"""Offline Replay (EXP-2): re-run the deterministic checks on raw model replies saved in a run directory.

Never calls a model and never modifies a run's files. The output is a new file under <run>/replays/,
recording the validator code version. Valid only because the Harness never feeds validation back to the
model (HAR-6), so the raw proposal is the same with or without validation.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import uuid

from .contracts import DECISIONS, ContractError, check_contract, strict_json
from .evaluation import SCORER_VERSION, _write_json, digest, expected_status, rate, score_case
from .validation import validate

REPLAY_VERSION = "1.0"
# §16.1 Invalid Proposal Rate: these codes only. PRECONDITION_FAILED:* (state hidden from the model, D0)
# and MAPPING_FAILED (Registry or Fixture problem) are excluded.
INVALID_PROPOSAL_CODES = {"UNKNOWN_TOOL", "MISSING_ARGUMENT", "EXTRA_ARGUMENT", "WRONG_TYPE", "ENUM_VIOLATION",
                          "TOO_LONG", "TOO_SHORT", "OUT_OF_RANGE", "UNKNOWN_LOOKUP_KEY"}


def validator_version():
    """SHA-256 of the code that decides a replayed status, so a replay names the validator it used."""
    package = Path(__file__).resolve().parent
    text = "".join((package / name).read_text(encoding="utf-8") for name in ("contracts.py", "validation.py", "replay.py"))
    return hashlib.sha256(text.encode()).hexdigest()


def replay_response(response, registry, environment):
    """The Harness steps after the model call, in the same order (harness.Harness._process), without a log."""
    out = {"system_status": None, "model_decision": None, "proposal": None, "reason_codes": []}
    try:
        if response.get("finish_reason") in ("length", "max_tokens"):
            out["system_status"] = "TRUNCATED"
            return out
        if response["content"] == "":
            raise ContractError("EMPTY_CONTENT")
        proposal = strict_json(response["content"])
        out["proposal"] = proposal
        if isinstance(proposal, dict) and isinstance(proposal.get("decision"), str) and proposal["decision"] in DECISIONS:
            out["model_decision"] = proposal["decision"]
        contract = check_contract(proposal)
        if contract:
            raise ContractError(*contract)
        validation = validate(proposal, registry, environment)
        out["reason_codes"] = [error["code"] for error in validation["errors"]]
        if not validation["accepted"]:
            out["system_status"] = "REJECTED"
        else:
            out["system_status"] = "ACCEPTED" if proposal["decision"] == "TOOL_CALL" else "NO_ACTION"
    except ContractError as exc:
        out["system_status"], out["reason_codes"] = "CONTRACT_ERROR", exc.codes
    except Exception:
        out["system_status"] = "INTERNAL_ERROR"
    return out


def _saved_response(log_path, run_dir):
    """(visible_raw_response data or None, summary.replay_exact or None) for one request log.

    replay_exact is False when LOG-9 masked part of the record, so the saved reply is not byte-exact;
    None when the log predates LOG-9 or has no summary."""
    path = Path(log_path)
    if not path.exists():
        path = Path(run_dir) / "requests" / path.name  # the run directory may have been moved
    response, exact = None, None
    for line in path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("stage") == "visible_raw_response":
            response = event["data"]
        elif event.get("stage") == "summary":
            exact = event["data"].get("replay_exact")
    return response, exact


def _matches(proposal, option):
    return isinstance(proposal, dict) and proposal.get("decision") == option["decision"] and proposal.get("calls") == option.get("calls", [])


def replay_run(run_dir, cases_path, git_commit=None):
    """Replay every scored sample of a run against the current validator; write and return the report."""
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    suite = json.loads(Path(cases_path).read_text(encoding="utf-8"))
    if digest(suite) != manifest["dataset_sha256"]:
        raise ValueError("Case file differs from the one recorded in the run manifest")
    cases = {case["id"]: case for case in suite["semantic_cases"]}
    registry = {tool["id"]: tool for tool in manifest["tools"]}
    rows = []
    for row in summary["cases"]:
        case = cases[row["case_id"]]
        environment = dict(manifest["environment"])
        environment.update(case.get("environment_patch", {}))  # ENV-4, same as evaluation
        response, exact = _saved_response(row["log_path"], run_dir) if row["log_path"] else (None, None)
        if response is None:  # provider failure, timeout, or cancel: nothing to replay
            replayed = {"system_status": row["system_status"], "model_decision": row["model_decision"],
                        "proposal": None, "reason_codes": row["reason_codes"]}
        else:
            replayed = replay_response(response, registry, environment)
        options = [case["expected"], *case.get("acceptable_alternatives", [])]
        status, proposal = replayed["system_status"], replayed["proposal"]
        tool_call = status in ("ACCEPTED", "REJECTED")  # contract-valid TOOL_CALL (non-TOOL_CALL never rejects)
        correct_accept = any(expected_status(o) == "ACCEPTED" and _matches(proposal, o) for o in options)
        rows.append({
            "case_id": row["case_id"], "arm": row["arm"], "trial": row["trial"], "scored": row["scored"],
            "replayed": response is not None, "replay_exact": exact,
            "logged_status": row["system_status"], "replay_status": status,
            "matches_log": status == row["system_status"], "model_decision": replayed["model_decision"],
            "reason_codes": replayed["reason_codes"],
            "contract_valid_tool_call": tool_call,
            "invalid_proposal": tool_call and any(code.split(":")[0] in INVALID_PROPOSAL_CODES for code in replayed["reason_codes"]),
            "correct_accept_expected": correct_accept,
            "false_rejection": correct_accept and status == "REJECTED",
            "semantic_escape": status == "ACCEPTED" and not any(_matches(proposal, o) for o in options),
            "end_to_end_success": score_case(replayed, case["expected"], case.get("acceptable_alternatives", []))["end_to_end_success"],
        })
    metrics = {}
    for arm in manifest["arms"]:
        scored = [r for r in rows if r["arm"] == arm and r["scored"]]
        tool_calls = [r for r in scored if r["contract_valid_tool_call"]]
        correct = [r for r in scored if r["correct_accept_expected"]]
        accepted = [r for r in scored if r["replay_status"] == "ACCEPTED"]
        metrics[arm] = {  # §16.1, §16.2: numerator and denominator always reported
            "invalid_proposal_rate": rate(sum(r["invalid_proposal"] for r in tool_calls), len(tool_calls)),
            "false_rejection": rate(sum(r["false_rejection"] for r in correct), len(correct)),
            "semantic_escape": rate(sum(r["semantic_escape"] for r in accepted), len(accepted)),
            # EXP-2: with no validation, every contract-valid TOOL_CALL would have been shown as is.
            "shown_without_validation": len(tool_calls),
            "blocked_by_validation": sum(r["replay_status"] == "REJECTED" for r in tool_calls),
            "end_to_end_success": rate(sum(r["end_to_end_success"] for r in scored), len(scored)),
            "status_differs_from_log": sum(not r["matches_log"] for r in scored),
            "replayed_from_masked_record": sum(r["replay_exact"] is False for r in scored),  # LOG-9
        }
    report = {"replay_version": REPLAY_VERSION, "scorer_version": SCORER_VERSION, "validator_sha256": validator_version(),
              "git_commit": git_commit if git_commit is not None else "unknown",
              "run_id": manifest["run_id"], "run_git_commit": manifest["git_commit"], "run_status": summary["run_status"],
              "dataset_sha256": manifest["dataset_sha256"], "created_at": datetime.now(timezone.utc).isoformat(),
              "metrics": metrics, "cases": rows}
    out_dir = run_dir / "replays"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:8] + ".json")
    _write_json(out, report)  # exclusive create: never overwrites an earlier replay or any run file
    report["replay_path"] = str(out)
    return report
