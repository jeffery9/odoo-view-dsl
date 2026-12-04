"""Odoo view arch → unified view DSL (reverse conversion / round-trip entry point).

Reverse existing Odoo views (the arch XML of an ir.ui.view, or a standalone arch fragment) into DSL YAML/JSON,
so they can be brought into the `designer → dsl → odoo` workflow (migrating existing views into the DSL).

Design principles (symmetric with the forward generator):
- Stay as structured as possible: standard tags → corresponding DSL Element
  (field/group/notebook/page/button/separator/label/div/filter/header/footer).
- header/footer/div/label are kept as first-class structural elements (attributes preserved key-by-key, children expanded recursively);
  only sheet remains a pure layout container whose children are expanded through into the parent.
- Lose no information: tags/attributes that cannot be expressed cleanly use the `raw` escape hatch (with a mandatory reason),
  ensuring the output passes schema validation and can be written back to the original text.
- Aggregate multiple views: multiple ir.ui.view records for the same (model, viewType) are grouped into one ViewTypeBinding,
  normalized into a layer stack by "primary first + ascending priority" (layer 0 is always the base layer).
- Same-file inherit → DSL slice (extension + inherit + patches); cross-module inherit →
  kept as a literal external base-view reference containing '.', still a valid slice (no longer downgraded to a whole raw block).
- `<xpath position="attributes"><attribute .../></xpath>` → `patch.attrs[]`;
  all other positions → `patch.elements[]`, matching schema/$defs/Patch one-to-one.
- When `registries` are passed (a raw spec or the output of collect_registry): arch tags matching
  `viewElements[].tag` are reversed into `{kind: customElement, ref}`, and the
  `viewTypes[]` / `viewElements[]` registries are written back verbatim into the reverse output, so the round-trip keeps registries intact.
  When not provided, registry entries cannot be inferred from arch and tags degrade to `raw` (existing behavior).

compositions / actions / menus come from different Odoo records
(ir.actions.act_window / ir.ui.menu); this tool does not reverse them and only notes "fill in manually" in the output header.
A custom view's OWL template content lives in static/src/xml/*.xml, not in the data XML arch;
reverse conversion can only recover its type-binding skeleton, and the template content must be restored by hand (known limitation).
"""
from __future__ import annotations

import argparse
import ast
import contextvars
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import yaml  # PyYAML (optional; --json still works when missing)
except ImportError:  # pragma: no cover
    yaml = None

try:
    from lxml import etree as _ET
    _HAVE_LXML = True
except ImportError:  # pragma: no cover
    import xml.etree.ElementTree as _ET
    _HAVE_LXML = False


# ── Type mappings ──────────────────────────────────────────
ROOT_TO_VTYPE = {
    "form": "form", "tree": "list", "list": "list", "search": "search",
    "kanban": "kanban", "graph": "graph", "pivot": "pivot",
    "calendar": "calendar", "activity": "activity", "dashboard": "dashboard",
    "gantt": "gantt", "cohort": "cohort", "map": "map", "qweb": "custom",
}
TYPE_TO_VTYPE = {
    "form": "form", "tree": "list", "search": "search", "kanban": "kanban",
    "graph": "graph", "pivot": "pivot", "calendar": "calendar",
    "activity": "activity", "dashboard": "dashboard", "gantt": "gantt",
    "cohort": "cohort", "map": "map",
}

# Arch tags with a clean mapping (all others → raw)
KNOWN_TAGS = {
    "field", "group", "notebook", "page", "button", "header", "footer",
    "div", "separator", "label", "filter",
}

# First-class field attributes (mapped directly, not placed in extra)
_FIELD_PROPS = {
    "name", "string", "widget", "invisible", "readonly", "required",
    "domain", "context", "groups", "colspan", "placeholder", "password",
    "force_save",
}


def _local(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.split("}")[-1]


def _children(elem: Any) -> List[Any]:
    out = []
    for c in elem:
        if not isinstance(getattr(c, "tag", None), str):
            continue
        out.append(c)
    return out


def _attrib(elem: Any) -> Dict[str, str]:
    return {_local(k): v for k, v in (elem.attrib or {}).items()}


# Pure layout wrappers (no DSL counterpart) → passthrough: expand their children into the parent's children.
# Only sheet remains a passthrough container; header/footer/div/label are already first-class DSL elements
# and must be preserved as structured nodes, otherwise their attributes and child nodes would be lost during reverse conversion.
PASSTHROUGH = {"sheet"}

# ── Custom element registry context (§2.1) ──
# The reverse-conversion node_to_element call chain is deep (_collect_children / the various _build_* recursions),
# so a read-only lookup is passed via contextvars, avoiding adding a parameter to a dozen builders; every arch_to_spec
# call resets it in a finally block, so it never leaks across calls or threads.
_CUSTOM_TAG_CTX = contextvars.ContextVar("oview_custom_element_tags", default={})


def _registry_list(registries: Optional[Dict], key: str) -> List[Dict]:
    """Accept two input shapes: a raw spec (arrays) or the output of collect_registry (an id→def dict)."""
    if not registries:
        return []
    items = registries.get(key) or []
    if isinstance(items, dict):
        return [dict(v) for v in items.values() if isinstance(v, dict)]
    if isinstance(items, list):
        return [dict(x) for x in items if isinstance(x, dict)]
    return []


def _custom_tag_lookup(registries: Optional[Dict]) -> Dict[str, str]:
    """tag → registry id (ref); when tag is absent it equals the id."""
    out: Dict[str, str] = {}
    for e in _registry_list(registries, "viewElements"):
        if e.get("id"):
            out[e.get("tag") or e["id"]] = e["id"]
    return out


def _attach_registries(spec: Dict, registries: Optional[Dict]) -> Dict:
    """Write the registries verbatim back into the reverse output (only possible when explicitly provided by the caller; never guessed from arch)."""
    if not registries:
        return spec
    vts = _registry_list(registries, "viewTypes")
    ves = _registry_list(registries, "viewElements")
    if vts:
        spec["viewTypes"] = vts
    if ves:
        spec["viewElements"] = ves
    return spec


def _collect_children(elem: Any, vtype: str, warnings: List[str],
                      skip: Tuple[str, ...] = ()) -> List[Dict[str, Any]]:
    """Recursively collect child elements into a list of DSL Elements; pass through the sheet pure layout container.

    skip is used for <attribute> nodes inside an xpath that were already parsed separately as attrs, preventing them from being
    downgraded to raw as DSL elements (which previously distorted the round-trip of attributes-type patches).
    """
    out: List[Dict[str, Any]] = []
    for c in _children(elem):
        if _local(c.tag) in skip:
            continue
        if _local(c.tag) in PASSTHROUGH:
            out.extend(_collect_children(c, vtype, warnings, skip=skip))
        else:
            out.append(node_to_element(c, vtype, warnings))
    return out


def _safe_literal(s: str) -> Any:
    try:
        return ast.literal_eval(s)
    except Exception:
        return s


def _parse_arch(text: str) -> Any:
    text = text.strip()
    if not text:
        return None
    # Data XML produced by the forward generator carries a <?xml ... encoding="utf-8"?> declaration;
    # lxml does not accept a unicode string with an encoding declaration, so always pass it as utf-8 bytes.
    return _ET.fromstring(text.encode("utf-8"))


def _serialize(elem: Any) -> str:
    if _HAVE_LXML:
        return _ET.tostring(elem, encoding="unicode")
    return _ET.tostring(elem, encoding="unicode")


# ── Node → DSL Element ─────────────────────────────────────
def _raw_for(elem: Any, reason: str) -> Dict[str, Any]:
    return {"kind": "raw", "qweb": _serialize(elem), "reason": reason}


def node_to_element(elem: Any, vtype: str, warnings: List[str]) -> Dict[str, Any]:
    tag = _local(elem.tag)
    if tag not in KNOWN_TAGS:
        # §2.1: a tag matching a viewElements[] registry entry → restore as customElement + ref
        ref = _CUSTOM_TAG_CTX.get().get(tag)
        if ref:
            d: Dict[str, Any] = {
                "kind": "customElement", "ref": ref, "props": dict(_attrib(elem)),
            }
            kids = _collect_children(elem, vtype, warnings)
            if kids:
                d["children"] = kids
            return d
        return _raw_for(
            elem, reason=f"arch tag <{tag}> is not in the DSL element vocabulary; preserved verbatim via the raw escape hatch"
        )

    attrib = _attrib(elem)

    # attrs: single-key invisible/readonly/required extraction; multiple keys / unparseable → whole block as raw
    if "attrs" in attrib:
        parsed = _safe_literal(attrib["attrs"])
        if isinstance(parsed, dict) and set(parsed) <= {"invisible", "readonly", "required"}:
            for k, v in parsed.items():
                attrib.setdefault(k, str(v))
        else:
            return _raw_for(
                elem,
                reason=f"attrs contains multiple/unknown keys; a single DSL field would lose information: attrs={attrib['attrs']!r}",
            )
        del attrib["attrs"]

    builders = {
        "field": _build_field, "group": _build_group, "notebook": _build_notebook,
        "page": _build_page, "button": _build_button, "separator": _build_separator,
        "label": _build_label, "filter": _build_filter, "div": _build_div,
        "header": _build_structure("header"), "footer": _build_structure("footer"),
    }
    return builders[tag](elem, attrib, vtype, warnings)


def _build_structure(kind: str):
    """<header>/<footer> → {kind, children, ...attrs}.

    Attributes are preserved key-by-key (class/groups/invisible/…); children is always present (including an empty array)
    to satisfy the schema's required: [children] and guarantee lossless structure when generated forward again.
    """
    def build(elem, attrib, vtype, warnings):
        d: Dict[str, Any] = {"kind": kind}
        d.update(_normalize_layout_attrib(attrib))
        d["children"] = _collect_children(elem, vtype, warnings)
        return d
    return build


def _normalize_layout_attrib(attrib: Dict[str, str]) -> Dict[str, Any]:
    """arch attribute strings → DSL scalars (colspan/col as integer, nolabel as boolean).

    The schema's Element constrains the types of these keys; keeping strings verbatim would make the reverse output
    fail the structural contract. The generator writes bools back as "1"/"0", so the round-trip is lossless.
    """
    out: Dict[str, Any] = {}
    for k, v in attrib.items():
        if k in ("colspan", "col"):
            try:
                out[k] = int(v)
            except (TypeError, ValueError):
                out[k] = v
        elif k == "nolabel":
            out[k] = str(v).strip().lower() in ("1", "true", "yes")
        else:
            out[k] = v
    return out


def _build_div(elem, attrib, vtype, warnings):
    """<div> → {kind: div, children, ...attrs}: neither the structure nor the attributes of the layout block are lost."""
    d: Dict[str, Any] = {"kind": "div"}
    d.update(_normalize_layout_attrib(attrib))
    d["children"] = _collect_children(elem, vtype, warnings)
    return d


def _build_field(elem, attrib, vtype, warnings):
    if "name" not in attrib:
        return _raw_for(elem, reason="<field> is missing the name attribute and cannot be expressed as a DSL field")
    d: Dict[str, Any] = {"kind": "field", "name": attrib.pop("name")}
    for k in list(attrib):
        if k in _FIELD_PROPS or k == "help":
            v = attrib.pop(k)
            if k in ("domain", "context"):
                v = _safe_literal(v)
            d[k] = v
        elif k == "nolabel":
            d["nolabel"] = (attrib.pop(k) == "1")
        elif k == "options":
            val = attrib.pop(k)
            d["options"] = _safe_literal(val)
    # Remaining attributes (decoration-* / digits / filename / sum etc.) → extra, to guarantee write-back
    if attrib:
        d["extra"] = dict(attrib)
    kids = _collect_children(elem, vtype, warnings)
    if kids:
        d["children"] = kids
    return d


def _build_group(elem, attrib, vtype, warnings):
    d: Dict[str, Any] = {"kind": "group"}
    if "string" in attrib:
        d["string"] = attrib.pop("string")
    if "col" in attrib:
        try:
            d["col"] = int(attrib.pop("col"))
        except ValueError:
            d["col"] = attrib.pop("col")
    if "colspan" in attrib:
        try:
            d["colspan"] = int(attrib.pop("colspan"))
        except ValueError:
            d["colspan"] = attrib.pop("colspan")
    if "groups" in attrib:
        d["groups"] = attrib.pop("groups")
    if attrib:
        d["extra"] = dict(attrib)
    kids = _collect_children(elem, vtype, warnings)
    if kids:
        d["children"] = kids
    return d


def _page_to_dict(elem, vtype, warnings):
    attrib = _attrib(elem)
    pg: Dict[str, Any] = {}
    if "string" in attrib:
        pg["string"] = attrib.pop("string")
    if "groups" in attrib:
        pg["groups"] = attrib.pop("groups")
    if attrib:
        pg["extra"] = dict(attrib)
    kids = [node_to_element(c, vtype, warnings) for c in _children(elem)]
    if kids:
        pg["children"] = kids
    return pg


def _build_notebook(elem, attrib, vtype, warnings):
    d: Dict[str, Any] = {"kind": "notebook"}
    pages = []
    for c in _children(elem):
        if _local(c.tag) == "page":
            pages.append(_page_to_dict(c, vtype, warnings))
        else:
            warnings.append(f"non-<page> child element <{_local(c.tag)}> found inside notebook, ignored")
    d["pages"] = pages
    leftover = {k: v for k, v in attrib.items() if k != "string"}
    if "string" in attrib:
        d["string"] = attrib["string"]
    if leftover:
        d["extra"] = leftover
    return d


def _build_page(elem, attrib, vtype, warnings):
    # Standalone page (rare) → return an Element with kind:page (allowed by the schema)
    pg = _page_to_dict(elem, vtype, warnings)
    pg["kind"] = "page"
    return pg


def _build_button(elem, attrib, vtype, warnings):
    d: Dict[str, Any] = {"kind": "button"}
    for k in ("string", "type", "name", "icon", "invisible", "groups",
              "confirm", "special", "help"):
        if k in attrib:
            d[k] = attrib.pop(k)
    if attrib:
        d["extra"] = dict(attrib)
    return d


def _build_separator(elem, attrib, vtype, warnings):
    d: Dict[str, Any] = {"kind": "separator"}
    for k in ("string", "colspan", "groups"):
        if k in attrib:
            v = attrib.pop(k)
            if k == "colspan":
                try:
                    v = int(v)
                except ValueError:
                    pass
            d[k] = v
    if attrib:
        d["extra"] = dict(attrib)
    return d


def _build_label(elem, attrib, vtype, warnings):
    d: Dict[str, Any] = {"kind": "label"}
    # Flatten key-by-key (for/string/class/groups/invisible/colspan/nolabel/help…)
    # instead of stuffing them into extra — the old version kept only for/string, losing the other attributes across forward→reverse→forward.
    d.update(_normalize_layout_attrib(attrib))
    kids = _collect_children(elem, vtype, warnings)
    if kids:
        d["children"] = kids
    return d


def _build_filter(elem, attrib, vtype, warnings):
    if "name" not in attrib:
        return _raw_for(elem, reason="<filter> is missing the name attribute")
    d: Dict[str, Any] = {"kind": "filter", "name": attrib.pop("name")}
    for k in ("string", "groups"):
        if k in attrib:
            d[k] = attrib.pop(k)
    if "domain" in attrib:
        d["domain"] = _safe_literal(attrib.pop("domain"))
    if "context" in attrib:
        d["context"] = _safe_literal(attrib.pop("context"))
    if attrib:
        d["extra"] = dict(attrib)
    return d


# ── record / aggregation ───────────────────────────────────
def _local_view_id(record_id: str) -> str:
    return record_id.replace(".", "_")


def _extract_arch(record_elem) -> Tuple[Optional[Any], List[str]]:
    warnings: List[str] = []
    for f in record_elem.findall("field"):
        if _local(f.tag) != "field" or f.get("name") != "arch":
            continue
        kids = _children(f)
        if kids:
            return kids[0], warnings
        text = (f.text or "").strip()
        if text:
            try:
                return _parse_arch(text), warnings
            except Exception as ex:
                warnings.append(f"arch text parsing failed: {ex}")
    return None, warnings


def _model_of(record_elem) -> Optional[str]:
    for f in record_elem.findall("field"):
        if f.get("name") == "model" and f.text:
            return f.text.strip() or None
    return None


def _vtype_of(record_elem, arch_root) -> Optional[str]:
    for f in record_elem.findall("field"):
        if f.get("name") == "type" and f.text:
            return TYPE_TO_VTYPE.get(f.text.strip()) or f.text.strip()
    if arch_root is not None:
        return ROOT_TO_VTYPE.get(_local(arch_root.tag))
    return None


def record_to_view(record_elem, warnings, id_map,
                   records_by_id=None, default_vtype: Optional[str] = None
                   ) -> Optional[Tuple[Dict, str, str]]:
    """Return (view_dict, model, vtype); return None when it cannot be processed.

    default_vtype: the arch root of an external base-view slice is <data>, so the view type cannot be inferred from its content;
    `--view-type` (default form) provides a fallback, avoiding an entire cross-module inherited view being skipped.
    """
    rid = record_elem.get("id")
    if not rid:
        return None
    local_id = _local_view_id(rid)

    model = _model_of(record_elem)
    arch_root, w = _extract_arch(record_elem)
    warnings.extend(w)
    if arch_root is None:
        warnings.append(f"view {rid} has no arch, skipping")
        return None

    vtype = _vtype_of(record_elem, arch_root)
    inherit_ref = None
    for f in record_elem.findall("field"):
        if f.get("name") == "inherit_id":
            inherit_ref = f.get("ref") or (f.get("eval") and f.get("eval").strip("\"'"))
    is_ext = inherit_ref is not None

    # An extension usually has no type and its arch root is <data> → fall back to the inherited target's viewType
    if vtype is None and is_ext and records_by_id and inherit_ref:
        target_local = _local_view_id(inherit_ref)
        tgt = records_by_id.get(target_local)
        if tgt is not None:
            vtype = _vtype_of(tgt, None)

    if vtype is None and is_ext:
        vtype = default_vtype or "form"
        warnings.append(
            f"view {rid}'s viewType cannot be inferred from arch (inherit_id={inherit_ref} is an external base view); "
            f"treating it as {vtype!r}; if incorrect, specify it with --view-type"
        )

    if vtype is None:
        warnings.append(
            f"view {rid}: cannot infer viewType (root={_local(arch_root.tag)}), skipping"
        )
        return None

    view: Dict[str, Any] = {"id": local_id}
    for f in record_elem.findall("field"):
        if f.get("name") == "name" and f.text:
            view["name"] = f.text.strip()
        elif f.get("name") == "priority" and f.text:
            try:
                view["priority"] = int(f.text.strip())
            except ValueError:
                pass
    view["mode"] = "extension" if is_ext else "primary"

    if is_ext:
        target_local = _local_view_id(inherit_ref) if inherit_ref else None
        if target_local in id_map.values():
            view["inherit"] = target_local
        else:
            # Cross-module base view: kept as a literal external inherit, so slice semantics are preserved (specification §4.1).
            # Downgrading to `mode:extension + elements:[raw]` previously produced invalid DSL "missing inherit".
            view["inherit"] = inherit_ref
            warnings.append(
                f"view {rid}'s inherit_id={inherit_ref} is a cross-module external base view; "
                f"kept as a literal external inherit (its existence must be verified by the Odoo runtime)"
            )

        xpaths = [c for c in _children(arch_root) if _local(c.tag) == "xpath"] \
            if _local(arch_root.tag) in ("data",) else \
            [c for c in _children(arch_root) if _local(c.tag) == "xpath"]
        if xpaths:
            patches = []
            for xp in xpaths:
                position = xp.get("position", "inside")
                attr_nodes = [c for c in _children(xp) if _local(c.tag) == "attribute"]
                attrs = [{"name": a.get("name"), "value": (a.text or "").strip()}
                         for a in attr_nodes if a.get("name")]
                expr = xp.get("expr") or ""
                # Locator rule: @string/@for can be duplicated and translated. Reverse conversion preserves the original text (no information loss),
                # but must warn explicitly, avoiding silently bringing unstable locators into the DSL.
                if re.search(r"@\s*(?:string|for)\b", expr, re.IGNORECASE):
                    warnings.append(
                        f"view {rid}'s xpath expr={expr!r} uses @string/@for for locating (may match multiple nodes); "
                        f"the original is preserved; consider rewriting to a unique anchor based on @name"
                    )
                patch: Dict[str, Any] = {"xpath": expr, "position": position}
                if position == "attributes" or attr_nodes:
                    # attributes-type patch: write only attrs, not elements (schema/generator bidirectional constraint)
                    patch["position"] = "attributes"
                    if attrs:
                        patch["attrs"] = attrs
                    others = [c for c in _children(xp) if _local(c.tag) != "attribute"]
                    if others:
                        warnings.append(
                            f"view {rid}'s xpath expr={xp.get('expr')!r} contains both <attribute> and "
                            f"{len(others)} other child node(s); attributes mode does not accept elements, warning preserved"
                        )
                else:
                    patch["elements"] = _collect_children(
                        xp, vtype, warnings, skip=("attribute",))
                patches.append(patch)
            view["patches"] = patches
        else:
            # An extension without <xpath> cannot be expressed as a slice. Downgrade to a primary view carrying raw,
            # keeping the output valid DSL (an extension with elements would be rejected by the contract/generator),
            # while warning explicitly that inherit/patches must be filled in manually.
            warnings.append(
                f"view {rid} has no <xpath> and cannot be expressed as a slice; downgraded to a primary view carrying raw; "
                f"fill in inherit/patches manually (original inherit_id={inherit_ref})"
            )
            view["mode"] = "primary"
            view.pop("inherit", None)
            view["elements"] = [_raw_for(
                arch_root,
                reason=f"extension view has no <xpath> and cannot be structured (original inherit_id={inherit_ref})",
            )]
    else:
        view["elements"] = _collect_children(arch_root, vtype, warnings)

    return view, model or "unknown.model", vtype


def _arch_to_spec_impl(text: str, module: str = "converted",
                       model: Optional[str] = None,
                       view_type: Optional[str] = None) -> Tuple[Dict[str, Any], List[str]]:
    """Input Odoo view XML text → (DSL spec dict, warnings) (internal implementation)."""
    warnings: List[str] = []
    root = _parse_arch(text)
    if root is None:
        return {"module": module, "bindings": []}, warnings

    # Determine the input shape: a standalone arch fragment (the root is a view-type tag) vs. data XML containing records
    has_record = any(
        isinstance(getattr(c, "tag", None), str) and _local(c.tag) == "record"
        for c in root.iter()
    )
    if _local(root.tag) in ROOT_TO_VTYPE and not has_record:
        vtype = ROOT_TO_VTYPE[_local(root.tag)]
        if not model:
            warnings.append("pure arch input has no --model; using the placeholder model 'unknown.model'")
            model = "unknown.model"
        view = {
            "id": f"{model.replace('.', '_')}_{vtype}_base",
            "mode": "primary",
            "elements": _collect_children(root, vtype, warnings),
        }
        binding = {
            "model": model, "viewType": vtype,
            "prefix": f"{model.replace('.', '_')}_{vtype}", "views": [view],
        }
        return {"module": module, "bindings": [binding]}, warnings

    # Data XML: collect ir.ui.view records
    records = [
        el for el in root.iter()
        if isinstance(getattr(el, "tag", None), str)
        and _local(el.tag) == "record" and el.get("model") == "ir.ui.view"
    ]
    if not records:
        warnings.append("no ir.ui.view record found")
        return {"module": module, "bindings": []}, warnings

    id_map: Dict[str, str] = {}
    records_by_id: Dict[str, Any] = {}
    for r in records:
        rid = r.get("id")
        if rid:
            id_map[_local_view_id(rid)] = _local_view_id(rid)
            records_by_id[_local_view_id(rid)] = r

    groups: Dict[Tuple[str, str], List[Dict]] = {}
    order: List[Tuple[str, str]] = []
    for r in records:
        res = record_to_view(r, warnings, id_map, records_by_id,
                             default_vtype=view_type)
        if res is None:
            continue
        view, m, vt = res
        m = m or model or "unknown.model"
        vt = vt or "form"
        key = (m, vt)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(view)

    bindings = []
    for (m, vt) in order:
        views = groups[(m, vt)]
        # Layer-stack normalization (§4.1): the primary base layer is always at layer 0, with slices following in ascending priority order.
        # In Odoo data XML an extension record may appear before the base; emitting them in file order directly
        # would break the "layer 0 = base layer" contract.
        views.sort(key=lambda v: (
            0 if v.get("mode", "primary") == "primary" else 1,
            v.get("priority") if isinstance(v.get("priority"), int) else 0,
        ))
        bindings.append({
            "model": m, "viewType": vt,
            "prefix": f"{m.replace('.', '_')}_{vt}",
            "views": views,
        })

    return {"module": module, "bindings": bindings}, warnings


def arch_to_spec(text: str, module: str = "converted",
                 model: Optional[str] = None,
                 view_type: Optional[str] = None,
                 registries: Optional[Dict] = None) -> Tuple[Dict[str, Any], List[str]]:
    """Odoo view XML → (DSL spec, warnings).

    registries: a raw spec dict or the output of `collect_registry(spec)`. When provided, arch tags matching
    `viewElements[].tag` are restored as `customElement`, and both registries are written back into the output;
    when not provided, existing behavior is kept (unknown tags → raw).
    """
    token = _CUSTOM_TAG_CTX.set(_custom_tag_lookup(registries))
    try:
        spec, warnings = _arch_to_spec_impl(
            text, module=module, model=model, view_type=view_type)
    finally:
        _CUSTOM_TAG_CTX.reset(token)
    return _attach_registries(spec, registries), warnings


def dump_yaml(spec: Dict[str, Any]) -> str:
    if yaml is None:
        raise RuntimeError("PyYAML is required to output YAML; run pip install pyyaml or add --json")
    header = (
        "# Generated by reverse conversion with oview.to_dsl (Odoo view arch → DSL)\n"
        "# Note: compositions / actions / menus come from other Odoo records\n"
        "#       (ir.actions.act_window / ir.ui.menu); this tool does not reverse them, fill them in manually.\n"
        "#       A custom view's OWL template content lives in static/src/xml/*.xml, not in the data XML\n"
        "#       arch; reverse conversion only recovers the type-binding skeleton, restore the template content manually.\n"
        "#       When --registries is passed, the viewTypes[] / viewElements[] registries are written back.\n"
    )
    return header + yaml.safe_dump(
        spec, sort_keys=False, allow_unicode=True, default_flow_style=False
    )


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Odoo view arch → DSL reverse conversion")
    ap.add_argument("input", help="Odoo view XML (containing ir.ui.view records, or a standalone arch fragment)")
    ap.add_argument("--module", default=None, help="Generated module name (defaults to the file stem / converted)")
    ap.add_argument("--model", default=None, help="The model when input is a pure arch fragment")
    ap.add_argument("--view-type", default=None,
                    help="Specify when a cross-module base-view slice (arch root <data>) cannot be typed; defaults to form")
    ap.add_argument("--registries", default=None,
                    help="Custom registry source (a DSL spec .yaml/.json): restore customElement and write back viewTypes[]/viewElements[]")
    ap.add_argument("--out", default=None, help="Output file (defaults to stdout)")
    ap.add_argument("--json", action="store_true", help="Output JSON instead of YAML")
    args = ap.parse_args(argv)

    text = Path(args.input).read_text(encoding="utf-8")
    module = args.module or Path(args.input).stem
    registries = None
    if args.registries:
        rp = Path(args.registries)
        rtext = rp.read_text(encoding="utf-8")
        if rp.suffix.lower() == ".json":
            registries = json.loads(rtext)
        else:
            if yaml is None:
                raise RuntimeError("PyYAML is required to read the --registries YAML file")
            registries = yaml.safe_load(rtext)
    spec, warnings = arch_to_spec(text, module=module, model=args.model,
                                  view_type=args.view_type, registries=registries)

    for w in warnings:
        print(f"# ⚠ {w}", file=sys.stderr)

    if args.json:
        out = json.dumps(spec, ensure_ascii=False, indent=2)
    else:
        out = dump_yaml(spec)

    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"Wrote {args.out}", file=sys.stderr)
    else:
        print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
