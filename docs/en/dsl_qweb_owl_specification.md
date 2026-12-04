# Unified View DSL Design Specification: Element → View → ViewTypeBinding (inherit Merge) → Composition

> **Language:** English | [中文](../zh/dsl_qweb_owl_specification.md)

> Scope: Odoo AI Software Factory (recursive 4-layer architecture).
> **This project is the authoritative home of this specification** (repository root `odoo-view-dsl/`): implementation in `oview/` (Backend A / Backend B + `pipeline`); static validation in `validator/` (vendored `dsl_validate.py` + `rng_validate.py`); reference samples in `examples/`; this file is the single source of truth and is not stored elsewhere.
> Originating skills (contributors of concepts and validation sources): `odoo-ux-expert` (OWL/QWeb owner), `odoo-qweb-diagnostics` (source of the validation engine), `odoo-kernel-expert` (model/ORM boundaries).
> Highest constraint: Occam's razor (entities must not be multiplied beyond necessity). Every entity newly introduced in this specification must demonstrate that it "reduces context/complexity".

> Translator's note: Sections 8 and 9 preserve the original historical status text; current implementation status is summarized in the [project overview](./README.md).

---

## 0. Positioning and Boundaries (Conclusions First)

1. **OWL is a technical framework, not a DSL, and not a view.** It is only a means to *build* custom view client components.
2. **Four-layer conceptual model (top to bottom):**
   - **Element** (atomic unit) — field / group / button / notebook / page / separator / label / subview embedding / component embedding.
   - **View** (single definition) — bound to (model, viewType), containing an element tree inside; may inherit another View via `inherit`.
   - **ViewTypeBinding** (a set of Views) — the **collection of views** defined under a given (model, viewType), linked to each other through `inherit`. **The result of merging this set of views through inheritance is the final result (effective view) for that view type**.
   - **Composition** (final screen) — only the combination of the **final results (effective views) of multiple view types** is the final interface shown to the user (e.g. `ir.actions.act_window` with `view_mode="list,form"`, a dashboard embedding multiple view types).
3. **Two levels of "composition" must be distinguished:**
   - **Intra-type composition (inherit merge)**: the set of views under the same (model, viewType) → the effective view for that type. **This is Odoo's native `ir.ui.view` inheritance mechanism (primary + extension + xpath).**
   - **Inter-type composition (Composition)**: multiple view types → the final screen.
4. **The DSL we are implementing covers these four layers.** QWeb is a template sublanguage shared by both types; OWL is only a construction framework for custom types.
5. **Advanced QWeb no longer leaves seams (§3.1)**: `t-if`/`t-foreach`/`t-set`/`t-call`/`t-slot`/dynamic attributes have been promoted to first-class `Element`s; `raw` is lowered into the QWeb IR internally (without bypassing the pipeline), and QA issues a `seam` warning to force a return to the declarative surface. View remains the single source of truth.
6. **The DSL's primary language is YAML**: authors write specifications in YAML (best readability, supports comments and multi-line blocks); this repository's `examples/*.yaml` are the authoritative samples; JSON is used only for compatibility/programmatic generation, and the loader accepts both. The TypeScript types in §2 serve only as a **formal description**; actual authoring, parsing, and persistence are all in YAML.

7. **One-sentence mission (dual positioning):** The DSL is used to **quickly use native view types and native view elements**, and to **precisely define custom view types and custom view elements**.
   - **Quick use of native types (acceleration surface)**: native types such as `form/list/tree/search/graph/pivot/calendar/activity/dashboard` and their elements are written declaratively using 17 first-class `kind`s, combined with one-click `inherit`/`Composition`; Backend A generates `ir.ui.view` + `act_window`, sparing the need to write arch and xpath by hand.
   - **Precise definition of custom types (expression surface)**: `viewTypes[]` declares named type keys; once referenced via `binding.viewType`, Backend B **fully generates** the OWL trio + `ir.ui.view(type=<type key>)` + `view_registry` registration + `ir.actions.client`, and they can enter `act_window.view_mode` via Composition's `viewType: <type key> + ref` (G1/G2); the legacy `custom: true` form remains verbatim compatible (see item 9 / §2.1).
   - **Boundary (must be kept clearly in mind)**: The DSL **precisely "defines and integrates" custom elements** (`kind: component` references + View-level `className`/`services`/`props` shape the contract and mount point); but the **behavioral implementation (JS logic) of a brand-new OWL element is itself OWL code, correctly lowered into OWL and not written by the DSL**. In other words: "definition/integration" of custom elements belongs to the DSL, "implementation" belongs to OWL. This follows the same principle as "the DSL is an acceleration layer for QWeb, not a replacement".

8. **"How it is opened and where it is mounted" are first-class semantic components (actions + menus)**: the native DSL previously covered only "view definition"; the opening method (action) was implicitly generated by Composition, and the mount location (menu) was entirely absent. These are now supplemented as two top-level semantic components:
   - `compositions[]` (already exists) → generates `ir.actions.act_window` / `client` (view-type openers, i.e. the mainstream way of "how it is opened").
   - `actions[]` (new) → non-view-type openers: `type: url` (`ir.actions.act_url`) / `type: server` (`ir.actions.server`), supplementing opening methods not bound to a view, such as URLs and server actions.
   - `menus[]` (new) → `ir.ui.menu` ("where it is mounted"): mounts actions onto the navigation tree; `action` points to a composition id / explicit action id / literal xml_id; `parent` points to a menu id / literal xml_id; **container menus (without `action`) are valid**, serving only as grouping parent nodes.
   - **Referential integrity (no silent degradation)**: `dsl_validate.check_menu_refs` verifies before generation that `menu.action` / `menu.parent` are not dangling (pointing to an unknown id that is not a literal xml_id raises `MENU_ACTION_DANGLING` / `MENU_PARENT_DANGLING` ERROR), so that menus pointing to non-existent actions are not generated. Structural validation (required fields/types) belongs to JSON Schema; referential integrity belongs to the IR validator — the two layers each have their own role.

9. **Three first-class registries for "customization" (§2.1)**: previously customization capabilities were hard-coded (only `viewType: custom`, only `kind: component` as a reference, and `actions[]` limited to url/server), making it impossible to declare arbitrary named types/elements/actions. These are now supplemented with three top-level registries, following **declare before reference**:
   - `viewTypes[]`: custom view types (type key → OWL component contract `className`/`template`/`tag`/`services`/`props`). Named reference via `binding.viewType`; Backend B generates the OWL trio + `ir.ui.view(type=<id>)` + `view_registry` + `ir.actions.client`, and the type key can enter `act_window.view_mode` directly.
   - `viewElements[]`: custom view elements (reference name → tag `tag` + `props` contract). Elements are referenced as `{ kind: "customElement", ref: <id>, props: {...} }` and expanded by the generator into tag nodes according to the registry; referential integrity and the required prop contract are enforced by `dsl_validate.check_registry_refs`.
   - `type: client` in `actions[]`: explicitly declares custom client actions (`tag`/`params`/`context`) → `ir.actions.client`, no longer only implicitly generated by Backend B.
   - **Boundary unchanged**: The DSL is responsible only for "definition + integration"; the JS business logic of OWL components still belongs to OWL (§0.7 item 7). Registries are contract declarations, not JS code generators; existing escape and reference mechanisms such as `raw`/`component` are retained.
   - **Compatibility**: unregistered `viewType: custom` + `custom: true` still synthesize an implicit registry entry under the legacy semantics (with the type key taken from view.id), so existing samples need no rewriting.

> Key corrections and evolution: (1) do not treat "standard/custom" as parallel DSLs; (2) `model` is a required binding at the View layer; (3) introduce Element and Composition; (4) one (model, viewType) is defined by **a set of views**, extended via **`inherit` inheritance**, with the merged result = the effective view for that view type; (5) **seam fix**: high-frequency advanced QWeb directives are promoted to first-class `Element`s, `raw` is lowered into the QWeb IR (without bypassing the pipeline) + QA `seam` warnings, restoring View as the single source; (6) **YAML established as the primary language** (declarative, readable, commentable).

---

## 1. Conceptual Layering

```mermaid
graph TD
  E["Element<br>(atom: field/group/button/<br>notebook/page/subview/component)"]
  E -->|composes| V["View<br>(single definition: model+viewType+element tree<br>may inherit another View)"]
  V -->|"set under the same model+type"| S["ViewTypeBinding<br>= a set of Views, linked via inherit"]
  S -. "inherit merge" .-> F["final result for that view type<br>(effective view)"]
  F -->|"inter-type composition"| C["Composition<br>(final screen: act_window/dashboard)"]
  Q["QWeb template sublanguage"] -. "serialize" .-> V
  O["OWL technical framework"] -. "build" .-> V
```

| Layer | Role | Is it a DSL object |
| :--- | :--- | :--- |
| **Element** | atomic structural unit, the smallest building block of a view | ✅ Yes (smallest unit) |
| **View** | single view definition (at the level of one `ir.ui.view` record) | ✅ Yes (binding unit) |
| **ViewTypeBinding** | a set of Views under (model, viewType), merged via inherit → the effective view for that type | ✅ Yes (type-level object) |
| **Composition** | combination of the effective views of multiple view types → screen | ✅ Yes (top-level object) |
| **QWeb** | template sublanguage; shared by both types | Yes (native to Odoo, reused rather than reinvented) |
| **OWL** | reactive component technical framework; custom types only | ❌ No (technical framework) |

---

## 2. Formal Model of the Unified View DSL (IR)

> **Note on the authoring language**: the following TypeScript types serve only as a **formal description** (clarifying discriminated unions and required/optional fields). The DSL's real authoring language is **YAML** (see `examples/*.yaml`), whose structure corresponds **one-to-one** with this IR (e.g. the `Element` discriminated union is distinguished by the `kind` field). JSON is also accepted by the loader (for compatibility), but documentation and samples always follow YAML.

```typescript
// ══ 1) Atomic unit: Element ══════════════════════════════
// Source alignment: the standard-view element vocabulary is authoritatively defined by Odoo 15 `odoo/addons/base/rng/*.rng`
// (common.rng shared; tree_view.rng=list; search_view.rng=search; notebook/page in form_view.rng).
// Custom views (OWL backend) do not consume RNG; they are serialized only via the §3 template sublanguage.
type Element =
  // —— Shared elements (common.rng: common to form/list/search) ——
  | { kind: "field";    name: string; widget?: string; string?: string; options?: Record<string,unknown>;
      invisible?: Expr; readonly?: Expr; required?: Expr; domain?: Expr; context?: Expr;
      groups?: string; colspan?: number; nolabel?: boolean; placeholder?: string;
      children?: Element[];                                  // RNG allows nested child elements in field
      extra?: Record<string,unknown> }                       // long-tail attributes (decoration-*/digits/filename…) → raw attr (§3.2)
  | { kind: "group";    string?: string; col?: number; name?: string; groups?: string; children: Element[] }
  | { kind: "button";   string: string; type: "object"|"action"|"special"; name?: string;
      icon?: string; invisible?: Expr; groups?: string; confirm?: string; context?: Expr;
      "aria-label"?: string; default_focus?: boolean }
  | { kind: "separator"; string?: string; colspan?: number; orientation?: string; name?: string; groups?: string }
  | { kind: "label";    for?: string; string?: string; colspan?: number; nolabel?: boolean; invisible?: Expr;
      class?: string; groups?: string; help?: string }                    // standalone label (implemented, attributes passed through key by key)
  | { kind: "div";      children?: Element[]; class?: string; string?: string; name?: string;
      groups?: string; invisible?: Expr; colspan?: number }               // general layout container (implemented, nestable)
  | { kind: "image";    name: string }                                   // common.rng <image name>
  | { kind: "html";     arch?: QWebArch }                                // common.rng <html> (including QWeb directives)
  | { kind: "newline";  }                                                // common.rng <newline/>
  // —— Type-specific elements (validator scopes them by viewType, see §6.5) ——
  | { kind: "notebook"; pages: Page[] }                                  // form only (form_view.rng)
  | { kind: "page";     string: string; children: Element[] }            // form only
  | { kind: "header";   children: Element[]; class?: string; groups?: string; invisible?: Expr }  // top bar for form/list (implemented)
  | { kind: "footer";   children: Element[]; class?: string; groups?: string; invisible?: Expr }  // bottom bar for form / dialog button area (implemented)
  | { kind: "filter";   name: string; string?: string; domain?: Expr; context?: Expr; date?: string; groups?: string } // search only
  | { kind: "searchpanel"; view_types?: string; children: Element[] }   // search only (search_view.rng)
  | { kind: "groupby";  name: string; expand?: boolean; children: Element[] } // list only (tree_view.rng, limited to field/button)
  | { kind: "control";  creates: { string: string; context: Expr }[] }   // list only (tree_view.rng, inline x2many creation)
  // —— Composition / custom ——
  | { kind: "subview";  viewRef: ViewRef }                  // embed another View (composition)
  | { kind: "component"; component: string; props?: Record<string,Expr> }  // custom: embedded component (directly reference an existing component)
  | { kind: "customElement"; ref: string; props?: Record<string,Expr>; children?: Element[] } // custom: reference a viewElements[] registry entry (§2.1)
  // —— Advanced QWeb directives: promoted to first-class elements to avoid falling back to raw (seam fix, see §3.1) ——
  | { kind: "if";        cond: Expr; children: Element[]; else?: Element[] }    // t-if / t-elif / t-else
  | { kind: "foreach";   expr: Expr; as: string; children: Element[] }          // t-foreach / t-as
  | { kind: "set";       var: string; value?: Expr; children?: Element[] }      // t-set / t-value (may also contain child nodes)
  | { kind: "slot";      name: string; fallback?: Element[] }                   // t-slot (custom view component composition)
  | { kind: "dynamicAttr"; attr: string; value: Expr|FString; mode?: "attr"|"f"|"map" } // t-att-* / t-attf-* / t-att
  | { kind: "call";      name: string; with?: Record<string,Expr>; block?: Element[] } // t-call named fragment (see fragments)
  // —— Escape hatch: only for extreme cases QWeb cannot cover; reason is required, and it is lowered into the QWeb IR (no pipeline bypass, see §3.1/§6.4) ——
  | { kind: "raw";       qweb: QWebArch; reason: string };          // escape hatch (last resort, QA flags a seam)

type Page = { string: string; children: Element[] };

// ══ 2) View: single definition (→ one ir.ui.view record) ════
type View = {
  id: string;                       // view identifier (→ ir.ui.view.xml_id)
  model: string;                    // required: bound Model
  viewType: ViewTypeRef;            // standard type name or custom type name
  name?: string;
  inherit?: string;                 // parent view: a layer id within this binding, or a literal external xml_id containing '.' (cross-module base view) → inherit_id
  mode?: "primary" | "extension";  // base layer = primary (default), slice layer = extension
  priority?: number;                // layer order (→ ir.ui.view.priority), merged in ascending order within the same binding
  elements?: Element[];             // primary only: the full set of elements
  patches?: Patch[];                // extension only: xpath/position incremental modifications to the parent arch
  fields?: FieldRef[];              // referenced model fields (for validation)
};
// Mutual-exclusion invariant: primary must not carry inherit/patches; extension must carry inherit and must not carry elements.
// The generator consumes only extension.patches; allowing elements would cause silent data loss, so it is forbidden at the contract layer.

type Patch = {
  xpath: string;                   // non-empty, locates a node in the parent arch
  position: "inside"|"after"|"before"|"replace"|"attributes";
  elements?: Element[];            // elements injected when position is not attributes (replace allows empty = delete the target node)
  attrs?: AttrPatch[];             // attributes to set only when position=attributes
};
type AttrPatch = { name: string; value?: string };
// position=attributes ↔ attrs (required, mutually exclusive with elements); all other positions ↔ elements (mutually exclusive with attrs).

type ViewRef = { id: string } | { model: string; type: string; name?: string };
type ViewTypeRef = string;         // "form" | "list" | "dashboard" | custom registry id

// ══ 2.1) Custom registries: three first-class declarations (declare before reference) ════
// Structural required/type checks belong to schema/$defs; cross-object referential integrity belongs to dsl_validate.check_registry_refs.
type CustomViewType = {
  id: string;                       // type key → ir.ui.view.type / act_window.view_mode / view_registry
  name?: string;
  className?: string;                // OWL component class name (when omitted, PascalCase is derived from id)
  template?: string;                 // QWeb template name (defaults to module.id)
  tag?: string;                      // ir.actions.client tag (defaults to module.id)
  services?: string[];               // explicitly declared, no implicit injection (§6.3)
  props?: string[];                  // component prop contract (goes into setup comments)
  description?: string;
};
type ViewElementProp = { name: string; required?: boolean; default?: unknown };
type CustomViewElement = {
  id: string;                        // DSL reference name (must not collide with a built-in kind)
  tag?: string;                      // tag name actually written into arch / QWeb (defaults to id)
  props?: ViewElementProp[];         // prop contract that must be satisfied at the reference site
  description?: string;
};
type CustomAction =
  | { id: string; type: "url";    url: string;  name?: string; target?: string }
  | { id: string; type: "server"; model: string; name?: string; code?: string; state?: string }
  | { id: string; type: "client"; tag: string;  name?: string;
      params?: Record<string,unknown>; context?: Expr; target?: string };

type Spec = {
  module: string;
  bindings: ViewTypeBinding[];
  viewTypes?: CustomViewType[];      // §2.1 custom view type registry
  viewElements?: CustomViewElement[]; // §2.1 custom view element registry
  compositions?: Composition[];
  actions?: CustomAction[];            // §2.1 including client custom actions
  menus?: Menu[];
};

// Conceptual-layer component contract (descriptive; the actual implementation follows the §2.1 registries)

type CustomType = {
  type: string;
  entry: { type: "client-action"; tag: string }
       | { type: "custom-view-mode"; name: string };
  component: ComponentContract;
  style?: boolean;
};
type ComponentContract = {
  name: string;
  props?: Record<string, PropSpec>;
  state?: Record<string, StateSpec>;
  services?: string[];  hooks?: HookSpec[];  events?: string[];
  slots?: string[];     a11y?: A11ySpec;
};

// ══ 3) ViewTypeBinding: a set of Views, inherit merged → the effective view for that type ══
type ViewTypeBinding = {
  model: string;
  viewType: ViewTypeRef;
  views: View[];                   // base(primary) + several extensions, linked via inherit
  fragments?: Fragment[];          // named reusable QWeb fragments (t-name equivalent), referenced by the element `call`; eliminates macro fallback to raw
  // Composition result = the effective arch after views are merged along the inherit chain (i.e. "the effective view for that view type")
};
type Fragment = { name: string; params?: string[]; children: Element[] };

// ══ 4) Composition: the effective views of multiple view types → the final screen ══
type Composition = {
  name: string;
  kind: "act_window" | "dashboard";
  model?: string;
  views: ViewTypeRef[];            // the multiple view types participating in the composition (each already an effective merged view)
  viewMode?: string;               // act_window: "list,form"
  layout?: LayoutSpec;             // dashboard: tabs/columns/grid
};
type LayoutSpec =
  | { type: "tabs";    tabs: { label: string; views: ViewTypeRef[] }[] }
  | { type: "columns"; columns: ViewTypeRef[] }
  | { type: "grid";    cells: ViewTypeRef[][] };
```

**IR semantic chain**: `Element` building blocks → `View` (single, may `inherit`) → `ViewTypeBinding` (set of views with the same model+type, **inherit merge = the effective view for that type**) → `Composition` (multiple types combined = screen). Intra-type `inherit` is Odoo's native mechanism for standard views; custom views implement the equivalent "effective view for that type" through component composition (see note in §5).

---

## 3. Template Sublanguage: QWeb Grammar (Shared by Both Types)

`Element` is serialized into QWeb nodes during generation (standard views go through Odoo semantic tags → internally converted to QWeb; custom views emit QWeb directly). The QWeb grammar, as a shared template sublanguage, is not restated or reinvented:

```ebnf
QWebDoc ::= Element*
Element ::= Tag [Attrs] (Element | Text | Directive)*
Attrs   ::= (StaticAttr | DynamicAttr | ControlAttr | BindingAttr)*
StaticAttr   ::= Name '="' Value '"'
DynamicAttr  ::= 't-att-' Name '="' Expr '"' | 't-att' '="' MapExpr '"' | 't-attf-' Name '="' FString '"'
BindingAttr  ::= 't-esc' '="' Expr '"' | 't-out' '="' Expr '"' | 't-field' '="' FieldRef '"' ['t-options' '="' OptMap '"']
ControlAttr  ::= 't-if' '="' Expr '"' | 't-elif' '="' Expr '"' | 't-else'
               | 't-foreach' '="' Expr '"' 't-as' '="' Var '"'
               | 't-set' '="' Var '"' ('t-value' '="' Expr '"' | Text)
               | 't-call' '="' TplName '"' ['t-call-block']
Directive    ::= 't-name' '="' TplName '"' | 't-debug' | 't-log' '="' Expr '"' | 't-translation' | 't-js' '="' Expr '"'
```

**Grammar ironclad rules (enforced for both types)**: the root of a server-side template is implicitly determined by the view type; the root of a client-side template must have `t-name`; control flow goes only through attribute positions; user-controllable data must always use `t-esc`/`t-field`, and `t-out` is limited to trusted backends.

### 3.1 Advanced QWeb Coverage and the Escape Hatch (Seam Fix)

**Problem**: in the early design, frequent advanced QWeb patterns (`t-if`/`t-foreach`/`t-set`/`t-call`/`t-slot`/dynamic attributes) were not first-class DSL elements, forcing authors to fall back to `raw` QWeb; and if `raw` did not go through the pipeline, it broke View's "single source of truth" — inheritance, composition, and validation all failed to apply to it, producing a hybrid seam of "DSL view + native arch".

**The fix = three principles**:

1. **First-class status for high-frequency directives (covering the seam)**: `if` / `foreach` / `set` / `slot` / `dynamicAttr` / `call` are directly `Element` kinds, on the same level as `field`/`group`. 90% of authors' "advanced" needs are solved within the declarative surface, with no need for `raw`. The `macro`/`t-call` equivalent is implemented via `ViewTypeBinding.fragments[]` (named fragments) + the element `call`, enabling reuse without fallback.

2. **`raw` lowered into the QWeb IR (containing the seam, without bypassing)**: `raw` no longer "bypasses" the generation pipeline; instead it is **lowered to a `RawNode` inside the QWeb IR**, sharing the same serialization/inheritance/composition/validation path as first-class elements. `raw` must carry `reason: string` (explaining why the DSL cannot express it), otherwise validation rejects it. Thus the "single source of truth" is restored — View is always the only fact, whether a node is declarative or passed through.

3. **QA seam warning (forcing a return to the declarative)**: the validator reports a `seam` level warning (not pass) for **every `raw`**. The goal: the number of `raw`s in standard views → 0; `raw` in custom views is limited to extreme cases where the DSL truly has no corresponding element. Every `raw` should trigger a retrospective on "can we add a new Element kind?".

**Two-layer lowering pipeline (key)**: `DSL Element` → `QWeb IR` (including `RawNode`) → `XML`. All nodes (declarative and `raw`) first converge on the QWeb IR, then are serialized uniformly; inheritance/composition merging is done at the QWeb IR layer, so fragments passed through by `raw` are also correctly merged by the inherit chain and Composition, no longer drifting outside the system.

```ebnf
QWebIR       ::= Node*
Node         ::= DeclNode | RawNode                 // declarative node or escape node, at the same layer
RawNode      ::= { kind: "raw"; qweb: QWebArch; reason: string }   // reason is required
DeclNode     ::= Field | Group | If | Foreach | Set | Slot | Call | DynamicAttr | ...
```

### 3.2 Element Vocabulary Aligned with Odoo 15 RNG (Authoritative Source)

The legal set of elements for standard views is **authoritatively defined solely by `odoo/addons/base/rng/*.rng`**; the DSL does not invent nodes of its own. File-by-file alignment has been completed:

| RNG file | Elements provided | DSL mapping |
| :--- | :--- | :--- |
| `common.rng` | `field` (with ~40 optional attributes + nestable child elements), `group`, `button`, `separator`, `label`, `image`, `html`, `newline`, `xpath` (overload) | shared `Element` body; `xpath`/`overload` map to `Patch` (`position` before/after/inside/replace/attributes + nested `attribute`) |
| `tree_view.rng` | `tree`/`header`/`control`/`create`/`groupby` | `header` (shared), `control`/`groupby` (list only) |
| `search_view.rng` | `search`/`searchpanel`/`filter` | `searchpanel`/`filter` (search only) |
| `form_view.rng` (not included in this directory, per Odoo 15 standard) | `form`/`sheet`/`notebook`/`page`/`header` | `notebook`/`page` (form only) |

**Long tail of attributes and `extra` containment**: RNG's `field` and others contain many low-frequency attributes (`decoration-*`, `digits`, `filename`, `states`, `password`, `statusbar_visible`…). The DSL lists only the high-frequency items (`name`/`widget`/`string`/`invisible`/`readonly`/`required`/`domain`/`context`/`groups`/`colspan`/`nolabel`/`placeholder`) as first-class fields; everything else goes through `field.extra: Record<string,unknown>`, which the generator **lowers key by key into raw attribute nodes** — this is an "attribute-level" narrow seam (still inside the QWeb IR, subject to validation and merging), layered separately from the "node-level" `raw` escape hatch. Goal: `extra` usage < total demand for advanced attributes, and any `extra` key that appears frequently should flow back into a first-class field.

**`groups` access control**: `field`/`group`/`button`/`separator`/`label`/`filter` all carry `groups?` (RNG `access_rights`); the generator emits `@groups` verbatim, and the DSL does not reinterpret permission semantics.

---

## 4. Compilation Backend A: Standard View / ViewTypeBinding / Composition → Server Side

**View (standard, single)**: `View{ id, model, viewType:standard, elements[] }` → one `ir.ui.view` record (arch serialized from `elements`). `inherit`/`mode`/`patches` map directly to Odoo inheritance fields.
**ViewTypeBinding (standard)**: the **collection of views** under the same (model, type) → **multiple `ir.ui.view` records** (base=primary, the rest=extension + `inherit_id` + xpath). **The Generator does not pre-merge** — this set of records is handed to the Odoo runtime to merge along the inherit chain, producing "the effective view for that view type".
**Composition (act_window)**: `Composition{ kind:"act_window", model, views:[list,form] }` → `ir.actions.act_window` (`res_model`, `view_mode="list,form"`, with each view type's effective view associated via `ir.actions.act_window.view`).

```mermaid
graph LR
  S["ViewTypeBinding<br>views[] + inherit"] --> R["multiple ir.ui.view<br>(primary+extension)<br>merged by Odoo runtime via inherit"]
  R -.->|"effective view for that view type"| F["Effective View"]
  C["Composition act_window<br>views: viewType[]"] --> A["ir.actions.act_window<br>(view_mode)"]
```

**Validation (inheritance-specific)**: the inherit chain must converge to one primary base (or one external base view containing `.`); no cycles; `model` and `viewType` are valid; `fields` belong to `model`. Of these, "whether the xpath target exists / whether a field belongs to the model" requires the Odoo runtime; the offline validator only marks `NEEDS_ODOO_ENV`.

### 4.1 Inherited Layer Stack / Slices (Layered inheritance)

`ViewTypeBinding.views[]` is not an unordered set but an **ordered inheritance layer stack** — the core concept by which this repository makes Odoo view inheritance explicit and orchestratable:

| Layer | mode | Content | Generator output |
| :-- | :--- | :--- | :--- |
| Layer 0 (base layer / base) | `primary` | full `elements` | `ir.ui.view` (no `inherit_id`, arch = root view) |
| Layer k>0 (slice layer / slice) | `extension` | `inherit` + `patches` | `ir.ui.view(mode=extension, inherit_id=…, arch=<data><xpath…/></data>)` |

Three invariants:

1. **Layer 0 is always the base layer**; a slice layer's `inherit` points to a **preceding layer** (a layer with a smaller index in the stack), so the chain is naturally acyclic and necessarily convergent. Slices are applied in ascending `priority` order, automatically maintained by the designer as `16 + layer index` — reordering in the UI adjusts the merge order.
2. **The root of a slice can be an external base view**: `inherit` may be written as a literal xml_id containing `.` (e.g. `sale.view_order_form`). In that case the entire binding can have **no primary** (an inheritance-only module), and the generator directly emits `<field name="inherit_id" ref="sale.view_order_form"/>`; the validator skips the existence check for the external reference and marks `EXTERNAL_BASE_VIEW`. This covers many real Odoo modules that "only do inheritance extensions".
3. **A slice carries only increments**: `patches` is the sole content source for a slice, and `elements` is forbidden by contract (otherwise the generator would silently discard it). `position=attributes` goes with `attrs`, all other positions go with `elements`, and the two are mutually exclusive; `replace` allows empty `elements`, meaning deletion of the target node.

**Effective view**: `base arch ⊕ all descendant slices` (applied along the inherit chain in ascending priority order). **The generator does not pre-merge**: what it produces is a set of layer records, and merging belongs to the Odoo runtime; the designer only offers "preview along the chain / full overlay preview" and does not produce a merged final artifact.

**Locator key constraint**: a slice's `patch.xpath` must use `@name` as the locator key. `@string` is a translatable and repeatable display label (two `<group string="Main Information">` are perfectly legal), and `@for` may also repeat; both may match multiple nodes; structural containers without a `name` do not get an auto-generated xpath and should instead use an internal field as an anchor (e.g. `//field[@name="partner_id"]/..`) written by hand by the author. See §6.6.

**Division of validation responsibilities**: structure (mode mutual exclusion, patch structure, position mutual exclusion, non-empty xpath) → `schema/`; cross-layer references and elements inside slices (unique ids, inherit target exists/no cycles, unknown kind/scope/raw/extra) → `validator/dsl_validate.py`; arch syntax → `rng_validate.py`; xpath targets and field ownership → Odoo runtime.

---

## 5. Compilation Backend B: Custom View / ViewTypeBinding / Composition → OWL Component Artifacts

**View (custom, single)**: `View{ model, viewType: custom, elements[] }` → OWL `.js` + `.xml` (QWeb template, serialized from `elements`) + `.scss`, with **type↔model registration**.
**ViewTypeBinding (custom)**: the set of views under the same (model, customType), whose "inherit merge" semantics map to **component composition** — the base component provides the skeleton and `slots`, and extension views implement "the effective view for that custom type" with additional composable components / slot overrides (Owl templates have no xpath inheritance, so composition replaces row-level merging).
**Composition (dashboard)**: `Composition{ kind:"dashboard", views:[...] }` → a layout component embeds the already-generated effective-view components of multiple view types according to `layout` (tabs/columns/grid).

```mermaid
graph LR
  S["ViewTypeBinding custom<br>views[]"] --> M["component composition<br>(base + extension components/slots)"]
  M -.->|"effective view for that custom type"| F["Effective Component"]
  C["Composition dashboard<br>views: viewType[]"] --> D["dashboard layout component<br>embeds effective views of multiple types"]
```

**Generation rules (hard constraints)**: `*.js` forbids `get xxx()` (use `useState`/`useCompute`), forbids the `patch` framework, and requires explicit `services` declarations; `*.xml` automatically carries `t-att-aria-*`; registration must not unilaterally change the global `assets` bundle. Custom view props come from the action context / env services, and `model` determines "which model to display".

---

## 6. Constraints, Anti-patterns, and QA Gates

### 6.1 Occam's Red Lines (Entities Newly Introduced by This Specification)
- ✅ Allowed: the four-layer DSL (**Element / View / ViewTypeBinding / Composition**) + the shared QWeb template sublanguage.
- ❌ Forbidden: treating "standard/custom" as parallel DSLs; `model` being optional; stopping at a single View without modeling "the inherit merge of a set of views"; wrapping another general-purpose view DSL on top of QWeb (except for the §4 batch scenario); expanding custom types into a front-end full-stack DSL.

### 6.2 Accessibility as DSL-Level Annotations (A1–A9, Throughout All Four Layers)
- **A1** Semantic priority: generate `<button>`/`<a>`/`<label>`, never a clickable `<div t-on-click>`.
- **A2** icon buttons carry `t-att-aria-label`; **A3** dialogs have `Esc` + focus trap; **A6** status does not rely on color; **A8** inputs have a real `<label for>`.
- Custom components/elements lacking a11y annotations are reported as **incomplete (not pass)** at the QA gate.

### 6.3 Security Red Lines
- QWeb user-controllable data must use `t-esc`/`t-field`; `t-out` is limited to trusted backends.
- Custom view `services` calls must be explicitly declared (bound to `ComponentContract.services`).

### 6.4 Escape Hatch and Seam Gates (QA Implementation of §3.1)
- **`raw` must carry `reason`**: a `raw` without `reason` is immediately judged **ERROR** (rejecting "lazy pass-through").
- **`raw` must be lowered into the QWeb IR**: the Generator must not concatenate `raw` directly into the final XML without passing through the QWeb IR layer; doing so is treated as a pipeline bypass and judged **ERROR**.
- **Seam warning**: every `raw` node reports a `seam` level warning. **Target number of `raw`s in standard views = 0**; `raw` in custom views is limited to extreme cases where the DSL truly has no corresponding element.
- **`call`/`fragments` convergence check**: `call.name` must have a corresponding `Fragment`; an undefined fragment is judged **ERROR** (replacing the drift of "hand-written t-call strings").

### 6.5 Element Scoping and Final RNG Review (Grounding Implementation)

- **Type scoping**: the validator limits element kinds by `viewType`, forbidding cross-type misuse: **`notebook`/`page` form only**; **`filter`/`searchpanel` search only**; **`groupby`/`control` list/tree only**; `header` limited to form/list; `footer` form only. Out-of-scope usage is judged **ERROR**.
- **`header`/`footer` structural position** (arch ordering constraint): both may appear only in the **view root `elements`**, and must not be nested into group/notebook/patch; at most one of each per view; `header` must be item 0 of the root `elements` and `footer` must be the last item. Violations are reported by the IR validator as `ELEMENT_STRUCTURE` (ERROR), avoiding the production of an arch that Odoo RNG would reject.
  - Slice `patches[].elements` are not subject to the position constraint: they are injected by xpath into a specified position in the parent arch, and positional semantics belong to xpath/position.
  - Reverse conversion: `sheet` remains a pure layout container (expanded through); `header`/`footer`/`div`/`label` **are retained as structured elements** (the attributes and child nodes of top/bottom bars, layout blocks, and labels are no longer lost). `div`'s `children` are always emitted (including empty arrays), ensuring lossless structure on forward regeneration.
- **Final RNG review**: the final `arch` generated for a standard view **must** pass the corresponding `*.rng` (form→`form_view.rng`, list→`tree_view.rng`, search→`search_view.rng`). It is recommended that the validator reuse Odoo's RNG (or an equivalently generated validator) as the **ultimate authority** for a "legal arch"; this DSL's IR-level checks are a pre-screening step and do not replace RNG.
- **`extra` key review**: every key of `field.extra` must exist in the target RNG's `field` attribute set; an unknown key is judged **ERROR** (preventing spelling drift, e.g. `decoation-danger`).

### 6.6 Slice Layer Gates (QA Implementation of Layered inheritance)

- **No silent degradation**: when `inherit` is neither a layer id within this binding nor a literal external xml_id containing `.`, the generator must judge **ERROR** and must not emit an extension record without `inherit_id`.
- **No silent data loss**: an extension carrying `elements` or a primary carrying `patches` are both judged **ERROR**; the generator consumes only `patches`, and any content that would be ignored must first be rejected at the contract/IR layer.
- **Elements inside slices held to the same standard as the main view**: `patches[].elements` must likewise pass the four checks `ELEMENT_UNKNOWN_KIND` / `ELEMENT_SCOPE_VIOLATION` / `RAW_MISSING_REASON` / `EXTRA_KEY_UNKNOWN` — slices are not a validation blind spot.
- **position and payload are mutually exclusive**: `attributes` accepts only `attrs` (≥1 item with `name`); `inside/after/before/replace` accept only `elements`; `xpath` is non-empty. Mixing them is judged **ERROR**, and an empty patch (other than `replace`) is judged **WARNING**.
- **Locator key uniqueness (`PATCH_XPATH_UNSTABLE`)**: `patch.xpath` may locate only by `@name`; `@string` / `@for` are forbidden. `string` is translatable and repeatable, and `for` may also repeat; both may match multiple nodes, undermining the predictability of slices. Containers without a `name` (group/page/notebook/…) do not get an auto-generated xpath: the designer gives a hint and guides the author to use an internal field as an anchor; on reverse conversion, existing `@string` xpaths are preserved verbatim but explicitly warned about.
- **Layer stack convergence**: view ids are unique; there is exactly one primary, or all slices converge to an external base view; inherit targets exist, form no cycle, and point to a preceding layer.

### 6.7 Custom Registry Gates (QA Implementation of §2.1)

- **Declare before reference, no silent degradation**: if `binding.viewType` is neither an Odoo standard type nor the compatibility literal `custom`, it **must** be registered in `viewTypes[]`, otherwise `CUSTOM_TYPE_UNREGISTERED` (ERROR) is reported — preventing a misspelled type name from being generated as a standard view with invalid arch.
- **Referential integrity**: the `ref` of `{kind: customElement, ref}` must match an id in `viewElements[]`, otherwise `CUSTOM_ELEMENT_UNREGISTERED` (ERROR) is reported; registry entry ids are unique and must not collide with a built-in `kind` or a standard view type.
- **props contract**: the reference site must provide every prop marked `required: true` in the registry entry (those with a `default` are filled in by the generator), and an unknown prop is judged ERROR; the generator writes props into tag attributes key by key without silent discarding.
- **Custom actions**: `actions[].type=client` must carry a non-empty `tag` (which may reference `viewTypes[].tag` or be a literal tag containing `.`); the generator produces `ir.actions.client` (`tag`/`params`/`context`) without rewriting the global assets bundle.
- **Unused declarations**: a registry entry not referenced by any binding / element reports `CUSTOM_*_UNUSED` (WARNING), prompting cleanup without blocking generation.
- **Reverse conversion**: arch tags matching `viewElements[].tag` are reversed to `customElement + ref`; the registries themselves cannot be inferred from arch, so the reverse output requires manually restoring `viewTypes[]` / `viewElements[]` (consistent with the existing known limitation for `compositions/actions/menus`).

---

## 7. Reference Samples

> For a complete end-to-end sample of the three custom registries (§2.1), see `examples/custom_registry.yaml` (`viewTypes[]` / `viewElements[]` / `actions[].type=client`); for full-chain regression, see `tests/test_custom_registry.py`; for designer orchestration, see `./designer.md`.

### 7.1 ViewTypeBinding: A Set of Views Merged via inherit into the Effective View for That Type (Standard, Backend A)
```yaml
viewTypeBinding:
  model: stock.move
  viewType: form
  views:
    - id: stock_move_form_base
      mode: primary
      elements:
        - group: { children: [ { field: { name: product_id } }, { field: { name: quantity } } ] }
        - field: { name: state }
    - id: stock_move_form_ext
      inherit: stock_move_form_base
      mode: extension
      patches:
        - xpath: "//field[@name='state']"
          position: after
          elements: [ { button: { string: "Validate", type: object, name: action_validate } } ]
```
Generates two `ir.ui.view` records (base primary + extension inherit_id=base); the Odoo runtime merges the button into the form — **the merge of this set of views = the effective view for that form type**. The validator checks that the inherit chain converges, the xpath target exists, and the fields belong to `stock.move`.

### 7.2 Composition: Multiple View Types Combined into the Final Screen
```yaml
composition:
  name: "Stock Operations Console"
  kind: act_window
  model: stock
  viewMode: "list,form"
  views: [list, form]          # each is the effective view of (stock.move, list)/(stock.move, form)
---
composition:
  name: "Inventory Dashboard"
  kind: dashboard
  layout: { type: tabs, tabs: [
    { label: "Overview", views: [dashboard] },
    { label: "Moves",    views: [list] }
  ]}
```

### 7.3 Custom View (Backend B: custom type + bound model → OWL component)
```yaml
view:
  id: stock_dashboard_view
  model: stock
  viewType: dashboard
  elements:
    - component: { component: KpiCard, props: { metric: "stock.value" } }
viewType:                              # custom type definition (once)
  type: dashboard
  entry: { type: client-action, tag: stock.dashboard }
  component: { name: StockDashboard, props: { context: Object }, services: [rpc], a11y: { role: main } }
  style: true
```
Generates `stock_dashboard.js` (OWL component) + `.xml` (QWeb) + `.scss` + type↔model registration.

### 7.4 Advanced QWeb First-Class Elements (No raw Seam): Conditions / Loops / Variables / Reusable Fragments / Component Slots

```yaml
viewTypeBinding:
  model: sale.order
  viewType: form
  fragments:                                    # named fragments (t-name equivalent) → reused by element call
    - name: amount_badge
      params: [value]
      children: [ { set: { var: warn, value: "value > 1000" } },
                  { if: { cond: "warn", children: [ { label: { string: "High" } } ] } } ]
  views:
    - id: sale_form_adv
      mode: primary
      elements:
        - foreach: { expr: "record.order_line", as: "line", children: [   # t-foreach
            { if: { cond: "line.price_subtotal > 0", children: [
                { field: { name: "price_subtotal" } } ] } } ] }
        - set: { var: total, value: "record.amount_total" }               # t-set / t-value
        - call: { name: amount_badge, with: { value: "total" } }          # t-call fragment
        - component: { component: KpiCard, props: { metric: "total" } }   # custom: component
        - slot: { name: footer_extra, fallback: [ { button: { string: "Print", type: action } } ] }  # t-slot
```

All of the above are declarative first-class elements with **zero `raw`**. The generator lowers them to QWeb IR (including the corresponding `t-if`/`t-foreach`/`t-set`/`t-call`/`t-slot` nodes) and then serializes; the inheritance chain and Composition merge normally at the QWeb IR layer. Only when encountering extreme QWeb for which the DSL truly has no corresponding kind (such as a custom `t-js` script or special `t-translation`) is `raw{qweb, reason}` used, with QA flagging a `seam` warning.

---

## 8. Implementation Priorities and "What We Will Not Do"

**Do first (low investment, high convergence):**
1. This specification now takes the project `odoo-view-dsl/` as its authoritative home (co-located with the `oview/` implementation in the same repository). If retrieval via `odoo-ux-expert` is needed, simply add a references pointer (KBAC compliant, not auto-loaded, avoiding drift between the specification and the implementation).
2. Using `validator/` as the base (vendored from `odoo-qweb-diagnostics`), implement **Element / View / ViewTypeBinding / Composition IR parsing + static validation** (validity of model/type, inherit chain convergence without cycles, xpath target existence, field ownership, missing a11y, reachability of view types referenced by Composition).

**Do next (as needed):**
> Note: the G1 generator has been implemented in a **separate project** `/Users/jeffery/Downloads/odoo-view-dsl` (package `oview`: Backend A/B + `pipeline`; end-to-end self-tested, covering G1 and G3 of §9); this project does not reimplement it.

3. Backend A generator (View → `ir.ui.view`; ViewTypeBinding → set of primary+extension records; Composition → `ir.actions.act_window`).
4. Backend B generator (custom View → OWL component; ViewTypeBinding → component composition; Composition(dashboard) → layout component).
5. Enable the batch Authoring Spec when multiple view types of the same model recur.

**Explicitly not doing (Occam):**
- Do not invent new syntax for QWeb; do not mistake the OWL framework for a DSL; do not expand custom types into a front-end full-stack DSL; do not introduce an Authoring layer for one-off standard views.

---

## 9. Completeness Audit and Known Gaps

**Overall judgement**: the conceptual model (four layers + QWeb/OWL support) has achieved **closed-loop completeness**; however, end-to-end implementation and several Odoo semantic details remain **incomplete**. The goal of the DSL is not to be "Turing-complete over all of QWeb/Odoo", but to "cover ~90% of declarative views + contain extreme cases through controlled narrow seams (extra / raw)".

### 9.1 Complete (Can Be Enforced as Constraints)
- **Closed-loop four-layer conceptual model**: Element → View (with inherit) → ViewTypeBinding (inherit merge = effective view for the type) → Composition (multiple types = screen).
- **Element vocabulary aligned with Odoo 15 RNG** (common/tree/search): restores missing native nodes, scopes elements by view type, `groups` access control, `extra` containment of the attribute long tail.
- **inherit merge model**: primary+extension + xpath/position/attributes, equivalent to RNG `overload`.
- **First-class advanced QWeb + `raw` lowered into QWeb IR + seam warnings** (§3.1/§6.4).
- **Static validation chain**: `validator/dsl_validate.py` (IR pre-screening) + `validator/rng_validate.py` (final RNG review) implement authoritative structural validation of arch.

### 9.2 Known Gaps (by Severity)

**P0 — Blocking end-to-end usability**
- **G1 DSL→arch / DSL→OWL generators not implemented**: authors write DSL but get no artifacts, and the chain breaks after "validation". Items 3 and 4 marked "do next" in specification §8 have not yet landed. Lowering tools need to be implemented: standard backend `DSL→QWeb IR→arch`; custom backend `DSL→OWL .js/.xml (still QWeb)/.scss + registration`.
- **G2 two classes of checks requiring the Odoo runtime are not connected to ORM**: whether a field belongs to `model` and whether the xpath target exists are currently only marked `NEEDS_ODOO_ENV` (validator/dsl_validate.py), with no Odoo introspection connected.

**P1 — Semantic completion**
- **G3 Composition layer incomplete**: missing explicit `view_ids` binding for `ir.actions.act_window` (overriding `view_mode`), `search_view_id`, `target` (new/inline/fullscreen), `domain`/`context`/`limit`, and `priority` selection semantics (priority among multiple primaries with the same model+type).
- **G4 incomplete view type coverage**: missing `gantt`/`cohort`/`map`; `kanban`'s `templates` mechanism and `qweb` report views only have shallow column names, with type-specific elements not modeled.
- **G5 view-level access control missing**: `groups` applies only at element level (corresponding to RNG element attributes), with no View / ViewTypeBinding-level `ir.ui.view.groups_id`.

**P2 — Long-tail polish**
- **G6 view-type-specific high-frequency configuration fields lowered into `extra`**: list's `editable`/`decoration-*`/`optional`, graph's `type`/`stacked`, calendar's `date_start`/`date_stop`/`color`/`mode`, etc. should be promoted to first-class fields rather than `extra`.
- **G7 i18n not modeled**: translation of a `field`'s `string`/`help`/`selection` and the `arch_db` strategy are not expressed in the DSL.
- **G8 cross-type consistency validation for Composition missing**: whether every `view_type` has a corresponding `ViewTypeBinding` is not validated.

### 9.3 Implementation Recommendations (Connecting with §8)
1. **First address G1 (the generators)** — this is the switch for "whether the DSL really works"; only after implementation does `dsl_validate` (pre-screening) → generate arch → `rng_validate` (final review) form a complete chain.
2. **Next address G3 / G5** (Composition semantics + view-level groups), so that the "screen-level" description aligns with all `act_window` fields.
3. G2 requires an Odoo environment; it is recommended to run it as a separate hook in the Odoo runtime, without blocking the offline chain.

---

*This specification now takes the independent project `odoo-view-dsl/` as its authoritative home: the specification document (`./dsl_qweb_owl_specification.md`), the generators (`oview/`), the validator (`validator/`), and the samples (`examples/`) co-exist in the same repository, keeping the specification and implementation aligned as a single source of truth.*
