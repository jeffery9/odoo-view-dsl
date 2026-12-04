#!/usr/bin/env python3
"""End-to-end regression tests for the three custom registries (spec §2.1 / §6.7).

Covers: viewTypes[] (custom view types) / viewElements[] (custom view elements) /
actions[].type=client (custom actions) contracts, IR reference integrity, generators,
reverse conversion, legacy syntax compatibility, and sample end-to-end pipelines.

Run (from the project root):
    python3 tests/test_custom_registry.py
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "validator"))

import yaml  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402

import dsl_validate  # noqa: E402
from oview import backend_a, backend_b, pipeline, qweb_ir  # noqa: E402
from oview.model import collect_registry, resolve_custom_type  # noqa: E402
from oview.to_dsl import arch_to_spec  # noqa: E402


def _ok(name: str) -> None:
    print(f"  [PASS] {name}")


def _fail(name: str, detail: str) -> None:
    print(f"  [FAIL] {name}: {detail}")
    raise SystemExit(1)


def _schema() -> dict:
    return yaml.safe_load((ROOT / "schema/dsl_schema.yaml").read_text(encoding="utf-8"))


def _example() -> dict:
    return yaml.safe_load((ROOT / "examples/custom_registry.yaml").read_text(encoding="utf-8"))


def _errors(doc: dict, schema: dict) -> list[str]:
    return [e.message for e in Draft202012Validator(schema).iter_errors(doc)]


# ── 1) Structural contract ──
def test_contract() -> None:
    j = json.loads((ROOT / "schema/dsl_schema.json").read_text(encoding="utf-8"))
    y = _schema()
    if j != y:
        _fail("contract", "dsl_schema.yaml and .json are not equivalent")
    Draft202012Validator.check_schema(j)
    if _errors(_example(), y):
        _fail("contract", f"custom_registry.yaml did not pass schema: {_errors(_example(), y)[:2]}")

    base = {"module": "x", "bindings": [
        {"model": "sale.order", "viewType": "form", "views": [{"id": "v", "elements": []}]}]}
    counters = {
        "customElement missing ref": {"elements": [{"kind": "customElement"}]},
        "viewType registration missing id": {"viewTypes": [{"name": "Board"}]},
        "viewElement registration invalid id": {"viewElements": [{"id": "1-bad"}]},
        "props contract item missing name": {"viewElements": [{"id": "badge", "props": [{"required": True}]}]},
        "client action missing tag": {"actions": [{"id": "a", "type": "client"}]},
        "url action missing url": {"actions": [{"id": "a", "type": "url"}]},
    }
    for label, extra in counters.items():
        doc = json.loads(json.dumps(base))
        doc.update(extra)
        if "elements" in extra:
            doc["bindings"][0]["views"][0]["elements"] = extra["elements"]
        if not _errors(doc, y):
            _fail("contract negative case", f"\"{label}\" was not rejected by the schema")
    _ok("two schemas equivalent, example valid, all 6 registry negative cases rejected")


# ── 2) IR reference integrity ──
def test_registry_validation() -> None:
    spec = _example()
    issues = dsl_validate.check_registry_refs(spec)
    if [i for i in issues if i.severity == "error"]:
        _fail("IR positive case", f"valid example reported falsely: {[(i.code, i.message) for i in issues]}")

    def codes(doc: dict) -> set[str]:
        return {i.code for i in dsl_validate.check_registry_refs(doc) if i.severity == "error"}

    bad_type = json.loads(json.dumps(spec))
    bad_type["bindings"][1]["viewType"] = "partener_board"
    if "CUSTOM_TYPE_UNREGISTERED" not in codes(bad_type):
        _fail("IR", "unregistered custom viewType not rejected")

    bad_ref = json.loads(json.dumps(spec))
    bad_ref["bindings"][1]["views"][0]["elements"][0]["ref"] = "no_such_element"
    if "CUSTOM_ELEMENT_UNREGISTERED" not in codes(bad_ref):
        _fail("IR", "dangling customElement.ref not rejected")

    missing_prop = json.loads(json.dumps(spec))
    missing_prop["bindings"][1]["views"][0]["elements"][0]["props"] = {}
    if "CUSTOM_ELEMENT_PROP_MISSING" not in codes(missing_prop):
        _fail("IR", "missing required prop not rejected")

    unknown_prop = json.loads(json.dumps(spec))
    unknown_prop["bindings"][1]["views"][0]["elements"][0]["props"]["bogus"] = "1"
    if "CUSTOM_ELEMENT_PROP_UNKNOWN" not in codes(unknown_prop):
        _fail("IR", "undeclared prop not rejected")

    dup = json.loads(json.dumps(spec))
    dup["viewTypes"].append(dict(dup["viewTypes"][0]))
    if "CUSTOM_TYPE_DUPLICATE" not in codes(dup):
        _fail("IR", "duplicate type key not rejected")

    reserved = json.loads(json.dumps(spec))
    reserved["viewElements"].append({"id": "field", "tag": "F"})
    if "CUSTOM_ELEMENT_RESERVED" not in codes(reserved):
        _fail("IR", "custom element id occupying a built-in kind not rejected")

    sliced = json.loads(json.dumps(spec))
    sliced["bindings"][1]["views"].append(
        {"id": "s", "mode": "extension", "inherit": "partner_board_main", "patches": []})
    if "CUSTOM_TYPE_INHERIT_UNSUPPORTED" not in codes(sliced):
        _fail("IR", "inherit slice of a custom type not rejected")

    no_tag = json.loads(json.dumps(spec))
    no_tag["actions"][0].pop("tag")
    if "CUSTOM_ACTION_TAG_MISSING" not in codes(no_tag):
        _fail("IR", "client action missing tag not rejected")

    unused = json.loads(json.dumps(spec))
    unused["viewElements"].append({"id": "unused_tile", "tag": "UnusedTile"})
    warns = {i.code for i in dsl_validate.check_registry_refs(unused) if i.severity == "warning"}
    if "CUSTOM_ELEMENT_UNUSED" not in warns:
        _fail("IR", "unused registration did not produce a WARNING")
    _ok("IR reference integrity: 8 violation classes rejected, unused declarations warned, valid example 0 errors")


# ── 3) Generators ──
def test_generators() -> None:
    spec = _example()
    reg = collect_registry(spec)
    if set(reg["viewTypes"]) != {"partner_board"} or set(reg["viewElements"]) != {"status_badge", "metric_tile"}:
        _fail("registry index", f"collect_registry result abnormal: {list(reg)}")

    b = spec["bindings"][1]
    ok, typedef = resolve_custom_type(b, b["views"][0], reg)
    if not ok or typedef.get("id") != "partner_board" or typedef.get("className") != "PartnerBoard":
        _fail("type resolution", f"registry lookup abnormal: {ok}, {typedef}")

    # legacy syntax compatibility: viewType=custom + custom:true → implicit registration, type key = view.id
    legacy = yaml.safe_load((ROOT / "examples/partner_combo.yaml").read_text(encoding="utf-8"))
    legacy_reg = collect_registry(legacy)
    legacy_b = legacy["bindings"][1]
    ok2, td2 = resolve_custom_type(legacy_b, legacy_b["views"][0], legacy_reg)
    if not ok2 or td2.get("id") != "partner_card":
        _fail("compatibility", f"legacy custom syntax degraded abnormally: {td2}")

    # QWeb IR: custom elements expand by registry tag, props get defaults, children recurse
    node = qweb_ir.element_to_node(
        {"kind": "customElement", "ref": "status_badge", "props": {"state": "state"},
         "children": [{"kind": "field", "name": "name"}]},
        "form", {}, reg["viewElements"])
    s = qweb_ir.node_to_string(node)
    if not (s.startswith("<StatusBadge") and 'state="state"' in s and 'label="Status"' in s
            and '<field name="name"/>' in s):
        _fail("QWeb IR", f"customElement expansion abnormal: {s}")
    try:
        qweb_ir.element_to_node({"kind": "customElement", "ref": "nope"}, "form", {}, reg["viewElements"])
        _fail("QWeb IR", "unregistered ref did not raise (violates no-silent-degradation)")
    except ValueError:
        pass

    # backend B: the registry is authoritative (type key / component class / services / tag / view_registry)
    files, actions, views = backend_b.binding_custom_records(
        b, module="dsl_custom_registry", registry=reg, view_elements=reg["viewElements"])
    js = dict(files)["static/src/js/partner_board_main.js"]
    xml = dict(files)["static/src/xml/partner_board_main.xml"]
    for needle in ("class PartnerBoard extends Component", "useService('rpc')",
                   "registry.category(\"views\").add('partner_board'", "static type = 'partner_board'"):
        if needle not in js:
            _fail("backend B", f"JS output missing {needle}")
    if "<StatusBadge" not in xml or "<MetricTile" not in xml:
        _fail("backend B", f"OWL template did not expand custom elements: {xml[:200]}")
    if views[0]["fields"]["type"] != "partner_board" or views[0]["arch"] != "<partner_board/>":
        _fail("backend B", "ir.ui.view type / arch did not use the registered type key")
    if actions[0]["fields"]["tag"] != "dsl_custom_registry.partner_board":
        _fail("backend B", "client action tag not taken from registry tag")

    # top-level client action
    recs = backend_a.explicit_action_records(spec["actions"], module="dsl_custom_registry")
    client = [r for r in recs if r["model"] == "ir.actions.client"][0]
    if client["fields"]["tag"] != "dsl_custom_registry.partner_board" or client["fields"]["params"] != {"defaultTab": "all"}:
        _fail("backend A", f"client action record abnormal: {client['fields']}")

    # Composition: named custom types enter view_mode + act_window.view
    acts, awvs = backend_a.composition_action_records(
        spec["compositions"][0], module="dsl_custom_registry", id_map={},
        custom_view_xmlid={"partner_board_main": "dsl_custom_registry.view_partner_board_main"},
        custom_types=set(reg["viewTypes"]))
    if acts[0]["fields"]["view_mode"] != "list,partner_board" or not awvs:
        _fail("Composition", f"custom type not in view_mode: {acts[0]['fields']}")
    try:
        backend_a.composition_action_records(
            {"kind": "act_window", "id": "x", "model": "res.partner",
             "views": [{"viewType": "partner_board"}]},
            module="x", id_map={}, custom_view_xmlid={}, custom_types=set(reg["viewTypes"]))
        _fail("Composition", "custom view missing ref not rejected (silently skipped)")
    except ValueError:
        pass
    _ok("generators: registry is authoritative, OWL trio / view_registry / client action / Composition all working, legacy custom syntax compatible")


# ── 4) Reverse conversion ──
def test_round_trip() -> None:
    spec = _example()
    reg = collect_registry(spec)
    arch = ('<form><div class="o_board_tiles">'
            '<StatusBadge state="state" label="Status"/>'
            '<MetricTile value="partner_count" caption="Partner Count"/>'
            '<field name="name"/></div></form>')
    back, warns = arch_to_spec(arch, module="t", model="res.partner", registries=reg)
    kids = back["bindings"][0]["views"][0]["elements"][0]["children"]
    if [k["kind"] for k in kids] != ["customElement", "customElement", "field"]:
        _fail("reverse", f"custom elements not restored: {kids}")
    if kids[0]["ref"] != "status_badge" or kids[0]["props"] != {"state": "state", "label": "Status"}:
        _fail("reverse", f"ref / props restored incorrectly: {kids[0]}")
    if [t["id"] for t in back.get("viewTypes", [])] != ["partner_board"]:
        _fail("reverse", "viewTypes[] not written back to output")
    if _errors(back, _schema()):
        _fail("reverse", f"output did not pass schema: {_errors(back, _schema())[:2]}")
    regen = backend_a.binding_view_records(
        back["bindings"][0], module="t", view_elements=reg["viewElements"])[0]["arch"]
    if regen != arch:
        _fail("round-trip", f"forward→reverse→forward arch mismatch: {regen}")

    raw, _ = arch_to_spec(arch, module="t", model="res.partner")
    kinds = [k["kind"] for k in raw["bindings"][0]["views"][0]["elements"][0]["children"]]
    if kinds[0] != "raw" or "viewElements" in raw:
        _fail("reverse", "without registries should degrade to raw and not fabricate a registry")
    _ok("reverse: matched tag → customElement, registry written back verbatim, forward→reverse→forward byte-for-byte identical; conservative degradation without registries")


# ── 5) End-to-end ──
def test_pipeline() -> None:
    with tempfile.TemporaryDirectory() as td:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            errs = pipeline.run(str(ROOT / "examples/custom_registry.yaml"), td)
        if errs:
            _fail("pipeline", f"example generation returned {errs} errors:\n{buf.getvalue()[-800:]}")
        out = Path(td) / "dsl_custom_registry"
        data_xml = (out / "views/dsl_generated.xml").read_text(encoding="utf-8")
        js = (out / "static/src/js/partner_board_main.js").read_text(encoding="utf-8")
        for needle in ('<field name="type">partner_board</field>',
                       '<field name="view_mode">list,partner_board</field>',
                       '<field name="tag">dsl_custom_registry.partner_board</field>',
                       'model="ir.actions.client"'):
            if needle not in data_xml:
                _fail("pipeline", f"data XML missing {needle}")
        if 'registry.category("views").add(\'partner_board\'' not in js:
            _fail("pipeline", "OWL JS did not register view_registry under the registered type key")

        # reverse (with registries) then forward again: closed loop with 0 errors
        from oview.to_dsl import main as to_dsl_main
        rt = Path(td) / "rt.yaml"
        with contextlib.redirect_stderr(io.StringIO()):
            to_dsl_main([str(out / "views/dsl_generated.xml"), "--module", "rt_creg",
                         "--registries", str(ROOT / "examples/custom_registry.yaml"),
                         "--out", str(rt)])
        back = yaml.safe_load(rt.read_text(encoding="utf-8"))
        if _errors(back, _schema()):
            _fail("pipeline", f"reversed output did not pass schema: {_errors(back, _schema())[:2]}")
        if [t["id"] for t in back.get("viewTypes", [])] != ["partner_board"]:
            _fail("pipeline", "reversed output lost viewTypes[]")
        with contextlib.redirect_stdout(io.StringIO()):
            errs2 = pipeline.run(str(rt), str(Path(td) / "rt2"))
        if errs2:
            _fail("pipeline", f"forward generation from reversed output has {errs2} errors")
    _ok("end-to-end: example pipeline 0 errors, output contains custom types/elements/actions, forward→reverse→forward loop holds")


def main() -> None:
    test_contract()
    test_registry_validation()
    test_generators()
    test_round_trip()
    test_pipeline()
    print("=== All passed ===")


if __name__ == "__main__":
    main()
