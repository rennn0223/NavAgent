"""Trust boundary: only accepted structured arguments become command previews."""
import json
import re
import shlex
from .contracts import check_contract, check_schema


def lookup(root, path, arguments=None):
    value = root
    for key in path.split("."):
        if key.startswith("$"):
            key = arguments[key[1:]]
        value = value[key]
    return value


def render(value, environment, arguments):
    if isinstance(value, dict):
        return {k: render(v, environment, arguments) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, environment, arguments) for v in value]
    if isinstance(value, str):
        match = re.fullmatch(r"\{(environment|arguments)\.([^{}]+)\}", value)
        if match:
            root = environment if match[1] == "environment" else arguments
            return lookup(root, match[2], arguments)
    return value


def _error(code, call_index=None, field=None):
    # VAL-5, VAL-8: structured errors; `field` only ever holds schema/registry-defined names.
    return {"call_index": call_index, "code": code, "field": field}


def validate(proposal, registry, environment):
    contract = check_contract(proposal)
    if contract:
        return {"accepted": False, "errors": [_error(code) for code in contract], "previews": []}
    errors, previews = [], []
    for i, call in enumerate(proposal["calls"]):
        tool = registry.get(call["tool_id"])
        if tool is None:
            errors.append(_error("UNKNOWN_TOOL", i))
            continue
        arguments = call["arguments"]
        issues = check_schema(arguments, tool["input_schema"])
        if issues:
            errors.extend(_error(code, i, field) for code, field in issues)
            continue
        lookup_failed = False
        for condition in tool["preconditions"]:
            try:
                actual = lookup(environment, condition["path"])
                if "equals" in condition:
                    expected = condition["equals"]
                    passed = type(actual) is type(expected) and actual == expected
                else:
                    key = arguments[condition["contains_argument"]]
                    passed = isinstance(actual, dict) and key in actual
            except (KeyError, TypeError):
                passed = False
            if not passed:
                if "equals" in condition:
                    errors.append(_error(f"PRECONDITION_FAILED:{condition['path']}", i))
                else:
                    errors.append(_error("UNKNOWN_LOOKUP_KEY", i, condition["contains_argument"]))
                    lookup_failed = True
        if lookup_failed:
            continue  # the mapping would fail only as a consequence; MAPPING_FAILED is kept for registry/fixture faults
        try:
            argv = render(tool["ros2_command_mapping"], environment, arguments)
            tokens = [json.dumps(v, ensure_ascii=False, separators=(",", ":")) if isinstance(v, (dict, list)) else str(v) for v in argv]
            if any("\x00" in token or "\n" in token or "\r" in token for token in tokens):
                raise ValueError("Invalid command token")
            previews.append({"tool_id": call["tool_id"], "arguments": arguments, "argv": tokens, "command": shlex.join(tokens), "executed": False})
        except (KeyError, TypeError, ValueError):
            errors.append(_error("MAPPING_FAILED", i))
    return {"accepted": not errors, "errors": errors, "previews": [] if errors else previews}
