# Odoo Unified View DSL · Central Repository

> **Language:** English (default) | [中文](docs/zh/README.md) | [Documentation index](docs/README.md)

> **This repository (`odoo-view-dsl/`) is the central repository (Central Repository / single source of truth) of the "Odoo Unified View DSL" project.**
> The design specification, generator, static validator, and reference examples **coexist in the same repository**, no longer scattered across multiple skill directories, fundamentally eliminating drift between the specification and its implementation.

This lowers the "Unified View DSL" (Element → View → ViewTypeBinding → Composition) of the specification **`docs/en/dsl_qweb_owl_specification.md`** (within this repository) into actionable Odoo artifacts.

> **One-sentence mission (dual positioning)**: The DSL is used to **quickly use native view types and native view elements**, and also to **precisely define custom view types and custom view elements**.
> Boundary: the "definition/integration" of custom elements belongs to the DSL, while "implementation (OWL JS logic)" belongs to OWL; the DSL is an acceleration layer for QWeb, not a replacement. See `docs/en/dsl_qweb_owl_specification.md` §0.7.

## Central Repository Positioning

This repository consolidates the relevant assets originally scattered across the Odoo AI Software Factory skill system, serving as the **primary venue and authoritative carrier** for the evolution of the Unified View DSL:

| Pillar | Location | Responsibility |
| :--- | :--- | :--- |
| **Design specification** | `docs/en/dsl_qweb_owl_specification.md` | Four-layer model (Element → View → ViewTypeBinding → Composition) + QWeb/OWL positioning + validation constraints, single source of truth |
| **Generator** | `oview/` | Two compilation backends: standard views → `ir.ui.view`; custom views → OWL trio |
| **Reverse conversion** | `oview/to_dsl.py` | Odoo view arch → DSL (migrating existing views into the `designer → dsl → odoo` workflow) |
| **Static validator** | `validator/` | `dsl_validate` (IR quick screening) + `rng_validate` (RNG final review) |
| **Structural contract** | `schema/dsl_schema.yaml` (default), `schema/dsl_schema.json` (equivalent) | JSON Schema (Draft 2020-12) formalizes the four-layer model; editor validation + offline structural gate |
| **Reference examples** | `examples/` | Standard + composition, custom OWL end-to-end examples |

**Relationship with upstream skills**: `odoo-ux-expert` (owner of QWeb/OWL concepts), `odoo-qweb-diagnostics` (source of the validation engine), and `odoo-kernel-expert` (model/ORM boundary) are the *sources* of the concepts; this repository is responsible for **landing, implementing, and continuously evolving** these concepts, with pointers within the skills all pointing back to this repository.

## Goals

DSL single source of truth → two compilation backends:

- **Backend A (standard views)**: `ir.ui.view` (primary + extension) + `ir.actions.act_window`, outputs Odoo `data` XML.
- **Backend B (custom views)**: OWL component trio `.js` / `.xml` (QWeb) / `.scss` + `ir.actions.client` registration.

> OWL is merely the **construction framework** for custom views, not the DSL; QWeb is the templating sublanguage shared by both backends (specification §0/§1).

## Installation

```bash
pip install pyyaml lxml
```

## Usage

```bash
# Standard views + composition (form/list/search + act_window)
python3 -m oview.pipeline examples/sale_order.yaml --out outputs

# Custom views (OWL components, legacy compatible syntax)
python3 -m oview.pipeline examples/custom_widget.yaml --out outputs

# Three types of custom registries (custom view type / view element / client action)
python3 -m oview.pipeline examples/custom_registry.yaml --out outputs
```

> **DSL primary language = YAML**: examples and documentation are always written in `.yaml` (readable, commentable, multi-line). The loader also accepts `.json` (for compatibility / programmatic generation), but it is **not recommended** as a hand-written format.

Validation is automatically chained after generation: `dsl_validate` (IR quick screening) → generate arch → `rng_validate` (RNG final review).

## Reverse Conversion: Odoo Views → DSL (`oview/to_dsl.py`)

Reverse **existing Odoo views** (the arch XML of an ir.ui.view, or a single arch fragment) into DSL,
to migrate existing views into the `designer → dsl → odoo` workflow (edit visually in the designer first, then generate).

```bash
# Data XML containing ir.ui.view records (single or batch) → DSL YAML
python3 -m oview.to_dsl views.xml --model sale.order --out sale_dsl.yaml

# Pure arch fragment (root is form/tree/search…) → requires --model to specify the model
python3 -m oview.to_dsl form_fragment.xml --model sale.order

# To get JSON instead of YAML
python3 -m oview.to_dsl views.xml --json

# Specify this when an external base view slice (arch root is <data>) cannot infer the view type from content
python3 -m oview.to_dsl views.xml --model sale.order --view-type form

# Restore with a custom registry: tags matching viewElements[].tag → customElement, registry written back into the output
python3 -m oview.to_dsl views.xml --registries examples/custom_registry.yaml --out sale_dsl.yaml
```

### Conversion Strategy (symmetric with the forward generator)

- **Structured mapping**: `field` `group` `div` `notebook`/`page` `button` `separator` `label` `filter` `header` `footer` are cleanly reversed into corresponding DSL Elements; attributes (`string`/`widget`/`invisible`/`readonly`/`required`/`domain`/`context`/`groups`/`col`/`colspan`/`nolabel`/`for`/`options`…) are preserved as-is and converted back according to schema types (`colspan`→integer, `nolabel`→boolean), while long-tail attributes such as `decoration-*` go into `extra`.
- **Single-key `attrs` extraction**: `attrs="{'invisible': [...]}"` is extracted into an `invisible` field; multiple keys / unknown keys cannot be cleanly expressed → the whole segment escapes as `raw` (no information loss).
- **`raw` escape hatch**: tags outside the DSL element vocabulary (such as `<newline>`, `<searchpanel>`) are preserved wholesale as `raw` (with a mandatory `reason`), ensuring the output passes schema validation and can be written back to the original text.
- **Only `sheet` penetrates; all other structural tags are structured**: `sheet` is a pure layout container with no corresponding DSL concept, so its child elements are expanded to avoid raw swallowing the internal structure; `header`/`footer`/`div`/`label` are implemented first-class elements, reversed into `{kind, children?, ...attrs}` with attributes and child nodes preserved losslessly (`label` no longer keeps only `for`/`string`, and `div` is no longer swallowed by penetration).
- **inherit → slice (extension)**: in-file inheritance (`<field name="inherit_id" ref="..."/>`) is reversed into `mode: extension` + `inherit` + `patches` (xpath/position restored); **cross-module inheritance is preserved as a literal external base view reference containing `.`**, still a valid slice, no longer degraded into invalid DSL with "missing inherit".
- **Structured reversal of `<attribute>`**: `<xpath position="attributes"><attribute name="invisible">1</attribute></xpath>` → `patch.attrs[]`; other positions → `patch.elements[]`, corresponding one-to-one with `schema/$defs/Patch`, with no information loss in round-trip.
- **Layer stack normalization**: multiple views with the same `(model, viewType)` are output in "primary first + ascending priority" order, ensuring layer 0 is always the base layer.
- **Multi-view aggregation**: multiple ir.ui.view records with the same `(model, viewType)` are automatically aggregated into one ViewTypeBinding.
- **Custom elements (optional `--registries`)**: when the raw spec / `collect_registry()` output is passed in, arch tags matching `viewElements[].tag` are reversed into `{kind: customElement, ref, props}`, and `viewTypes[]` / `viewElements[]` are written back into the output verbatim; when not provided, it degrades to `raw` as before (registries cannot be inferred from arch).

### Known Limitations

- **`compositions` / `actions` / `menus` are not reverse-generated**: they come from other Odoo records (`ir.actions.act_window` / `ir.ui.menu`), and the output header already notes "please add manually".
- **Custom view OWL template content is not in the data XML**: templates are in the generated `static/src/xml/*.xml`; reverse conversion can only restore the type-binding skeleton (empty `elements`), and template content must be added back manually; `--registries` ensures registries and `customElement` references are not lost.
- **The existence of external base views must be verified at Odoo runtime**: cross-module `inherit` is preserved as a literal xml_id; slice content (xpath/position, attrs, elements) has been fully reversed.
- **Legacy `@string` / `@for` locating**: the original text is preserved (no information loss) but an explicit warning is issued; this repository only allows `@name` as the sole stable locating key (see the next section).
- The reverse output has been verified through a forward `pipeline` round-trip: `button.class`, `field.options`, attrs extraction, etc. can all be written back into arch completely (the forward generator has been synchronously enhanced to support these two items).

## Directory Structure

```
docs/
  README.md                       # Bilingual documentation index (English default)
  en/                             # English documentation set (default)
  zh/                             # Complete Chinese documentation set (second language)
  dsl_qweb_owl_specification.md   # Compatibility stub → docs/en/ + docs/zh/ specifications
designer/         # Canvas designer prototype: intent → DSL
  i18n.js                         # English/Chinese message catalogs (English default)
  models/zh/                      # Chinese variants of the sample model definitions
designer-owl/     # OWL-component designer prototype: intent → DSL
  i18n.js                         # English/Chinese message catalogs (English default)
oview/
  model.py        # Load YAML/JSON → IR; binding-layer model/viewType inheritance fallback
  qweb_ir.py      # Element → QWeb IR nodes → arch XML (including raw degradation, extra, advanced elements)
  backend_a.py    # Standard: View→ir.ui.view(primary/extension); Composition→act_window
  backend_b.py    # Custom: View→OWL trio + registration
  pipeline.py     # Validation→generation→disk-write main pipeline
  to_dsl.py       # Reverse conversion: Odoo view arch → DSL (existing-view migration)
validator/        # vendored: dsl_validate.py + rng_validate.py (from odoo-qweb-diagnostics)
schema/           # dsl_schema.yaml (default) + dsl_schema.json (equivalent): JSON Schema structural contract + validate.py (self-check script)
examples/         # sale_order.yaml (standard+composition), custom_widget.yaml (OWL), partner_combo.yaml (composition with custom view),
                  # sale_order_layers.yaml (three-layer inheritance chain + cross-module external base view slice),
                  # custom_registry.yaml (end-to-end example of three types of custom registries)
outputs/          # Generated artifacts (packaged by module, ignored by .gitignore)
tests/            # regression.py (B1/B2/G3), test_to_dsl.py (reverse conversion), test_layers.py (layer stack/slice end-to-end),
                  # test_custom_registry.py (three types of custom registries end-to-end)
```

## DSL Specification Format (top level, YAML primary)

```yaml
module: dsl_demo
bindings:                       # A set of views under each (model, viewType), linked by inherit
  - model: x
    viewType: form
    views:
      - id: base
        mode: primary
        elements: [ ... ]
      - id: ext
        mode: extension
        inherit: base
        patches:
          - xpath: "//sheet"
            position: inside
            elements: [ ... ]
  - model: x
    viewType: custom
    custom: true
    views:
      - id: card
        className: Card
        services: [rpc]
        elements:
          - kind: field
            name: display_name
          # ...
compositions:                   # Multiple view types combined into the final screen
  - kind: act_window
    model: x
    views:
      - viewType: list
      - viewType: form
    target: current
    searchViewRef: [2, "search_base"]
```

Element kinds: `field` `group` `div` `notebook` `page` `button` `separator` `label`
`header` `footer` `subview` `component` `customElement` (references a registry) `filter` (search) `if` `foreach` `set` `slot` `dynamicAttr`
`call` (named fragment) `raw` (escape hatch, requires a reason).

> For complete runnable examples, see `examples/sale_order.yaml` (standard + composition), `examples/custom_widget.yaml` (custom OWL),
> `examples/partner_combo.yaml` (composition with custom view + menus/actions), `examples/custom_registry.yaml` (three types of custom registries).

## Three Types of Custom Registries (view type / view element / action)

Previously, custom capabilities were hardcoded: only one `viewType: custom`, one kind of reference `kind: component`, and `actions[]` only supported url/server. Now, per specification §2.1, top-level registries are provided, **declare first, then reference**:

```yaml
viewTypes:                       # ① Custom view type
  - id: partner_board            # Type key → ir.ui.view.type / view_mode / view_registry
    name: Partner Board
    className: PartnerBoard
    services: [rpc, notification]
    props: [partnerId]
    tag: my_module.partner_board
viewElements:                    # ② Custom view element
  - id: status_badge             # Reference name
    tag: StatusBadge             # The tag actually written into arch / QWeb (default = id)
    props:
      - { name: state, required: true }
      - { name: label, default: Status }
bindings:
  - model: res.partner
    viewType: partner_board       # ③ Named reference to a registered type (no longer hardcoded custom)
    custom: true
    views:
      - id: board
        elements:
          - kind: customElement    # References viewElements[].id
            ref: status_badge
            props: { state: state }
actions:                         # ④ Custom client action
  - id: open_board
    type: client
    tag: my_module.partner_board
    params: { defaultTab: all }
```

- **Backend B treats the registry as authoritative**: `className` / `template` / `tag` / `services` / `props` come from `viewTypes[]`; the generated OWL trio calls `registry.category("views").add(<id>, ...)` in JS and produces `ir.ui.view(type=<id>)` + `ir.actions.client(tag=<tag>)`. Named types can be written directly into a Composition's `viewType` to enter `act_window.view_mode`.
- **Custom elements expand according to the contract**: a `customElement.ref` that misses the registry, a missing `required` prop, or an undeclared prop passed in all report ERROR via `dsl_validate.check_registry_refs`; the generator outputs nodes by `tag` and fills in `default`, and reverse conversion can restore them losslessly with `--registries`.
- **Custom actions made explicit**: `type: client` generates `ir.actions.client` (`tag`/`params`/`context`/`target`), no longer only implicitly generated by Backend B.
- **Compatibility unchanged**: unregistered `viewType: custom` + `custom: true` still synthesizes an implicit registry entry (type key taken from the view id); `custom_widget.yaml` / `partner_combo.yaml` need no modification.
- **Boundary**: the DSL is only responsible for "definition + integration", while the JS business logic of OWL components belongs to OWL; `props` values are written into tag attributes as strings (for dynamic expressions, use `component` / `dynamicAttr`). Custom view types do not support inherit slicing (Backend B does not pre-merge views).
- The designer's left panel "Custom Registry" can orchestrate all three directly; see `docs/en/designer.md` for details; end-to-end regression see `tests/test_custom_registry.py`.

## How It Is Opened / Where It Is Mounted (actions + menus)

The DSL also treats "how a view is opened and where it is mounted in navigation" as **first-class semantic components**, on par with view type / view element:

- **`compositions[]`** → view-type openers: `ir.actions.act_window` / `client` (the mainstream "how it is opened").
- **`actions[]`** → non-view-type openers: `type: url` (`ir.actions.act_url`) / `type: server` (`ir.actions.server`) / `type: client` (custom `ir.actions.client`, see previous section).
- **`menus[]`** (new) → `ir.ui.menu` ("where it is mounted"): `action` points to a composition id / explicit action id / literal xml_id; `parent` points to a menu id / literal xml_id; **container menus (without `action`) are valid**, serving only as grouping parent nodes.
- **Referential integrity**: a dangling `menu.action` / `menu.parent` (pointing to an unknown id and not a literal xml_id) is reported as `MENU_ACTION_DANGLING` / `MENU_PARENT_DANGLING` ERROR by `dsl_validate` (no silent degradation). Structural validation (required fields/types) belongs to JSON Schema, referential integrity to the IR validator; the two layers have distinct responsibilities.

```yaml
compositions:
  - kind: act_window
    id: partner_action          # Give an id so menus can reference the generated action
    model: res.partner
    name: Partners
    views: [{viewType: list}, {viewType: custom, ref: partner_card}]

actions:                        # How it is opened: supplement URL / server actions
  - id: open_docs
    type: url
    name: Documentation
    url: https://www.odoo.com/documentation
    target: new

menus:                          # Where it is mounted: navigation tree
  - id: partner_root
    name: Partners
    sequence: 10
  - id: partner_menu
    name: Partner List
    parent: partner_root        # Mounted under the menu above
    action: partner_action      # References the act_window generated by the Composition
    sequence: 10
  - id: partner_docs_menu
    name: Partner Documentation (External Link)
    parent: partner_root
    action: open_docs           # References the explicit url action
    sequence: 20
```

## Structural Contract (JSON Schema)

`schema/dsl_schema.yaml` (default) / `schema/dsl_schema.json` formalize the four-layer model of specification §2 (Element → View → ViewTypeBinding → Composition) into **JSON Schema Draft 2020-12**, serving as the machine-readable structural contract of the DSL. **The two files are byte-for-byte equivalent** (programmatically dumped from JSON, round-trip consistent), with shared validation logic; since the project uses YAML as its primary language, the validation script loads the `.yaml` version by default and falls back to `.json` if missing.

- Corresponds **one-to-one** with the §2 IR of `docs/en/dsl_qweb_owl_specification.md`; YAML/JSON inputs are isomorphic;
- The `kind` enum aligns with the **implemented** generator/validator `KNOWN_KINDS` (`field/group/div/notebook/page/button/separator/label/header/footer/filter/subview/component/customElement/if/foreach/set/slot/dynamicAttr/call/raw`); the `image/html/newline/searchpanel/groupby/control` additionally listed in specification §2 have not yet entered the generator, so they are temporarily excluded from the enum to avoid letting through inputs the generator would reject; custom elements do not extend the enum (a static enum cannot express instance data), all going through `kind: customElement + ref`;
- Two new top-level registries `viewTypes[]` / `viewElements[]` (`$defs/CustomViewType`, `$defs/CustomViewElement`, `$defs/ViewElementProp`); `Action.type` extended with `client` and `if/then` used to enforce required fields per type; cross-object referential integrity belongs to the IR validator;
- Use `if/then` to enforce required fields for each element kind (`field→name`, `button→string`, `filter→name`, `foreach→expr+as`, `raw→qweb+reason`, `dynamicAttr→attr+value`, `header`/`footer`→`children`, extension views `→inherit`, etc.), and `additionalProperties:false` for extra top-level keys;
- Use `if/then` to enforce **mode mutual exclusion for slices** (primary forbids `patches`/`inherit`, extension forbids `elements`) and **position/payload mutual exclusion for patches** (`attributes` accepts only `attrs`, other positions accept only `elements`), with `xpath` non-empty;
- Assertion-based negative test validation proves it is not a no-op (see `schema/validate.py`).

```bash
# Self-check: schema self-consistency + all examples pass + negative cases blocked (default YAML schema)
python3 schema/validate.py
# Validate a single file
python3 schema/validate.py examples/partner_combo.yaml
# Explicitly specify the schema (JSON version)
python3 schema/validate.py --schema schema/dsl_schema.json examples/partner_combo.yaml
```

> Editors (VS Code, etc.) can use `schema/dsl_schema.yaml` or `schema/dsl_schema.json` as the `$schema` for YAML, obtaining automatic validation and completion during editing.

## Layers / Slices (Layered inheritance)

`bindings[].views[]` is not a flat list of views, but an **ordered inheritance stack** — the core concept by which this repository makes Odoo view inheritance explicit and orchestratable (specification §4.1):

| Layer | `mode` | Content | Generator Output |
| :-- | :--- | :--- | :--- |
| Layer 0 (base layer / base) | `primary` | Full `elements` | `ir.ui.view` (arch root view, no `inherit_id`) |
| Layer k>0 (slice layer / slice) | `extension` | `inherit` + `patches` | `ir.ui.view(mode=extension, inherit_id, arch=<data><xpath…/></data>)` |

**Three invariants**:

1. **Layer 0 is always the base layer**. A slice's `inherit` points to a previous layer, so the chain is naturally acyclic and convergent; slices are applied in ascending `priority` order, which the designer automatically maintains as `16 + layer index`, and reordering in the UI adjusts the merge order.
2. **The root of a slice can be an external base view**. `inherit` allows a literal xml_id containing `.` (such as `sale.view_order_form`), in which case the entire binding may have no primary (a pure inheritance module); the generator directly outputs `<field name="inherit_id" ref="sale.view_order_form"/>`, and the validator skips its existence check and marks it `EXTERNAL_BASE_VIEW`.
3. **Slices carry only increments**. `patches` is the sole content source of a slice, and `elements` is forbidden by the contract (otherwise the generator would silently discard it). `position=attributes` accepts only `attrs`, other positions accept only `elements` (`replace` allows empty `elements` = delete the target node).

**Locating iron rule**: `patch.xpath` **only allows `@name` as the locating key**. `@string` is a translatable and repeatable display label (two `<group string="Main Information">` elements are perfectly legal), and `@for` can also repeat; both may match multiple nodes → the IR validator reports `PATCH_XPATH_UNSTABLE` ERROR. Structural containers without `name` do not get an automatically generated xpath; authors should write it by hand using an internal field as an anchor (e.g. `//field[@name="partner_id"]/..`); selecting such a container in the designer gives a hint rather than generating an unreliable expression.

**Effective view** = `base arch ⊕ all descendant slices`. The generator **does not pre-merge**: it produces a set of layer records, and merging belongs to the Odoo runtime; the designer only offers "preview along the chain / overlay all slices", and does not produce a merged final product.

**Division of validation responsibilities**: structure (mode mutual exclusion, patch structure, position mutual exclusion, non-empty xpath) → `schema/`; cross-layer references and in-slice elements (id uniqueness, inherit target/acyclicity/layer order, unknown kind/scope/raw/extra, locating-key uniqueness) → `validator/dsl_validate.py`; arch syntax → `rng_validate.py`; xpath targets and field ownership → Odoo runtime.

```bash
# End-to-end example of a three-layer inheritance chain + cross-module external base view slice
python3 -m oview.pipeline examples/sale_order_layers.yaml --out outputs
python3 tests/test_layers.py      # Layer stack / slice end-to-end regression
```

> For the corresponding operations in the designer, see the "Layers / Slices" section of `docs/en/designer.md`.

### Structural Bars `header` / `footer`

The top and bottom bars of an Odoo `form` arch have become **first-class DSL elements** throughout the contract, validation, generation, reverse conversion, and designer (specification §2 / §6.5):

```yaml
elements:
  - kind: header            # Must be the first item of root elements, limited to form / list
    class: o_statusbar_buttons
    children:
      - kind: button
        name: action_confirm
        string: Confirm Order
        type: object
      - kind: field
        name: state
        widget: statusbar
  - kind: group
    children: [{ kind: field, name: partner_id }]
  - kind: footer            # Must be the last item of root elements, form only
    children:
      - kind: button
        name: action_cancel
        string: Cancel
        type: object
```

- The generator outputs `<form><header>…</header>…<footer>…</footer></form>` in array order, **without reordering**; attributes such as `class` / `groups` / `invisible` are passed through, and `children` are generated recursively.
- Reverse conversion turns `<header>` / `<footer>` / `<div>` / `<label>` into structured elements (only `sheet` continues to be penetrated), and the forward → reverse → forward arch is character-for-character identical.
- The IR validator's `ELEMENT_STRUCTURE` blocks misplacement (not first/last), duplication, and nesting; `ELEMENT_SCOPE_VIOLATION` blocks `footer` appearing in non-form views. Custom OWL templates (`vtype=custom`) reject both kinds of server-side primitives.
- The designer's left panel can add structural bars with one click, and the canvas renders the status bar area and bottom button area separately; see the "Top Bar / Bottom Bar" section of `docs/en/designer.md` for details.

### Layout Block `div` and Standalone Label `label`

- `div` is a general-purpose layout container (`{ kind: div, children: [...] }`) that can nest fields, labels, groups, and even other divs; attributes such as `class` / `groups` / `invisible` / `colspan` are passed through to the arch key by key. The generator recursively generates child nodes, reverse conversion no longer penetrates, and `children` is always output (including empty arrays).
- `label` is a standalone tag (`for` points to a field name in the same form, indicating display association), with attributes such as `string` / `class` / `colspan` / `nolabel` / `invisible` / `groups` / `help` round-tripping completely; previously the generator only output `for` / `string` and reverse conversion stuffed the rest into `extra`, which the generator did not read, so attributes were lost in forward → reverse → forward.
- Both are **shared elements** (not restricted by viewType); `div.children` and main-view elements go through the same set of IR element-level validation; the designer's left panel "+ Layout Block div" / "+ Label" can add them with one click, and slice patches can also inject divs.
- **Note**: `label.for` is only for display association, **not an xpath locating key** (the locating iron rule still only allows `@name`); divs / labels without `name` do not get an automatically generated xpath.

## Filled Specification Gaps

| Gap | Status |
|---|---|
| **G1 Generator** (standard + custom OWL trio) | ✅ Implemented |
| **G3 Composition** (view_ids / search_view_id / target / domain / context) | ✅ Implemented |
| **B1 `dynamicAttr` map mode** | ✅ Fixed: map mode now generates `t-att` (multiple attributes), no longer mistakenly generating `t-att-{attr}` |
| **B2 Unknown element kind blocking** | ✅ Fixed: `dsl_validate` reports `ELEMENT_UNKNOWN_KIND` ERROR; the generator throws an error directly for unknown kinds, no longer silently producing `<span>` dead nodes |
| **G3 Generator self-protection** | ✅ Hardened: custom (`vtype=custom`) views reject server-side primitives such as `notebook/page/separator/filter/subview`, not relying on the "validate first, then generate" order |
| **G1/G2 Custom views entering compositions + view_registry** | ✅ Implemented: Backend B additionally generates `ir.ui.view(type=type key)` and registers `view_registry` in JS; a Composition can reference via `viewType: custom + ref` (legacy syntax) or a named registered type, entering `act_window.view_mode` and `ir.actions.act_window.view` |
| **G4 RNG path configurability + SKIP reporting** | ✅ Fixed: `DEFAULT_RNG_DIR` changed to reuse `rng_validate` (respecting the `ODOO_RNG_DIR` environment variable, removing hardcoded checkout paths); SKIPped view types are explicitly reported at the end, no longer silent |
| **Structural contract (JSON Schema)** | ✅ Added: `schema/dsl_schema.json` (Draft 2020-12) formalizes the four-layer model + `schema/validate.py` self-check (examples pass + negative cases blocked); usable as an editor `$schema` and an offline structural gate |
| **Fragment body field alignment** | ✅ Fixed: `collect_fragments` now reads `children` from specification §2 (the authoritative name), while remaining compatible with the legacy `elements` syntax; previously reading only `elements` caused `call` fragments to silently expand to empty |
| **L1 slice layer first-class status** | ✅ Contract (`if/then` mode/patch mutual exclusion), IR validation (`patches[].elements` held to the same standard as main views), generator (dispatch by position, no silent degradation), reverse conversion (`<attribute>`→`attrs`, layer stack sorting) aligned end-to-end |
| **Cross-module inherit** | ✅ Now a literal external base view slice containing `.`; previously degraded into invalid DSL with "missing inherit". Pure inheritance modules (no primary) are valid |
| **`@name` as sole locating key** | ✅ `@string`/`@for` disabled (repeatable, translatable); IR validator reports `PATCH_XPATH_UNSTABLE`, the designer only generates xpath for elements with `name`, and reverse conversion preserves the original text and warns |
| **Forward → reverse → forward closed loop** | ✅ Fixed `to_dsl._parse_arch` for Unicode strings with an XML declaration (lxml throws `ValueError`); `pipeline → to_dsl → pipeline` is now verified to pass |
| **`header` / `footer` structural bars** | ✅ Contract (`kind` enum + `children` required), IR validation (position/uniqueness/nesting/scope `ELEMENT_STRUCTURE`), generator (no reordering, attribute passthrough), reverse conversion (no penetration, lossless structure), designer (one-click add, status bar / bottom button area rendering) connected end-to-end |
| **`div` / `label` elements** | ✅ `div` upgraded from a penetrating container to a first-class layout element (recursive children, attribute passthrough); `label` attributes round-trip completely (`colspan`→integer, `nolabel`→boolean), no longer only `for`/`string`. Contract, validation, generation, reverse conversion, and designer connected end-to-end |
| **Three types of custom registries** | ✅ `viewTypes[]` / `viewElements[]` / `actions[].type=client` became first-class top-level semantics; contract (`$defs` + `if/then`), IR (`check_registry_refs` referential integrity), Backend B (registry as authoritative, generating the OWL trio + view_registry + client action), Composition (named types into view_mode), reverse (`--registries` restores customElement and writes back the registries), designer (left-panel registry cards + canvas projection) connected end-to-end; legacy `custom: true` syntax compatible verbatim |

## Known Limitations (corresponding to specification §9)

- **G2 (runtime side)**: the custom view type key (`type`) must be `selection_add`ed to `ir.ui.view.type` in a real Odoo module to be natively recognized; the generator already produces a structurally correct `ir.ui.view` + `view_registry` registration skeleton.
- **G4 (environment side)**: the RNG final review of some view types depends on a complete Odoo tree (e.g. `base/rng/form_view.rng`, `dashboard_view.rng`). When these files are missing from the local checkout, it degrades gracefully to SKIP and **explicitly reports the SKIPped types** (no longer silent); configuring `ODOO_RNG_DIR` correctly enables the final review.
- **G4 (coverage side)**: gantt/cohort/map are not modeled; kanban `templates` and qweb reports are not specialized.
- **G6**: high-frequency items such as list `editable`/`decoration-*` and graph `type` still fall through to `extra`.
- Whether a field belongs to the `model` and whether an xpath target exists require the Odoo runtime (the generator marks `NEEDS_ODOO_ENV`, without blocking the offline pipeline).
