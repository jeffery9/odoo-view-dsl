#!/usr/bin/env python3
"""DSL schema validation script: proves that schema/dsl_schema.yaml (default) / dsl_schema.json
is self-consistent, admits valid examples, and rejects invalid DSL.

The YAML and JSON schemas are byte-equivalent (programmatically dumped, round-trip consistent),
and the validation logic works for both. By default the script loads the YAML version first
(consistent with the project's "YAML as the primary language" positioning) and falls back to
the JSON version if it is missing.

Usage:
  python3 schema/validate.py                 # validate all examples under examples/ + counter-cases
  python3 schema/validate.py <file.yaml>...   # validate the specified files
  python3 schema/validate.py --schema schema/dsl_schema.json  # specify a schema
Dependencies: jsonschema (pip install jsonschema), pyyaml (pip install pyyaml)
"""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "schema"
EXAMPLES_DIR = ROOT / "examples"

# Default to YAML (the primary language), fall back to JSON; use --schema to specify explicitly
def _resolve_schema(path_arg=None) -> Path:
    if path_arg:
        return Path(path_arg)
    for cand in ("dsl_schema.yaml", "dsl_schema.json"):
        p = SCHEMA_DIR / cand
        if p.exists():
            return p
    return SCHEMA_DIR / "dsl_schema.yaml"

SCHEMA_PATH = _resolve_schema(os.environ.get("DSL_SCHEMA"))


def _load_schema(path: Path):
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".yaml", ".yml"):
        return yaml.safe_load(text)
    return json.loads(text)


_schema = _load_schema(SCHEMA_PATH)
# Self-consistency check: the schema itself must be a valid Draft 2020-12 document
Draft202012Validator.check_schema(_schema)
VALIDATOR = Draft202012Validator(_schema)


def load(path: Path):
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".yaml", ".yml"):
        return yaml.safe_load(text)
    return json.loads(text)


def errors_of(doc) -> list:
    return sorted(VALIDATOR.iter_errors(doc), key=lambda e: list(e.path))


def check_example(path: Path) -> bool:
    doc = load(path)
    errs = errors_of(doc)
    if errs:
        print(f"  [FAIL] {path.name}: {len(errs)} structural error(s)")
        for e in errs[:8]:
            loc = "/".join(str(p) for p in e.path) or "<root>"
            print(f"        - {loc}: {e.message}")
        return False
    print(f"  [PASS] {path.name}: structurally valid")
    return True


# ── Counter-cases: must be rejected by the schema, proving validation is not a no-op ──
def _slice_case(slice_view: dict) -> dict:
    """Build a valid skeleton with one primary base layer + one slice layer, so only the slice itself is faulty."""
    return {"module": "x", "bindings": [{
        "model": "sale.order", "viewType": "form",
        "views": [
            {"id": "base", "mode": "primary", "elements": []},
            slice_view,
        ]}]}


COUNTER_CASES = {
    "missing module/bindings": {},
    "field missing name": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "elements": [{"kind": "field"}]}]}],
    },
    "unknown kind (spelling drift field→fild)": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "elements": [{"kind": "fild", "name": "x"}]}]}],
    },
    "extension missing inherit": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "mode": "extension", "elements": []}]}],
    },
    "raw missing reason": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "elements": [{"kind": "raw", "qweb": "<b/>"}]}]}],
    },
    "dynamicAttr missing value": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "elements": [{"kind": "dynamicAttr", "attr": "class"}]}]}],
    },
    "extra top-level key": {
        "module": "x", "bindings": [], "bogus_key": 1},
    # ── Slice-layer contracts (§4.1/§6.6) ──
    "slice xpath is empty": _slice_case({
        "id": "s", "mode": "extension", "inherit": "base",
        "patches": [{"xpath": "", "position": "after",
                     "elements": [{"kind": "field", "name": "x"}]}]}),
    "slice position=attributes missing attrs": _slice_case({
        "id": "s", "mode": "extension", "inherit": "base",
        "patches": [{"xpath": "//field[@name='x']", "position": "attributes"}]}),
    "slice position=attributes mixes in elements": _slice_case({
        "id": "s", "mode": "extension", "inherit": "base",
        "patches": [{"xpath": "//field[@name='x']", "position": "attributes",
                     "attrs": [{"name": "invisible", "value": "1"}],
                     "elements": [{"kind": "field", "name": "y"}]}]}),
    "slice position=after carries attrs": _slice_case({
        "id": "s", "mode": "extension", "inherit": "base",
        "patches": [{"xpath": "//field[@name='x']", "position": "after",
                     "elements": [{"kind": "field", "name": "y"}],
                     "attrs": [{"name": "invisible", "value": "1"}]}]}),
    "primary carries patches": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "mode": "primary", "elements": [],
                       "patches": [{"xpath": "//field[@name='x']", "position": "after",
                                    "elements": []}]}]}],
    },
    "extension carries elements (silently discarded by the generator)": _slice_case({
        "id": "s", "mode": "extension", "inherit": "base",
        "elements": [{"kind": "field", "name": "x"}]}),
    # ── Structure-bar contracts (§6.5): children is required, otherwise arch contains an empty <header>/<footer> ──
    "header missing children": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "elements": [{"kind": "header"}]}]}],
    },
    "footer missing children": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "elements": [
                {"kind": "group", "children": []}, {"kind": "footer"}]}]}],
    },
    # ── div / label: type constraints and recursive children validation ──
    "label colspan is not an integer": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "elements": [{"kind": "label", "colspan": "two"}]}]}],
    },
    "unknown kind inside div.children": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "elements": [
                {"kind": "div", "children": [{"kind": "fild", "name": "x"}]}]}]}],
    },
    # ── Custom-registry contracts (§2.1): declare before use, missing required fields must be rejected ──
    "customElement missing ref": {
        "module": "x", "bindings": [{
            "model": "sale.order", "viewType": "form",
            "views": [{"id": "v", "elements": [{"kind": "customElement"}]}]}],
    },
    "viewTypes entry missing id": {
        "module": "x", "viewTypes": [{"name": "kanban"}],
        "bindings": [{"model": "sale.order", "viewType": "form",
                      "views": [{"id": "v", "elements": []}]}],
    },
    "viewTypes entry has invalid id": {
        "module": "x", "viewTypes": [{"id": "1_bad-type"}],
        "bindings": [{"model": "sale.order", "viewType": "form",
                      "views": [{"id": "v", "elements": []}]}],
    },
    "viewElements props entry missing name": {
        "module": "x", "viewElements": [{"id": "badge", "props": [{"required": True}]}],
        "bindings": [{"model": "sale.order", "viewType": "form",
                      "views": [{"id": "v", "elements": []}]}],
    },
    "client action missing tag": {
        "module": "x", "actions": [{"id": "open_board", "type": "client"}],
        "bindings": [{"model": "sale.order", "viewType": "form",
                      "views": [{"id": "v", "elements": []}]}],
    },
    "url action missing url": {
        "module": "x", "actions": [{"id": "docs", "type": "url"}],
        "bindings": [{"model": "sale.order", "viewType": "form",
                      "views": [{"id": "v", "elements": []}]}],
    },
}


def check_counter(name: str, doc: dict) -> bool:
    errs = errors_of(doc)
    if errs:
        print(f'  [PASS] Counter-case "{name}" was rejected ({len(errs)} issue(s))')
        return True
    print(f'  [FAIL] Counter-case "{name}" was not rejected (the schema is ineffective)')
    return False


def main(argv) -> int:
    ok = True
    files = []
    schema_arg = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--schema":
            schema_arg = argv[i + 1]
            i += 2
            continue
        files.append(Path(a))
        i += 1

    # If the user specified a different file via --schema, rebuild the validator
    global SCHEMA_PATH, VALIDATOR
    if schema_arg:
        SCHEMA_PATH = _resolve_schema(schema_arg)
        _schema = _load_schema(SCHEMA_PATH)
        Draft202012Validator.check_schema(_schema)
        VALIDATOR = Draft202012Validator(_schema)

    print(f"◆ Using schema: {SCHEMA_PATH.name}")
    print("◆ Schema self-consistency: passed (Draft 2020-12)")

    if files:
        pass
    else:
        files = sorted(EXAMPLES_DIR.glob("*.yaml"))

    print(f"\n◆ Valid-example validation ({len(files)} files)")
    for f in files:
        ok &= check_example(f)

    print("\n◆ Counter-case rejection (proving the schema is not a no-op)")
    for name, doc in COUNTER_CASES.items():
        ok &= check_counter(name, doc)

    print("\n=== Result:", "all passed" if ok else "failures present", "===")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
