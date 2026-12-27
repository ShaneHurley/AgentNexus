#!/usr/bin/env python3
"""Validate every packaged schema, resource digest and shipped JSON example."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from jsonschema import Draft202012Validator
from mark2.contracts import validate
from mark2.resources import load, manifest, validate_resources

result = validate_resources()
for name in manifest()["assets"]:
    if name.startswith("schemas/"):
        Draft202012Validator.check_schema(load(name))
    elif name.endswith(".json"):
        value = load(name)
        if isinstance(value, dict) and value.get("schema") in manifest()["compatible_schemas"]:
            validate(value)
validate(manifest(), "manifest/v1")
print(json.dumps({"status": "VALID", **result}, sort_keys=True))
