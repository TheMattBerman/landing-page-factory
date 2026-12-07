"""Minimal JSON Schema (2020-12 subset) validator, stdlib only.

Supports: type, enum, const, required, properties, additionalProperties,
items, minItems, minLength, pattern, anyOf, oneOf, $ref to #/$defs/<name>.
That covers the kit's own schemas in schemas/; it is not a general validator.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas"
TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "integer": int, "number": (int, float), "null": type(None),
}


def _type_ok(value, t) -> bool:
    if isinstance(t, list):
        return any(_type_ok(value, x) for x in t)
    if t in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, TYPES[t])


def validate(value, schema: dict, root: dict | None = None, path: str = "$") -> list[str]:
    root = root or schema
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        return validate(value, root["$defs"][name], root, path)
    errs: list[str] = []
    if "type" in schema and not _type_ok(value, schema["type"]):
        return [f"{path}: expected {schema['type']}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: {value!r} not in {schema['enum']}")
    if "const" in schema and value != schema["const"]:
        errs.append(f"{path}: must be {schema['const']!r}")
    for key in ("anyOf", "oneOf"):
        if key in schema:
            matches = sum(1 for s in schema[key] if not validate(value, s, root, path))
            if matches == 0 or (key == "oneOf" and matches > 1):
                errs.append(f"{path}: does not match {key}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errs.append(f"{path}: shorter than {schema['minLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{path}: does not match {schema['pattern']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errs.append(f"{path}: fewer than {schema['minItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                errs += validate(item, schema["items"], root, f"{path}[{i}]")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errs.append(f"{path}: missing required '{key}'")
        props = schema.get("properties", {})
        for key, item in value.items():
            if key in props:
                errs += validate(item, props[key], root, f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                errs.append(f"{path}: unexpected key '{key}'")
            elif isinstance(schema.get("additionalProperties"), dict):
                errs += validate(item, schema["additionalProperties"], root, f"{path}.{key}")
    return errs


def load_schema(name: str) -> dict:
    return json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))


def check_file(path: Path, name: str) -> list[str]:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")), load_schema(name))


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 3:
        print("usage: schema_check.py SCHEMA_NAME FILE.json", file=sys.stderr)
        raise SystemExit(2)
    problems = check_file(Path(sys.argv[2]), sys.argv[1])
    for p in problems:
        print(p)
    raise SystemExit(1 if problems else 0)
