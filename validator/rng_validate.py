#!/usr/bin/env python3
"""
Odoo view arch → RELAX NG validation wrapper
===========================================

Wraps Odoo's native ``odoo/addons/base/rng/*.rng`` directly as a programmable validator,
performing authoritative structural validation on **view arch fragments** (rather than the
``<record>`` data files governed by ``import_xml.rng``).

Difference from the existing `xmllint --relaxng import_xml.rng` in SKILL.md:
  - ``import_xml.rng`` validates the structure of ``<odoo><record>...`` data files;
  - this module validates the **arch content itself** such as ``<form>``/``<tree>``/``<search>``,
    with finer granularity — exactly the "RNG final review" defined in specification
    `docs/dsl_qweb_owl_specification.md` §6.5.

Dependency: lxml (ships with the Odoo environment). No Odoo runtime or database required.

Usage:
  python3 rng_validate.py --view-type form --arch-file arch.xml
  python3 rng_validate.py --view-type list --arch-string '<tree><field name="x"/></tree>'
  python3 rng_validate.py --arch-file arch.xml --json
  ODOO_RNG_DIR=/path/to/base/rng python3 rng_validate.py --view-type form --arch-string ...

Exit codes: 0 = no ERROR (including skip); 1 = ERROR present.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, asdict, field
from typing import Optional

from lxml import etree

# ── Default RNG directory: the user-specified Odoo 15 checkout; overridable via environment variable ──
DEFAULT_RNG_DIR = os.environ.get(
    "ODOO_RNG_DIR",
    "/Users/jeffery/_project/topdon/USA/odoo-15.0.post20250115/odoo/addons/base/rng",
)

# View type → RNG filename (aligned with Odoo 15 base/rng)
VIEW_TYPE_TO_RNG = {
    "form": "form_view.rng",
    "list": "tree_view.rng",
    "tree": "tree_view.rng",
    "search": "search_view.rng",
    "graph": "graph_view.rng",
    "pivot": "pivot_view.rng",
    "calendar": "calendar_view.rng",
    "activity": "activity_view.rng",
    "dashboard": "dashboard_view.rng",
}

# arch root tag → view type (used for inference when view-type is not explicitly given)
ROOT_TAG_TO_VIEW_TYPE = {
    "form": "form",
    "tree": "list",
    "search": "search",
    "graph": "graph",
    "pivot": "pivot",
    "calendar": "calendar",
    "activity": "activity",
    "dashboard": "dashboard",
}

# libxml2 RELAX NG validation error codes (common values of the xmlRelaxNGValidityError enum)
# Used only as a numeric lookup fallback; normalization primarily relies on message keywords (see _normalize_code).
RELAXNG_ERR_CODES = {
    1001: "ELEMNAME", 1002: "ELEMNAMEREDEF", 1003: "ELEMNCNAME",
    1006: "EXTRACONTENT", 1007: "MISSING_ATTR", 1008: "INVALID_ATTR",
    1010: "MISSING_ELEM", 1012: "INVALID_CONTENT",
}


def _normalize_code(message: str, type_code: int) -> str:
    """Normalize libxml2 RNG validation messages into readable error codes, aligned with SKILL.md terminology.

    Message keywords take priority (stable); numeric codes are only a fallback.
    """
    msg = message.lower()
    if "extra content" in msg or "did not expect element" in msg:
        return "EXTRACONTENT"          # ≡ SKILL.md RELAXNG_ERR_EXTRACONTENT
    if "invalid attribute" in msg or ("not allowed" in msg and "attribute" in msg):
        return "INVALID_ATTR"           # ≡ SKILL.md RELAXNG_ERR_INVALIDATTR
    if "attribute" in msg and ("expect" in msg or "required" in msg or "missing" in msg):
        return "MISSING_ATTR"
    if "element" in msg and ("expect" in msg or "missing" in msg):
        return "MISSING_ELEM"
    if "expect" in msg:
        return "UNEXPECTED_CONTENT"
    return RELAXNG_ERR_CODES.get(int(type_code), f"RNG_TYPE_{type_code}")


@dataclass
class Issue:
    severity: str            # "error" | "warning" | "skip" | "info"
    code: str                # machine-readable code
    message: str
    line: Optional[int] = None
    view_type: Optional[str] = None
    rng_file: Optional[str] = None


@dataclass
class ValidationResult:
    view_type: Optional[str]
    rng_file: Optional[str]
    well_formed: bool = True
    issues: list[Issue] = field(default_factory=list)

    @property
    def has_error(self) -> bool:
        return any(i.severity == "error" for i in self.issues)

    def as_dict(self) -> dict:
        return asdict(self)


_SCHEMA_CACHE: dict[str, "etree.RelaxNG | None"] = {}


def _load_schema(view_type: str, rng_dir: str) -> tuple[Optional["etree.RelaxNG"], Optional[str]]:
    """Load and cache the RNG schema for the given view type. Returns (schema, error_msg)."""
    cache_key = f"{rng_dir}::{view_type}"
    if cache_key in _SCHEMA_CACHE:
        schema = _SCHEMA_CACHE[cache_key]
        return schema, None

    rng_name = VIEW_TYPE_TO_RNG.get(view_type)
    if rng_name is None:
        _SCHEMA_CACHE[cache_key] = None
        return None, f"Unknown view type: {view_type!r} (valid: {sorted(VIEW_TYPE_TO_RNG)})"

    rng_path = os.path.join(rng_dir, rng_name)
    if not os.path.isfile(rng_path):
        _SCHEMA_CACHE[cache_key] = None
        return None, f"RNG file missing: {rng_path} (this checkout does not provide {rng_name})"

    try:
        rng_tree = etree.parse(rng_path)  # lxml automatically resolves rng:include href="common.rng"
        schema = etree.RelaxNG(rng_tree)
        _SCHEMA_CACHE[cache_key] = schema
        return schema, None
    except etree.RelaxNGParseError as exc:  # RNG itself is invalid (should not happen with official Odoo files)
        _SCHEMA_CACHE[cache_key] = None
        return None, f"RNG parse failed for {rng_path}: {exc}"


def validate_arch(
    arch: str | bytes,
    view_type: Optional[str] = None,
    rng_dir: Optional[str] = None,
) -> ValidationResult:
    """Perform RNG validation on a single view arch. arch is an XML string/bytes.

    - Auto-infer view_type (from the root tag when not provided).
    - Degrade to skip when RNG is unavailable (no false verdict), never crash.
    """
    rng_dir = rng_dir or DEFAULT_RNG_DIR
    result = ValidationResult(view_type=view_type, rng_file=None)

    # 1) XML well-formedness (preliminary quick check)
    try:
        if isinstance(arch, str):
            arch_bytes = arch.encode("utf-8")
        else:
            arch_bytes = arch
        doc = etree.fromstring(arch_bytes)
    except etree.XMLSyntaxError as exc:
        result.well_formed = False
        result.issues.append(Issue(
            severity="error", code="XML_NOT_WELL_FORMED",
            message=f"arch is not well-formed XML: {exc}", view_type=view_type,
        ))
        return result

    root_tag = doc.tag
    if view_type is None:
        view_type = ROOT_TAG_TO_VIEW_TYPE.get(root_tag)
        result.view_type = view_type
    if view_type is None:
        result.issues.append(Issue(
            severity="error", code="UNKNOWN_VIEW_TYPE",
            message=f"Cannot infer the view type from root tag {root_tag!r}; "
                    f"please pass --view-type explicitly",
            view_type=None,
        ))
        return result

    rng_name = VIEW_TYPE_TO_RNG.get(view_type)
    result.rng_file = rng_name

    # 2) Root-tag / view-type consistency hint
    expected_root = {"list": "tree", "tree": "tree"}.get(view_type, view_type)
    if root_tag != expected_root:
        result.issues.append(Issue(
            severity="warning", code="ROOT_TAG_MISMATCH",
            message=f"View type {view_type!r} expects root tag <{expected_root}>, got <{root_tag}>",
            view_type=view_type, rng_file=rng_name,
        ))

    # 3) Load RNG (with graceful degradation)
    schema, err = _load_schema(view_type, rng_dir)
    if schema is None:
        result.issues.append(Issue(
            severity="skip", code="RNG_UNAVAILABLE",
            message=f"RNG final review skipped: {err} (falling back to IR-level checks)",
            view_type=view_type, rng_file=rng_name,
        ))
        return result

    # 4) Run RELAX NG validation
    try:
        ok = schema.validate(doc)
    except Exception as exc:  # Extreme case: internal validator exception; do not swallow, convert to error
        result.issues.append(Issue(
            severity="error", code="RNG_VALIDATE_CRASH",
            message=f"RelaxNG validation exception: {exc}", view_type=view_type, rng_file=rng_name,
        ))
        return result

    if ok:
        result.issues.append(Issue(
            severity="info", code="RNG_PASS",
            message=f"{view_type} arch passed {rng_name} validation",
            view_type=view_type, rng_file=rng_name,
        ))
    else:
        for entry in schema.error_log:
            code_name = _normalize_code(entry.message, entry.type)
            # libxml2 validation error levels: 2=ERROR, 3=FATAL; warning=1
            sev = "error" if entry.level >= 2 else "warning"
            result.issues.append(Issue(
                severity=sev,
                code=f"RELAXNG_{code_name}",
                message=entry.message.strip(),
                line=int(entry.line) if entry.line else None,
                view_type=view_type, rng_file=rng_name,
            ))
    return result


def allowed_field_attributes(rng_dir: Optional[str] = None) -> set[str]:
    """Extract the set of legal attribute names from ``define[@name='field']`` in common.rng.

    Used in DSL IR validation to decide whether a ``field.extra`` key "belongs to Odoo"
    (specification §3.2/§6.5).
    """
    rng_dir = rng_dir or DEFAULT_RNG_DIR
    common_path = os.path.join(rng_dir, "common.rng")
    if not os.path.isfile(common_path):
        return set()
    tree = etree.parse(common_path)
    ns = {"rng": "http://relaxng.org/ns/structure/1.0"}
    field_def = tree.find(".//rng:define[@name='field']", ns)
    if field_def is None:
        return set()
    attrs = set()
    for el in field_def.iter(f"{{{ns['rng']}}}attribute"):
        name = el.get("name")
        if name:
            attrs.add(name)
    # Handle attributes nested inside choice/group within the define
    for el in field_def.iter():
        if el.tag == f"{{{ns['rng']}}}attribute" and el.get("name"):
            attrs.add(el.get("name"))
    return attrs


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Odoo view arch RELAX NG validator")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--arch-file", help="arch XML file path")
    src.add_argument("--arch-string", help="arch XML string")
    parser.add_argument("--view-type", help="view type: form/list/search/graph/pivot/calendar/activity/dashboard")
    parser.add_argument("--rng-dir", default=None, help=f"RNG directory (default {DEFAULT_RNG_DIR})")
    parser.add_argument("--json", action="store_true", help="output JSON")
    args = parser.parse_args(argv)

    if args.arch_file:
        with open(args.arch_file, "rb") as fh:
            arch = fh.read()
    else:
        arch = args.arch_string.encode("utf-8")

    result = validate_arch(arch, view_type=args.view_type, rng_dir=args.rng_dir)

    if args.json:
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
    else:
        vt = result.view_type or "?"
        print(f"[view_type={vt}] rng={result.rng_file or '-'} well_formed={result.well_formed}")
        for i in result.issues:
            loc = f":{i.line}" if i.line else ""
            print(f"  - {i.severity.upper()}{loc} [{i.code}] {i.message}")

    return 1 if result.has_error else 0


if __name__ == "__main__":
    sys.exit(main())
