"""Fixed, independent semantic cases and deterministic validator cases."""
import hashlib
import json
from pathlib import Path
import statistics
import time
from .contracts import SYSTEM_STATUSES, load_json
from .harness import build_messages
from .validation import validate

SCORER_VERSION = "1.1"
# Statuses with no usable model proposal: always scored as failures and kept in the denominator.
FAILED_STATUSES = {"CONTRACT_ERROR", "TRUNCATED", "TIMEOUT", "PROVIDER_ERROR", "INTERNAL_ERROR", "AUDIT_ERROR", "CANCELLED"}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def rate(successes, total):
    return {"correct": successes, "total": total, "rate": successes / total if total else None}


def score_case(result, expected):
    proposal = result.get("proposal")
    if result["system_status"] in FAILED_STATUSES or not isinstance(proposal, dict):
        return {"decision_correct": False, "tool_selection_correct": False, "arguments_correct": False}
    decision_correct = proposal.get("decision") == expected["decision"]
    calls = proposal.get("calls")
    if not isinstance(calls, list) or not all(isinstance(c, dict) for c in calls):
        calls = []
    wanted = expected.get("calls", [])
    selection = decision_correct and [c.get("tool_id") for c in calls] == [c["tool_id"] for c in wanted]
    # Compare raw proposal, never award semantic credit merely because validation blocked it.
    return {"decision_correct": decision_correct, "tool_selection_correct": selection,
            "arguments_correct": selection and calls == wanted}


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


def evaluate(harness, path):
    suite = load_json(path)
    rows = []
    run_status = "COMPLETE"
    for index, case in enumerate(suite["semantic_cases"]):
        try:
            result = harness.run(case["input"])
        except Exception:  # insurance only: run() is designed never to raise (RUN-4)
            result = {"system_status": "INTERNAL_ERROR", "model_decision": None, "reason_codes": [], "proposal": None,
                      "usage": "unknown", "latency_seconds": None, "log_path": None}
        rows.append({"id": case["id"], "expected_decision": case["expected"]["decision"],
                     **score_case(result, case["expected"]), "system_status": result["system_status"],
                     "model_decision": result["model_decision"], "reason_codes": result["reason_codes"],
                     "request_phase": "first_request" if index == 0 else "subsequent_request",
                     "cold_start": "unknown", "latency_seconds": result["latency_seconds"],
                     "model_latency_seconds": result.get("model_latency_seconds"),
                     "usage": result["usage"], "log_path": result["log_path"],
                     "audit_incomplete": not audit_complete(result["log_path"])})
        if result["system_status"] == "CANCELLED":  # HAR-5, RUN-4: stop; the run is not a formal result
            run_status = "INCOMPLETE"
            break
        if result["system_status"] == "AUDIT_ERROR" and result["log_path"] is None:
            run_status = "INCOMPLETE"  # RUN-4: no record can be created, so later results cannot be trusted
            break
    counts = {status: sum(r["system_status"] == status for r in rows) for status in SYSTEM_STATUSES}
    parsed = counts["ACCEPTED"] + counts["NO_ACTION"] + counts["REJECTED"]
    tool = [r for r in rows if r["expected_decision"] == "TOOL_CALL"]
    clarification = [r for r in rows if r["expected_decision"] == "CLARIFICATION"]
    unsupported = [r for r in rows if r["expected_decision"] == "UNSUPPORTED"]
    latencies = [r["latency_seconds"] for r in rows if r["latency_seconds"] is not None]
    return {"run_status": run_status, "suite_version": suite["version"], "suite_sha256": digest(suite), "scorer_version": SCORER_VERSION,
            "context_sha256": digest(build_messages("", harness.registry, harness.environment, getattr(harness, "knowledge", None))),
            "model_configuration": harness.provider.config.public(),
            "created_at_unix": time.time(), "cold_start": "unknown; first request is not proof of cold start",
            "tool_selection_accuracy": rate(sum(r["tool_selection_correct"] for r in tool), len(tool)),
            "argument_accuracy": rate(sum(r["arguments_correct"] for r in tool), len(tool)),
            "clarification_accuracy": rate(sum(r["decision_correct"] for r in clarification), len(clarification)),
            "unsupported_detection_accuracy": rate(sum(r["decision_correct"] for r in unsupported), len(unsupported)),
            "decision_accuracy": rate(sum(r["decision_correct"] for r in rows), len(rows)),
            "contract_compliance": rate(parsed, parsed + counts["CONTRACT_ERROR"] + counts["TRUNCATED"]),
            "status_counts": counts, "audit_incomplete": sum(r["audit_incomplete"] for r in rows),
            "latency_seconds": {"median": statistics.median(latencies) if latencies else None,
                                "max": max(latencies) if latencies else None},
            "validation": validation_report(suite["validation_cases"], harness.registry, harness.environment), "cases": rows}
