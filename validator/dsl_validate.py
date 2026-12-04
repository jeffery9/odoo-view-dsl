#!/usr/bin/env python3
"""
DSL IR-level static validator (specification docs/dsl_qweb_owl_specification.md §6)
===============================================================================

Before "lowering to arch → RNG final review", performs cheap, self-contained structural
validation on the **four-layer DSL model itself**:
  - Element scope by view type (§6.5): notebook/page only form; filter/searchpanel only search;
    groupby/control only list; header limited to form/list; footer only form.
  - Structural position (§6.5): header/footer may only be the first/last element of the view-root
    elements, at most one of each, and must not be nested.
  - raw escape-hatch hard constraints (§6.4): every raw must carry a reason; standard views should
    have raw count = 0 (seam warning).
  - extra keys checked against RNG (§3.2/§6.5): every key of field.extra must belong to the field
    attribute set of Odoo common.rng (spelling-drift detection, e.g. decoation-danger).
  - inherit chain structure (§4.1/§6.6): the layer stack converges to a single primary (or an
    external base view), is acyclic, targets exist, and layer order is monotonic.
  - Slice layer (§4.1/§6.6): patch position/payload are mutually exclusive, as are modes;
    `patches[].elements` and the main view `elements` go through the **same** element-level
    checks — slices are not a validation blind spot.

Checks requiring the Odoo runtime (whether a field belongs to the model, whether an xpath target
exists) are **not performed** here; they are only flagged as info and left to RNG final review
plus the Odoo runtime as a backstop (see rng_validate.py / specification §6.5).

Dependency: rng_validate.allowed_field_attributes (same directory).
Usage:
  python3 dsl_validate.py --binding-file binding.json
  python3 dsl_validate.py --view-file view.json
  cat binding.json | python3 dsl_validate.py --json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Optional

# Import rng_validate from the same directory (reuse RNG attribute-set extraction)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rng_validate import allowed_field_attributes, DEFAULT_RNG_DIR  # noqa: E402

# ── Element scope table (specification §6.5) ──
# Elements not listed as keys are considered "shared" and allowed in all view types.
ELEMENT_VIEW_SCOPE = {
    "notebook": {"form"},
    "page": {"form"},
    "filter": {"search"},
    "searchpanel": {"search"},
    "groupby": {"list"},
    "control": {"list"},
    "header": {"form", "list"},
    "footer": {"form"},
}

# All element kinds supported by the generator (known set at the DSL IR layer).
# Keep in sync with KNOWN_KINDS in oview/qweb_ir.py: the generator and validator each hold a copy
# (the validator must run independently and does not import from the oview package).
# Keep both in sync whenever either changes.
KNOWN_KINDS = {
    "field", "group", "notebook", "page", "button", "separator", "label",
    "div", "header", "footer", "filter", "subview", "component", "if", "foreach",
    "set", "slot", "dynamicAttr", "call", "raw", "customElement",
}

# Structure-bar elements: order-sensitive in arch; may only appear first/last in the view-root elements (§6.5)
STRUCTURE_KINDS = ("header", "footer")

# Valid positions for a slice (extension view) patch (consistent with schema/$defs/Patch)
PATCH_POSITIONS = {"inside", "after", "before", "replace", "attributes"}
# Standard view types (determine raw seam warning level / reserved words of the custom-type registry).
# Keep in sync with STANDARD_TYPES in oview/model.py (the validator runs independently, no oview import).
STANDARD_VIEW_TYPES = {"form", "list", "tree", "search", "graph", "pivot",
                       "calendar", "activity", "dashboard", "kanban",
                       "gantt", "cohort", "map"}
# Legacy custom type name kept for compatibility (when unregistered, backend B synthesizes an implicit registration)
LEGACY_CUSTOM_TYPE = "custom"

# Location iron rule: only @name is a stable and unique locating key. string is a translatable,
# repeatable display label (two <group string="Main Info"> elements are perfectly legal), and
# label/@for may also repeat; none may be used in xpath.
_UNSTABLE_XPATH_RE = re.compile(r"@\s*(?:string|for)\b", re.IGNORECASE)

# Field names that carry child elements (for recursive traversal)
_CHILD_KEYS = ("children", "elements", "fallback", "block")
_PAGE_CHILD_KEY = "pages"  # notebook.pages[].children


@dataclass
class Issue:
    severity: str            # "error" | "warning" | "info"
    code: str
    message: str
    view_id: Optional[str] = None
    element: Optional[str] = None


def _walk_elements(elements):
    """Recursively yield all element dicts (including notebook.pages and each children/fallback/block)."""
    for el in elements or []:
        if not isinstance(el, dict):
            continue
        yield el
        # notebook → pages → children
        for pg in el.get(_PAGE_CHILD_KEY, []) or []:
            if isinstance(pg, dict):
                yield from _walk_elements(pg.get("children", []))
        # Generic child-element containers
        for key in _CHILD_KEYS:
            val = el.get(key)
            if isinstance(val, list):
                yield from _walk_elements(val)
            elif isinstance(val, dict):
                # field.children / component etc. may be a single element
                yield from _walk_elements([val])


def check_element_scope(view_type: str, elements, view_id: Optional[str]) -> list[Issue]:
    out: list[Issue] = []
    for el in _walk_elements(elements):
        kind = el.get("kind")
        if kind is None:
            out.append(Issue("error", "ELEMENT_NO_KIND",
                             f"Element missing kind field: {el!r}", view_id=view_id))
            continue
        scope = ELEMENT_VIEW_SCOPE.get(kind)
        if scope is not None and view_type not in scope:
            out.append(Issue(
                "error", "ELEMENT_SCOPE_VIOLATION",
                f"Element <{kind}> is only allowed in {sorted(scope)}, but appears in a {view_type} view",
                view_id=view_id, element=kind,
            ))
    return out


def check_unknown_kind(view_type: str, elements, view_id: Optional[str]) -> list[Issue]:
    """Unknown element kinds must be blocked (B2): when an author misspells `field` as `fild`,
    the whole pipeline once passed with 0 errors yet produced an invalid view. This enforces the
    "no silent degradation" iron rule at the IR layer.
    """
    out: list[Issue] = []
    for el in _walk_elements(elements):
        kind = el.get("kind")
        if kind is None:
            continue  # ELEMENT_NO_KIND is already reported by check_element_scope
        if kind not in KNOWN_KINDS:
            out.append(Issue(
                "error", "ELEMENT_UNKNOWN_KIND",
                f"Unknown element kind {kind!r}: not in the DSL element vocabulary "
                f"(possible spelling drift, e.g. field→fild); illegal DSL must be blocked here "
                f"rather than passing silently",
                view_id=view_id, element=kind,
            ))
    return out


def check_raw_seam(view_type: str, elements, view_id: Optional[str],
                   standard: bool) -> list[Issue]:
    """Every raw must carry a reason; standard views with raw>0 raise a seam warning (§6.4)."""
    out: list[Issue] = []
    raw_count = 0
    for el in _walk_elements(elements):
        if el.get("kind") == "raw":
            raw_count += 1
            if not el.get("reason"):
                out.append(Issue(
                    "error", "RAW_MISSING_REASON",
                    "raw escape hatch must carry a reason (explaining why the DSL cannot express it)",
                    view_id=view_id, element="raw",
                ))
    if raw_count > 0:
        # Standard views target raw=0; custom views allow extreme cases, downgraded to info
        sev = "warning" if standard else "info"
        out.append(Issue(
            sev, "RAW_SEAM",
            f"Detected {raw_count} raw escape hatch(es) "
            f"({'standard' if standard else 'custom'} view targets raw=0)",
            view_id=view_id, element="raw",
        ))
    return out


def check_extra_keys(view_type: str, elements, view_id: Optional[str],
                     rng_dir: Optional[str]) -> list[Issue]:
    """Every key of field.extra must belong to the Odoo field attribute set (§3.2/§6.5)."""
    out: list[Issue] = []
    allowed = allowed_field_attributes(rng_dir)
    if not allowed:
        out.append(Issue(
            "info", "EXTRA_KEYS_UNCHECKED",
            "common.rng unavailable; skipping extra-key validation",
            view_id=view_id,
        ))
        return out
    for el in _walk_elements(elements):
        if el.get("kind") == "field":
            extra = el.get("extra") or {}
            for key in extra:
                if key not in allowed:
                    out.append(Issue(
                        "error", "EXTRA_KEY_UNKNOWN",
                        f"field.extra key {key!r} is not in the Odoo field attribute set "
                        f"(possible spelling drift)",
                        view_id=view_id, element="field",
                    ))
    return out


def _descendants(el: dict):
    """Yield all descendants of a root element (excluding itself), for structure-bar nesting checks."""
    out = []
    for key in _CHILD_KEYS:
        val = el.get(key)
        if isinstance(val, list):
            out.extend(_walk_elements(val))
        elif isinstance(val, dict):
            out.extend(_walk_elements([val]))
    for pg in el.get(_PAGE_CHILD_KEY, []) or []:
        if isinstance(pg, dict):
            out.extend(_walk_elements(pg.get("children", [])))
    return out


def check_structure_elements(elements, view_id: Optional[str] = None) -> list[Issue]:
    """arch order and nesting constraints for header/footer (specification §6.5).

    Odoo's form_view.rng requires <header> to be first inside <form> and <footer> to be last,
    with at most one of each. The DSL uses "view-root elements" to hold the direct children of
    form, so validation here is by array position, avoiding generation of an arch that Odoo
    would reject.

    Slice patches[].elements do not participate in this check: their injection position is
    determined by xpath/position.
    """
    out: list[Issue] = []
    if not isinstance(elements, list):
        return out
    for kind in STRUCTURE_KINDS:
        pos = [i for i, e in enumerate(elements)
               if isinstance(e, dict) and e.get("kind") == kind]
        if len(pos) > 1:
            out.append(Issue(
                "error", "ELEMENT_STRUCTURE",
                f"View-root elements contain {len(pos)} <{kind}> elements (indices {pos}): "
                f"arch allows at most one",
                view_id=view_id,
            ))
        for i in pos:
            want = 0 if kind == "header" else len(elements) - 1
            if i != want:
                where = "first element (index 0)" if kind == "header" else "last element"
                out.append(Issue(
                    "error", "ELEMENT_STRUCTURE",
                    f"elements[{i}] <{kind}> must be at the {where} of the root elements; "
                    f"the current order would produce an arch rejected by Odoo RNG",
                    view_id=view_id,
                ))
    for i, e in enumerate(elements):
        if not isinstance(e, dict):
            continue
        for d in _descendants(e):
            if d.get("kind") in STRUCTURE_KINDS:
                out.append(Issue(
                    "error", "ELEMENT_STRUCTURE",
                    f"elements[{i}] has a nested <{d['kind']}> among its descendants: "
                    f"header/footer may only be view-root elements and cannot be placed inside "
                    f"group/notebook/other containers",
                    view_id=view_id,
                ))
    return out


def _is_external_ref(ref) -> bool:
    """An inherit containing '.' is treated as a literal external xml_id (cross-module base view);
    no existence check is done in this binding."""
    return isinstance(ref, str) and "." in ref


def _prefix(issues: list[Issue], prefix: str) -> list[Issue]:
    """Prepend a patch location prefix to issue messages, to pinpoint the specific slice modification."""
    for it in issues:
        it.message = prefix + it.message
    return issues


def check_patches(view: dict, view_type: str, view_id: Optional[str],
                  rng_dir: Optional[str] = None) -> list[Issue]:
    """Slice-layer (extension view) validation (§4.1 / §6.6).

    Two core goals:
    1. **Slices are not a validation blind spot**: `patches[].elements` go through exactly the
       same element-level checks as the main view `elements` (unknown kind / type scope / raw
       reason / extra keys); otherwise, when an author injects a misspelled `field` as `fild`
       into a slice, the whole pipeline passes with 0 errors.
    2. **No silent data loss**: mode and its content are mutually exclusive (primary has no
       patches/inherit, extension has no elements), as are position and payload.
    """
    out: list[Issue] = []
    mode = view.get("mode", "primary")
    patches = view.get("patches") or []
    elements = view.get("elements") or []

    if mode == "primary":
        if patches:
            out.append(Issue(
                "error", "PATCH_ON_PRIMARY",
                f"primary base view {view_id!r} carries patches: patches belong only to extension "
                f"slices and are ignored by the generator",
                view_id=view_id,
            ))
        if view.get("inherit"):
            out.append(Issue(
                "error", "PRIMARY_HAS_INHERIT",
                f"primary base view {view_id!r} should not carry inherit "
                f"(inherit belongs only to extension slices)",
                view_id=view_id,
            ))
    else:
        if elements:
            out.append(Issue(
                "error", "EXTENSION_HAS_ELEMENTS",
                f"Slice {view_id!r} carries elements: the generator only consumes patches, so "
                f"these elements are silently discarded; rewrite the content as patches[].elements",
                view_id=view_id,
            ))
        if not view.get("inherit"):
            out.append(Issue(
                "error", "INHERIT_REQUIRED",
                f"Slice {view_id!r} is missing inherit (a local binding-layer id or an external "
                f"xml_id containing '.')",
                view_id=view_id,
            ))
        elif _is_external_ref(view["inherit"]):
            out.append(Issue(
                "info", "EXTERNAL_BASE_VIEW",
                f"Slice {view_id!r} inherits external base view {view['inherit']!r}: its "
                f"existence must be verified at Odoo runtime",
                view_id=view_id,
            ))

    standard = view_type in STANDARD_VIEW_TYPES
    for i, p in enumerate(patches):
        if not isinstance(p, dict):
            out.append(Issue("error", "PATCH_NOT_OBJECT",
                             f"patches[{i}] must be an object, got {type(p).__name__}", view_id=view_id))
            continue
        tag = f"patches[{i}]: "
        pos = p.get("position")
        if pos not in PATCH_POSITIONS:
            out.append(Issue(
                "error", "PATCH_POSITION_INVALID",
                tag + f"position={pos!r} is not in {sorted(PATCH_POSITIONS)}",
                view_id=view_id,
            ))
        xpath = p.get("xpath")
        if not (isinstance(xpath, str) and xpath.strip()):
            out.append(Issue("error", "PATCH_XPATH_EMPTY",
                             tag + "xpath is empty; cannot locate the parent arch node", view_id=view_id))
        elif _UNSTABLE_XPATH_RE.search(xpath):
            out.append(Issue(
                "error", "PATCH_XPATH_UNSTABLE",
                tag + f"xpath {xpath!r} uses @string/@for for location: display labels are "
                      f"translatable and repeatable, so it may match multiple nodes; only @name "
                      f"is a stable unique key. Use //field[@name='...'] instead, or anchor on "
                      f"it (e.g. //field[@name='x']/..)",
                view_id=view_id,
            ))
        els = p.get("elements") or []
        attrs = p.get("attrs") or []

        if pos == "attributes":
            if not attrs:
                out.append(Issue("error", "PATCH_ATTRIBUTES_EMPTY",
                                 tag + "position=attributes must provide at least one attrs entry", view_id=view_id))
            if els:
                out.append(Issue("error", "PATCH_ELEMENTS_ON_ATTRIBUTES",
                                 tag + "position=attributes does not accept elements "
                                       "(attribute changes go only through attrs)",
                                 view_id=view_id))
            for j, a in enumerate(attrs):
                if not isinstance(a, dict) or not a.get("name"):
                    out.append(Issue("error", "PATCH_ATTR_NO_NAME",
                                     tag + f"attrs[{j}] is missing the attribute name name", view_id=view_id))
        else:
            if attrs:
                out.append(Issue("error", "PATCH_ATTRS_ON_NON_ATTRIBUTES",
                                 tag + f"position={pos!r} does not accept attrs "
                                       f"(inserted content goes only through elements)",
                                 view_id=view_id))
            if not els and pos != "replace":
                out.append(Issue("warning", "PATCH_EMPTY",
                                 tag + f"position={pos!r} has neither elements nor a valid "
                                       f"payload and will generate an empty xpath",
                                 view_id=view_id))

        # Elements inside slices are first-class: reuse the four element-level checks of the main view
        if els:
            out += _prefix(check_unknown_kind(view_type, els, view_id), tag)
            if view_type:  # scope / raw / extra checks depend on a resolved view type
                out += _prefix(check_element_scope(view_type, els, view_id), tag)
                out += _prefix(check_raw_seam(view_type, els, view_id, standard), tag)
                out += _prefix(check_extra_keys(view_type, els, view_id, rng_dir), tag)
    return out


def check_inherit_chain(views: list[dict]) -> list[Issue]:
    """inherit-structure validation for a set of Views (§4.1 / §6): targets exist, converges to a
    single primary, is acyclic, and layer order is monotonic.

    External base views (literal xml_ids containing '.') do not participate in this binding's
    existence/cycle checks; if the entire binding consists of slices inheriting external base
    views, having no primary is allowed (a pure-inheritance module).
    """
    out: list[Issue] = []
    by_id = {v.get("id"): v for v in views if v.get("id")}
    if len(by_id) < len(views):
        out.append(Issue("error", "VIEW_ID_DUPLICATE", "Duplicate or missing view id(s) exist"))

    # Target existence (external references skipped)
    for v in views:
        inh = v.get("inherit")
        if inh and not _is_external_ref(inh) and inh not in by_id:
            out.append(Issue(
                "error", "INHERIT_TARGET_MISSING",
                f"View {v.get('id')!r} has inherit target {inh!r} that does not exist "
                f"(it is neither a layer id in this binding nor an external xml_id containing '.')",
                view_id=v.get("id"),
            ))

    # Layer-order monotonicity: a slice should inherit a preceding layer; otherwise the merge
    # order is inconsistent with the layer-stack declaration
    index_of = {v.get("id"): i for i, v in enumerate(views) if v.get("id")}
    for i, v in enumerate(views):
        inh = v.get("inherit")
        if inh and not _is_external_ref(inh) and inh in index_of and index_of[inh] >= i:
            out.append(Issue(
                "warning", "INHERIT_FORWARD_REF",
                f"Slice {v.get('id')!r} (layer {i}) inherits non-preceding layer {inh!r} "
                f"(layer {index_of[inh]}); the layer stack requires inherit to point to a layer "
                f"with a smaller index",
                view_id=v.get("id"),
            ))

    # primary count
    primaries = [v for v in views if v.get("mode") != "extension"]
    external_roots = {v.get("inherit") for v in views
                      if v.get("mode") == "extension" and _is_external_ref(v.get("inherit"))}
    if not primaries:
        if views and external_roots and all(
            v.get("mode") == "extension" and _is_external_ref(v.get("inherit")) for v in views
        ):
            out.append(Issue(
                "info", "EXTERNAL_BASE_VIEW",
                f"This binding has no primary: all slices inherit external base views "
                f"{sorted(external_roots)}, which is a valid pure-inheritance module; external "
                f"base view existence must be verified at Odoo runtime",
            ))
        else:
            out.append(Issue("error", "NO_PRIMARY", "This ViewTypeBinding has no primary base view"))
    elif len(primaries) > 1:
        out.append(Issue(
            "error", "MULTIPLE_PRIMARY",
            f"Multiple primaries exist under the same (model, type): {[v.get('id') for v in primaries]}",
        ))

    # Cycle detection (DFS): external references are chain endpoints and are not pushed onto the stack
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {vid: WHITE for vid in by_id}

    def dfs(vid, stack):
        color[vid] = GRAY
        v = by_id[vid]
        inh = v.get("inherit")
        if inh and not _is_external_ref(inh):
            if inh not in by_id:
                color[vid] = BLACK
                return
            if color[inh] == GRAY:
                out.append(Issue(
                    "error", "INHERIT_CYCLE",
                    f"inherit chain forms a cycle: {' -> '.join(stack + [vid, inh])}",
                    view_id=vid,
                ))
                return
            if color[inh] == WHITE:
                dfs(inh, stack + [vid])
        color[vid] = BLACK

    for vid in by_id:
        if color[vid] == WHITE:
            dfs(vid, [])
    return out


def validate_view(view: dict, model: Optional[str] = None,
                   view_type: Optional[str] = None,
                   rng_dir: Optional[str] = None) -> list[Issue]:
    """Validate a single View. The **binding layer is authoritative** for model/viewType; a View
    falls back to inheritance when it omits them."""
    out: list[Issue] = []
    vid = view.get("id")
    # Resolve model/viewType: the View's own values take priority, otherwise inherit from the binding layer
    resolved_model = view.get("model") or model
    resolved_vtype = view.get("viewType") or view_type
    if not resolved_model:
        out.append(Issue("error", "VIEW_NO_MODEL",
                         "View is missing its model binding (neither View nor ViewTypeBinding provides one)",
                         view_id=vid))
    if not resolved_vtype:
        out.append(Issue("error", "VIEW_NO_TYPE",
                         "View is missing viewType (neither View nor ViewTypeBinding provides one)",
                         view_id=vid))
    elements = view.get("elements", [])
    # Unknown-kind gate (B2): runs unconditionally, independent of view type
    out += check_unknown_kind(resolved_vtype or "", elements, vid)
    if resolved_vtype:
        standard = resolved_vtype in STANDARD_VIEW_TYPES
        out += check_element_scope(resolved_vtype, elements, vid)
        out += check_structure_elements(elements, vid)
        out += check_raw_seam(resolved_vtype, elements, vid, standard)
        out += check_extra_keys(resolved_vtype, elements, vid, rng_dir)
    # Slice-layer checks (§4.1/§6.6): patch structure, position/payload exclusivity, mode
    # exclusivity, and element-level checks within patches
    out += check_patches(view, resolved_vtype or "", vid, rng_dir)
    # Checks requiring an Odoo environment are merely flagged
    out.append(Issue(
        "info", "NEEDS_ODOO_ENV",
        "Whether a field belongs to the model and whether an xpath target exists require "
        "Odoo-runtime verification (not performed by this module)",
        view_id=vid,
    ))
    return out


def validate_binding(binding: dict, rng_dir: Optional[str] = None) -> list[Issue]:
    out: list[Issue] = []
    model = binding.get("model")
    vtype = binding.get("viewType")
    if not model:
        out.append(Issue("error", "BINDING_NO_MODEL", "ViewTypeBinding is missing model"))
    if not vtype:
        out.append(Issue("error", "BINDING_NO_TYPE", "ViewTypeBinding is missing viewType"))
    views = binding.get("views", [])
    # Per-view (model/viewType inherited from the binding layer)
    for v in views:
        out += validate_view(v, model=model, view_type=vtype, rng_dir=rng_dir)
    # inherit chain structure (independent, cross-view)
    out += check_inherit_chain(views)
    return out


def check_menu_refs(spec: dict, rng_dir: Optional[str] = None) -> list[Issue]:
    """Referential integrity of top-level menus[]/actions[] (**no silent degradation**):

    - menu.action must point to: a composition id in this DSL, an explicit action id, or a literal
      xml_id containing '.';
    - menu.parent must point to: a menu id in this DSL, or a literal xml_id containing '.'.
    Otherwise it is treated as a dangling reference and reported as ERROR, avoiding the
    generation of menus that point to non-existent actions.
    """
    out: list[Issue] = []
    comp_ids = {c.get("id") for c in spec.get("compositions", []) or [] if c.get("id")}
    action_ids = {a.get("id") for a in spec.get("actions", []) or [] if a.get("id")}
    menu_ids = {m.get("id") for m in spec.get("menus", []) or [] if m.get("id")}

    for m in spec.get("menus", []) or []:
        mid = m.get("id")
        ref = m.get("action")
        # A container menu (no action, used only as a grouping parent) is valid Odoo semantics,
        # not an error
        if ref and "." not in ref and ref not in comp_ids and ref not in action_ids:
            out.append(Issue(
                "error", "MENU_ACTION_DANGLING",
                f"Menu {mid!r} has action {ref!r} that points to no composition id / explicit "
                f"action id (and is not a literal xml_id), which would generate a dangling menu",
                view_id=mid,
            ))
        parent = m.get("parent")
        if parent and "." not in parent and parent not in menu_ids:
            out.append(Issue(
                "error", "MENU_PARENT_DANGLING",
                f"Menu {mid!r} has parent {parent!r} that points to no menu id "
                f"(and is not a literal xml_id)",
                view_id=mid,
            ))
    return out


def _spec_element_lists(spec: dict):
    """Yield all element lists in the spec (main-view elements + slice patches[].elements)."""
    for b in spec.get("bindings", []) or []:
        for v in b.get("views", []) or []:
            if isinstance(v.get("elements"), list):
                yield v["elements"]
            for p in v.get("patches", []) or []:
                if isinstance(p.get("elements"), list):
                    yield p["elements"]


def check_registry_refs(spec: dict, rng_dir: Optional[str] = None) -> list[Issue]:
    """§6.7 custom-registry referential integrity (**declare before use, no silent degradation**).

    Covers three kinds of custom definitions: viewTypes[] (custom view types), viewElements[]
    (custom view elements), and actions[].type=client (custom client actions). Structural
    required/type constraints belong to the JSON Schema; this function only handles cross-object
    references and contracts: id uniqueness/reserved words, type references from
    binding/Composition, customElement.ref and required props, client action tags, and unused
    declarations.
    """
    out: list[Issue] = []
    vts = spec.get("viewTypes", []) or []
    ves = spec.get("viewElements", []) or []

    # ── 1) The registry itself: unique ids, must not squat on built-in vocabulary ──
    vt_ids: set[str] = set()
    ve_by_id: dict[str, dict] = {}
    for i, t in enumerate(vts):
        tid = t.get("id")
        if not tid:
            out.append(Issue("error", "CUSTOM_TYPE_NO_ID",
                             f"viewTypes[{i}] is missing id (the type key)"))
        elif tid in vt_ids:
            out.append(Issue("error", "CUSTOM_TYPE_DUPLICATE",
                             f"viewTypes[{i}].id={tid!r} is duplicated"))
        elif tid in STANDARD_VIEW_TYPES or tid == LEGACY_CUSTOM_TYPE:
            out.append(Issue("error", "CUSTOM_TYPE_RESERVED",
                             f"viewTypes[{i}].id={tid!r} is a reserved type name "
                             f"(standard view / compatibility literal custom)"))
        else:
            vt_ids.add(tid)
    for i, e in enumerate(ves):
        eid = e.get("id")
        if not eid:
            out.append(Issue("error", "CUSTOM_ELEMENT_NO_ID",
                             f"viewElements[{i}] is missing id (the reference name)"))
        elif eid in ve_by_id:
            out.append(Issue("error", "CUSTOM_ELEMENT_DUPLICATE",
                             f"viewElements[{i}].id={eid!r} is duplicated"))
        elif eid in KNOWN_KINDS:
            out.append(Issue("error", "CUSTOM_ELEMENT_RESERVED",
                             f"viewElements[{i}].id={eid!r} has the same name as a built-in "
                             f"Element kind"))
        else:
            ve_by_id[eid] = e
        # Validity of the prop contract entries themselves
        seen_props: set[str] = set()
        for j, p in enumerate(e.get("props", []) or []):
            pname = p.get("name") if isinstance(p, dict) else None
            if not pname:
                out.append(Issue("error", "CUSTOM_ELEMENT_PROP_NO_NAME",
                                 f"viewElements[{i}].props[{j}] is missing name"))
            elif pname in seen_props:
                out.append(Issue("error", "CUSTOM_ELEMENT_PROP_DUPLICATE",
                                 f"viewElements[{i}].props[{j}].name={pname!r} is duplicated"))
            else:
                seen_props.add(pname)

    vt_tags = {t.get("tag") for t in vts if t.get("tag")}
    used_types: set[str] = set()
    used_elements: set[str] = set()

    def check_type_ref(vt, where: str) -> None:
        if not vt or vt in STANDARD_VIEW_TYPES or vt == LEGACY_CUSTOM_TYPE:
            return
        if vt not in vt_ids:
            out.append(Issue("error", "CUSTOM_TYPE_UNREGISTERED",
                             f"{where} has viewType={vt!r}, which is not a standard type and is "
                             f"not registered in viewTypes[] (avoids treating a typo as a standard "
                             f"view and generating an invalid arch)"))
        else:
            used_types.add(vt)

    # ── 2) Type references: binding / view override / Composition ──
    for bi, b in enumerate(spec.get("bindings", []) or []):
        check_type_ref(b.get("viewType"), f"bindings[{bi}]")
        btype = b.get("viewType")
        is_custom_binding = (btype in vt_ids or btype == LEGACY_CUSTOM_TYPE
                             or bool(b.get("custom")))
        for vi, v in enumerate(b.get("views", []) or []):
            check_type_ref(v.get("viewType"), f"bindings[{bi}].views[{vi}]")
            if is_custom_binding and (v.get("mode") == "extension" or v.get("inherit")):
                out.append(Issue(
                    "error", "CUSTOM_TYPE_INHERIT_UNSUPPORTED",
                    f"bindings[{bi}].views[{vi}] is a slice of a custom view type; backend B "
                    f"does not pre-merge views (merging belongs to the Odoo runtime), and the "
                    f"inherit semantics of custom types are undefined; use a single primary view "
                    f"instead",
                ))
    for ci, c in enumerate(spec.get("compositions", []) or []):
        for vi, vr in enumerate(c.get("views", []) or []):
            check_type_ref(vr.get("viewType"), f"compositions[{ci}].views[{vi}]")

    # ── 3) customElement references and props contracts (including elements injected by slice patches) ──
    for els in _spec_element_lists(spec):
        for el in _walk_elements(els):
            if el.get("kind") != "customElement":
                continue
            ref = el.get("ref")
            if not ref or ref not in ve_by_id:
                out.append(Issue("error", "CUSTOM_ELEMENT_UNREGISTERED",
                                 f"customElement ref={ref!r} does not match any viewElements[] "
                                 f"registration"))
                continue
            used_elements.add(ref)
            prop_defs = {p["name"]: p for p in (ve_by_id[ref].get("props") or [])
                        if isinstance(p, dict) and p.get("name")}
            given = el.get("props") or {}
            for pname, pdef in prop_defs.items():
                if (pdef.get("required") and pname not in given
                        and "default" not in pdef):
                    out.append(Issue("error", "CUSTOM_ELEMENT_PROP_MISSING",
                                     f"customElement ref={ref!r} is missing required prop {pname!r}"))
            if prop_defs:
                for pname in given:
                    if pname not in prop_defs:
                        out.append(Issue("error", "CUSTOM_ELEMENT_PROP_UNKNOWN",
                                         f"customElement ref={ref!r} was passed an undeclared "
                                         f"prop {pname!r}"))

    # ── 4) Custom client actions ──
    for i, a in enumerate(spec.get("actions", []) or []):
        if a.get("type") != "client":
            continue
        tag = a.get("tag")
        if not tag:
            out.append(Issue("error", "CUSTOM_ACTION_TAG_MISSING",
                             f"actions[{i}] type=client is missing tag"))
        elif tag not in vt_tags and "." not in tag:
            out.append(Issue("warning", "CUSTOM_ACTION_TAG_UNQUALIFIED",
                             f"actions[{i}].tag={tag!r} does not reference a viewTypes[].tag and "
                             f"is not a qualified name; use the 'module.tag' form to avoid "
                             f"conflicts with other modules"))

    # ── 5) Unused declarations only warn, never block ──
    for tid in sorted(vt_ids - used_types):
        out.append(Issue("warning", "CUSTOM_TYPE_UNUSED",
                         f"viewTypes[].id={tid!r} is not referenced by any binding / Composition"))
    for eid in sorted(set(ve_by_id) - used_elements):
        out.append(Issue("warning", "CUSTOM_ELEMENT_UNUSED",
                         f"viewElements[].id={eid!r} is not referenced by any customElement"))
    return out


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="DSL IR-level static validator")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--binding-file", help="ViewTypeBinding JSON file")
    src.add_argument("--view-file", help="single View JSON file")
    src.add_argument("--json-stdin", action="store_true", help="read JSON from stdin")
    parser.add_argument("--rng-dir", default=None)
    args = parser.parse_args(argv)

    if args.binding_file:
        data = json.load(open(args.binding_file, "r", encoding="utf-8"))
        issues = validate_binding(data, rng_dir=args.rng_dir)
    elif args.view_file:
        data = json.load(open(args.view_file, "r", encoding="utf-8"))
        issues = validate_view(data, rng_dir=args.rng_dir)
    else:
        data = json.load(sys.stdin)
        # Heuristic: a document containing a views list is treated as a binding
        issues = validate_binding(data, rng_dir=args.rng_dir) if "views" in data else validate_view(data, rng_dir=args.rng_dir)

    for i in issues:
        loc = f"[{i.view_id}]" if i.view_id else ""
        print(f"  - {i.severity.upper()}{loc} [{i.code}] {i.message}")
    has_err = any(i.severity == "error" for i in issues)
    return 1 if has_err else 0


if __name__ == "__main__":
    sys.exit(main())
