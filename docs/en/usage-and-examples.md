# Odoo Unified View DSL — Usage & Examples

> **Language:** English | [中文](../zh/usage-and-examples.md)

## Workflow overview

The unified view DSL lowers a declarative YAML description into Odoo views. The designer compiles intent into DSL only; the Python pipeline compiles DSL into Odoo artifacts; validators gate the result.

```mermaid
flowchart LR
    A[Designer<br/>index.html] -->|exports DSL| B[DSL YAML]
    B --> C[oview.pipeline]
    C --> D[Validators<br/>dsl_validate → arch → rng_validate]
    D --> E[Outputs<br/>dsl_generated.xml / OWL triplet]
```

- **Designer** — a pure front-end canvas that emits DSL (YAML/JSON), never QWeb.
- **DSL** — the single source of truth; its contract lives in `schema/dsl_schema.yaml` / `.json`.
- **oview pipeline** — two backends: standard views → `ir.ui.view` + `act_window`; custom views → OWL triplet plus registration.
- **Validators** — `dsl_validate` (IR fast check) → generated arch → `rng_validate` (RNG final check); `schema/validate.py` is the offline structural gate.

## Prerequisites / installation

- Python 3 with `pip`.
- A modern browser for the designer (no build step, no server).

```bash
pip install pyyaml lxml
```

> Online, the designer loads `js-yaml` and Ajv 8 (Draft 2020-12) from a CDN; offline it falls back to JSON export plus lean validation.

## Example catalogue

All examples live in [`../../examples/`](../../examples/) and describe themselves in their header comments.

| Example | Purpose |
| :--- | :--- |
| [`sale_order.yaml`](../../examples/sale_order.yaml) | Standard views + composition: sale.order form/list/search combined into one screen via `act_window`. |
| [`custom_widget.yaml`](../../examples/custom_widget.yaml) | Custom view: a res.partner `custom` type (OWL component); backend B emits `.js`/`.xml`/`.scss` plus registration. |
| [`partner_combo.yaml`](../../examples/partner_combo.yaml) | Composition: res.partner standard list + custom OWL view in one `act_window`, with explicit actions and menus. |
| [`sale_order_layers.yaml`](../../examples/sale_order_layers.yaml) | End-to-end layered inheritance: a three-layer slice chain plus a cross-module external base view slice. |
| [`custom_registry.yaml`](../../examples/custom_registry.yaml) | First-class registries for all three custom categories: view type / view element / action. |

## Common commands

Run these from the repository root.

Compile each example:

```bash
python3 -m oview.pipeline examples/sale_order.yaml --out outputs
python3 -m oview.pipeline examples/custom_widget.yaml --out outputs
python3 -m oview.pipeline examples/partner_combo.yaml --out outputs
python3 -m oview.pipeline examples/sale_order_layers.yaml --out outputs
python3 -m oview.pipeline examples/custom_registry.yaml --out outputs
```

Structural validation ([`../../schema/validate.py`](../../schema/validate.py)):

```bash
python3 schema/validate.py
python3 schema/validate.py examples/partner_combo.yaml
python3 schema/validate.py --schema schema/dsl_schema.json examples/partner_combo.yaml
```

Reverse conversion — existing Odoo view / arch fragment → DSL:

```bash
python3 -m oview.to_dsl views.xml --model sale.order --out sale_dsl.yaml
python3 -m oview.to_dsl form_fragment.xml --model sale.order
python3 -m oview.to_dsl views.xml --json
python3 -m oview.to_dsl views.xml --model sale.order --view-type form
python3 -m oview.to_dsl views.xml --registries examples/custom_registry.yaml --out sale_dsl.yaml
```

Open the designer: open [`../../designer/index.html`](../../designer/index.html) directly in a browser — no build and no server required. The header language selector defaults to English and can switch to Chinese; the OWL variant is at [`../../designer-owl/index.html`](../../designer-owl/index.html).

## Outputs

- Standard views land in `outputs/<module>/views/dsl_generated.xml` (`ir.ui.view` primary/extension + `act_window`).
- Custom views produce the OWL triplet `.js` / `.xml` (QWeb) / `.scss` plus registration.
- The designer exports DSL as `.yaml` via "Download .yaml / Copy" in the right-hand panel.
- Reverse conversion writes `sale_dsl.yaml`, or JSON when `--json` is used.

## Authoring checklist

- YAML is the primary authoring language; `.json` is only for compatibility or generated input.
- `@name` is the only stable xpath locator — `@string` and `@for` are not allowed.
- Put `header` first and `footer` last in the root `elements` of a form.
- A slice (`mode: extension`) carries only `patches`, never `elements`.
- Declare registries (`viewTypes`, `viewElements`, client `actions`) before referencing them.

## Language links

- [中文](../zh/usage-and-examples.md)
- [README](./README.md)
- [DSL / QWeb / OWL specification](./dsl_qweb_owl_specification.md)
- [Designer](./designer.md)
