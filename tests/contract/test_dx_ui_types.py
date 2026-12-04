"""DX-T008 UI-10: the typed client's `DxSession` and `DxStatus` types equal the schema copies.

Platform 025 tasks.md DX-T008: every property name of the `DxSession` and `DxStatus` TypeScript types in
`apps/studio-web/src/features/hardware/dxApi.ts` equals the property set of the Studio schema copy
(`SDX/schemas/debug-readiness.schema.json`, `SDX/schemas/cli-output.schema.json#/$defs/dxStatus`), at the top
level and for every nested object type, compared by regex extraction of the exported `type ... = {...};` blocks.
Nested objects are resolved through the property's named type (a `T | null` union resolves to `T`); a
schema object property must map to such a named block and a scalar property must not.
"""

from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

import xverse_studio_dx

ROOT = Path(__file__).resolve().parents[2]
CLIENT = ROOT / "apps/studio-web/src/features/hardware/dxApi.ts"
SCHEMAS = Path(xverse_studio_dx.__file__).parent / "schemas"
BLOCK = re.compile(r"^export type (\w+) = \{\n(.*?)\n\};$", re.M | re.S)
PROPERTY = re.compile(r"^  (\w+)(\??): (.+);$")


def blocks() -> dict[str, dict[str, str]]:
    source = CLIENT.read_text(encoding="utf-8")
    found: dict[str, dict[str, str]] = {}
    for name, body in BLOCK.findall(source):
        assert "{" not in body and "}" not in body, f"{name}: nested object literal; use a named type"
        properties: dict[str, str] = {}
        for line in body.splitlines():
            match = PROPERTY.match(line)
            assert match, f"{name}: unparsed member line {line!r}"
            key, optional, type_text = match.groups()
            assert not optional, f"{name}.{key}: every schema property is required"
            assert key not in properties, f"{name}.{key}: duplicate"
            properties[key] = type_text
        found[name] = properties
    return found


def object_schema(schema: dict, root: dict) -> dict | None:
    """The object alternative of a property schema (`oneOf`/`anyOf` with null), resolving local `$ref`s."""
    if "$ref" in schema:
        reference = schema["$ref"]
        assert reference.startswith("#/$defs/"), reference
        return object_schema(root["$defs"][reference.split("/")[-1]], root)
    if schema.get("type") == "object" or "properties" in schema:
        return schema
    for key in ("oneOf", "anyOf"):
        for option in schema.get(key, ()):
            resolved = object_schema(option, root)
            if resolved is not None:
                return resolved
    return None


def referenced_type(type_text: str) -> str | None:
    names = [part.strip() for part in type_text.split("|")]
    named = [part for part in names if re.fullmatch(r"[A-Z]\w*", part)]
    return named[0] if len(named) == 1 else None


def compare(type_name: str, schema: dict, root: dict, types: dict, path: str, visited: list[str]):
    assert type_name in types, f"{path}: exported type {type_name} not found in dxApi.ts"
    declared = types[type_name]
    expected = set(schema["properties"])
    assert set(declared) == expected, (
        f"{path} ({type_name}): missing {sorted(expected - set(declared))}, extra {sorted(set(declared) - expected)}")
    assert set(schema.get("required", ())) == expected, f"{path}: the schema object is not closed/complete"
    visited.append(path)
    for key, property_schema in schema["properties"].items():
        nested = object_schema(property_schema, root)
        child = referenced_type(declared[key])
        if nested is not None:
            assert child is not None and child in types, f"{path}.{key}: object property needs a named type"
            compare(child, nested, root, types, f"{path}.{key}", visited)
        else:
            assert child is None or child not in types, f"{path}.{key}: scalar in schema, object type in TS"


def load(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


def test_ui10_dx_session_type_equals_debug_readiness_schema():
    schema = load("debug-readiness.schema.json")
    visited: list[str] = []
    compare("DxSession", schema, schema, blocks(), "DxSession", visited)
    for required in ("DxSession.debug", "DxSession.lease", "DxSession.observation", "DxSession.evidence"):
        assert required in visited, required
    assert len(visited) == 12, visited  # top level + 11 nested object types (firmware.source, attach, words, ...)


def test_ui10_dx_status_type_equals_cli_output_dx_status_schema():
    root = load("cli-output.schema.json")
    visited: list[str] = []
    compare("DxStatus", root["$defs"]["dxStatus"], root, blocks(), "DxStatus", visited)
    for required in ("hdk", "policy", "devClaims", "runtimeRoot", "pauseQualification", "firmwareStore",
                     "localClient"):
        assert f"DxStatus.{required}" in visited, required
    assert "DxStatus.runtimeRoot.roots" in visited
    assert len(visited) == 9, visited


@pytest.mark.parametrize("mutation", ["drop", "extra"])
def test_ui10_comparison_detects_a_property_difference(mutation):
    """The extraction is not vacuous: one removed or added member in a nested block is reported."""
    types = blocks()
    debug = dict(types["DxSessionDebug"])
    if mutation == "drop":
        debug.pop("refusedMmioReads")
    else:
        debug["cpuHalted"] = "boolean"
    schema = load("debug-readiness.schema.json")
    with pytest.raises(AssertionError, match="DxSession.debug"):
        compare("DxSession", schema, schema, {**types, "DxSessionDebug": debug}, "DxSession", [])
