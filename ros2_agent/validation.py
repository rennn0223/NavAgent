"""Trust boundary: only accepted structured arguments become command previews."""
import json
import re
import shlex
from .contracts import check_schema, PROPOSAL_SCHEMA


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


def validate(proposal, registry, environment):
    errors = check_schema(proposal, PROPOSAL_SCHEMA)
    if errors:
        return {"accepted": False, "errors": errors, "previews": []}
    calls = proposal["calls"]
    if (proposal["decision"] == "TOOL_CALL") != bool(calls):
        errors.append("TOOL_CALL requires calls; all other decisions require an empty calls array")
    previews = []
    for i, call in enumerate(calls):
        tool = registry.get(call["tool_id"])
        if tool is None:
            errors.append(f"calls[{i}]: unknown tool")
            continue
        arguments = call["arguments"]
        issues = check_schema(arguments, tool["input_schema"], f"calls[{i}].arguments")
        if issues:
            errors.extend(issues)
            continue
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
                errors.append(f"calls[{i}]: precondition failed: {condition['path']}")
        try:
            argv = render(tool["ros2_command_mapping"], environment, arguments)
            tokens = [json.dumps(v, ensure_ascii=False, separators=(",", ":")) if isinstance(v, (dict, list)) else str(v) for v in argv]
            if any("\x00" in token or "\n" in token or "\r" in token for token in tokens):
                raise ValueError("Invalid command token")
            previews.append({"tool_id": call["tool_id"], "arguments": arguments, "argv": tokens, "command": shlex.join(tokens), "executed": False})
        except (KeyError, TypeError, ValueError):
            errors.append(f"calls[{i}]: command mapping could not be rendered")
    return {"accepted": not errors, "errors": errors, "previews": [] if errors else previews}
