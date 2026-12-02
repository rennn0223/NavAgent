"""Small, closed JSON-schema subset used by the registry and proposal contract."""
import json
import math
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


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result
    def invalid(value):
        raise ValueError(f"Invalid JSON constant: {value}")
    return json.loads(text, object_pairs_hook=pairs, parse_constant=invalid)


def check_schema(value, schema, path="$"):
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "number": (int, float), "integer": int}
    kind = schema.get("type")
    if kind and (not isinstance(value, types[kind]) or (kind in ("number", "integer") and isinstance(value, bool))):
        return [f"{path}: expected {kind}"]
    errors = []
    if isinstance(value, float) and not math.isfinite(value):
        errors.append(f"{path}: non-finite number")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value outside enum")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key}: required")
        for key, item in value.items():
            if key in properties:
                errors.extend(check_schema(item, properties[key], f"{path}.{key}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}.{key}: unexpected property")
    if isinstance(value, list):
        if len(value) > schema.get("maxItems", float("inf")):
            errors.append(f"{path}: too many items")
        for i, item in enumerate(value):
            errors.extend(check_schema(item, schema.get("items", {}), f"{path}[{i}]"))
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", float("inf")):
            errors.append(f"{path}: invalid string length")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < schema.get("minimum", -float("inf")) or value > schema.get("maximum", float("inf")):
            errors.append(f"{path}: outside numeric bounds")
    return errors


def load_json(path):
    return strict_json(Path(path).read_text(encoding="utf-8"))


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
