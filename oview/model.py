"""DSL source IR: load YAML (primary) / JSON (compatibility), normalize binding-level model/viewType inheritance fallback.

**The primary DSL language is YAML**: authors write specifications in `.yaml`, which offers the best readability and supports comments/multiline values.
JSON is still accepted by the loader (for legacy input or programmatic generation), but examples and documentation always use YAML as the reference.
The source IR conforms to specification §2 and uses a dict shape (with a "kind" discriminator field), making it straightforward to interface directly with the
vendored dsl_validate.py / rng_validate.py (both validate against dicts).
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import yaml  # Optional dependency; when missing, only JSON input is supported
except ImportError:  # pragma: no cover
    yaml = None


# Standard view types (natively known to Odoo, consumed directly by the server)
STANDARD_TYPES = {
    "form", "list", "tree", "search", "graph", "pivot",
    "calendar", "activity", "dashboard", "kanban",
    "gantt", "cohort", "map",
}
# Mapping of standard types to arch root tags (list → tree; Odoo uses tree internally)
ROOT_TAG = {"list": "tree", "tree": "tree"}

# Valid positions for slice patches. Kept in sync with schema/$defs/Patch and
# PATCH_POSITIONS in validator/dsl_validate.py (the validator runs standalone, so each keeps its own copy).
PATCH_POSITIONS = {"inside", "after", "before", "replace", "attributes"}


def is_external_inherit(ref) -> bool:
    """Whether inherit is a literal external xml_id (a cross-module base view, contains '.').

    The root of a slice stack can be either this binding's primary base layer or an
    ir.ui.view from another module; the latter is emitted directly as `<field name="inherit_id" ref="..."/>`.
    """
    return isinstance(ref, str) and "." in ref


def load_spec(path: str | Path) -> Dict[str, Any]:
    """Load a DSL specification file (.yaml / .yml primary; .json for compatibility).

    YAML is recommended for authoring (the primary DSL language); JSON is only for compatibility/programmatic generation.
    """
    text = Path(path).read_text(encoding="utf-8")
    suffix = str(path).lower()
    if suffix.endswith((".yaml", ".yml")):
        if yaml is None:
            raise RuntimeError("PyYAML is required to parse .yaml; run `pip install pyyaml` or use .json instead")
        return yaml.safe_load(text)
    return json.loads(text)


def normalize_binding(binding: Dict[str, Any]) -> Dict[str, Any]:
    """Inherit the binding-level model/viewType into each View; an error is raised only when both levels are missing (the validator handles this)."""
    bmodel = binding.get("model")
    btype = binding.get("viewType")
    for v in binding.get("views", []):
        if v.get("model") is None:
            v["model"] = bmodel
        if v.get("viewType") is None:
            v["viewType"] = btype
    return binding


def view_root_tag(view_type: str) -> str:
    return ROOT_TAG.get(view_type, view_type)


def is_standard(view_type: str) -> bool:
    return view_type in STANDARD_TYPES


def collect_fragments(binding: Dict[str, Any]) -> Dict[str, List[Dict]]:
    """ViewTypeBinding.fragments[]: named reusable fragments (the t-call equivalent).

    A fragment body comes from `children` (the authoritative name in specification §2) or `elements` (legacy compatibility spelling);
    either is accepted; if both are missing it is treated as an empty fragment (a call expands to nothing, with no silent error swallowing — a missing fragment name is reported as an ERROR by the validator).
    """
    out: Dict[str, List[Dict]] = {}
    for frag in binding.get("fragments", []) or []:
        out[frag["name"]] = frag.get("children") or frag.get("elements") or []
    return out


def collect_registry(spec: Dict[str, Any]) -> Dict[str, Dict[str, Dict]]:
    """The three top-level custom registries (§2.1) → indexed by id.

    `viewTypes[]` / `viewElements[]` are "declare before reference" contract tables; once indexed they are consumed by the generator,
    QWeb IR, and reverse conversion. Empty registries return an empty dict; legacy spellings still follow the compatibility path.
    """
    view_types: Dict[str, Dict] = {}
    for t in spec.get("viewTypes", []) or []:
        if isinstance(t, dict) and t.get("id"):
            view_types[t["id"]] = t
    view_elements: Dict[str, Dict] = {}
    for e in spec.get("viewElements", []) or []:
        if isinstance(e, dict) and e.get("id"):
            view_elements[e["id"]] = e
    return {"viewTypes": view_types, "viewElements": view_elements}


def resolve_custom_type(binding: Dict[str, Any], view: Dict[str, Any],
                        registry: Optional[Dict[str, Dict[str, Dict]]] = None
                        ) -> tuple[bool, Optional[Dict]]:
    """Determine whether a View goes through backend B, and return its custom type contract.

    A `viewTypes[]` registry entry takes precedence (the registry is authoritative); unregistered legacy spellings
    (`custom: true` / `viewType: custom`) synthesize an implicit registry entry whose type key is view.id,
    keeping existing examples byte-for-byte compatible. Returns (is_custom, typedef | None).
    """
    reg = (registry or {}).get("viewTypes", {})
    vtype = view.get("viewType") or binding.get("viewType")
    if vtype in reg:
        typedef = dict(reg[vtype])
        # View-level fields only fill in metadata not declared by the registry (for compatibility with view-level className etc. in legacy examples)
        for k in ("className", "services", "props", "name", "context"):
            if typedef.get(k) is None and view.get(k) is not None:
                typedef[k] = view[k]
        return True, typedef
    legacy = (binding.get("custom") or view.get("custom")
              or vtype == "custom" or binding.get("viewType") == "custom")
    if legacy:
        vid = view.get("id") or vtype or "custom"
        typedef = {"id": vid}
        for k in ("className", "services", "props", "name", "context"):
            if view.get(k) is not None:
                typedef[k] = view[k]
        return True, typedef
    return False, None
