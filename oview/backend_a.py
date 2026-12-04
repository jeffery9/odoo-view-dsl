"""Backend A: standard View / ViewTypeBinding / Composition → server-side (Odoo data XML).

- View(primary)        → ir.ui.view(model, type, arch)
- View(extension)      → ir.ui.view(inherit_id, mode=extension, arch=<data><xpath/></data>)
- ViewTypeBinding      → multiple ir.ui.view records (base primary + extension(s)),
                         merged by the Odoo runtime along the inherit chain into the final result for that type (specification §4)
- Composition(act_window) → ir.actions.act_window (view_mode + optional view_ids / search_view_id / target)
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from .model import (view_root_tag, normalize_binding, collect_fragments,
                    PATCH_POSITIONS, is_external_inherit)
from .qweb_ir import element_to_node, elements_to_root, node_to_string


def view_xml_id(binding: Dict, view: Dict, module: str) -> str:
    prefix = binding.get("prefix") or f"{binding['model'].replace('.', '_')}_{binding['viewType']}"
    return f"{module}.{prefix}_{view['id']}"


def binding_view_records(binding: Dict, module: str = "dsl_gen",
                          view_elements: Optional[Dict[str, Dict]] = None) -> List[Dict]:
    """ViewTypeBinding → multiple ir.ui.view records (no pre-merging; left to the Odoo runtime).

    Layer-stack semantics (specification §4.1): layer 0 = the primary base layer (full elements); the rest = slice layers
    (extension, inheriting a preceding layer or an external base view containing '.', with content coming only from patches).
    **No silent fallback**: an unresolvable inherit, a primary with patches, or an extension with elements
    all raise ValueError directly, avoiding dangling records or silently discarding the author's content.
    """
    binding = normalize_binding(binding)
    bmodel = binding["model"]
    btype = binding["viewType"]
    vtype_root = view_root_tag(btype)
    fragments = collect_fragments(binding)
    id_by_view = {v["id"]: v for v in binding["views"]}
    records: List[Dict] = []

    for v in binding["views"]:
        xid = view_xml_id(binding, v, module)
        fields: Dict[str, Any] = {
            "name": v.get("name", f"{bmodel} ({btype})"),
            "model": bmodel,
            "type": vtype_root,
        }
        if v.get("priority") is not None:
            fields["priority"] = v["priority"]
        groups = v.get("groups") or binding.get("groups")
        if groups:
            fields["_groups"] = groups  # rendered as groups_id eval

        mode = v.get("mode", "primary")
        if mode == "primary":
            if v.get("patches"):
                raise ValueError(
                    f"View {v['id']!r} is a primary base layer but has patches; "
                    f"patches belong only to extension slices (they would be ignored by the generator)"
                )
            if v.get("inherit"):
                raise ValueError(
                    f"View {v['id']!r} is a primary base layer but has inherit; "
                    f"change it to mode: extension"
                )
            root = elements_to_root(v.get("elements", []), btype, fragments, view_elements)
            records.append({
                "xml_id": xid, "model": "ir.ui.view", "fields": fields,
                "arch": node_to_string(root), "inherit": None,
            })
        else:
            inherit_ref = v.get("inherit")
            if not inherit_ref:
                raise ValueError(
                    f"Slice {v['id']!r} is missing inherit (a view id within this binding or an external xml_id containing '.')"
                )
            if is_external_inherit(inherit_ref):
                # Cross-module base view: the literal xml_id is emitted directly as <field ref="..."/>
                inherit_xid = inherit_ref
            else:
                inherit_view = id_by_view.get(inherit_ref)
                if inherit_view is None:
                    raise ValueError(
                        f"Slice {v['id']!r} has an inherit target {inherit_ref!r} that does not exist: "
                        f"it is neither a view id within this binding nor an external xml_id containing '.'; "
                        f"refusing to generate a dangling extension record without an inherit_id"
                    )
                inherit_xid = view_xml_id(binding, inherit_view, module)
            if v.get("elements"):
                raise ValueError(
                    f"Slice {v['id']!r} has elements: the generator only consumes patches, "
                    f"so this content would be silently dropped; rewrite it as patches[].elements"
                )

            # Extension arch: <data> wraps multiple <xpath> nodes (Odoo ir_ui_view recognizes data/xpath/position).
            # position determines the payload: attributes writes only <attribute>, all others write only injected elements (§4.1).
            data = etree.Element("data")
            for p in v.get("patches", []):
                pos = p.get("position", "inside")
                if pos not in PATCH_POSITIONS:
                    raise ValueError(
                        f"Slice {v['id']!r} has patch position={pos!r}, which is not in "
                        f"{sorted(PATCH_POSITIONS)}"
                    )
                xp = etree.SubElement(data, "xpath", {"expr": p["xpath"], "position": pos})
                if pos == "attributes":
                    for attr in p.get("attrs", []):
                        a = etree.SubElement(xp, "attribute", {"name": attr["name"]})
                        if attr.get("value") is not None:
                            a.text = str(attr["value"])
                else:
                    for el in p.get("elements", []):
                        xp.append(element_to_node(el, btype, fragments, view_elements))
            fields["mode"] = "extension"
            records.append({
                "xml_id": xid, "model": "ir.ui.view", "fields": fields,
                "arch": node_to_string(data), "inherit": inherit_xid,
            })
    return records


def composition_action_records(
    composition: Dict,
    module: str,
    id_map: Dict[Tuple[int, str], str],
    custom_view_xmlid: Optional[Dict[str, str]] = None,
    custom_types: Optional[set] = None,
) -> Tuple[List[Dict], List[Dict]]:
    """Composition → ir.actions.act_window (+ ir.actions.act_window.view).

    Returns (action_records, act_window_view_records).
    id_map: {(binding_index, view_id): xml_id} injected by the pipeline (covers standard and custom views).
    custom_view_xmlid: {vid: xml_id} xml_ids of custom-view ir.ui.view records (for custom viewType references, G1).
    custom_types: the set of type keys registered in viewTypes[]; a match enters view_mode as a named custom type.
    """
    custom_view_xmlid = custom_view_xmlid or {}
    custom_types = custom_types or set()
    kind = composition.get("kind", "act_window")
    base_id = composition.get("id") or f"action_{composition.get('model','x').replace('.','_')}"
    action_xid = f"{module}.{base_id}"
    act_records: List[Dict] = []
    awv_records: List[Dict] = []

    if kind == "act_window":
        fields: Dict[str, Any] = {
            "name": composition.get("name", "DSL Action"),
            "res_model": composition["model"],
        }
        # Building view_mode: standard types are listed directly; custom types (viewType=custom) enter via ir.ui.view (custom type)
        view_mode_parts: List[str] = []
        # Explicit view_ids binding (covers standard viewRefs and custom views, all linked via awv rows)
        xml_ids: List[str] = []
        for i, vt in enumerate(composition.get("views", [])):
            vtype = vt.get("viewType")
            if vtype == "custom" or vtype in custom_types:
                # Custom views enter the composition (G1): link the accompanying ir.ui.view (type=custom key).
                # A named custom type (a viewTypes[] registry entry) uses vtype as the type key;
                # legacy literal custom still derives the type key from ref (old example partner_card).
                ref = vt.get("ref")
                if isinstance(ref, str):
                    xid = custom_view_xmlid.get(ref)
                    legacy_key = ref
                elif isinstance(ref, (list, tuple)):
                    xid = id_map.get(tuple(ref)) or custom_view_xmlid.get(ref[1])
                    legacy_key = ref[1] if len(ref) > 1 else ref[0]
                else:
                    xid, legacy_key = None, None
                if not xid:
                    raise ValueError(
                        f"Composition {base_id!r} has custom viewType={vtype!r} "
                        f"without a resolvable ref (or the ref points to a nonexistent custom view); "
                        f"refusing to silently skip this view"
                    )
                type_key = legacy_key if vtype == "custom" else vtype
                view_mode_parts.append(type_key)  # Custom view type key (e.g. partner_board)
                xml_ids.append(xid)
                awv_records.append({
                    "xml_id": f"{module}.{base_id}_vw{i}",
                    "model": "ir.actions.act_window.view",
                    "fields": {
                        "act_window_id": f"ref:{action_xid}",
                        "view_id": f"ref:{xid}",
                        "sequence": i,
                    },
                })
            else:
                view_mode_parts.append(vtype)
        fields["view_mode"] = ",".join(view_mode_parts)
        if composition.get("target"):
            fields["target"] = composition["target"]
        if composition.get("domain"):
            fields["domain"] = composition["domain"]
        if composition.get("context"):
            fields["context"] = composition["context"]
        if composition.get("limit") is not None:
            fields["limit"] = composition["limit"]
        if composition.get("groups"):
            fields["_groups"] = composition["groups"]

        # search_view_id (G3 completion)
        sv = composition.get("searchViewRef")
        if sv:
            if isinstance(sv, (list, tuple)):
                fields["search_view_id"] = id_map.get(tuple(sv))
            else:
                fields["search_view_id"] = sv

        # Explicit view_ids binding (overrides view_mode order/selection, G3 completion)
        view_refs = composition.get("viewRefs")
        if view_refs:
            for i, ref in enumerate(view_refs):
                if isinstance(ref, (list, tuple)):
                    xid = id_map.get(tuple(ref))
                else:
                    xid = ref
                if not xid:
                    continue
                xml_ids.append(xid)
                awv_records.append({
                    "xml_id": f"{module}.{base_id}_vwref{i}",
                    "model": "ir.actions.act_window.view",
                    "fields": {
                        "act_window_id": f"ref:{action_xid}",
                        "view_id": f"ref:{xid}",
                        "sequence": 100 + i,
                    },
                })
        if xml_ids:
            fields["_view_ids"] = xml_ids  # rendered as view_ids eval

        act_records.append({"xml_id": action_xid, "model": "ir.actions.act_window", "fields": fields})
    elif kind == "dashboard":
        # Simplified: a dashboard is expressed as act_window + view_mode=dashboard (Odoo's native dashboard view type)
        fields = {
            "name": composition.get("name", "DSL Dashboard"),
            "res_model": composition.get("model", "board.board"),
            "view_mode": "dashboard",
        }
        act_records.append({"xml_id": action_xid, "model": "ir.actions.act_window", "fields": fields})
    return act_records, awv_records


def explicit_action_records(actions: List[Dict], module: str = "dsl_gen") -> List[Dict]:
    """Top-level actions[] → non-view openers (**how they are opened**): act_url / act_server / client.

    Composition already covers act_window (the view-type opener); here we add URL and server actions, plus
    explicitly declared custom client actions `ir.actions.client` (whose tag points to an OWL-registered action).
    """
    records: List[Dict] = []
    for a in actions or []:
        aid = a["id"]
        xid = f"{module}.{aid}"
        atype = a.get("type", "url")
        if atype == "url":
            fields = {
                "name": a.get("name", "Open URL"),
                "url": a["url"],
                "target": a.get("target", "new"),
            }
            records.append({"xml_id": xid, "model": "ir.actions.act_url", "fields": fields})
        elif atype == "client":
            # Custom action (§2.1): the tag must already have been checked for reference integrity by the IR validator
            tag = a.get("tag")
            if not tag:
                raise ValueError(f"action {aid!r} has type=client but is missing tag (no silent fallback)")
            fields = {"name": a.get("name", "Client Action"), "tag": tag}
            if a.get("params") is not None:
                fields["params"] = a["params"]
            if a.get("context") is not None:
                fields["context"] = a["context"]
            if a.get("target"):
                fields["target"] = a["target"]
            records.append({"xml_id": xid, "model": "ir.actions.client", "fields": fields})
        elif atype == "server":
            fields = {
                "name": a.get("name", "Server Action"),
                "state": a.get("state", "code"),
            }
            if a.get("model"):
                fields["model_id"] = f"ref:{a['model']}"  # rendered as <field name="model_id" ref="..."/>
            if a.get("code"):
                fields["code"] = a["code"]
            records.append({"xml_id": xid, "model": "ir.actions.server", "fields": fields})
    return records


def menu_records(menus: List[Dict], module: str,
                 resolver) -> List[Dict]:
    """Top-level menus[] → ir.ui.menu (**where they are attached**): mount actions into the navigation tree.

    resolver(ref, kind) -> xml_id | None: resolve a reference within this DSL (composition id / explicit
    action id / menu id) into a full xml_id; literal references containing '.' are returned unchanged; unresolvable ones return None.
    """
    records: List[Dict] = []
    for m in menus or []:
        mid = m["id"]
        xid = f"{module}.{mid}"
        fields: Dict[str, Any] = {"name": m["name"]}
        action_xid = resolver(m.get("action"), kind="action") if m.get("action") else None
        if action_xid:
            fields["action"] = f"ref:{action_xid}"
        if m.get("parent"):
            parent_xid = resolver(m["parent"], kind="menu")
            if parent_xid:
                fields["parent_id"] = f"ref:{parent_xid}"
        if m.get("sequence") is not None:
            fields["sequence"] = m["sequence"]
        if m.get("groups"):
            fields["_groups"] = m["groups"]
        if m.get("icon"):
            fields["web_icon"] = m["icon"]
        records.append({"xml_id": xid, "model": "ir.ui.menu", "fields": fields})
    return records


def render_data_xml(records: List[Dict], root_tag: str = "odoo") -> str:
    """Render a list of records as Odoo data XML (arch is an embedded subtree, not an escaped string)."""
    root = etree.Element(root_tag)
    for rec in records:
        r = etree.SubElement(root, "record", {"id": rec["xml_id"], "model": rec["model"]})
        # The arch field takes priority (embedded subtree)
        if rec.get("arch") is not None:
            arch_field = etree.SubElement(r, "field", {"name": "arch", "type": "xml"})
            arch_node = etree.fromstring(rec["arch"])
            arch_field.append(arch_node)
        for fname, fval in rec["fields"].items():
            if fname == "_groups":
                gids = [f"ref({g.strip()!r})" for g in str(fval).split(",") if g.strip()]
                etree.SubElement(r, "field", {"name": "groups_id", "eval": f"[(6,0,[{','.join(gids)}])]"})
            elif fname == "_view_ids":
                vids = [f"ref({v!r})" for v in fval]
                etree.SubElement(r, "field", {"name": "view_ids", "eval": f"[(6,0,[{','.join(vids)}])]"})
            elif isinstance(fval, str) and fval.startswith("ref:"):
                # ref references on arbitrary fields (menu.action / menu.parent_id / server.model_id etc.)
                etree.SubElement(r, "field", {"name": fname, "ref": fval[4:]})
            elif fname == "search_view_id":
                etree.SubElement(r, "field", {"name": "search_view_id", "ref": str(fval)})
            elif fname == "inherit_id" or (fname == "inherit" ):
                pass  # handled by the inherit key
            else:
                if isinstance(fval, (list, dict)):
                    f = etree.SubElement(r, "field", {"name": fname, "eval": repr(fval)})
                else:
                    f = etree.SubElement(r, "field", {"name": fname})
                    f.text = str(fval)
        # inherit reference (ir.ui.view extension)
        if rec.get("inherit"):
            etree.SubElement(r, "field", {"name": "inherit_id", "ref": rec["inherit"]})
    etree.indent(root, space="    ")
    return etree.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
