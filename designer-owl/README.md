# OWL Designer (prototype)

> **Language:** English | [中文](../docs/zh/designer-owl.md)

The OWL-component designer is a **pure front-end prototype** that produces **DSL only**. It is the OWL-based counterpart of the `designer/` prototype: same DSL contract, same output, different component architecture. The resulting DSL is consumed by `oview.pipeline` to generate Odoo views.

## Running

Open `designer-owl/index.html` directly in a browser. No build step and no server are required. All runtime dependencies are self-hosted in `designer-owl/vendor/`.

> Authoritative Ajv validation fetches `../schema/dsl_schema.json`; when that fetch is unavailable (for example from `file://`), the prototype automatically falls back to its built-in lean validation.

## Files in this directory

| File | Role |
|---|---|
| `index.html` | Page shell, three-column layout styles, header language switch, script loading order |
| `i18n.js` | `window.DSL_OWL_DESIGNER_I18N`: English/Chinese catalogs, `t()`, `setLang()`, `lang`, `catalogs` |
| `dsl-core.js` | Framework-free DSL kernel: contracts, id-tree utilities, lean validation, arch/DSL serialization, sample models and default spec |
| `app.js` | OWL components, store/actions, canvas, inspector, output panel and app bootstrap |
| `odoo.css` | Simulated Odoo form styling (`.o_form_view`, `.o_group`, `.o_notebook`, `.o_field_widget`, …) |
| `vendor/owl.iife.min.js` | OWL 2.3.0 browser build |
| `vendor/js-yaml.min.js` | js-yaml browser build used for YAML export |
| `vendor/ajv2020.bundle.js` | Ajv 2020-12 browser build used for authoritative schema validation |
| `README.md` | This document |

## Components

`app.js` is an IIFE that mounts a single `DesignerApp` component into `#app`. The store is the DSL spec itself, wrapped in OWL `useState`; UI-only metadata is prefixed with `_` and stripped on export. Every node carries a stable `_id`, so components subscribe to local subtrees rather than re-rendering from path strings.

The component tree includes `DropZone`, `NodeToolbar`, `FieldWidget`, `NodeList`, `Node`, `FormCanvas`, `PlainCanvas`, `ViewCanvas`, `CanvasBar`, `FieldPalette`, `AddButtons`, `LayerPanel`, `RegistryEditor`, `StructTree`, `Toolbox`, `PatchEditor`, `Inspector`, `OutputPanel`, `RightPanel`, `NoticeDialog` and the root `DesignerApp`. The interface is a three-column canvas: toolbox on the left, view canvas in the middle, inspector and DSL output on the right.

## Export and validation

- **Export:** `dsl-core.js` builds a clean spec (internal `_` fields removed) and `app.js` serializes it with `js-yaml.dump(...)` (JSON is used if js-yaml is unavailable). The output panel offers YAML / JSON / arch preview tabs and a **Copy** button.
- **Lean validation:** `Core.leanValidate()` in `dsl-core.js` checks layers, bindings, registries, patches, structural bars and element contracts. It runs in the browser with no network access.
- **Authoritative validation:** `vendor/ajv2020.bundle.js` compiles `../schema/dsl_schema.json` (Draft 2020-12). If the schema cannot be fetched, validation falls back to the lean result. The final authority is still `python3 -m oview.pipeline`.

## Language switch

The header contains a compact **Language** selector with `English` and `中文`. `i18n.js` defines `window.DSL_OWL_DESIGNER_I18N` with flat `en` / `zh` catalogs keyed by dotted names, `t(key, vars)` with English fallback and `{name}` interpolation, and `setLang(lang)`.

`setLang()` stores the choice under the `dsl-owl-designer-lang` localStorage key, sets `document.documentElement.lang` to `en` or `zh-CN`, and dispatches `dsl-owl:i18n-change`. The app listens for that event, refreshes the store and re-renders. The default language is **English**. Demo content serialized into the DSL is generated through `t("demo.*")`, so a store created under the selected locale exports that locale's strings.

## Relationship to the rest of the repository

```
designer-owl/   (this prototype: OWL components → DSL)
    │  produces DSL (YAML / JSON)
    ▼
schema/         (../schema/dsl_schema.json contract)
    │
    ▼
oview/          (python3 -m oview.pipeline: DSL → Odoo view / OWL components)
```

The designer does not generate authoritative QWeb or OWL templates; that conversion belongs to `oview.pipeline`.
