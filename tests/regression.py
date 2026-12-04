#!/usr/bin/env python3
"""View DSL generator regression tests: covering B1 / B2 / G3 found in review.

Run (from the project root):
    python3 tests/regression.py

Does not depend on the Odoo runtime or the RNG directory; pure IR-layer / generator-layer assertions.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)                      # import oview
sys.path.insert(0, os.path.join(ROOT, "validator"))  # import dsl_validate / rng_validate

from oview.qweb_ir import element_to_node  # noqa: E402
import dsl_validate  # noqa: E402


def _ok(name: str) -> None:
    print(f"  [PASS] {name}")


def _fail(name: str, detail: str) -> None:
    print(f"  [FAIL] {name}: {detail}")
    raise SystemExit(1)


# ── B1: dynamicAttr map mode should generate t-att (multiple attributes), not t-att-{attr} ──
def test_b1_dynamic_attr_modes():
    # map mode: the entire dict sets multiple attributes
    n = element_to_node({"kind": "dynamicAttr", "mode": "map", "value": "{a:1, b:2}"}, vtype="form")
    assert n.get("t-att") == "{a:1, b:2}", f"map mode did not generate t-att: {n.attrib}"
    assert not any(k.startswith("t-att-") for k in n.attrib), f"map mode incorrectly generated t-att-*: {n.attrib}"
    # attr mode (default): a single attribute
    n2 = element_to_node({"kind": "dynamicAttr", "mode": "attr", "attr": "class", "value": "x"}, vtype="form")
    assert n2.get("t-att-class") == "x", f"attr mode did not generate t-att-class: {n2.attrib}"
    # f mode: formatted-string attribute
    n3 = element_to_node({"kind": "dynamicAttr", "mode": "f", "attr": "class", "value": "x {y}"}, vtype="form")
    assert n3.get("t-attf-class") == "x {y}", f"f mode did not generate t-attf-class: {n3.attrib}"
    _ok("B1 dynamicAttr map/attr/f: all three modes output correctly")


# ── B2: unknown element kinds must be rejected (generator raises + validator reports ERROR), no longer passing silently ──
def test_b2_unknown_kind_generator_raises():
    try:
        element_to_node({"kind": "fild", "name": "x"})
    except ValueError:
        pass
    else:
        _fail("B2 generator", "unknown kind `fild` did not raise (previously generated <span> silently)")
    _ok("B2 generator raises ValueError for unknown kinds")


def test_b2_unknown_kind_validator_errors():
    binding = {
        "model": "x.model", "viewType": "form",
        "views": [{"id": "base", "mode": "primary",
                   "elements": [{"kind": "fild", "name": "x"}]}],
    }
    issues = dsl_validate.validate_binding(binding)
    errs = [i for i in issues if i.severity == "error" and i.code == "ELEMENT_UNKNOWN_KIND"]
    if not errs:
        _fail("B2 validator", f"unknown kind was not rejected, issues={[(i.code, i.message) for i in issues]}")
    _ok("B2 validator reports ELEMENT_UNKNOWN_KIND ERROR for unknown kinds")


# ── G3: custom OWL templates reject server-side view primitives (independent of "validate-then-generate" ordering) ──
def test_g3_custom_rejects_server_primitives():
    for k in ("notebook", "page", "separator", "filter", "subview", "header", "footer"):
        try:
            element_to_node({"kind": k}, vtype="custom")
        except ValueError:
            pass
        else:
            _fail("G3 self-guard", f"server-side primitive <{k}> in a custom view did not raise")
    # standard views still allow these primitives
    n = element_to_node({"kind": "notebook", "pages": []}, vtype="form")
    assert n.tag == "notebook", "standard form views should allow <notebook>"
    assert element_to_node({"kind": "header", "children": []}, vtype="form").tag == "header"
    assert element_to_node({"kind": "footer", "children": []}, vtype="form").tag == "footer"
    _ok("G3 custom views reject server-side primitives (including header/footer); standard views still allow them")


# ── Sanity: valid specs must not trigger false positives for unknown kinds ──
def test_sanity_known_kinds_no_false_positive():
    binding = {
        "model": "x.model", "viewType": "form",
        "views": [{"id": "base", "mode": "primary", "elements": [
            {"kind": "header", "children": [{"kind": "button", "string": "OK", "name": "x", "type": "object"}]},
            {"kind": "group", "children": [
                {"kind": "field", "name": "name"},
                {"kind": "button", "string": "OK", "name": "x", "type": "object"},
            ]},
            {"kind": "if", "cond": "a", "children": [{"kind": "label", "string": "L"}]},
            {"kind": "foreach", "expr": "r", "as": "rec", "children": [
                {"kind": "component", "component": "x", "props": {"p": 1}}]},
            {"kind": "set", "var": "v", "value": "1"},
            {"kind": "slot", "name": "s"},
            {"kind": "dynamicAttr", "mode": "f", "attr": "class", "value": "x"},
            {"kind": "call", "name": "frag"},
            {"kind": "footer", "children": [{"kind": "button", "string": "Cancel", "name": "c", "type": "object"}]},
        ]}],
    }
    issues = dsl_validate.validate_binding(binding)
    false = [i for i in issues if i.code == "ELEMENT_UNKNOWN_KIND"]
    if false:
        _fail("sanity", f"valid elements misjudged as unknown: {false}")
    _ok("sanity: all valid element kinds pass, no ELEMENT_UNKNOWN_KIND false positives")


def main() -> int:
    print("=== View DSL regression tests (B1/B2/G3) ===")
    test_b1_dynamic_attr_modes()
    test_b2_unknown_kind_generator_raises()
    test_b2_unknown_kind_validator_errors()
    test_g3_custom_rejects_server_primitives()
    test_sanity_known_kinds_no_false_positive()
    print("=== All passed ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
