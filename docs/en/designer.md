# Designer (prototype)

> **Language:** English | [中文](../zh/designer.md)

A **pure front-end prototype** that compiles user intent into **DSL** (contract = repository-root `../../schema/dsl_schema.json`), which the Python pipeline `oview.pipeline` then converts into an Odoo view. **The Designer produces only DSL, not QWeb** — this is precisely the source of the efficiency of the "designer → DSL → Odoo view" pipeline (see the comparison in the repository's top-level [README](./README.md)).

## Running

Simply open `index.html` in a browser (no build and no server required).

> When online, `js-yaml` is loaded from a CDN (for YAML export), along with the **Draft 2020-12 browser build of Ajv 8** `dist/2020.bundle.js` (authoritative schema validation). This repository's contract is Draft 2020-12: the previously referenced `ajv.min.js` is a single-file CommonJS build, which makes the browser throw `exports is not defined`, and it only supports draft-07, so it cannot compile this contract. When offline or when the CDN is unreachable, the prototype falls back to JSON export + lean validation and still works; authoritative validation is enabled only after loading `../../schema/dsl_schema.json` via **Choose File** in the right-hand column.

## Language switch

The designer is English by default. Use the **Language** selector in the page header to switch between English and Chinese. `i18n.js` holds both catalogs, persists the choice in `localStorage` (`dsl-designer-lang`), and re-renders the UI on change. Demo labels are localized as well, so an exported demo DSL follows the selected language; technical identifiers (model names, field names, xml ids, DSL keys) are unchanged. Chinese variants of the bundled sample model definitions are in `../../designer/models/zh/`.

## Interface: three-column canvas

The Designer is **canvas-based** (what you see is what you get), not a fill-in form:

- **Left column = toolbox**: Module; the Models card (load/upload model definitions); the layers panel; the fields panel (draggable field chips); **Add Element** buttons (group / layout block div / notebook / button / separator / label + **registered custom elements**), plus structural bar buttons (top bar header / bottom bar footer); the **Custom Registrations** card (declarations of three kinds: view type / view element / action); and the structure tree (including a registry summary).
- **Middle column = canvas**: renders the current form in real time — groups appear as cards, notebooks as tabs, and fields as "label + control" rows (control styles vary by field type: boolean → checkbox, selection → dropdown, many2one → search box, one2many → list block, ...); custom view types show a type banner + element projection, and custom elements appear as `⟨Tag⟩ props` blocks. Fields can be dragged into containers, elements can be selected by clicking, and ▲▼ moves them; the top bar offers **+ View Binding** to create a new binding using a standard or registered type.
- **Right column = inspector + DSL output**: the selected element's properties (display control) at the top; DSL (YAML) + structural validation status + approximate arch preview at the bottom; **Download .yaml / Copy** for export.

### Canvas simulation details (close to real Odoo)

The middle column is not merely a "mock-up box"; it reuses the DOM structure of the real Odoo front end and the Community Edition light theme wherever possible (see `odoo.css`, whose class names follow `.o_form_view` / `.o_form_statusbar` / `.o_group` / `.o_field_widget` / `.o_notebook`, etc.):

- **Status bar (statusbar)**: the top of the form renders `.o_form_statusbar` — action buttons on the left and status pills on the right (from the primary model's status selection field, e.g. the five states of `sale.order.state`); the first state is highlighted by default (chevron shape), consistent with Odoo's behavior. When an explicit `<header>` is present, buttons and the status field are taken from `header.children`; when it is absent, legacy DSL is still supported by automatically hoisting root-level `button` elements.
- **Group**: a `.o_group.o_inner_group` grid laid out in `col` columns, with `colspan` spanning columns horizontally; a field row = `.o_form_label` + `.o_field_widget` + a type badge, annotated with `o_readonly_modifier` / `o_invisible_modifier`.
- **Notebook**: `.o_notebook` tabs (`.o_notebook_headers` / `.o_notebook_tab` / page containers); clicking a tab selects that page and opens it in the inspector. In DSL, notebooks are expressed as `pages: [{ string, children }]`, fully aligned with `../../schema/dsl_schema.json` and the `oview` generator.
- **Layout block (div)**: a `.o_layout_div` dashed container labeled `<div class="…">` at the top (Odoo classes written by the user are text annotations only and are not applied to the canvas DOM, so as not to break the simulated layout); `children` are rendered recursively, fields can be dragged in or added by selecting the container and then clicking a field, and `colspan` is supported for spanning columns.
- **Standalone label**: `.o_dsl_label` displays `string` and uses a small badge to show the field name referenced by `for` and the `class`; `for` is used only to display the association and **is not an xpath locating key** (the iron rule for locating still permits only `@name`).
- **Field controls simulated by type**: boolean → checkbox, text → multiline box, selection → dropdown (options taken from `selection`), `radio` widget → radio group, many2one → input with a search icon, many2many → tag list, one2many → embedded list block, date → date picker, binary/image → upload/preview; read-only fields render as `.o_readonly_value`.
- **List view / search view**: when `viewType` is switched to `list` / `search`, the canvas renders a `.o_list_view` table (with sample data rows) and a `.o_search_panel` / search chips (from `filter` elements), respectively.

### Top bar / bottom bar (header / footer)

`header` / `footer` are **first-class structural bars** of the Odoo `form` arch ([Specification](./dsl_qweb_owl_specification.md) §2 / §6.5), not the page header and footer of the Designer page itself:

- `header` (limited to `form` / `list`): rendered at the top of the canvas as a status bar area holding action buttons and the status field with `widget="statusbar"`; in DSL it is `{ kind: header, children: [...] }`, and `class` / `groups` / `invisible` are passed through to the arch.
- `footer` (`form` only): rendered at the bottom of the canvas as a right-aligned button area, commonly used for the "Save / Cancel" buttons of a dialog.
- **Fixed positions**: `header` must be the **first item** of the view's root `elements`, and `footer` must be the **last item**; at most one of each is allowed, and neither can be nested inside a group/notebook. This is required by Odoo's RNG ordering of `<form>` child nodes; the Designer therefore disables ▲▼ reordering for structural bars, content added to the root level from the fields panel / drag-and-drop / **+ Element** is **automatically inserted before the footer**, and ordinary elements cannot move ▼ past the footer or ▲ past the header. Both lean validation and the back-end `ELEMENT_STRUCTURE` check intercept violations.
- **Editing**: one-click addition via **+ Top bar header / + Bottom bar footer** in the left column (automatically placed first/last, de-duplicated, and filtered by `viewType`); after selecting a structural bar on the canvas, the fields panel / drag-and-drop / **+ Field** all add into its `children`; slice layers cannot add structural bars (a native dialog prompts you to use a `patches` xpath instead), but the canvas still displays a mirror of the base layer's structural bars.
- The default sample's `base` layer already includes a `header` (Confirm Order / Send Quotation / the `state` status bar) and a `footer` (Save / Cancel), visible as soon as you open it; the exported DSL corresponds one-to-one with the `<header>` / `<footer>` in `oview.pipeline` output, and reverse conversion preserves the structure as well (it is no longer swallowed by pass-through).

### Layout blocks and standalone labels (div / label)

`div` and `label` are shared elements of the Odoo arch and are now first-class DSL elements ([Specification](./dsl_qweb_owl_specification.md) §2):

- **div**: `{ kind: div, children: [...] }`, a general-purpose layout container; attributes such as `class` / `groups` / `invisible` / `colspan` / `name` are passed through key by key, and `children` can be nested arbitrarily (including other divs, labels, groups, and fields). The generator emits it recursively, reverse conversion no longer passes through it (older versions treated `<div>` as a layout container and swallowed its structure and attributes), and `sheet` remains the only pass-through container.
- **label**: `{ kind: label, for, string, class, colspan, nolabel, invisible, groups, help }`. The inspector can edit all attributes; `nolabel` uses a tri-state dropdown (unset / 1 / 0) to write a boolean value, so it never emits a `"True"` string that the schema would reject. `for` points to a field name in the same form and is used only to display the association.
- **How to add**: **+ Layout block div** and **+ Label** in the left column; after selecting a container, clicking or dragging a field in the fields panel adds it to that container's `children`; a div can also be inserted into a slice patch's `elements` as an injection container.
- **Lossless round trip**: `colspan` is reversed to an integer and `nolabel` to a boolean, and the generator writes `1` / `0` back into the arch; other long-tail attributes pass through key by key via `extra`. The default sample's `base` layer contains a `div.oe_title` (a label plus the reference-number field with `nolabel`).
- **Locating constraints**: no xpath is generated automatically for divs / labels without a `name`; selecting one prompts you to use a field with a `name` inside it as an anchor instead. A div with a `name` can generate `//div[@name="…"]`.

### Three kinds of custom registration (view type / view element / action)

The top-level registry of [Specification](./dsl_qweb_owl_specification.md) §2.1 is edited in the **Custom Registrations** card in the left column; **declare first, reference later**, and on export it becomes first-class DSL semantics:

| Category | What you edit | How it is referenced |
|---|---|---|
| **1 · view type** | `id` (type key), `name`, `className`, `tag`, `services`, `props` | Select the type via **+ View Binding** in the top bar or the `viewType` dropdown in the right-hand inspector; back end B generates the OWL trio + `view_registry` + `ir.ui.view(type=id)` + client action from the registry |
| **2 · view element** | `id` (reference name), `tag` (actual arch tag), required/optional props contract, `description` | An `+ <id>` button appears under **Add Element** in the left column → generates `{ kind: customElement, ref, props }`; the inspector lists props inputs according to the contract, and a missing required prop is intercepted by lean validation |
| **3 · action** | `id`, `name`, `type` (url / server / **client**), with `url` / `model+code` / `tag+params+context` shown according to the type | Exports `actions[]`; `type=client` makes back end A generate `ir.actions.client` |

- **What you see is what you get**: when a binding with a custom view type is selected, a `Custom view type · <id> → <className>` banner appears at the top of the canvas and elements are rendered as a projection; custom elements display the registered `tag` and prop values, and the right-hand column lets you switch `ref` and edit props according to the contract.
- **Consistent with the back end**: lean validation covers unique ids/reserved words, `viewType` must be registered, `customElement.ref` must resolve, required props, `client` actions must have a `tag`, and custom types do not support inherit slices — reaching the same conclusions as `dsl_validate.check_registry_refs`, so there is no "passes in the front end, fails in the back end".
- **arch preview**: custom elements expand attributes according to their registered `tag` (props flattened key by key), and the arch root tag of a custom view type is the type key; authoritative generation of OWL templates still belongs to `python3 -m oview.pipeline`.
- **Boundary**: the Designer does not generate OWL JS logic, nor does it treat an Odoo `tag` written by the user as a real DOM tag name (a `<div>` projection is always used, to avoid creating a second banner/contentinfo landmark).

### Layers / slices (Layered inheritance)

A binding's `views[]` is an **ordered inheritance stack** ([Specification](./dsl_qweb_owl_specification.md) §4.1; contract in `../../schema/`):

- **Layer 0 = base layer**: `mode: primary`, carrying the complete `elements`.
- **Layer k>0 = slice layer**: `mode: extension`, with `inherit` pointing to a **preceding layer** (or a cross-module base-view xml_id containing a `.`), making incremental changes through `patches` (xpath/position); it carries **no `elements`** (the generator consumes only patches).
- **Effective view** = base-layer arch ⊕ all descendant slices. The generator does not pre-merge; at runtime Odoo merges along the inherit chain in ascending `priority` order.

The **Layers (inheritance stack)** panel in the left column:

- Lists all layers, marked with `Base` / `Slice` badges and `Layer k · p{priority}`; clicking a row title switches the layer currently being edited.
- **+ Slice**: generates a unique slice id that inherits from the base layer by default; the layer stack is automatically normalized to `priority = 16 + layer index`.
- **▲▼ reordering**: layer 0 is always the base layer (the base layer cannot be moved down, and a slice cannot be moved up to layer 0); reordering recomputes priorities and the inherit predecessor constraints.
- **Delete**: the base layer cannot be deleted; after deleting a slice, dangling inherits in the remaining slices are repaired automatically.
- **inherit input**: accepts a preceding layer id of this binding, or a cross-module base-view xml_id containing a `.` (a pure-inheritance module may have no base layer).

**Slice editing loop**:

- After a slice is selected, the middle canvas renders a **mirror of the base layer + an overlay preview of the slice**; the top bar can switch between **Along chain to current slice** and **All slices overlaid (≈ effective view)**.
- The preview is more than badges: `invisible`/`readonly`/`required`/`string` from `position=attributes` are actually reflected in the controls, inserted elements appear as placeholder blocks, and a hint is given when a target is not matched; the current slice and inherited slices are distinguished by different colors.
- **Select a canvas element → generate a modification target in one click**: the right-hand column shows `//field[@name="…"]` and **+ Add modification targeting this element**; alternatively, click **🎯 Pick target from canvas** on a patch and then click an element.
- **Iron rule for locating: only `@name` is a unique stable key**. `string` is translatable and can repeat (two `<group>` elements both named "Main Information" are perfectly legal), and `for` can repeat as well, so the Designer **does not** automatically generate xpath for containers without a `name`, such as group/page/notebook/separator/label — selecting one prompts you to use a field with a `name` inside it as an anchor, or to write `//field[@name="…"]/..` manually. Hand-written `@string`/`@for` is intercepted by both lean validation and the back-end `PATCH_XPATH_UNSTABLE` check.
- The **Slice Modifications (patches)** editor in the right-hand column: each patch sets a target xpath and a `position`; switching the position **automatically migrates the payload** (`attributes`↔`attrs`, all others↔`elements`), ensuring the output always conforms to the contract. Fields / other elements can be added; click a chip to open the inserted element in the inspector, or × to delete it.
- Base-layer elements within a slice layer are a **read-only mirror**: the inspector does not let users accidentally modify the base layer in a slice context; to edit an inserted element, click its chip in the patch. Elements added from the fields panel / by drag-and-drop land in the patch, not in `extension.elements`.

> The default sample already includes the slice `slice_hide_amount`, which hides "Total" and appends "Customer PO Number" after "Notes"; the effect is visible as soon as you open it.

### Canvas interactions
- **Load model**: use **Load sample model** in the left column (built-in `res.partner` / `sale.order` / `sale.order.line`) or upload JSON.
- **Switch primary model**: the **Model** dropdown in the canvas top bar directly **rebinds the current binding** to another loaded model; the fields panel switches to that model's fields accordingly. With multiple bindings, each binding's model can be set independently.
- **Add a field**: **drag** it from the fields panel onto a container on the canvas (group/page/root), or **click** a chip — if a container is currently selected, the field is added to it; otherwise it is added to the root. Containers also have a **+ Field** dropdown as a fallback.
- **Select an element**: click any field/group/button on the canvas and the right-hand inspector shows its properties; after selecting a container, clicking a field in the panel adds it to that container.
- **Positioning**: use ▲▼ in the inspector to adjust order, or drag to a different container.
- **Layout / column span**: a group can have `col` set in the inspector (number of columns per row, default 2), and fields and groups can have `colspan` (number of columns to span, default 1) — the canvas grid reflects this in real time: groups are arranged in `col` columns, and fields/groups with `colspan` span the corresponding number of columns horizontally. Both are written into the DSL (`col`/`colspan`) and passed to the arch unchanged by the back-end pipeline.
- **Display control**: in the inspector, change the label, choose a widget by type, toggle Hidden/Read-only/Required, and fill in domain/context/groups.
- **Add a container**: use the **Add Element** button in the left column; it is added to the currently selected container or to the root.

### Other semantic components
- **Bindings**: switch the `(model, viewType)` to edit and the specific view (primary / extension + inherit) in the canvas top bar.
- **Compositions**: `act_window` / `dashboard`, combining multiple view types (custom views can be referenced with `ref`) — i.e. "how it is opened".
- **Actions**: the ways of opening via `url` / `server` / `client` (custom OWL client actions: `tag` / `params` / `context`), which can be added, edited, and deleted in the registration card in the left column.
- **Menus**: `id` / `name` / `action` / `parent` — i.e. "where it is hung".
- **Authoritative validation (optional)**: use **Choose File** in the right-hand column to load the live `../../schema/dsl_schema.json`; strict validation against the repository contract is then performed with Ajv 2020-12 (requires an internet connection to load `2020.bundle.js` from the CDN; when offline it automatically falls back to lean validation).

## Converting to an Odoo view

```bash
# Put the downloaded YAML file into the project
python3 -m oview.pipeline your_file.yaml --out outputs
# Offline structural gate (equivalent to schema validation in the Designer)
python3 ../../schema/validate.py your_file.yaml
```

The outputs are `outputs/<module>/views/dsl_generated.xml` and the OWL trio for custom views.

## Model definitions (field source)

To compile **intent** into DSL, the Designer must first know which fields a model has — that is the prerequisite for deciding "where fields are placed and how they are displayed". Therefore the Designer introduces a **model definition (model def)** as UI context:

```
model def  ──knows fields and types──▶  field discovery (select from model fields instead of typing blindly)
                                          │
                                          ├─ placement: ▲▼ reordering, positioning within group/page containers, quick add from the fields panel
                                          └─ display control: label, widget suggestions by type, Hidden/Read-only/Required, domain/groups
```

> A model definition **lives only in the Designer** and is not written into the DSL output — the DSL still references only field names (`name`). This keeps the DSL declarative and model-agnostic.

### How to load
- **Load sample model**: click **Load sample model** in the Models card in the left column; built-in models are `res.partner` / `sale.order` / `sale.order.line`.
- **Upload JSON**: choose a file in the same card; three forms are supported — a single definition / an array of definitions / a `{ "model.name": {...} }` mapping.
- The repository includes samples: `../../designer/models/res.partner.json`, `../../designer/models/sale.order.json`, `../../designer/models/sale.order.line.json` (you can generate your own model definitions from Odoo's `fields_get()` with tools other than `python3 -m oview.pipeline`).

### Model definition format
```json
{
  "name": "res.partner",
  "label": "Contact / Customer",
  "fields": [
    { "name": "name",    "type": "char",      "string": "Name",    "required": true },
    { "name": "email",   "type": "char",      "string": "Email",   "widget": "email" },
    { "name": "company_id", "type": "many2one", "string": "Company", "relation": "res.company" }
  ]
}
```
Field attribute descriptions: `name` — the technical name of the field; `type` — the Odoo field type (determines the widget candidates); `string` — the default display label; `required`/`readonly` — hints only; `relation` — the related model; `widget` — an optional default control.

### What you can do after loading
- **Field discovery**: the fields panel lists all fields of the model (chips carry a type badge); on the canvas, a selected field's `name` also becomes an input with a datalist, and selecting a value automatically fills in the `string` label and the default `widget`.
- **Placement**: **drag/click** from the fields panel into a canvas container or the root; use ▲▼ in the inspector to adjust order; validation recursively checks nested child elements.
- **Display control**: the `widget` dropdown in the inspector is filtered by field type (e.g. `many2many` → `many2many_tags`/`kanban`); **Hidden/Read-only/Required** are one-click toggles (writing `invisible`/`readonly`/`required = "1"`); `domain`/`context`/`groups` remain available.
- **Cross-validation**: if `field.name` is not in the loaded model, or the `widget` does not match the field type, lean validation gives a hint.

## Design boundaries (intentional)

- **No embedded QWeb generator**. Authoritative generation of arch/OWL stays on the Python side, avoiding re-baking Odoo mechanics into the front end (which would revert to a naive pipeline).
- The **approximate arch preview** on the right is only a layout illustration, not an authoritative result; for changes, rely on the back-end `oview.pipeline` output.
- Validation has two layers: in-browser lean validation (immediate feedback) + optional authoritative Ajv validation (with the live schema loaded); ultimately `../../schema/validate.py` and the pipeline are authoritative.
- **Lean validation is aligned with the back-end `../../validator/dsl_validate.py`**: unique layer ids, exactly one base layer, inherit targets that exist/are acyclic/point to a preceding layer, mutual exclusivity of mode and fields, mutual exclusivity of patch position and payload, recursive validation of elements inside slices, uniqueness of xpath locating keys, **scope/position/uniqueness/nesting checks for structural bars**, **recursive element validation of div.children**, **reference integrity of all three registries (unique ids/reserved words, viewType registered, customElement.ref, required props, client tag)** — the ✓ shown by the Designer agrees with the back end, so there is no more "passes in the front end, fails in the back end".
- **The front-end implementation follows current best practices retrieved from Google Chrome's `modern-web-guidance`**: native `<dialog>` (no hand-written focus trap / Esc handling), native `<button>` for layer switching, explicit `<label for>`/`id` association, focus restoration after a full column DOM rebuild, interaction targets ≥24×24 CSS px; the browser's native focus indicator is not overridden. The dynamically added/removed lists in the registration cards **do not use `aria-live`** (one operation should be announced only once, rather than having every moving item read aloud); during typing, `renderOutput()` refreshes only the output and does not rebuild the left column, avoiding loss of focus while typing; all auxiliary buttons explicitly set `type="button"`. The Odoo DOM simulation nodes on the canvas retain pure mouse-based selection and do not masquerade as `role="button"`, so as not to flatten the semantics of the real form controls inside them.
- **The simulated `<header>` / `<footer>` / DSL `<label>` nodes on the canvas are always carried by `<div>` elements**: they are visual projections of the view being edited, not document regions of the Designer page; using real `<header>` / `<footer>` elements would create a second `banner` / `contentinfo` landmark (only one of each is allowed per page), and an orphaned `<label>` with no associated control would pollute the page's form semantics. The Designer page itself keeps a single page-level `<header>` / `<main>` / `<footer>`; structural bars are labeled with visible text, and `aria-label` is not added to role-less `<div>` elements.
- **Canvas field labels are explicitly associated in line with the guidance**: at the end of `renderCanvas()`, `associateLabels()` is reused to associate `.o_form_label` with the real input/select inside the same field container via `for` / `id`, and `aria-label` is added to preview controls; read-only values / embedded list labels that still have no control to associate with fall back to `<div>`. Thus no orphaned `<label>` or unnamed form controls remain inside the canvas.
- **arch classes of `div` / `label` are not applied to the canvas DOM**: what the user writes are Odoo class names, used only as text annotations, so that user content cannot change the Designer's own layout.

## Relationship to the rest of the repository

```
designer/  (this prototype: intent → DSL)
    │  produces DSL (YAML/JSON)
    ▼
schema/    (dsl_schema.json/.yaml contract + validate.py gate)
    │
    ▼
oview/     (pipeline: DSL → Odoo view / OWL components)
```
