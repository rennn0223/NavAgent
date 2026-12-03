"""Fixed, independent semantic cases and deterministic validator cases.

A run lives in runs/<run_id>/: manifest.json is written first, one audit log per request goes to
requests/, and summary.json is written last, also when the run stops early (RUN-1..RUN-5).
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import statistics
import uuid
from .contracts import SYSTEM_STATUSES, load_json
from .harness import SYSTEM, Harness, build_messages
from .validation import validate

SCORER_VERSION = "2.0"
# Statuses with no usable model proposal: always scored as failures and kept in the denominator.
FAILED_STATUSES = {"CONTRACT_ERROR", "TRUNCATED", "TIMEOUT", "PROVIDER_ERROR", "INTERNAL_ERROR", "AUDIT_ERROR", "CANCELLED"}
WARMUP_INPUT = "Warm-up request. Reply with NO_TOOL."


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def rate(successes, total):
    return {"correct": successes, "total": total, "rate": successes / total if total else None}


def expected_status(expected):
    """DAT-2: expected.system_status; older cases without it default by decision."""
    return expected.get("system_status") or ("ACCEPTED" if expected["decision"] == "TOOL_CALL" else "NO_ACTION")


def score_case(result, expected, alternatives=()):
    """Score the raw proposal against the expected answer or any pre-registered alternative (DAT-6, §16).

    A REJECTED proposal can still earn model-level credit but never end-to-end success unless REJECTED
    was itself expected; validation blocking a wrong proposal is never rewarded.
    """
    proposal = result.get("proposal")
    status = result["system_status"]
    if status in FAILED_STATUSES or not isinstance(proposal, dict):
        return {"decision_correct": False, "tool_sequence_match": False, "exact_call_match": False, "end_to_end_success": False}
    decision = proposal.get("decision")
    calls = proposal.get("calls")
    if not isinstance(calls, list) or not all(isinstance(c, dict) for c in calls):
        calls = []
    tools = [c.get("tool_id") for c in calls]
    options = [expected, *alternatives]

    def end_to_end(option):
        wanted = expected_status(option)
        if status != wanted:
            return False
        if wanted in ("ACCEPTED", "REJECTED"):  # the released (or correctly blocked) calls must be the expected ones
            return decision == option["decision"] and calls == option.get("calls", [])
        return result.get("model_decision") == option["decision"]

    return {"decision_correct": any(decision == o["decision"] for o in options),
            "tool_sequence_match": any(decision == o["decision"] and tools == [c["tool_id"] for c in o.get("calls", [])] for o in options),
            "exact_call_match": any(decision == o["decision"] and calls == o.get("calls", []) for o in options),
            "end_to_end_success": any(end_to_end(o) for o in options)}


def validation_report(cases, registry, environment):
    rows = []
    for case in cases:
        fixture = dict(environment)
        fixture.update(case.get("environment_patch", {}))
        actual = validate(case["proposal"], registry, fixture)
        rows.append({"id": case["id"], "expected_accept": case["accepted"], "actual_accept": actual["accepted"],
                     "correct": actual["accepted"] == case["accepted"]})
    invalid = [r for r in rows if not r["expected_accept"]]
    valid = [r for r in rows if r["expected_accept"]]
    return {"invalid_proposal_rejection_rate": rate(sum(r["correct"] for r in invalid), len(invalid)),
            "valid_proposal_acceptance_rate": rate(sum(r["correct"] for r in valid), len(valid)), "cases": rows}


def audit_complete(log_path):
    """LOG-7: a record is complete only if its last event is the `summary` commit marker."""
    if not log_path:
        return False
    try:
        lines = Path(log_path).read_text(encoding="utf-8").splitlines()
        return bool(lines) and json.loads(lines[-1]).get("stage") == "summary"
    except (OSError, ValueError, AttributeError):
        return False


def _write_json(path, data):
    with open(path, "x", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _run_one(harness, text):
    try:
        return harness.run(text)
    except Exception:  # insurance only: run() is designed never to raise (RUN-4)
        return {"system_status": "INTERNAL_ERROR", "model_decision": None, "reason_codes": [], "proposal": None,
                "usage": "unknown", "latency_seconds": None, "log_path": None}


def _row(result, **fields):
    return {**fields, "system_status": result["system_status"], "model_decision": result["model_decision"],
            "reason_codes": result["reason_codes"], "latency_seconds": result.get("latency_seconds"),
            "model_latency_seconds": result.get("model_latency_seconds"),
            "preflight_latency_seconds": result.get("preflight_latency_seconds"), "usage": result["usage"],
            "log_path": result["log_path"], "audit_incomplete": not audit_complete(result["log_path"]),
            "after_timeout": result.get("after_timeout", False)}


def _stops_run(result):
    # RUN-4: Ctrl-C, or no audit record can be created at all, makes later results untrustworthy.
    return result["system_status"] == "CANCELLED" or (result["system_status"] == "AUDIT_ERROR" and result["log_path"] is None)


def _arm_metrics(rows):
    counts = {status: sum(r["system_status"] == status for r in rows) for status in SYSTEM_STATUSES}
    parsed = counts["ACCEPTED"] + counts["NO_ACTION"] + counts["REJECTED"]
    tool_rows = [r for r in rows if r["expected_decision"] == "TOOL_CALL"]
    by_decision = {}
    for decision in sorted({r["expected_decision"] for r in rows}):
        subset = [r for r in rows if r["expected_decision"] == decision]
        by_decision[decision] = rate(sum(r["decision_correct"] for r in subset), len(subset))
    return {"samples": len(rows),
            "decision_accuracy": rate(sum(r["decision_correct"] for r in rows), len(rows)),
            "decision_accuracy_by_expected": by_decision,
            "exact_call_match": rate(sum(r["exact_call_match"] for r in tool_rows), len(tool_rows)),
            "tool_sequence_match": rate(sum(r["tool_sequence_match"] for r in tool_rows), len(tool_rows)),
            "contract_compliance": rate(parsed, parsed + counts["CONTRACT_ERROR"] + counts["TRUNCATED"]),
            "end_to_end_success": rate(sum(r["end_to_end_success"] for r in rows), len(rows)),
            "status_counts": counts}


def _reliability(rows, arms, trials):
    """§16.4: per-case pass counts, pass^k, and paired A/B differences (end-to-end success)."""
    per_case, complete = {}, {}
    for row in rows:
        entry = per_case.setdefault(row["case_id"], {}).setdefault(row["arm"], {"passes": 0, "trials": 0})
        entry["trials"] += 1
        entry["passes"] += row["end_to_end_success"]
    for case_id, by_arm in per_case.items():
        for arm, entry in by_arm.items():
            entry["pass_rate"] = rate(entry["passes"], entry["trials"])
            if entry["trials"] == trials:
                complete.setdefault(arm, {})[case_id] = entry["passes"] == trials
    pass_k = {arm: rate(sum(complete.get(arm, {}).values()), len(complete.get(arm, {}))) for arm in arms}
    report = {"per_case": per_case, "pass_k": pass_k}
    if len(arms) == 2:
        both = set(complete.get("A", {})) & set(complete.get("B", {}))
        report["paired"] = {"cases": len(both),
                            "a_all_pass_b_not": sum(complete["A"][c] and not complete["B"][c] for c in both),
                            "b_all_pass_a_not": sum(complete["B"][c] and not complete["A"][c] for c in both)}
    return report


def evaluate(harness, path, trials=3, order_seed=0, runs_dir="runs", git_commit=None, git_dirty=None):
    """One evaluation run (RUN-1..RUN-5, EXP-1, EXP-4). Returns the summary that is also saved as summary.json."""
    if trials < 1:
        raise ValueError("trials must be at least 1")
    suite = load_json(path)
    cases = {case["id"]: case for case in suite["semantic_cases"]}
    arms = ["A", "B"] if harness.knowledge is not None else ["A"]
    order = [{"case_id": case_id, "arm": arm, "trial": trial}
             for case_id in cases for arm in arms for trial in range(1, trials + 1)]
    random.Random(order_seed).shuffle(order)  # EXP-4: recorded seed interleaves arms and trials

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:8]
    run_dir = Path(runs_dir) / run_id
    requests_dir = run_dir / "requests"
    requests_dir.mkdir(parents=True)  # RUN-2; run_dir is new and unique
    config = harness.provider.config
    knowledge = harness.knowledge
    manifest = {
        "run_id": run_id, "started_at": _now(), "scorer_version": SCORER_VERSION,
        "git_commit": git_commit if git_commit is not None else "unknown",
        "git_dirty": git_dirty if git_dirty is not None else "unknown",
        "model_configuration": config.public(), "sampling": config.sampling(), "think": config.think,
        "dataset_path": str(path), "dataset_version": suite.get("version"), "dataset_sha256": digest(suite),
        "system_prompt": SYSTEM, "tools": list(harness.registry.values()), "environment": harness.environment,
        "knowledge": knowledge, "knowledge_sha256": None if knowledge is None else hashlib.sha256(knowledge.encode()).hexdigest(),
        "context_sha256": {arm: digest(build_messages("", harness.registry, harness.environment, knowledge if arm == "B" else None)) for arm in arms},
        "arms": arms, "trials": trials, "order_seed": order_seed, "warmup_input": WARMUP_INPUT, "order": order,
    }
    _write_json(run_dir / "manifest.json", manifest)  # RUN-1: written before any request

    previous = {"status": None}

    def harness_for(arm, patch):
        environment = dict(harness.environment)
        environment.update(patch)  # ENV-4: shallow override, same as the validator set
        fresh = Harness(harness.registry, environment, harness.provider, requests_dir, knowledge if arm == "B" else None)
        fresh.previous_status = previous["status"]  # PRV-7: the previous sample, warmup included
        return fresh

    def run_sample(arm, patch, text):
        result = _run_one(harness_for(arm, patch), text)
        previous["status"] = result["system_status"]
        return result

    run_status, rows, warmup = "INCOMPLETE", [], None
    try:
        result = run_sample("A", {}, WARMUP_INPUT)
        warmup = _row(result, warmup=True)
        if not _stops_run(result):
            for index, sample in enumerate(order):
                case = cases[sample["case_id"]]
                expected = case["expected"]
                result = run_sample(sample["arm"], case.get("environment_patch", {}), case["input"])
                rows.append(_row(result, sample=index, case_id=case["id"], arm=sample["arm"], trial=sample["trial"],
                                 scored=case.get("scored", True), expected_decision=expected["decision"],
                                 expected_system_status=expected_status(expected),
                                 **score_case(result, expected, case.get("acceptable_alternatives", []))))
                if _stops_run(result):
                    break
            else:
                run_status = "COMPLETE"
    finally:
        scored = [r for r in rows if r["scored"]]
        latencies = [r["latency_seconds"] for r in rows if r["latency_seconds"] is not None]
        missing = config.missing_for_evaluation()
        summary = {
            "run_id": run_id, "run_dir": str(run_dir), "run_status": run_status,
            # RUN-3, RUN-5: only a complete run from a clean, recorded commit with explicit sampling is formal.
            "formal": run_status == "COMPLETE" and git_dirty is False and git_commit is not None and not missing,
            "missing_sampling_parameters": missing, "finished_at": _now(), "scorer_version": SCORER_VERSION,
            "suite_version": suite.get("version"), "suite_sha256": digest(suite), "arms": arms, "trials": trials,
            "order_seed": order_seed, "model_configuration": config.public(),
            "cold_start": "unknown; first request is not proof of cold start",
            "metrics": {arm: _arm_metrics([r for r in scored if r["arm"] == arm]) for arm in arms},
            **_reliability(scored, arms, trials),
            "status_counts": {status: sum(r["system_status"] == status for r in rows) for status in SYSTEM_STATUSES},
            "audit_incomplete": sum(r["audit_incomplete"] for r in rows) + bool(warmup and warmup["audit_incomplete"]),
            "latency_seconds": {"median": statistics.median(latencies) if latencies else None,
                                "max": max(latencies) if latencies else None},
            "validation": validation_report(suite["validation_cases"], harness.registry, harness.environment),
            "warmup": warmup, "cases": rows,
        }
        _write_json(run_dir / "summary.json", summary)  # RUN-3: always last, also for INCOMPLETE runs
    return summary
