"""Small, closed JSON-schema subset used by the registry and proposal contract."""
import json
import math
import re
from pathlib import Path

RESOURCES = Path(__file__).parent / "resources"
PROPOSAL_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["TOOL_CALL", "CLARIFICATION", "UNSUPPORTED", "NO_TOOL"]},
        "calls": {"type": "array", "maxItems": 32, "items": {
            "type": "object", "properties": {"tool_id": {"type": "string", "minLength": 1}, "arguments": {"type": "object"}},
            "required": ["tool_id", "arguments"], "additionalProperties": False}},
        "message": {"type": "string", "minLength": 1, "maxLength": 4000},
    },
    "required": ["decision", "calls", "message"], "additionalProperties": False,
}
DECISIONS = ("TOOL_CALL", "CLARIFICATION", "UNSUPPORTED", "NO_TOOL")
MAX_CALLS = 32
MAX_MESSAGE_LENGTH = 4000

# STS-1: exactly one system_status per request, and the single-request exit code for each.
EXIT_CODES = {
    "ACCEPTED": 0, "NO_ACTION": 0, "REJECTED": 1, "CONTRACT_ERROR": 1, "TRUNCATED": 1,
    "TIMEOUT": 2, "PROVIDER_ERROR": 2, "INTERNAL_ERROR": 3, "AUDIT_ERROR": 3, "CANCELLED": 130,
}
SYSTEM_STATUSES = tuple(EXIT_CODES)


class ContractError(ValueError):
    """L1 contract violation (VAL-1, VAL-2). The message is only the reason code, never model text."""
    def __init__(self, code, *more_codes):
        super().__init__(code)
        self.code = code
        self.codes = [code, *more_codes]


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ContractError("DUPLICATE_KEY")
            result[key] = value
        return result
    def constant(_):
        raise ContractError("NON_STANDARD_CONSTANT")
    def finite(literal):
        value = float(literal)
        if not math.isfinite(value):  # e.g. 1e999 overflows to inf without hitting parse_constant
            raise ContractError("NON_FINITE_NUMBER")
        return value
    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant, parse_float=finite)
    except ContractError:
        raise
    except (ValueError, RecursionError):  # JSONDecodeError, integer digit limit, excessive nesting
        raise ContractError("INVALID_JSON") from None


def _call_shape_ok(call):
    return (isinstance(call, dict) and set(call) == {"tool_id", "arguments"}
            and isinstance(call["tool_id"], str) and bool(call["tool_id"]) and isinstance(call["arguments"], dict))


def check_contract(proposal):
    """L1 envelope checks (DEC-2..DEC-5), independent of the registry. Returns reason codes."""
    if not isinstance(proposal, dict):
        return ["NOT_AN_OBJECT"]
    codes = []
    fields = {"decision", "calls", "message"}
    if fields - proposal.keys():
        codes.append("MISSING_FIELD")
    if proposal.keys() - fields:
        codes.append("EXTRA_FIELD")
    decision = proposal.get("decision")
    valid_decision = isinstance(decision, str) and decision in DECISIONS
    if "decision" in proposal and not valid_decision:
        codes.append("INVALID_DECISION")
    if "calls" in proposal:
        calls = proposal["calls"]
        if not isinstance(calls, list):
            codes.append("INVALID_CALL_SHAPE")
        else:
            if decision == "TOOL_CALL" and not calls:
                codes.append("CALLS_EMPTY")
            if valid_decision and decision != "TOOL_CALL" and calls:
                codes.append("CALLS_NOT_EMPTY")
            if len(calls) > MAX_CALLS:
                codes.append("TOO_MANY_CALLS")
            if not all(_call_shape_ok(call) for call in calls):
                codes.append("INVALID_CALL_SHAPE")
    if "message" in proposal:
        message = proposal["message"]
        if not isinstance(message, str):
            codes.append("INVALID_MESSAGE")
        elif not message:
            codes.append("EMPTY_MESSAGE")
        elif len(message) > MAX_MESSAGE_LENGTH:
            codes.append("MESSAGE_TOO_LONG")
    return codes


def _field(parent, name):
    return name if parent is None else f"{parent}.{name}"


def check_schema(value, schema, field=None):
    """Closed JSON-schema subset for tool arguments. Returns (reason_code, field) pairs.

    `field` is built only from names defined in the schema (VAL-8); a model-supplied
    extra key is reported against its parent and never echoed.
    """
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "number": (int, float), "integer": int}
    kind = schema.get("type")
    if kind and (not isinstance(value, types[kind]) or (kind in ("number", "integer") and isinstance(value, bool))):
        return [("WRONG_TYPE", field)]
    errors = []
    if isinstance(value, float) and not math.isfinite(value):
        errors.append(("WRONG_TYPE", field))
    if "enum" in schema and value not in schema["enum"]:
        errors.append(("ENUM_VIOLATION", field))
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(("MISSING_ARGUMENT", _field(field, key)))
        for key, item in value.items():
            if key in properties:
                errors.extend(check_schema(item, properties[key], _field(field, key)))
            elif schema.get("additionalProperties") is False:
                errors.append(("EXTRA_ARGUMENT", field))
    if isinstance(value, list):
        if len(value) > schema.get("maxItems", float("inf")):
            errors.append(("TOO_LONG", field))
        for i, item in enumerate(value):
            errors.extend(check_schema(item, schema.get("items", {}), f"{field or ''}[{i}]"))
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append(("TOO_SHORT", field))
        if len(value) > schema.get("maxLength", float("inf")):
            errors.append(("TOO_LONG", field))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < schema.get("minimum", -float("inf")) or value > schema.get("maximum", float("inf")):
            errors.append(("OUT_OF_RANGE", field))
    return errors


def load_json(path):
    return strict_json(Path(path).read_text(encoding="utf-8"))


def load_knowledge(path):
    """KNO-1: the file may open with an HTML comment holding its sources; that header is not knowledge
    and is never sent to the model. Returns the remaining text; empty text is rejected (N5)."""
    text = path.read_text(encoding="utf-8")
    stripped = text.lstrip()
    if stripped.startswith("<!--"):
        end = stripped.find("-->")
        if end == -1:
            raise ValueError("Knowledge header comment is not closed")
        text = stripped[end + 3:].lstrip("\r\n")
    if not text.strip():
        raise ValueError("Knowledge file is empty")  # N5: an empty file must not be labelled arm B
    return text


def load_registry(path=None):
    tools = load_json(path or RESOURCES / "tools.json")
    registry = {}
    supported = {"type", "properties", "required", "additionalProperties", "items", "enum", "minLength", "maxLength", "maxItems", "minimum", "maximum"}
    def verify_schema(schema):
        if not isinstance(schema, dict) or set(schema) - supported:
            raise ValueError("Unsupported registry schema keyword")
        if schema.get("type") not in {"object", "array", "string", "boolean", "number", "integer"}:
            raise ValueError("Registry schema must declare a supported type")
        if schema["type"] == "object" and schema.get("additionalProperties") is not False:
            raise ValueError("Tool object schemas must be closed")
        for sub in schema.get("properties", {}).values():
            verify_schema(sub)
        if "items" in schema:
            verify_schema(schema["items"])
    for tool in tools:
        for key in ("id", "description", "input_schema", "output_description", "preconditions", "ros2_command_mapping"):
            if key not in tool:
                raise ValueError(f"Missing tool field: {key}")
        if tool["id"] in registry:
            raise ValueError("Duplicate tool ID")
        verify_schema(tool["input_schema"])
        for condition in tool["preconditions"]:
            if set(condition) not in ({"path", "equals"}, {"path", "contains_argument"}):
                raise ValueError("Unsupported precondition")
        if not isinstance(tool["ros2_command_mapping"], list) or not tool["ros2_command_mapping"]:
            raise ValueError("Command mapping must be a nonempty argv list")
        registry[tool["id"]] = tool
    return registry


_REFERENCE = re.compile(r"\{(environment|arguments)\.([^{}]+)\}")


def check_registry_against_environment(registry, environment):
    """Load-time checks (REG-5, REG-6, TB-6). Raises ValueError on the first problem.

    - every "{environment.<path>}" in a command mapping resolves in the Fixture (a path segment
      starting with "$" is an argument lookup; only the part before it is checked);
    - "{arguments.<name>}" may only reference an argument whose schema has an enum, so free model
      text can never reach argv;
    - every number in the Fixture is finite.
    """
    def strings(value):
        if isinstance(value, dict):
            for item in value.values():
                yield from strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from strings(item)
        elif isinstance(value, str):
            yield value

    for tool in registry.values():
        properties = tool["input_schema"].get("properties", {})
        for text in strings(tool["ros2_command_mapping"]):
            match = _REFERENCE.fullmatch(text)
            if not match:
                continue
            root, path = match.groups()
            if root == "arguments":
                if "enum" not in properties.get(path, {}):
                    raise ValueError("Mapping may reference only enum-constrained arguments directly")
                continue
            node = environment
            for key in path.split("."):
                if key.startswith("$"):
                    break
                if not isinstance(node, dict) or key not in node:
                    raise ValueError("Mapping references a Fixture path that does not exist")
                node = node[key]

    def check_finite(value):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("Fixture numbers must be finite")
        for item in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
            check_finite(item)
    check_finite(environment)
    check_waypoint_aliases(environment)


def check_waypoint_aliases(environment):
    """D15, ENV-1: aliases are model-visible environment facts. Each is a nonempty string, no alias repeats,
    and no alias equals a canonical waypoint key. The validator still accepts canonical keys only (VAL-7)."""
    waypoints = environment.get("waypoints")
    if not isinstance(waypoints, dict):
        raise ValueError("Fixture waypoints must be an object")
    seen = set()
    for waypoint in waypoints.values():
        aliases = waypoint.get("aliases", []) if isinstance(waypoint, dict) else None
        if not isinstance(aliases, list):
            raise ValueError("Waypoint aliases must be a list")
        for alias in aliases:
            if not isinstance(alias, str) or not alias.strip():
                raise ValueError("Waypoint aliases must be nonempty strings")
            if alias in seen or alias in waypoints:
                raise ValueError("Waypoint aliases must be unique and differ from waypoint keys")
            seen.add(alias)
