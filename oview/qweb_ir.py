"""QWeb IR and serialization: lower a DSL Element into a QWeb IR node, then serialize it into arch XML.

Two lowering stages: DSL Element ──→ QWeb IR node (including RawNode fallback) ──→ lxml Element.
`raw` does not bypass the pipeline; it is lowered into an internal QWeb IR node (which must carry a reason) and
shares the same serialization / inheritance / composition / validation path as first-class elements (see specification §3.1).
"""
from __future__ import annotations
import json
from typing import Any, Dict, List, Optional

from lxml import etree

# Known field attributes (not extra), skipped during generation
_FIELD_KNOWN = {
    "kind", "name", "widget", "string", "options", "invisible", "readonly",
    "required", "domain", "context", "groups", "children", "pages", "col",
    "icon", "type", "colspan", "for", "viewRef", "component", "props",
    "cond", "as", "var", "value", "fallback", "attr", "mode", "with",
    "block", "qweb", "reason", "extra",
}

# All element kinds supported by the generator (the known set at the DSL IR layer).
# Kept in sync with KNOWN_KINDS in validator/dsl_validate.py: the validator must run standalone,
# so it does not import from this module, and each keeps its own copy (sync both when changing).
KNOWN_KINDS = {
    "field", "group", "notebook", "page", "button", "separator", "label",
    "div", "header", "footer", "filter", "subview", "component", "if", "foreach",
    "set", "slot", "dynamicAttr", "call", "raw", "customElement",
}

# These elements are server-side (standard) view primitives and should not appear in custom OWL templates (G3 generator self-protection).
# Unlike standard views, custom views are pure QWeb/HTML templates without Odoo structures such as <notebook>/<filter>.
_SERVER_ONLY_KINDS = {"notebook", "page", "separator", "filter", "subview",
                      "header", "footer"}

def _set_if(elem: etree._Element, key: str, val: Any) -> None:
    if val is None:
        return
    # Boolean attributes in Odoo arch use "1" / "0", not Python's True / False
    if isinstance(val, bool):
        val = "1" if val else "0"
    elem.set(key, str(val))


# Pass arch attributes through key-by-key for layout/structure elements (div / label / header / footer).
# Symmetric with to_dsl's _build_div/_build_label/_build_structure: reverse conversion flattens all arch
# attributes into first-class DSL keys, so the forward generator must write each one back, never silently dropping them.
_SKIP_ATTRS = {"kind", "children", "pages", "extra"}


def _passthrough_attrs(node: etree._Element, elem: Dict) -> None:
    for k, v in elem.items():
        if k in _SKIP_ATTRS or isinstance(v, (dict, list)):
            continue
        _set_if(node, k, v)
    for k, v in (elem.get("extra") or {}).items():
        _set_if(node, k, v)


def _collect_children(elem: Dict) -> List[Dict]:
    out: List[Dict] = []
    for key in ("children", "pages"):
        sub = elem.get(key)  # pages: list of {string, children}
        if not sub:
            continue
        if key == "children":
            out.extend(sub)
        else:  # pages → already page nodes
            for p in sub:
                pg = {"kind": "page", "string": p.get("string"), "groups": p.get("groups"),
                      "children": p.get("children", [])}
                out.append(pg)
    return out


def element_to_node(
    elem: Dict,
    vtype: Optional[str] = None,
    fragments: Optional[Dict[str, List[Dict]]] = None,
    view_elements: Optional[Dict[str, Dict]] = None,
) -> etree._Element:
    """Lower a single DSL Element into an lxml node.

    view_elements: the `viewElements[]` registry indexed by id; when `kind=customElement`, expand according to the
    registry entry's tag / props contract; a missing registry entry raises an error directly (no silent fallback).
    """
    kind = elem.get("kind")
    fragments = fragments or {}
    view_elements = view_elements or {}

    # No-silent-fallback rule (specification §6.4): an unknown/missing kind raises an error directly, never producing a dead <span> node.
    if kind is None:
        raise ValueError(f"Element is missing the kind field: {elem!r}")
    if kind not in KNOWN_KINDS:
        raise ValueError(
            f"Unknown element kind {kind!r}: not in the DSL element vocabulary, "
            f"and no longer silently downgraded to a dead <span> node (violates the specification's no-silent-fallback principle)"
        )
    # G3 generator self-protection: custom OWL templates reject server-side view primitives (does not rely on "validate first, generate later" ordering).
    if vtype == "custom" and kind in _SERVER_ONLY_KINDS:
        raise ValueError(
            f"Element <{kind}> is a server-side (standard) view primitive and cannot appear in a custom OWL template "
            f"(vtype=custom): custom views are pure QWeb/HTML; use if/foreach/component etc. instead"
        )

    if kind == "field":
        # Custom views (OWL templates) have no <field> tag: map to t-esc to display the props field
        if vtype == "custom":
            e = etree.Element("t")
            e.set("t-esc", f"props.{elem['name']}")
            return e
        e = etree.Element("field")
        e.set("name", elem["name"])
        for k in ("widget", "string", "invisible", "readonly", "required",
                  "domain", "context", "groups", "force_save", "placeholder",
                  "password", "nolabel", "colspan", "help"):
            _set_if(e, k, elem.get(k))
        if elem.get("options") is not None:
            e.set("options", json.dumps(elem["options"], ensure_ascii=False))
        for k, v in (elem.get("extra") or {}).items():
            e.set(k, str(v))
        for c in elem.get("children", []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind in ("header", "footer"):
        # Structure bars: arch order is determined by the array order of the DSL root elements (header first / footer last);
        # the generator does not reorder them, avoiding <form> child-node sequences that Odoo RNG rejects.
        e = etree.Element(kind)
        _passthrough_attrs(e, elem)
        for c in elem.get("children", []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind == "group":
        e = etree.Element("group")
        _set_if(e, "string", elem.get("string"))
        _set_if(e, "col", elem.get("col"))
        _set_if(e, "groups", elem.get("groups"))
        for c in elem.get("children", []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind == "notebook":
        e = etree.Element("notebook")
        for p in elem.get("pages", []):
            pg = etree.SubElement(e, "page")
            _set_if(pg, "string", p.get("string"))
            _set_if(pg, "groups", p.get("groups"))
            for c in p.get("children", []):
                pg.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind == "page":
        e = etree.Element("page")
        _set_if(e, "string", elem.get("string"))
        _set_if(e, "groups", elem.get("groups"))
        for c in elem.get("children", []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind == "button":
        e = etree.Element("button")
        _set_if(e, "string", elem.get("string"))
        _set_if(e, "type", elem.get("type", "object"))
        _set_if(e, "name", elem.get("name"))
        _set_if(e, "icon", elem.get("icon"))
        _set_if(e, "invisible", elem.get("invisible"))
        _set_if(e, "groups", elem.get("groups"))
        _set_if(e, "confirm", elem.get("confirm"))
        _set_if(e, "special", elem.get("special"))
        _set_if(e, "help", elem.get("help"))
        for k, v in (elem.get("extra") or {}).items():
            e.set(k, str(v))
        return e

    if kind == "separator":
        e = etree.Element("separator")
        _set_if(e, "string", elem.get("string"))
        _set_if(e, "colspan", elem.get("colspan"))
        _set_if(e, "groups", elem.get("groups"))
        return e

    if kind == "label":
        e = etree.Element("label")
        _passthrough_attrs(e, elem)   # for / string / class / colspan / nolabel / …
        return e

    if kind == "div":
        # Generic layout container: attributes are passed through key-by-key, children are generated recursively (no longer swallowed by passthrough)
        e = etree.Element("div")
        _passthrough_attrs(e, elem)
        for c in elem.get("children", []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind == "filter":
        # Specific to search views: <filter name string domain context groups/>
        e = etree.Element("filter")
        _set_if(e, "name", elem.get("name"))
        _set_if(e, "string", elem.get("string"))
        if elem.get("domain") is not None:
            e.set("domain", str(elem["domain"]))
        if elem.get("context") is not None:
            e.set("context", str(elem["context"]))
        _set_if(e, "groups", elem.get("groups"))
        return e

    if kind == "subview":
        # Embed another View: use a field pointing to an o2m/m2m field (Odoo's standard subview mechanism)
        e = etree.Element("field")
        e.set("name", elem["viewRef"])
        _set_if(e, "context", elem.get("context"))
        return e

    if kind == "component":
        # Custom: embed an OWL component (t-component in the QWeb template)
        e = etree.Element("div")
        e.set("t-component", elem["component"])
        for k, v in (elem.get("props") or {}).items():
            e.set(f"t-props-{k}", str(v))
        return e

    if kind == "customElement":
        # Custom element (§2.1): declare in the registry before referencing, expand according to the registry entry's tag / props contract.
        # An unregistered ref raises an error directly — never silently downgraded to a dead <span> node.
        ref = elem.get("ref")
        reg = view_elements.get(ref)
        if not reg:
            raise ValueError(
                f"customElement ref={ref!r} does not match any viewElements[] registry entry, "
                f"cannot generate a tag (no silent fallback)"
            )
        e = etree.Element(reg.get("tag") or ref)
        prop_defs = {p["name"]: p for p in (reg.get("props") or [])
                     if isinstance(p, dict) and p.get("name")}
        given = dict(elem.get("props") or {})
        for name, pdef in prop_defs.items():
            if name not in given and "default" in pdef:
                given[name] = pdef["default"]
        for k, v in given.items():
            if isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            _set_if(e, k, v)
        for c in elem.get("children", []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind == "if":
        e = etree.Element("t")
        e.set("t-if", elem["cond"])
        for c in elem.get("children", []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        for el in (elem.get("else") or []):
            en = etree.SubElement(e, "t")
            en.set("t-else", "")
            en.append(element_to_node(el, vtype, fragments, view_elements))
        return e

    if kind == "foreach":
        e = etree.Element("t")
        e.set("t-foreach", elem["expr"])
        e.set("t-as", elem["as"])
        for c in elem.get("children", []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind == "set":
        e = etree.Element("t")
        e.set("t-set", elem["var"])
        if elem.get("value") is not None:
            e.set("t-value", str(elem["value"]))
        for c in elem.get("children", []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind == "slot":
        e = etree.Element("t")
        e.set("t-slot", elem["name"])
        for c in (elem.get("fallback") or []):
            e.append(element_to_node(c, vtype, fragments, view_elements))
        return e

    if kind == "dynamicAttr":
        e = etree.Element("t")
        mode = elem.get("mode", "attr")
        if mode == "f":
            # Formatted-string attribute: t-attf-{name} = "format {expr}"
            e.set(f"t-attf-{elem['attr']}", elem["value"])
        elif mode == "map":
            # Multi-attribute mapping: t-att = {a:1, b:2} — set multiple attributes at once from a dict.
            # Note: this is not t-att-{attr} (that is "single-attribute mode", where attr becomes the attribute-name suffix).
            e.set("t-att", elem["value"])
        else:
            # Single-attribute mode (default attr): t-att-{name} = expr
            e.set(f"t-att-{elem['attr']}", elem["value"])
        return e

    if kind == "call":
        # t-call named fragment: expand into fragment nodes (instead of leaving a hand-written t-call string dangling)
        e = etree.Element("t")
        e.set("t-call", elem["name"])
        for k, v in (elem.get("with") or {}).items():
            e.set(f"t-call-{k}", str(v))
        for sub in fragments.get(elem["name"], []):
            e.append(element_to_node(sub, vtype, fragments, view_elements))
        return e

    if kind == "raw":
        # Lower into QWeb IR: parse the qweb string into a node (a reason is mandatory; the validator already enforces this at the IR layer)
        try:
            return etree.fromstring(elem["qweb"])
        except Exception as ex:  # Parse failure → mark the node, never silently drop it
            e = etree.Element("span")
            e.set("data-raw-error", str(ex))
            return e

    # Fallback: theoretically unreachable (unknown kinds already raise at the top); kept as a defensive failure, never silently generating a dead node.
    raise ValueError(f"Unhandled element kind {kind!r} (a branch is missing from element_to_node, please report this)")


def elements_to_root(elements: List[Dict], vtype: str,
                     fragments: Optional[Dict[str, List[Dict]]] = None,
                     view_elements: Optional[Dict[str, Dict]] = None) -> etree._Element:
    """Wrap multiple top-level elements into the view root tag."""
    from .model import view_root_tag
    root = etree.Element(view_root_tag(vtype))
    for el in elements:
        root.append(element_to_node(el, vtype, fragments, view_elements))
    return root


def node_to_string(node: etree._Element) -> str:
    return etree.tostring(node, encoding="unicode")
