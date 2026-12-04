"""Generation pipeline: load the DSL specification → validate (IR quick check + RNG final review) → generate (backend A/B) → write to disk.

Chain: dsl_validate (quick check) → generate arch → rng_validate (final review) → write files.
"""
from __future__ import annotations
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

# Vendored validators (standalone scripts, imported by path)
_VALIDATOR_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "validator")
if _VALIDATOR_DIR not in sys.path:
    sys.path.insert(0, _VALIDATOR_DIR)
import dsl_validate  # type: ignore
import rng_validate  # type: ignore

from . import backend_a, backend_b
from .model import collect_registry, load_spec, normalize_binding, resolve_custom_type

# Single source of truth for the RNG directory: from rng_validate (which already supports the ODOO_RNG_DIR environment variable override;
# no hardcoded checkout paths here anymore, improving portability — G4).
from rng_validate import DEFAULT_RNG_DIR  # noqa: E402


def _emit_issues(log: List[str], label: str, issues: List[Any]) -> int:
    errors = sum(1 for i in issues if getattr(i, "severity", "info") == "error")
    if not issues:
        log.append(f"  [OK] {label}")
    else:
        log.append(f"  [{errors}E] {label}")
        for i in issues:
            log.append(f"       - {getattr(i,'severity','?'):>5} {getattr(i,'code','?')}: {getattr(i,'message','')}")
    return errors


def run(spec_path: str, out_dir: str, module: str = "dsl_gen",
        rng_dir: str = DEFAULT_RNG_DIR) -> int:
    spec = load_spec(spec_path)
    bindings = spec.get("bindings", [])
    compositions = spec.get("compositions", [])
    module = spec.get("module") or module
    # The three custom registries (§2.1): indexed by id for consumption by backend A/B and QWeb IR
    registry = collect_registry(spec)
    view_elements = registry["viewElements"]
    custom_types = set(registry["viewTypes"])
    log: List[str] = []
    total_errors = 0

    # 1) IR quick check (per binding)
    log.append("◆ DSL IR quick check (dsl_validate)")
    for b in bindings:
        b = normalize_binding(b)
        issues = dsl_validate.validate_binding(b, rng_dir=rng_dir)
        total_errors += _emit_issues(log, f"binding {b.get('model')}/{b.get('viewType')}", issues)

    # 1.5) Top-level menus/actions reference integrity (no silent fallback: dangling references must raise an error)
    menu_issues = dsl_validate.check_menu_refs(spec)
    if menu_issues:
        total_errors += _emit_issues(log, "top-level menus/actions references", menu_issues)

    # 1.6) The three custom registries' reference integrity (viewTypes / viewElements / client action)
    registry_issues = dsl_validate.check_registry_refs(spec, rng_dir=rng_dir)
    if registry_issues:
        total_errors += _emit_issues(log, "custom registry references", registry_issues)

    # 2) Generate backend A (standard view records); custom bindings are handled by backend B and skipped here
    log.append("◆ Backend A generation (standard views → ir.ui.view / act_window)")
    view_records: List[Dict] = []
    id_map: Dict[Tuple[int, str], str] = {}
    for bi, b in enumerate(bindings):
        b = normalize_binding(b)
        if any(resolve_custom_type(b, v, registry)[0] for v in b.get("views", [])):
            continue  # Custom views do not produce a standard ir.ui.view; handled by backend B
        try:
            recs = backend_a.binding_view_records(b, module=module,
                                                   view_elements=view_elements)
        except (ValueError, KeyError) as ex:
            # Convert generation-time self-protection failures (dangling inherit / invalid layer combination) into report items instead of a traceback;
            # the other bindings still generate, so a single run gives complete diagnostics.
            total_errors += 1
            log.append(f"  [ERROR] binding {b.get('model')}/{b.get('viewType')} generation failed: {ex}")
            continue
        for r, v in zip(recs, b.get("views", [])):
            view_records.append(r)
            id_map[(bi, v["id"])] = r["xml_id"]

    # 3) Generate backend B (custom views → OWL triple + ir.actions.client + ir.ui.view (custom type))
    log.append("◆ Backend B generation (custom views → OWL components)")
    if custom_types or view_elements:
        log.append(f"  [OK] Custom registries: {len(custom_types)} view type(s) + "
                   f"{len(view_elements)} view element(s)")
    custom_files: List[Tuple[str, str]] = []
    custom_actions: List[Dict] = []
    custom_view_records: List[Dict] = []
    custom_view_xmlid: Dict[str, str] = {}  # vid -> ir.ui.view xml_id (for Composition references, G1)
    for bi, b in enumerate(bindings):
        b = normalize_binding(b)
        custom_views = [v for v in b.get("views", [])
                        if resolve_custom_type(b, v, registry)[0]]
        if not custom_views:
            continue
        files, actions, view_recs = backend_b.binding_custom_records(
            b, module=module, registry=registry, view_elements=view_elements)
        custom_files.extend(files)
        custom_actions.extend(actions)
        custom_view_records.extend(view_recs)
        for v in custom_views:
            vid = v["id"]
            xid = f"{module}.view_{vid}"
            id_map[(bi, vid)] = xid
            custom_view_xmlid[vid] = xid
    if custom_files:
        log.append(f"  [OK] {len(custom_files)} OWL file(s) + {len(custom_actions)} client action(s) "
                    f"+ {len(custom_view_records)} custom ir.ui.view record(s)")

    # 4) Composition → action records
    log.append("◆ Composition generation (act_window / dashboard)")
    action_records: List[Dict] = []
    awv_records: List[Dict] = []
    for c in compositions:
        try:
            acts, awvs = backend_a.composition_action_records(
                c, module=module, id_map=id_map,
                custom_view_xmlid=custom_view_xmlid, custom_types=custom_types)
        except ValueError as ex:
            total_errors += 1
            log.append(f"  [ERROR] Composition {c.get('id')!r} generation failed: {ex}")
            continue
        action_records.extend(acts)
        awv_records.extend(awvs)

    # 4.5) Top-level actions (url/server) + menus (navigation mounting) — "how opened / where attached"
    log.append("◆ Top-level actions / menus generation (act_url/act_server/client + ir.ui.menu)")
    comp_ids = {c.get("id") for c in compositions if c.get("id")}
    action_ids = {a.get("id") for a in (spec.get("actions") or []) if a.get("id")}
    menu_ids = {m.get("id") for m in (spec.get("menus") or []) if m.get("id")}

    def _resolver(ref, *, kind="action"):
        if not isinstance(ref, str):
            return None
        if "." in ref:
            return ref  # literal full xml_id (external or cross-module reference)
        if kind == "menu":
            return f"{module}.{ref}" if ref in menu_ids else None
        # action: composition id or explicit action id
        return f"{module}.{ref}" if (ref in comp_ids or ref in action_ids) else None

    try:
        explicit_action_recs = backend_a.explicit_action_records(
            spec.get("actions", []), module=module)
    except ValueError as ex:
        total_errors += 1
        log.append(f"  [ERROR] top-level actions generation failed: {ex}")
        explicit_action_recs = []
    menu_recs = backend_a.menu_records(spec.get("menus", []), module=module, resolver=_resolver)
    if explicit_action_recs or menu_recs:
        log.append(f"  [OK] {len(explicit_action_recs)} explicit action(s) + {len(menu_recs)} menu(s)")

    # 5) Aggregate and write the data XML
    all_records = (view_records + custom_view_records + action_records + awv_records
                   + custom_actions + explicit_action_recs + menu_recs)
    out_path = Path(out_dir) / module / "views" / "dsl_generated.xml"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    xml = backend_a.render_data_xml(all_records)
    out_path.write_text(xml, encoding="utf-8")
    log.append(f"  [OK] Wrote {out_path} ({len(all_records)} record(s))")

    # 6) Write custom OWL files
    for rel, content in custom_files:
        p = Path(out_dir) / module / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    # 7) RNG final review (standard primary archs only)
    log.append("◆ RNG final review (rng_validate, standard primary only)")
    rng_checked = 0
    skipped_types: set = set()
    for r in view_records:
        if r.get("inherit"):  # extension archs are merged by the Odoo runtime, skip RNG
            continue
        vtype = r["fields"].get("type")
        res = rng_validate.validate_arch(r["arch"], view_type=vtype, rng_dir=rng_dir)
        rng_checked += 1
        is_skip = any(i.severity == "skip" for i in res.issues)
        if is_skip:
            skipped_types.add(vtype)
        if res.issues:
            total_errors += _emit_issues(log, f"{r['xml_id']} ({vtype})", res.issues)
        else:
            status = "SKIP" if is_skip else "OK"
            log.append(f"  [{status}] {r['xml_id']} ({vtype})")
    log.append(f"  (RNG checked {rng_checked} arch(es))")
    # G4: SKIPped view types must be reported explicitly, never silently — these types are not covered by the RNG final review.
    if skipped_types:
        log.append(f"  ⚠ View types SKIPped by the RNG final review due to a missing rng file: "
                    f"{sorted(skipped_types)} — configure the correct ODOO_RNG_DIR to enable the final review")

    print("\n".join(log))
    print(f"\n=== Result: {total_errors} error(s) ===")
    return total_errors


def main(argv: List[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Odoo unified view DSL generator")
    ap.add_argument("spec", help="DSL specification file (.yaml primary; .json for compatibility)")
    ap.add_argument("--out", default="outputs", help="Output directory")
    ap.add_argument("--module", default="dsl_gen", help="Generated module name")
    ap.add_argument("--rng-dir", default=DEFAULT_RNG_DIR, help="Odoo base/rng directory")
    args = ap.parse_args(argv)
    return run(args.spec, args.out, module=args.module, rng_dir=args.rng_dir)


if __name__ == "__main__":
    raise SystemExit(main())
