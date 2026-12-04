"""Backend B: custom View → OWL component triple (.js/.xml/.scss) + registration.

Custom views are not natively recognized by Odoo and must be developed as OWL components (specification §5).
Generator hard constraints:
  - Do not emit `get xxx()` (violates the getters ban) → use useState + methods instead;
  - Do not `patch` the framework;
  - services must be declared explicitly (bound to ComponentContract.services);
  - a11y A1–A9: inject role/aria-label at the template root, and inject an Esc-to-close skeleton in setup.
"""
from __future__ import annotations
import re
from typing import Any, Dict, List, Tuple

from lxml import etree

from .model import collect_fragments, normalize_binding, resolve_custom_type
from .qweb_ir import element_to_node


def _pascal(name: str) -> str:
    parts = [p for p in name.replace("-", "_").split("_") if p]
    return "".join(p[:1].upper() + p[1:] for p in parts) or "CustomView"


def _slug(s: str) -> str:
    return re.sub(r"[^0-9A-Za-z_]", "_", s).strip("_") or "custom"


def _template_inner_xml(elements: List[Dict], fragments: Dict) -> str:
    root = etree.Element("t")
    for el in elements:
        root.append(element_to_node(el, "custom", fragments))
    return etree.tostring(root, encoding="unicode")


def generate_custom_view(view: Dict, binding: Dict, module: str = "dsl_gen",
                          typedef: Dict | None = None,
                          view_elements: Dict[str, Dict] | None = None) -> Dict:
    """A single custom View → a set of files + an action record.

    typedef: a `viewTypes[]` registry entry (§2.1). The registry is authoritative: type key, component class name, template name,
    client action tag, and the services/props contract all come from it; view-level fields with the same names only fill in undeclared items.
    When not supplied, synthesize it from the view's own fields (for compatibility with the legacy `custom: true` spelling).
    """
    binding = normalize_binding(binding)
    model = view.get("model") or binding.get("model")
    name = view.get("name") or view.get("id") or "custom"
    vid = view.get("id") or _slug(name)
    typedef = typedef or {}
    # Type key: the registry entry id (→ ir.ui.view.type / view_mode / view_registry);
    # the legacy compatibility spelling falls back to view.id.
    type_key = typedef.get("id") or vid
    cls = typedef.get("className") or view.get("className") or _pascal(type_key)
    tmpl = typedef.get("template") or f"{module}.{vid}"
    tag = typedef.get("tag") or f"{module}.{type_key}"
    alias = f"{module}.{vid}"
    services: List[str] = typedef.get("services") or view.get("services") or []
    props: List[str] = typedef.get("props") or view.get("props") or []
    fragments = collect_fragments(binding)
    view_elements = view_elements or {}

    # —— JS component (no getters, no patch, explicit services) ——
    svc_lines = "\n".join(f"        this.{s} = useService({s!r});" for s in services)
    prop_lines = "\n".join(f"        // prop: {p}" for p in props)
    js = f'''/** @odoo-module alias={alias} */
import {{ Component }} from "@odoo/owl";
import {{ useState }} from "@odoo/owl";
import {{ useService }} from "@web/core/utils/hooks";
import {{ registry }} from "@web/core/registry";
import {{ View }} from "@web/views/view";

// Custom view component: props come from the action context / env services (not a recordset binding)
export class {cls} extends Component {{
    setup() {{
        this.state = useState({{}});
{svc_lines}
{prop_lines}
        // A1–A9 accessibility: Esc-to-close skeleton
        this.env.bus.on("keydown", this, (ev) => {{
            if (ev.key === "Escape") this._onClose();
        }});
    }}
    _onClose() {{
        // The concrete business logic decides whether to close; this hook is kept here
    }}
}}
{cls}.template = {tmpl!r};

// Register as a client action (opened from a menu/button, compatible with non-view_mode entry points)
registry.category("actions").add({tag!r}, {cls});

// Register as a view type (G2): can appear as the view_mode of an ir.actions.act_window,
// and requires a matching ir.ui.view(type={type_key!r}) (see the ir.ui.view records produced by this generator).
// If the Model / Controller need to fetch data, add them in a subclass (static Model / static Controller).
class {cls}View extends View {{
    static type = {type_key!r};
    static Renderer = {cls};
}}
registry.category("views").add({type_key!r}, {cls}View);
'''
    # —— XML QWeb template (t-name root, reuses QWeb IR) ——
    tname = etree.Element("t", {"t-name": tmpl, "t-att-role": "'region'",
                                "t-att-aria-label": f"{name!r}"})
    for el in view.get("elements", []):
        tname.append(element_to_node(el, "custom", fragments, view_elements))
    templates = etree.Element("templates")
    templates.append(tname)
    etree.indent(templates, space="    ")
    xml = '<?xml version="1.0" encoding="utf-8"?>\n' + etree.tostring(templates, encoding="unicode")

    # —— SCSS ——
    scss = f""".{_slug(name)} {{\n    /* Base styles generated by the DSL; append custom styles here */\n}}\n"""

    files = [
        (f"static/src/js/{vid}.js", js),
        (f"static/src/xml/{vid}.xml", xml),
        (f"static/src/scss/{vid}.scss", scss),
    ]

    # —— Registration record: ir.actions.client (binds res_model + routes via tag) ——
    action_fields: Dict[str, Any] = {
        "name": view.get("name") or name,
        "tag": tag,
    }
    if model:
        action_fields["res_model"] = model
    ctx = typedef.get("context") or view.get("context")
    if ctx:
        action_fields["context"] = ctx
    action_record = {
        "xml_id": f"{module}.action_{vid}",
        "model": "ir.actions.client",
        "fields": action_fields,
    }
    # —— ir.ui.view (custom view type, G1/G2) ——
    # type=type_key (the viewTypes[] registry entry id / view.id in the legacy compatibility spelling),
    # consistent with the JS view_registry key; the arch root tag is that key, and actual rendering is taken over by the OWL component.
    # Together with an act_window's view_mode/view_ids, it can appear as a view.
    # Note: a real Odoo module must add this type via selection_add to ir.ui.view.type in __manifest__ / the model.
    view_record = {
        "xml_id": f"{module}.view_{vid}",
        "model": "ir.ui.view",
        "fields": {
            "name": view.get("name") or name,
            "model": model,
            "type": type_key,
            "mode": "primary",
        },
        "arch": f"<{type_key}/>",
        "inherit": None,
    }
    return {"files": files, "action": action_record, "view": view_record,
            "tag": tag, "template": tmpl, "class": cls, "type": type_key,
            "view_id": vid}


def binding_custom_records(binding: Dict, module: str = "dsl_gen",
                           registry: Dict[str, Dict[str, Dict]] | None = None,
                           view_elements: Dict[str, Dict] | None = None
                           ) -> Tuple[List, List, List]:
    """ViewTypeBinding (custom) → files for all custom Views + action records + ir.ui.view records.

    Custom detection is delegated uniformly to `model.resolve_custom_type`: a registry type-key match takes precedence,
    otherwise it falls back to an implicit registry entry for `custom: true` / `viewType: custom` compatibility.
    """
    binding = normalize_binding(binding)
    all_files: List[Tuple[str, str]] = []
    action_records: List[Dict] = []
    view_records: List[Dict] = []
    for v in binding.get("views", []):
        is_custom, typedef = resolve_custom_type(binding, v, registry)
        if not is_custom:
            continue
        res = generate_custom_view(v, binding, module, typedef=typedef,
                                    view_elements=view_elements)
        all_files.extend(res["files"])
        action_records.append(res["action"])
        view_records.append(res["view"])
    return all_files, action_records, view_records
