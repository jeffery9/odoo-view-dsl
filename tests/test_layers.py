#!/usr/bin/env python3
"""End-to-end regression tests for layered inheritance (spec §4.1 / §6.6).

Covers: contract negative cases, IR validation (including elements inside slices), generator dispatch and no silent degradation,
reverse-conversion round-trips, layer-stack ordering, locator-key uniqueness, and sample end-to-end pipelines.

Run (from the project root):
    python3 tests/test_layers.py
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "validator"))

import yaml  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402
from lxml import etree  # noqa: E402

import dsl_validate  # noqa: E402
from oview import backend_a, pipeline  # noqa: E402
from oview.to_dsl import arch_to_spec  # noqa: E402


def _ok(name: str) -> None:
    print(f"  [PASS] {name}")


def _fail(name: str, detail: str) -> None:
    print(f"  [FAIL] {name}: {detail}")
    raise SystemExit(1)


def _binding(views, vtype="form", model="sale.order"):
    return {"model": model, "viewType": vtype, "views": views}


def _primary(vid="base", elements=None, **kw):
    d = {"id": vid, "mode": "primary", "elements": elements if elements is not None else []}
    d.update(kw)
    return d


def _slice(vid="s", inherit="base", patches=None, **kw):
    d = {"id": vid, "mode": "extension", "inherit": inherit,
         "patches": patches if patches is not None else []}
    d.update(kw)
    return d


def _patch(xpath="//field[@name='x']", position="after", **kw):
    d = {"xpath": xpath, "position": position}
    d.update(kw)
    return d


def _err_codes(binding):
    return {i.code for i in dsl_validate.validate_binding(binding)
            if i.severity == "error"}


def _all_codes(binding):
    return {i.code for i in dsl_validate.validate_binding(binding)}


# ── 1) Elements inside slices are not a validation blind spot ──
def test_slice_elements_are_first_class():
    cases = [
        ("unknown kind", [{"kind": "fild", "name": "y"}], "form", "ELEMENT_UNKNOWN_KIND"),
        ("type scope", [{"kind": "notebook", "pages": []}], "search", "ELEMENT_SCOPE_VIOLATION"),
        ("raw missing reason", [{"kind": "raw", "qweb": "<b/>"}], "form", "RAW_MISSING_REASON"),
    ]
    for name, elements, vtype, expected in cases:
        b = _binding([_primary(), _slice(patches=[_patch(elements=elements)])], vtype=vtype)
        if expected not in _err_codes(b):
            _fail("slice element validation", f"{name} did not report {expected}; actual {sorted(_err_codes(b))}")
    _ok("slice patches[].elements are validated to the same standard as main-view elements (unknown kind / scope / raw)")


# ── 2) patch position / payload / locator key ──
def test_patch_semantics():
    f = {"kind": "field", "name": "y"}
    cases = [
        ("attributes missing attrs", _patch(position="attributes"), "PATCH_ATTRIBUTES_EMPTY"),
        ("attributes mixed with elements", _patch(position="attributes",
                                          attrs=[{"name": "invisible", "value": "1"}],
                                          elements=[f]), "PATCH_ELEMENTS_ON_ATTRIBUTES"),
        ("after with attrs", _patch(position="after", elements=[f],
                                   attrs=[{"name": "invisible"}]), "PATCH_ATTRS_ON_NON_ATTRIBUTES"),
        ("empty xpath", _patch(xpath="", elements=[f]), "PATCH_XPATH_EMPTY"),
        ("invalid position", _patch(position="bogus", elements=[f]), "PATCH_POSITION_INVALID"),
        ("@string locator", _patch(xpath="//group[@string='Main Information']", elements=[f]),
         "PATCH_XPATH_UNSTABLE"),
        ("@for locator", _patch(xpath="//label[@for='note']", elements=[f]),
         "PATCH_XPATH_UNSTABLE"),
    ]
    for name, patch, expected in cases:
        b = _binding([_primary(), _slice(patches=[patch])])
        if expected not in _err_codes(b):
            _fail("patch semantics", f"{name} did not report {expected}; actual {sorted(_err_codes(b))}")
    # a valid @name locator must not trigger a false positive
    ok_binding = _binding([_primary(), _slice(patches=[
        _patch(elements=[f]),
        _patch(xpath="//field[@name='x']", position="attributes",
                attrs=[{"name": "invisible", "value": "1"}]),
    ])])
    if "PATCH_XPATH_UNSTABLE" in _err_codes(ok_binding) or "PATCH_POSITION_INVALID" in _err_codes(ok_binding):
        _fail("patch semantics", "valid @name locator triggered a false positive")
    _ok("patch position/payload exclusivity + @name as unique locator key (@string/@for forbidden)")


# ── 3) mode exclusivity and inherit chain ──
def test_mode_and_inherit_chain():
    f = {"kind": "field", "name": "y"}
    cases = [
        ("primary with patches", _binding([_primary(patches=[_patch()])]), "PATCH_ON_PRIMARY"),
        ("primary with inherit", _binding([_primary(inherit="base")]), "PRIMARY_HAS_INHERIT"),
        ("extension with elements", _binding([_primary(), _slice(elements=[f])]),
         "EXTENSION_HAS_ELEMENTS"),
        ("inherit target missing", _binding([_primary(), _slice(inherit="nope")]),
         "INHERIT_TARGET_MISSING"),
        ("no primary", _binding([_slice(inherit="nope")]), "NO_PRIMARY"),
    ]
    for name, b, expected in cases:
        if expected not in _err_codes(b):
            _fail("layer stack", f"{name} did not report {expected}; actual {sorted(_err_codes(b))}")

    # cycle
    cyc = _binding([_primary(), _slice("a", inherit="b"), _slice("b", inherit="a")])
    if "INHERIT_CYCLE" not in _err_codes(cyc):
        _fail("layer stack", "inherit cycle did not report INHERIT_CYCLE")
    # forward reference (layer order not monotonic)
    fwd = _binding([_primary(), _slice("a", inherit="b"), _slice("b", inherit="a")])
    if "INHERIT_FORWARD_REF" not in _all_codes(fwd):
        _fail("layer stack", "inherit forward reference did not report INHERIT_FORWARD_REF")

    # external base view: a pure-inheritance module with no primary is valid (info, not error)
    ext = _binding([_slice("ext", inherit="sale.view_order_form",
                           patches=[_patch(position="attributes",
                                           attrs=[{"name": "invisible", "value": "1"}])])])
    if "NO_PRIMARY" in _err_codes(ext) or "INHERIT_TARGET_MISSING" in _err_codes(ext):
        _fail("layer stack", f"external base view slice misjudged: {sorted(_err_codes(ext))}")
    if "EXTERNAL_BASE_VIEW" not in _all_codes(ext):
        _fail("layer stack", "external base view not marked EXTERNAL_BASE_VIEW")
    _ok("mode exclusivity, inherit convergence/acyclicity/layer order, external base view pure-inheritance modules")


# ── 4) Generator: dispatch by position + no silent degradation ──
def test_generator_dispatch_and_fail_loud():
    b = _binding([_primary(), _slice(patches=[
        _patch(xpath="//field[@name='x']", position="attributes",
               attrs=[{"name": "invisible", "value": "1"}]),
        _patch(xpath="//field[@name='y']", position="after",
               elements=[{"kind": "field", "name": "z"}]),
    ])], )
    recs = backend_a.binding_view_records(b, module="t")
    root = etree.fromstring(recs[1]["arch"])
    xps = root.findall("xpath")
    if len(xps) != 2:
        _fail("generator dispatch", f"expected 2 xpaths, actual {len(xps)}")
    if xps[0].find("attribute") is None or len(xps[0]) != 1:
        _fail("generator dispatch", "position=attributes should only output <attribute>")
    if xps[1].find("field") is None or xps[1].find("attribute") is not None:
        _fail("generator dispatch", "position=after should only output injected elements")

    ext = _binding([_slice("ext", inherit="sale.view_order_form",
                           patches=[_patch(position="attributes",
                                           attrs=[{"name": "invisible", "value": "1"}])])])
    recs = backend_a.binding_view_records(ext, module="t")
    if recs[0]["inherit"] != "sale.view_order_form":
        _fail("external base view", f"inherit did not preserve the literal xml_id: {recs[0]['inherit']}")
    xml = backend_a.render_data_xml(recs)
    if 'name="inherit_id" ref="sale.view_order_form"' not in xml:
        _fail("external base view", "data XML is missing inherit_id ref")

    bad = [
        ("primary with patches", _binding([_primary(patches=[_patch()])])),
        ("extension with elements", _binding([_primary(), _slice(elements=[{"kind": "field", "name": "x"}])])),
        ("dangling inherit", _binding([_primary(), _slice(inherit="nope")])),
        ("missing inherit", _binding([_primary(), _slice(inherit=None)])),
        ("invalid position", _binding([_primary(), _slice(patches=[_patch(position="bogus")])])),
    ]
    for name, bb in bad:
        try:
            backend_a.binding_view_records(bb, module="t")
        except ValueError:
            pass
        else:
            _fail("generator no silent degradation", f"{name} did not raise ValueError")
    _ok("generator dispatches by position, external inherit output correct, invalid layer combinations raise immediately")


# ── 5) Reverse conversion: attribute / cross-module inheritance / layer-stack ordering / locator warnings ──
def test_to_dsl_round_trip():
    xml = """<odoo>
  <record id="my.view_ext" model="ir.ui.view">
    <field name="model">sale.order</field>
    <field name="priority">20</field>
    <field name="inherit_id" ref="sale.view_order_form"/>
    <field name="arch" type="xml"><data>
      <xpath expr="//field[@name='amount_total']" position="attributes">
        <attribute name="invisible">1</attribute>
      </xpath>
      <xpath expr="//field[@name='note']" position="after">
        <field name="client_order_ref"/>
      </xpath>
    </data></field>
  </record>
</odoo>"""
    spec, warns = arch_to_spec(xml, module="t", model="sale.order", view_type="form")
    v = spec["bindings"][0]["views"][0]
    if v["inherit"] != "sale.view_order_form" or v["mode"] != "extension":
        _fail("reverse conversion", f"cross-module inheritance not preserved as external base view slice: {v}")
    if "elements" in v:
        _fail("reverse conversion", "cross-module inheritance must not degrade to extension.elements")
    p0, p1 = v["patches"]
    if p0["position"] != "attributes" or p0["attrs"] != [{"name": "invisible", "value": "1"}]:
        _fail("reverse conversion", f"<attribute> not reversed to attrs: {p0}")
    if p1.get("elements") != [{"kind": "field", "name": "client_order_ref"}]:
        _fail("reverse conversion", f"after patch elements reversed incorrectly: {p1}")

    ordered = """<odoo>
  <record id="ext" model="ir.ui.view">
    <field name="model">sale.order</field>
    <field name="inherit_id" ref="base"/>
    <field name="arch" type="xml"><data>
      <xpath expr="//field[@name='x']" position="after"><field name="y"/></xpath>
    </data></field>
  </record>
  <record id="base" model="ir.ui.view">
    <field name="model">sale.order</field>
    <field name="type">form</field>
    <field name="arch" type="xml"><form><field name="x"/></form></field>
  </record>
</odoo>"""
    spec2, _ = arch_to_spec(ordered, module="t")
    views = spec2["bindings"][0]["views"]
    if views[0]["mode"] != "primary" or views[1]["mode"] != "extension":
        _fail("reverse conversion", f"layer 0 not normalized to primary: {[x['mode'] for x in views]}")

    unstable = """<odoo>
  <record id="ext" model="ir.ui.view">
    <field name="model">sale.order</field>
    <field name="inherit_id" ref="sale.view_order_form"/>
    <field name="arch" type="xml"><data>
      <xpath expr="//page[@string='Notes']" position="inside"><field name="note"/></xpath>
    </data></field>
  </record>
</odoo>"""
    spec3, w3 = arch_to_spec(unstable, module="t", view_type="form")
    if not any("@string" in w for w in w3):
        _fail("reverse conversion", "legacy @string xpath did not trigger a warning")
    if spec3["bindings"][0]["views"][0]["patches"][0]["xpath"] != "//page[@string='Notes']":
        _fail("reverse conversion", "warnings must not alter the original xpath (no information loss)")
    _ok("reverse conversion: <attribute>→attrs, cross-module inherit preserved, layer-stack ordering, unstable-locator warnings")


# ── 5b) header/footer structural bars: contract, IR validation, forward generation, reverse round-trip ──
def test_header_footer_structures():
    schema = yaml.safe_load((ROOT / "schema" / "dsl_schema.yaml").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    header = {"kind": "header", "class": "o_statusbar_buttons", "children": [
        {"kind": "button", "name": "action_confirm", "string": "Confirm", "type": "object"},
        {"kind": "field", "name": "state", "widget": "statusbar"},
    ]}
    group = {"kind": "group", "children": [{"kind": "field", "name": "partner_id"}]}
    footer = {"kind": "footer", "children": [
        {"kind": "button", "name": "action_cancel", "string": "Cancel", "type": "object"},
    ]}

    good = {"module": "hf", "bindings": [_binding([_primary(elements=[header, group, footer])])]}
    schema_errs = [e.message for e in validator.iter_errors(good)]
    if schema_errs:
        _fail("structural bar contract", f"valid DSL did not pass schema: {schema_errs[:2]}")
    b = good["bindings"][0]
    if _err_codes(b):
        _fail("structural bar contract", f"valid DSL rejected by IR validator: {sorted(_err_codes(b))}")

    arch = backend_a.binding_view_records(b, module="hf")[0]["arch"]
    root = etree.fromstring(arch)
    if [c.tag for c in root] != ["header", "group", "footer"]:
        _fail("structural bar generation", f"arch child order incorrect: {[c.tag for c in root]}")
    if root.find("header").get("class") != "o_statusbar_buttons":
        _fail("structural bar generation", "header.class not passed through")
    if root.find("header/button") is None or root.find("footer/button") is None:
        _fail("structural bar generation", "header/footer child elements not generated")

    # preserve structure on reverse → then forward again; arch is byte-for-byte identical
    back, _ = arch_to_spec(arch, module="hf", model="sale.order", view_type="form")
    els = back["bindings"][0]["views"][0]["elements"]
    if [e["kind"] for e in els] != ["header", "group", "footer"]:
        _fail("structural bar reverse", f"header/footer hoisted through or degraded: {[e['kind'] for e in els]}")
    if els[0]["class"] != "o_statusbar_buttons" or els[0]["children"][0]["kind"] != "button":
        _fail("structural bar reverse", "header attributes/children lost")
    if backend_a.binding_view_records(back["bindings"][0], module="hf")[0]["arch"] != arch:
        _fail("structural bar round-trip", "regenerated arch differs from original arch")

    # structural violations: position / duplication / nesting / scope
    bad = [
        ("header not first", [group, header, footer], "form"),
        ("footer not last", [header, footer, group], "form"),
        ("duplicate header", [header, dict(header), group, footer], "form"),
        ("nested footer", [header, {"kind": "group", "children": [footer]}, footer], "form"),
        ("footer on list", [header, group, footer], "list"),
    ]
    for name, elements, vtype in bad:
        codes = _err_codes(_binding([_primary(elements=elements)], vtype=vtype))
        expected = "ELEMENT_SCOPE_VIOLATION" if name.endswith("on list") else "ELEMENT_STRUCTURE"
        if expected not in codes:
            _fail("structural bar validation", f"{name} did not report {expected}; actual {sorted(codes)}")

    # contract negative case: a structural bar missing children must be rejected by the schema
    no_children = {"module": "hf", "bindings": [_binding([_primary(elements=[{"kind": "header"}])])]}
    if not list(validator.iter_errors(no_children)):
        _fail("structural bar contract", "header missing children was not rejected by the schema")
    _ok("header/footer: contract, scope/position validation, forward generation, reverse→forward byte-for-byte round-trip")


# ── 5c) div / label: first-class elements, lossless attributes, sheet still hoists through ──
def test_div_label_elements():
    schema = yaml.safe_load((ROOT / "schema" / "dsl_schema.yaml").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    label = {"kind": "label", "for": "partner_id", "string": "Customer", "class": "o_form_label",
             "colspan": 2, "invisible": "0", "nolabel": False, "extra": {"data-x": "y"}}
    div = {"kind": "div", "class": "oe_title", "groups": "base.group_user",
           "children": [label, {"kind": "field", "name": "partner_id"}]}
    good = {"module": "dl", "bindings": [_binding([_primary(elements=[div])])]}
    if [e.message for e in validator.iter_errors(good)]:
        _fail("div/label contract", "valid DSL did not pass schema")
    if _err_codes(good["bindings"][0]):
        _fail("div/label contract", f"valid DSL rejected by IR: {sorted(_err_codes(good['bindings'][0]))}")

    arch = backend_a.binding_view_records(good["bindings"][0], module="dl")[0]["arch"]
    root = etree.fromstring(arch)
    d = root.find("div")
    if d is None or d.get("class") != "oe_title" or d.get("groups") != "base.group_user":
        _fail("div generation", "div structure or attributes lost")
    lab = d.find("label")
    if lab is None or lab.get("for") != "partner_id" or lab.get("colspan") != "2" \
            or lab.get("nolabel") != "0" or lab.get("data-x") != "y":
        _fail("label generation", f"label attributes not fully passed through: {dict(lab.attrib) if lab is not None else None}")
    if d.find("field") is None:
        _fail("div generation", "div.children not generated recursively")

    # reverse: attribute type round-trip (colspan→int, nolabel→bool), then forward again byte-for-byte identical
    back, _ = arch_to_spec(arch, module="dl", model="sale.order", view_type="form")
    els = back["bindings"][0]["views"][0]["elements"]
    if els[0]["kind"] != "div" or els[0]["children"][0]["kind"] != "label":
        _fail("div/label reverse", "div/label hoisted through or degraded")
    rev_label = els[0]["children"][0]
    if rev_label["colspan"] != 2 or rev_label["nolabel"] is not False:
        _fail("div/label reverse", "colspan/nolabel not converted back to integer/boolean")
    if [e.message for e in validator.iter_errors(back)]:
        _fail("div/label reverse", "reversed output did not pass schema (attribute type drift)")
    if backend_a.binding_view_records(back["bindings"][0], module="dl")[0]["arch"] != arch:
        _fail("div/label round-trip", "regenerated arch differs from original arch")

    # sheet remains the only pure-layout pass-through container
    sheet_spec, _ = arch_to_spec(
        "<form><sheet><group><field name='x'/></group></sheet></form>",
        module="dl", model="sale.order", view_type="form")
    if [e["kind"] for e in sheet_spec["bindings"][0]["views"][0]["elements"]] != ["group"]:
        _fail("sheet pass-through", "sheet no longer passes through, or div mistakenly treated as a pass-through container")
    # div.children recursively go through element-level validation (not a validation blind spot)
    bad = _binding([_primary(elements=[{"kind": "div", "children": [{"kind": "fild"}]}])])
    if "ELEMENT_UNKNOWN_KIND" not in _err_codes(bad):
        _fail("div validation", "unknown kind inside div.children was not rejected")
    _ok("div/label: contract, attribute pass-through + type round-trip, forward→reverse→forward byte-for-byte round-trip, sheet still passes through, recursive children validation")


# ── 6) Contract and sample end-to-end ──
def test_schema_and_pipeline():
    sy = yaml.safe_load((ROOT / "schema" / "dsl_schema.yaml").read_text(encoding="utf-8"))
    sj = json.loads((ROOT / "schema" / "dsl_schema.json").read_text(encoding="utf-8"))
    if sy != sj:
        _fail("contract", "YAML / JSON schemas are not equivalent")
    Draft202012Validator.check_schema(sy)
    validator = Draft202012Validator(sy)
    for f in sorted((ROOT / "examples").glob("*.yaml")):
        doc = yaml.safe_load(f.read_text(encoding="utf-8"))
        errs = [e.message for e in validator.iter_errors(doc)]
        if errs:
            _fail("contract", f"{f.name} did not pass schema: {errs[:2]}")

    # all patch xpaths in the examples use only @name locators
    layers = yaml.safe_load((ROOT / "examples" / "sale_order_layers.yaml").read_text(encoding="utf-8"))
    for bnd in layers["bindings"]:
        for v in bnd["views"]:
            for p in v.get("patches", []):
                if re.search(r"@\s*(?:string|for)\b", p["xpath"], re.I):
                    _fail("locator rule", f"example contains unstable locator: {p['xpath']}")

    with tempfile.TemporaryDirectory() as tmp:
        with contextlib.redirect_stdout(io.StringIO()):
            errors = pipeline.run(str(ROOT / "examples" / "sale_order_layers.yaml"), tmp)
        if errors:
            _fail("pipeline", f"layer-stack sample generation returned {errors} errors")
        out = (Path(tmp) / layers["module"] / "views" / "dsl_generated.xml").read_text(encoding="utf-8")
        for needle in ('ref="sale.view_sale_order_search"',
                       '<attribute name="invisible">1</attribute>',
                       'name="client_order_ref"',
                       '<header', '<footer', '<div', 'nolabel="1"'):
            if needle not in out:
                _fail("pipeline", f"output missing {needle}")

        # forward output (with XML declaration) → reverse conversion → forward again: the loop must not break
        back, _ = arch_to_spec(out, module="rt_demo")
        rev = {b["viewType"]: b for b in back["bindings"]}
        form_views = rev["form"]["views"]
        if [v["mode"] for v in form_views] != ["primary", "extension", "extension"]:
            _fail("round-trip", f"three-layer chain reversed abnormally: {[v['mode'] for v in form_views]}")
        base_els = form_views[0]["elements"]
        if base_els[0]["kind"] != "header" or base_els[-1]["kind"] != "footer":
            _fail("round-trip", "header/footer structure lost or misplaced during forward→reverse")
        if base_els[0]["children"][0]["kind"] != "button":
            _fail("round-trip", "header children lost")
        if base_els[1]["kind"] != "div" or base_els[1]["children"][0]["kind"] != "label":
            _fail("round-trip", "div/label structure lost during forward→reverse")
        if base_els[1]["children"][0].get("colspan") != 2:
            _fail("round-trip", "label.colspan not converted back to integer")
        if form_views[1]["patches"][0].get("attrs") != [{"name": "invisible", "value": "1"}]:
            _fail("round-trip", "<attribute> not reversed back to attrs")
        if rev["search"]["views"][0]["inherit"] != "sale.view_sale_order_search":
            _fail("round-trip", "external base view inherit not preserved")
        rt_path = Path(tmp) / "roundtrip.yaml"
        rt_path.write_text(yaml.safe_dump(back, sort_keys=False, allow_unicode=True), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            if pipeline.run(str(rt_path), tmp):
                _fail("round-trip", "forward generation from reversed output returned errors")
    _ok("two schemas equivalent, all examples valid, layer-stack sample generates end-to-end with 0 errors, forward→reverse→forward loop holds")


def main() -> int:
    print("=== Layered inheritance regression tests ===")
    test_slice_elements_are_first_class()
    test_patch_semantics()
    test_mode_and_inherit_chain()
    test_generator_dispatch_and_fail_loud()
    test_to_dsl_round_trip()
    test_header_footer_structures()
    test_div_label_elements()
    test_schema_and_pipeline()
    print("=== All passed ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
