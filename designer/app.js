/* Odoo View DSL · Designer prototype (canvas)
 * Three columns: left = toolbox (model/fields panel), center = canvas (WYSIWYG, simulating an Odoo view), right = inspector + DSL.
 * Role: compile user intent into DSL (contract = schema/dsl_schema.json). No QWeb output;
 * Conversion is performed by the Python pipeline oview.pipeline.
 *
 * A model definition (model def) is required context for intent compilation:
 *   model def -> know which fields exist and their types -> place fields and control their display.
 * Model definitions live only in the Designer (UI context) and are not written into the DSL output.
 *
 * Canvas simulation: the center column renders DOM structures and appearance close to real Odoo views
 * (.o_form_view / .o_form_sheet / .o_group / .o_field_widget / .o_notebook /
 *  .o_form_statusbar, etc.); see odoo.css in the same directory for styles (approximate Community light theme).
 */
(function () {
  "use strict";

  const I18N = window.DSL_DESIGNER_I18N;
  const t = I18N.t;

  // ── kind definitions ──
  const KIND_DEFS = {
    field:       { req: ["name"], opt: ["string", "widget", "options", "colspan", "invisible", "readonly", "required", "domain", "context", "groups"], children: false },
    group:       { children: true, opt: ["string", "col", "colspan"] },
    header:      { children: true, opt: ["class", "groups", "invisible"] },
    footer:      { children: true, opt: ["class", "groups", "invisible"] },
    notebook:    { children: true },
    page:        { children: true, opt: ["string"] },
    button:      { req: ["string"], opt: ["type", "name", "icon", "groups"] },
    separator:   { opt: ["string"] },
    label:       { opt: ["string", "for", "class", "groups", "invisible", "colspan", "nolabel"] },
    div:         { children: true, opt: ["class", "string", "groups", "invisible", "colspan", "name"] },
    filter:      { req: ["name"], opt: ["string", "domain", "context", "groups"] },
    subview:     { opt: ["view_type", "mode", "ref"] },
    component:   { req: ["name"], opt: ["props", "className", "services"] },
    "if":        { req: ["cond"], children: true, opt: ["groups"] },
    foreach:    { req: ["expr", "as"], children: true, opt: ["groups"] },
    set:        { req: ["name", "value"] },
    slot:       { opt: ["name"] },
    call:       { req: ["name"], opt: ["args"] },
    dynamicAttr:{ req: ["attr", "value"], opt: ["mode"] },
    raw:        { req: ["qweb", "reason"] },
    customElement: { req: ["ref"], opt: ["props"] },
  };
  const KINDS = Object.keys(KIND_DEFS);
  const PATCH_POSITIONS = ["inside", "after", "before", "replace", "attributes"];
  const VIEW_TYPES = ["form", "list", "tree", "search", "graph", "pivot", "calendar", "activity", "dashboard",
    "kanban", "gantt", "cohort", "map", "custom"];
  const CONTAINER_KINDS = ["group", "div", "header", "footer", "notebook", "page", "if", "foreach"];
  // ── Three custom registrations (§2.1): viewTypes[] / viewElements[] / actions[] ──
  const STANDARD_TYPES = VIEW_TYPES.filter((vt) => vt !== "custom");
  function customTypeIds() { return (state.viewTypes || []).map((td) => td.id).filter(Boolean); }
  function isCustomVType(vt) { return vt === "custom" || customTypeIds().indexOf(vt) >= 0; }
  function viewTypeDef(id) { return (state.viewTypes || []).find((d) => d.id === id) || null; }
  function viewElementDef(id) { return (state.viewElements || []).find((d) => d.id === id) || null; }
  function parseNameList(s) { return String(s || "").split(/[,，\s]+/).map((x) => x.trim()).filter(Boolean); }
  // Order-sensitive structural bars of the arch: only the first / last root element, at most one each
  const STRUCTURE_KINDS = ["header", "footer"];
  const STRUCTURE_SCOPE = { header: ["form", "list"], footer: ["form"] };

  // ── Model registry ──
  const modelRegistry = {};
  function loadModelDefs(input) {
    const add = (d) => { if (d && typeof d.name === "string" && Array.isArray(d.fields)) modelRegistry[d.name] = d; };
    if (Array.isArray(input)) input.forEach(add);
    else if (input && typeof input === "object") {
      if (input.name && Array.isArray(input.fields)) add(input);
      else for (const k in input) add(input[k]);
    }
  }
  function getModel(name) { return modelRegistry[name] || null; }
  function fieldOf(modelDef, name) { return modelDef ? modelDef.fields.find((f) => f.name === name) || null : null; }

  const WIDGETS = {
    char: ["text", "email", "url", "phone", "password"], text: ["text", "html"], boolean: ["boolean", "boolean_toggle"],
    integer: ["integer", "handle", "priority"], float: ["float", "percentage", "progressbar"], monetary: ["monetary"],
    date: ["date"], datetime: ["datetime"], selection: ["selection", "radio", "statusbar"],
    many2one: ["many2one", "many2one_avatar", "many2one_button"], one2many: ["one2many", "list", "kanban", "form"],
    many2many: ["many2many", "many2many_tags", "many2many_binary", "kanban"], binary: ["binary", "image", "pdf_viewer"],
  };
  function widgetSuggestions(type) { return WIDGETS[type] || []; }

  const SAMPLE_MODELS = {
    "res.partner": {
      name: "res.partner", label: t("demo.resPartner.label"),
      fields: [
        { name: "name", type: "char", string: t("demo.resPartner.name"), required: true },
        { name: "email", type: "char", string: t("demo.resPartner.email"), widget: "email" },
        { name: "phone", type: "char", string: t("demo.resPartner.phone"), widget: "phone" },
        { name: "website", type: "char", string: t("demo.resPartner.website"), widget: "url" },
        { name: "is_company", type: "boolean", string: t("demo.resPartner.isCompany") },
        { name: "active", type: "boolean", string: t("demo.resPartner.active") },
        { name: "category_id", type: "many2many", string: t("demo.resPartner.categoryId"), relation: "res.partner.category" },
        { name: "company_id", type: "many2one", string: t("demo.resPartner.companyId"), relation: "res.company" },
        { name: "country_id", type: "many2one", string: t("demo.resPartner.countryId"), relation: "res.country" },
        { name: "street", type: "char", string: t("demo.resPartner.street") },
        { name: "city", type: "char", string: t("demo.resPartner.city") },
        { name: "zip", type: "char", string: t("demo.resPartner.zip") },
        { name: "comment", type: "text", string: t("demo.resPartner.comment") },
        { name: "customer_rank", type: "integer", string: t("demo.resPartner.customerRank") },
        { name: "credit_limit", type: "monetary", string: t("demo.resPartner.creditLimit"), relation: "res.currency" },
        { name: "create_date", type: "datetime", string: t("demo.resPartner.createDate") }
      ]
    },
    "sale.order": {
      name: "sale.order", label: t("demo.saleOrder.label"),
      fields: [
        { name: "name", type: "char", string: t("demo.saleOrder.name"), readonly: true },
        { name: "partner_id", type: "many2one", string: t("demo.saleOrder.partnerId"), relation: "res.partner", required: true },
        { name: "company_id", type: "many2one", string: t("demo.resPartner.companyId"), relation: "res.company" },
        { name: "date_order", type: "datetime", string: t("demo.saleOrder.dateOrder") },
        { name: "validity_date", type: "date", string: t("demo.saleOrder.validityDate") },
        { name: "state", type: "selection", string: t("demo.saleOrder.state"), readonly: true, selection: [["draft", t("demo.state.draft")], ["sent", t("demo.state.sent")], ["sale", t("demo.saleOrder.label")], ["done", t("demo.state.done")], ["cancel", t("demo.state.cancel")]] },
        { name: "user_id", type: "many2one", string: t("demo.saleOrder.userId"), relation: "res.users" },
        { name: "pricelist_id", type: "many2one", string: t("demo.saleOrder.pricelistId"), relation: "product.pricelist" },
        { name: "order_line", type: "one2many", string: t("demo.saleOrder.orderLine"), relation: "sale.order.line" },
        { name: "note", type: "text", string: t("demo.saleOrder.note") },
        { name: "client_order_ref", type: "char", string: t("demo.saleOrder.clientOrderRef") },
        { name: "amount_total", type: "monetary", string: t("demo.saleOrder.amountTotal"), readonly: true, relation: "res.currency" }
      ]
    },
    "sale.order.line": {
      name: "sale.order.line", label: t("demo.saleOrderLine.label"),
      fields: [
        { name: "sequence", type: "integer", string: t("demo.saleOrderLine.sequence") },
        { name: "name", type: "text", string: t("demo.saleOrderLine.name") },
        { name: "order_id", type: "many2one", string: t("demo.saleOrderLine.orderId"), relation: "sale.order", readonly: true },
        { name: "product_id", type: "many2one", string: t("demo.saleOrderLine.productId"), relation: "product.product", required: true },
        { name: "product_uom_qty", type: "float", string: t("demo.saleOrderLine.productUomQty"), required: true },
        { name: "product_uom", type: "many2one", string: t("demo.saleOrderLine.productUom"), relation: "uom.uom" },
        { name: "price_unit", type: "float", string: t("demo.saleOrderLine.priceUnit") },
        { name: "discount", type: "float", string: t("demo.saleOrderLine.discount") },
        { name: "tax_id", type: "many2many", string: t("demo.saleOrderLine.taxId"), relation: "account.tax" },
        { name: "customer_lead", type: "float", string: t("demo.saleOrderLine.customerLead") },
        { name: "price_subtotal", type: "monetary", string: t("demo.saleOrderLine.priceSubtotal"), readonly: true, relation: "res.currency" },
        { name: "price_total", type: "monetary", string: t("demo.saleOrderLine.priceTotal"), readonly: true, relation: "res.currency" },
        { name: "qty_delivered", type: "float", string: t("demo.saleOrderLine.qtyDelivered"), readonly: true },
        { name: "qty_invoiced", type: "float", string: t("demo.saleOrderLine.qtyInvoiced"), readonly: true },
        { name: "state", type: "selection", string: t("demo.saleOrder.state"), readonly: true, selection: [["draft", t("demo.state.draft")], ["sale", t("demo.saleOrder.label")], ["cancel", t("demo.state.cancel")]] },
        { name: "currency_id", type: "many2one", string: t("demo.saleOrderLine.currencyId"), relation: "res.currency", readonly: true },
        { name: "company_id", type: "many2one", string: t("demo.resPartner.companyId"), relation: "res.company" }
      ]
    }
  };

  // ── State (four-layer model) ──
  const state = {
    module: "dsl_gen",
    // Top-level custom registrations (§2.1): declare first, reference later; on export they are first-class DSL semantics
    viewTypes: [],
    viewElements: [],
    bindings: [{
      model: "sale.order", viewType: "form",
      views: [
        {
          id: "base", mode: "primary",
          elements: [
            // header / footer are order-sensitive structural bars of the arch: one at the start / end each
            { kind: "header", children: [
              { kind: "button", name: "action_confirm", string: t("demo.confirmOrder"), type: "object" },
              { kind: "button", name: "action_quotation_send", string: t("demo.sendQuotation"), type: "object" },
              { kind: "field", name: "state", widget: "statusbar" },
            ]},
            // General layout block + standalone label (label.for points to a field, not an xpath locating key)
            { kind: "div", class: "oe_title", children: [
              { kind: "label", for: "name", string: t("demo.saleOrder.name"), class: "o_form_label" },
              { kind: "field", name: "name", nolabel: true },
            ]},
            { kind: "group", string: t("demo.mainInfo"), children: [
              { kind: "field", name: "partner_id" },
              { kind: "field", name: "date_order" },
              { kind: "field", name: "user_id" },
            ]},
            { kind: "group", string: t("demo.amount"), children: [
              { kind: "field", name: "pricelist_id" },
              { kind: "field", name: "amount_total" },
            ]},
            { kind: "notebook", pages: [
              { string: t("demo.saleOrder.orderLine"), children: [ { kind: "field", name: "order_line" } ] },
              { string: t("demo.saleOrder.note"), children: [ { kind: "field", name: "note" } ] },
            ] },
            { kind: "footer", children: [
              { kind: "button", name: "action_save", string: t("demo.save"), type: "object" },
              { kind: "button", name: "action_cancel", string: t("demo.cancel"), type: "object" },
            ]},
          ],
        },
        {
          id: "slice_hide_amount", name: t("demo.hideAmountSlice"),
          mode: "extension", inherit: "base",
          patches: [
            { xpath: "//field[@name='amount_total']", position: "attributes", attrs: [{ name: "invisible", value: "1" }] },
            { xpath: "//field[@name='note']", position: "after", elements: [{ kind: "field", name: "client_order_ref", string: t("demo.saleOrder.clientOrderRef") }] },
          ],
        },
      ],
    }],
    compositions: [{ kind: "act_window", id: "action_sale", model: "sale.order", name: t("demo.saleOrder.label"), views: [{ viewType: "form" }, { viewType: "list" }], target: "current" }],
    actions: [],
    menus: [{ id: "sale_root", name: t("demo.saleMenu") }, { id: "sale_menu", name: t("demo.saleOrder.label"), action: "action_sale", parent: "sale_root" }],
  };

  // UI-only (not in the DSL)
  let liveSchema = null;
  let selectedPath = null;          // Path of the currently selected element
  let activeB = 0, activeV = 0;      // Binding/view currently being edited on the canvas
  const notebookActive = {};         // notebook path -> active page index
  let dragField = null;              // Drag fallback
  let pickXpathFor = null;           // {viewIdx, patchIdx}: canvas target-picking mode for a patch
  let pickHint = "";                 // Live hint in target-picking mode (e.g. "this element has no name")
  let previewScope = "chain";        // "chain" (up to the current slice) | "all" (all slices overlaid = effective view)

  // ── Utilities ──
  const $ = (s) => document.querySelector(s);
  function el(tag, props, kids) {
    const n = document.createElement(tag);
    // Non-submit buttons always set type="button" explicitly, so wrapping them in a <form> later cannot trigger a submit.
    if (tag === "button" && !(props && (props.type != null || props.value != null))) n.type = "button";
    if (props) for (const k in props) {
      if (k === "class") n.className = props[k];
      else if (k === "text") n.textContent = props[k];
      else if (k === "html") n.innerHTML = props[k];
      else if (k.startsWith("on") && typeof props[k] === "function") n.addEventListener(k.slice(2), props[k]);
      else if (k === "value") n.value = props[k];
      else if (props[k] != null) n.setAttribute(k, props[k]);
    }
    (kids || []).forEach((c) => n.appendChild(typeof c === "string" ? document.createTextNode(c) : c));
    return n;
  }
  // Paths support both "a.b.c" and "a[0].b[1]" (array indices)
  function getPath(obj, path) { return path.replace(/\[(\d+)\]/g, ".$1").split(".").reduce((o, k) => (o == null ? o : o[k]), obj); }
  function setPath(obj, path, val) {
    const ks = path.replace(/\[(\d+)\]/g, ".$1").split(".");
    let o = obj;
    for (let i = 0; i < ks.length - 1; i++) { if (o[ks[i]] == null) o[ks[i]] = {}; o = o[ks[i]]; }
    o[ks[ks.length - 1]] = val;
  }
  // ════════════ Layer stack / slice utilities ════════════
  function isExternalInherit(ref) { return typeof ref === "string" && ref.indexOf(".") >= 0; }
  function isExtension(v) { return !!v && (v.mode || "primary") === "extension"; }
  function isSliceSelected() { return isExtension(getActive().view); }

  // Iron rule for locating: **only @name is a stable and unique key**.
  // string is a translatable, repeatable display label (two groups both named "Main Information" is perfectly legal),
  // label/@for may repeat as well, so neither may be used for xpath locating.
  // Only view elements with a name get an automatic xpath; nameless structural containers (group/page/div/
  // notebook/separator/label…) do not — use a named field inside as an anchor
  // (e.g. //field[@name="x"]/..) written by hand. QWeb directive elements are excluded.
  const XPATH_KINDS = new Set(["field", "filter", "button", "group", "div", "label",
    "separator", "page", "notebook", "header", "footer", "subview"]);
  function xpathForElement(e) {
    if (!e || !e.kind || !e.name || !XPATH_KINDS.has(e.kind)) return null;
    const q = (s) => '"' + String(s).replace(/"/g, '\\"') + '"';
    return "//" + e.kind + "[@name=" + q(e.name) + "]";
  }
  // Unstable locating keys (may match several nodes): blocked by both the Designer and the back-end validator
  const UNSTABLE_XPATH = /@\s*(?:string|for)\b/i;
  function targetName(xpath) {
    if (!xpath) return null;
    const m = String(xpath).match(/@name\s*=\s*['"]([^'"]+)['"]/);
    return m ? m[1] : null;
  }
  function describeElem(e) { return e && e.kind === "field" ? (e.name || "field") : (e && e.kind) || "?"; }
  function posTextShort(pos) {
    return { after: t("position.after"), before: t("position.before"), inside: t("position.inside"), replace: t("position.replace"), attributes: t("position.attributes") }[pos] || pos;
  }
  function defaultPatchElement(kind, modelDef) {
    const f = modelDef && modelDef.fields && modelDef.fields[0];
    switch (kind) {
      case "field": return { kind, name: f ? f.name : "name" };
      case "button": return { kind, string: t("ui.button"), type: "object" };
      case "group": return { kind, string: t("ui.group"), children: [] };
      case "notebook": return { kind, pages: [{ string: t("ui.pageWithNo", { n: 1 }), children: [] }] };
      case "page": return { kind, string: t("ui.page"), children: [] };
      case "separator": return { kind, string: t("ui.separator") };
      case "label": return { kind, string: t("ui.label") };
      case "div": return { kind, class: "oe_title", children: [] };
      case "filter": return { kind, name: "my_filter", string: t("ui.myFilter") };
      case "if": return { kind, cond: "records", children: [] };
      case "foreach": return { kind, expr: "records", as: "rec", children: [] };
      case "raw": return { kind, qweb: "<span/>", reason: t("ui.notExpressible") };
      default: return { kind };
    }
  }
  // Node tagging: data-path = edit path, data-xpath = expression targeting this element in a slice.
  // Edit / drop / field-picking entry points are unified into the focus-following contextual toolbar (see initCtxToolbar),
  // so only path tagging happens here; no permanent hover buttons per element, to avoid flooding the canvas.
  function mark(node, path, e) {
    node.setAttribute("data-path", path);
    const xp = xpathForElement(e);
    if (xp) node.setAttribute("data-xpath", xp);
    return node;
  }

  // Native <dialog> notice: showModal() provides inert page, focus containment, Esc and focus return,
  // so no role="dialog" / aria-modal / focus trap / Esc handler is written.
  function showNotice(title, message) {
    const dlg = $("#noticeDialog");
    if (!dlg || typeof dlg.showModal !== "function") {
      alert(title + "\n\n" + message);   // Graceful fallback when <dialog> is unavailable
      return;
    }
    $("#noticeTitle").textContent = title;
    $("#noticeBody").textContent = message;
    if (!dlg.open) dlg.showModal();
  }

  // Form accessibility: visible <label> and its control are explicitly associated with for/id (speech-recognition software relies on this);
  // controls that still have no name get aria-label, rather than letting title / placeholder act as the naming mechanism.
  let labelSeq = 0;
  function associateLabels(root) {
    if (!root || !root.querySelectorAll) return;
    const isCanvas = root.id === "canvas";
    root.querySelectorAll("label:not([for])").forEach((lab) => {
      // Two forms: label immediately followed by a control; or a wrapping label (input inside the label, e.g. "Hidden/Read-only/Required").
      // The latter is implicitly associated, but speech-recognition software relies on an explicit for/id relationship.
      let ctrl = lab.nextElementSibling;
      if (!ctrl || !/^(INPUT|SELECT|TEXTAREA)$/.test(ctrl.tagName)) {
        ctrl = lab.querySelector("input,select,textarea");
      }
      // Canvas field controls are wrapped in .o_ctl (not adjacent siblings of the label): add a third form:
      // Look only inside that field container, to avoid associating with other controls in the same column.
      if (!ctrl && lab.parentElement && lab.parentElement.classList.contains("o_field_widget")) {
        ctrl = lab.parentElement.querySelector("input,select,textarea");
      }
      if (!ctrl) return;
      if (!ctrl.id) ctrl.id = "ui-field-" + (++labelSeq);
      lab.setAttribute("for", ctrl.id);
    });
    root.querySelectorAll("input,select,textarea").forEach((ctrl) => {
      if (ctrl.getAttribute("aria-label") || ctrl.getAttribute("aria-labelledby")) return;
      if (ctrl.closest("label")) return;   // Already named by a label; do not override visible text with aria-label
      if (ctrl.id && root.querySelector('label[for="' + ctrl.id + '"]')) return;
      const host = ctrl.closest && ctrl.closest("[data-field]");
      const hint = ctrl.getAttribute("title") || ctrl.getAttribute("placeholder") ||
        (isCanvas ? t("ui.canvasPreview", { name: (host && host.getAttribute("data-field")) || t("ui.control") }) : null);
      if (hint) ctrl.setAttribute("aria-label", hint);
    });
  }

  function uid(s) { return "dl-" + String(s).replace(/[^a-zA-Z0-9]/g, "_"); }
  function ensureFieldDatalist(modelDef) {
    const id = uid(modelDef.name); let dl = document.getElementById(id);
    if (!dl) { dl = el("datalist", { id }); modelDef.fields.forEach((f) => dl.appendChild(el("option", { value: f.name, text: f.string + " (" + f.type + ")" }))); document.body.appendChild(dl); }
    return id;
  }
  function onFieldChosen(elem, modelDef) {
    const f = fieldOf(modelDef, elem.name); if (!f) return;
    if (!elem.string) elem.string = f.string;
    if (!elem.widget) { const sug = widgetSuggestions(f.type); if (sug.length) elem.widget = sug[0]; }
  }
  function clampActive() {
    if (activeB >= state.bindings.length) activeB = Math.max(0, state.bindings.length - 1);
    const vws = (state.bindings[activeB] && state.bindings[activeB].views) || [];
    if (activeV >= vws.length) activeV = Math.max(0, vws.length - 1);
  }
  function getActive() {
    clampActive();
    const binding = state.bindings[activeB];
    const view = (binding && binding.views && binding.views[activeV]) || null;
    const modelDef = binding ? getModel(binding.model) : null;
    return { b: activeB, v: activeV, binding, view, modelName: binding && binding.model, modelDef };
  }
  // Field "drop into" target: selected container -> its children; otherwise the root elements
  function getAddTargetPath() {
    const a = getActive();
    const slice = isSliceSelected();
    const inPatch = selectedPath && /\.patches\[\d+\]\.elements/.test(selectedPath);
    // When a slice layer selects a "base layer mirror" element, content must not be added to extension.elements
    if (selectedPath && (!slice || inPatch)) {
      const e = getPath(state, selectedPath);
      if (e && KIND_DEFS[e.kind] && KIND_DEFS[e.kind].children) {
        if (e.kind === "notebook") {
          const pages = e.pages || (e.pages = []);
          const pi = notebookActive[selectedPath] != null ? notebookActive[selectedPath] : 0;
          if (!pages[pi]) pages[pi] = { string: t("ui.pageWithNo", { n: pi + 1 }), children: [] };
          if (!pages[pi].children) pages[pi].children = [];
          return selectedPath + ".pages[" + pi + "].children";
        }
        if (!e.children) e.children = [];
        return selectedPath + ".children";
      }
    }
    // Slice layer: drop into a patch's elements (the only content the generator consumes)
    if (slice) return sliceAddTargetPath(a.view, a.binding);
    if (a.view && !a.view.elements) a.view.elements = [];
    return "bindings[" + activeB + "].views[" + activeV + "].elements";
  }

  // Structural bars have fixed positions: header first / footer last. When appending to root elements, insert
  // before the footer, otherwise the new element pushes the footer into the middle and arch ordering validation fails.
  function appendBeforeFooter(arr, obj) {
    if (!Array.isArray(arr)) return false;
    const last = arr[arr.length - 1];
    if (last && last.kind === "footer") arr.splice(arr.length - 1, 0, obj);
    else arr.push(obj);
    return true;
  }
  function appendAtTarget(arrPath, obj) {
    return appendBeforeFooter(getPath(state, arrPath), obj);
  }
  // Insert at a given index: keep the "footer always last" invariant (if the insertion point is the footer
  // fall back to before it; an out-of-range index is the same as appending). Slice targets are redirected to a patch, so the index no longer
  // corresponds to the base layer; callers pass null to use appendAtTarget.
  function insertAtTarget(arrPath, index, obj) {
    const arr = getPath(state, arrPath);
    if (!Array.isArray(arr)) return false;
    let i = (index == null) ? arr.length : Math.max(0, Math.min(index, arr.length));
    if (i >= arr.length) return appendBeforeFooter(arr, obj);
    if (arr[i] && arr[i].kind === "footer") i = arr.length - 1;   // Never insert after the footer
    if (i >= arr.length) return appendBeforeFooter(arr, obj);
    arr.splice(i, 0, obj);
    return true;
  }

  // A full column DOM rebuild removes the focused element; restore focus to an equivalent control by a stable key (no guessing).
  function focusSnapshot() {
    const el = document.activeElement;
    if (!el || el === document.body || (el.closest && el.closest("dialog"))) return null;
    if (el.id) return { kind: "id", value: el.id };
    const head = el.closest && el.closest(".layer-head[data-layer-idx]");
    if (head) return { kind: "layer", value: head.getAttribute("data-layer-idx") };
    return null;
  }
  function focusRestore(snap) {
    if (!snap) return;
    const el = snap.kind === "id"
      ? document.getElementById(snap.value)
      : document.querySelector('.layer-head[data-layer-idx="' + snap.value + '"]');
    if (el && typeof el.focus === "function") el.focus();
  }

  function rerenderStatic() {
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      node.innerHTML = t(node.getAttribute("data-i18n"));
    });
  }
  function rerenderAll() {
    const snap = focusSnapshot();
    rerenderStatic();
    renderToolbox(); renderCanvas(); renderRight();
    focusRestore(snap);
  }
  function updateCanvas() { renderCanvas(); renderOutput(); }

  // ════════════ Left column: toolbox ════════════
  function renderModelsCard() {
    const card = el("div", { class: "card" });
    card.appendChild(el("h2", { text: t("ui.modelsCard") }));
    card.appendChild(el("p", { class: "muted", text: t("ui.modelsHint") }));
    const loadSample = el("button", { class: "sm", text: t("ui.loadSampleModel"), onclick: () => { Object.values(SAMPLE_MODELS).forEach((d) => { modelRegistry[d.name] = d; }); rerenderAll(); } });
    const fileInput = el("input", { type: "file", accept: ".json", multiple: "multiple", "aria-label": t("ui.uploadModelJson"), style: "width:auto;font-size:12px", onchange: (e) => {
      const files = Array.from(e.target.files || []); let pending = files.length; if (!pending) return;
      files.forEach((f) => { const r = new FileReader(); r.onload = () => { try { loadModelDefs(JSON.parse(r.result)); } catch (err) { showNotice(t("notice.modelParseFailed"), f.name + t("ui.colon") + err.message); } if (--pending === 0) rerenderAll(); }; r.readAsText(f); });
    }});
    card.appendChild(el("div", { class: "row", style: "align-items:center" }, [loadSample, fileInput]));
    const keys = Object.keys(modelRegistry);
    if (keys.length) {
      card.appendChild(el("label", { text: t("ui.loadedModels", { count: keys.length }) }));
      const list = el("div", { class: "modlist" });
      keys.forEach((n) => list.appendChild(el("div", { class: "moditem", text: n + t("ui.fieldCount", { count: modelRegistry[n].fields.length }) })));
      card.appendChild(list);
    }
    return card;
  }

  function renderPalette() {
    const card = el("div", { class: "card" });
    const a = getActive();
    card.appendChild(el("h2", { text: t("ui.paletteTitle") }));
    const modelDef = a.modelDef;
    if (!modelDef) { card.appendChild(el("div", { class: "muted pad", text: t("ui.noModelDef") })); return card; }
    card.appendChild(el("p", { class: "muted", text: t("ui.modelHint", { model: a.modelName, label: modelDef.label, target: isContainerSelected() ? t("ui.selectedContainer") : t("ui.root") }) }));
    const pal = el("div", { class: "palette" });
    modelDef.fields.forEach((f) => {
      const chip = el("div", { class: "chip", draggable: "true", text: f.name }, [el("span", { class: "t", text: f.type })]);
      chip.addEventListener("dragstart", (e) => { dragField = f.name; try { e.dataTransfer.setData("text", f.name); } catch (_) {} });
      chip.addEventListener("dragend", () => { dragField = null; });
      chip.addEventListener("click", () => { if (appendAtTarget(getAddTargetPath(), { kind: "field", name: f.name })) rerenderAll(); });
      pal.appendChild(chip);
    });
    card.appendChild(pal);
    return card;
  }
  function isContainerSelected() {
    if (!selectedPath) return false;
    const e = getPath(state, selectedPath);
    return !!(e && KIND_DEFS[e.kind] && KIND_DEFS[e.kind].children);
  }

  // header/footer can only be added at the first / last position of base-layer root elements (arch ordering constraint), at most one each.
  // Structural bars are not slice content; slice layers use patches' xpath to modify the parent arch.
  function addStructureBar(kind) {
    const a = getActive();
    if (!a.view) return;
    if (isExtension(a.view)) {
      showNotice(t("notice.onlyBaseLayer"), t("ui.onlyBaseLayerBody"));
      return;
    }
    const vt = a.binding.viewType;
    if (STRUCTURE_SCOPE[kind].indexOf(vt) < 0) {
      showNotice(t("ui.viewTypeUnsupported"), t("ui.viewTypeUnsupportedBody", { kind: kind, allowed: STRUCTURE_SCOPE[kind].join(" / "), type: vt }));
      return;
    }
    const els = a.view.elements || (a.view.elements = []);
    if (els.some((e) => e && e.kind === kind)) {
      showNotice(t("ui.structureExists"), t("ui.structureExistsBody", { kind: kind }));
      return;
    }
    const bar = {
      kind,
      children: [kind === "header"
        ? { kind: "button", name: "action_confirm", string: t("demo.confirm"), type: "object" }
        : { kind: "button", name: "action_cancel", string: t("demo.cancel"), type: "object" }],
    };
    if (kind === "header") els.unshift(bar); else els.push(bar);
    selectedPath = "bindings[" + activeB + "].views[" + activeV + "].elements[" +
      (kind === "header" ? 0 : els.length - 1) + "]";
    pickXpathFor = null;
    rerenderAll();
  }

  // ════════════ Three custom registrations (§2.1) ════════════
  // Form controls always use "visible <label> + immediately following input": the associateLabels()
  // call at the end of renderToolbox adds for/id; typing does not rebuild the left column, so focus is kept.
  function regField(labelText, value, oninput, extra) {
    const wrap = el("div", { class: "reg-field" });
    wrap.appendChild(el("label", { text: labelText }));
    const input = el("input", Object.assign(
      { value: value == null ? "" : value }, extra || {},
      { oninput: (e) => oninput(e.target.value) }));
    wrap.appendChild(input);
    wrap.input = input;
    return wrap;
  }
  function propContract(d, reqStr, optStr) {
    const old = {};
    (d.props || []).forEach((p) => { if (p && p.name) old[p.name] = p; });
    const out = parseNameList(reqStr).map((n) => Object.assign({}, old[n] || {}, { name: n, required: true }));
    parseNameList(optStr).forEach((n) => {
      if (!out.some((p) => p.name === n)) out.push(Object.assign({}, old[n] || {}, { name: n, required: false }));
    });
    d.props = out;
  }

  function renderRegistryCard() {
    const card = el("div", { class: "card reg-card" });
    card.appendChild(el("h2", { text: t("registry.title") }));
    card.appendChild(el("p", { class: "muted", text:
      t("registry.hint") }));

    // ── 1 · viewTypes[] ──
    card.appendChild(el("h3", { text: t("registry.viewTypeSection") }));
    (state.viewTypes || []).forEach((td, i) => {
      const box = el("div", { class: "reg-item" });
      box.appendChild(regField(t("registry.idTypeKey"), td.id, (v) => { td.id = v.trim(); renderOutput(); },
        { onchange: () => rerenderAll() }));
      box.appendChild(regField("name", td.name, (v) => { td.name = v; renderOutput(); }));
      box.appendChild(regField("className", td.className, (v) => { td.className = v; renderOutput(); }));
      box.appendChild(regField(t("registry.tagClientAction"), td.tag, (v) => { td.tag = v; renderOutput(); }));
      box.appendChild(regField(t("registry.services"), (td.services || []).join(", "),
        (v) => { td.services = parseNameList(v); renderOutput(); }));
      box.appendChild(regField(t("registry.props"), (td.props || []).join(", "),
        (v) => { td.props = parseNameList(v); renderOutput(); }));
      box.appendChild(el("button", { class: "sm danger", text: t("registry.deleteViewType"), onclick: () => {
        state.viewTypes.splice(i, 1); rerenderAll();
      } }));
      card.appendChild(box);
    });
    card.appendChild(el("button", { class: "sm", text: t("registry.addViewType"), onclick: () => {
      const n = (state.viewTypes || []).length + 1;
      (state.viewTypes || (state.viewTypes = [])).push(
        { id: "custom_view_" + n, name: t("registry.customView", { n: n }), services: [], props: [] });
      rerenderAll();
    } }));

    // ── 2 · viewElements[] ──
    card.appendChild(el("h3", { text: t("registry.viewElementSection") }));
    (state.viewElements || []).forEach((d, i) => {
      const box = el("div", { class: "reg-item" });
      box.appendChild(regField(t("registry.idRefName"), d.id, (v) => { d.id = v.trim(); renderOutput(); },
        { onchange: () => rerenderAll() }));
      box.appendChild(regField(t("registry.tagActual"), d.tag, (v) => { d.tag = v; renderOutput(); }));
      const req = (d.props || []).filter((p) => p.required).map((p) => p.name).join(", ");
      const opt = (d.props || []).filter((p) => !p.required).map((p) => p.name).join(", ");
      let reqRow, optRow;
      const sync = () => { propContract(d, reqRow.input.value, optRow.input.value); renderOutput(); };
      reqRow = regField(t("registry.requiredProps"), req, sync);
      optRow = regField(t("registry.optionalProps"), opt, sync);
      box.appendChild(reqRow); box.appendChild(optRow);
      box.appendChild(regField("description", d.description, (v) => { d.description = v; renderOutput(); }));
      box.appendChild(el("button", { class: "sm danger", text: t("ui.deleteElement"), onclick: () => {
        state.viewElements.splice(i, 1); rerenderAll();
      } }));
      card.appendChild(box);
    });
    card.appendChild(el("button", { class: "sm", text: t("registry.addElement"), onclick: () => {
      const n = (state.viewElements || []).length + 1;
      (state.viewElements || (state.viewElements = [])).push(
        { id: "custom_element_" + n, tag: "CustomElement" + n, props: [] });
      rerenderAll();
    } }));

    // ── 3 · actions[] (including type=client) ──
    card.appendChild(el("h3", { text: t("registry.actionSection") }));
    (state.actions || []).forEach((a, i) => {
      const box = el("div", { class: "reg-item" });
      box.appendChild(regField("id *", a.id, (v) => { a.id = v.trim(); renderOutput(); }));
      box.appendChild(regField("name", a.name, (v) => { a.name = v; renderOutput(); }));
      const tr = el("div", { class: "reg-field" });
      tr.appendChild(el("label", { text: "type" }));
      const tsel = el("select", { onchange: (e) => { a.type = e.target.value; rerenderAll(); } });
      [["url", t("registry.actionUrl")], ["server", t("registry.actionServer")], ["client", t("registry.actionClient")]]
        .forEach(([v, label]) => tsel.appendChild(el("option", { value: v, text: label,
          selected: a.type === v ? "selected" : null })));
      tr.appendChild(tsel); box.appendChild(tr);
      if (a.type === "client") {
        box.appendChild(regField("tag *", a.tag, (v) => { a.tag = v; renderOutput(); }));
        box.appendChild(regField(t("registry.paramsJson"), JSON.stringify(a.params || {}), (v) => {
          try { a.params = JSON.parse(v || "{}"); } catch (err) { /* Still typing; keep the previous value */ }
          renderOutput();
        }));
        box.appendChild(regField("context", typeof a.context === "string" ? a.context : "", (v) => {
          if (v) a.context = v; else delete a.context; renderOutput();
        }));
      } else if (a.type === "server") {
        box.appendChild(regField("model *", a.model, (v) => { a.model = v; renderOutput(); }));
        box.appendChild(regField("code", a.code, (v) => { a.code = v; renderOutput(); }));
      } else {
        box.appendChild(regField("url *", a.url, (v) => { a.url = v; renderOutput(); }));
        box.appendChild(regField(t("registry.targetNewSelf"), a.target, (v) => { a.target = v; renderOutput(); }));
      }
      box.appendChild(el("button", { class: "sm danger", text: t("registry.deleteAction"), onclick: () => {
        state.actions.splice(i, 1); rerenderAll();
      } }));
      card.appendChild(box);
    });
    card.appendChild(el("button", { class: "sm", text: t("registry.addAction"), onclick: () => {
      const n = (state.actions || []).length + 1;
      (state.actions || (state.actions = [])).push(
        { id: "custom_action_" + n, type: "client", name: t("registry.customAction", { n: n }),
          tag: (state.module || "dsl_gen") + ".custom_action_" + n, params: {} });
      rerenderAll();
    } }));
    return card;
  }

  function renderAddButtons() {
    const card = el("div", { class: "card" });
    card.appendChild(el("h2", { text: t("ui.addActionTitle") }));
    const add = (kind, obj) => { if (appendAtTarget(getAddTargetPath(), obj)) rerenderAll(); };
    const btns = [
      [t("ui.addGroup"), () => add("GROUP", { kind: "group", string: t("ui.group"), children: [] })],
      [t("ui.addDiv"), () => add("div", { kind: "div", class: "oe_title", children: [] })],
      [t("ui.addNotebook"), () => add("notebook", { kind: "notebook", pages: [{ string: t("ui.pageWithNo", { n: 1 }), children: [] }] })],
      [t("ui.addButton"), () => add("button", { kind: "button", string: t("ui.button"), type: "object" })],
      [t("ui.addSeparator"), () => add("separator", { kind: "separator" })],
      [t("ui.addLabel"), () => add("label", { kind: "label", string: t("ui.label") })],
    ];
    const wrap = el("div", { class: "addbtns" });
    btns.forEach(([label, fn]) => wrap.appendChild(el("button", { class: "sm", text: label, onclick: fn })));
    const vt = getActive().binding && getActive().binding.viewType;
    if (vt) {
      const sw = el("div", { class: "addbtns structural" });
      STRUCTURE_KINDS.forEach((k) => {
        if (STRUCTURE_SCOPE[k].indexOf(vt) < 0) return;
        sw.appendChild(el("button", { class: "sm", text: k === "header" ? t("ui.addHeader") : t("ui.addFooter"),
          title: t("ui.addBarTitle", { position: k === "header" ? t("ui.first") : t("ui.last") }), onclick: () => addStructureBar(k) }));
      });
      wrap.appendChild(sw);
    }
    // Custom elements (§2.1): one button per viewElements[] entry, adding default props per the contract
    if ((state.viewElements || []).length) {
      const cw = el("div", { class: "addbtns custom" });
      state.viewElements.forEach((d) => {
        if (!d || !d.id) return;
        cw.appendChild(el("button", {
          class: "sm", text: "+ " + d.id, title: t("ui.customElementTitle", { tag: d.tag || d.id }),
          onclick: () => {
            const props = {};
            (d.props || []).forEach((p) => {
              if (p && p.name && p.default !== undefined) props[p.name] = p.default;
            });
            add("customElement", { kind: "customElement", ref: d.id, props: props });
          },
        }));
      });
      wrap.appendChild(cw);
    }
    card.appendChild(wrap);
    card.appendChild(el("p", { class: "muted", text: t("ui.addHint") }));
    return card;
  }

  function renderTree() {
    const card = el("div", { class: "card" });
    card.appendChild(el("h2", { text: t("ui.structure") }));
    const lines = [];
    (state.viewTypes || []).forEach((td) => lines.push("◈ viewType: " + (td.id || "?")));
    (state.viewElements || []).forEach((d) => lines.push("◈ element: " + (d.id || "?") + " → " + (d.tag || d.id)));
    (state.actions || []).forEach((a) => lines.push("◈ action: " + (a.id || "?") + " (" + (a.type || "url") + ")"));
    state.bindings.forEach((b, bi) => {
      lines.push((bi === activeB ? "▶ " : "  ") + "binding: " + b.model + " / " + b.viewType);
      (b.views || []).forEach((v, vi) => {
        lines.push("   " + (bi === activeB && vi === activeV ? "● " : "○ ") + v.id +
          " (" + (v.mode || "primary") + ")" + (v.inherit ? " ← " + v.inherit : ""));
        treeElems(v.elements, "     ");
        (v.patches || []).forEach((p, pi) => {
          lines.push("     ⌁ patch " + pi + " " + (p.position || "after") + " " + (p.xpath || ""));
          treeElems(p.elements, "       ");
          (p.attrs || []).forEach((a) => lines.push("       @" + (a.name || "") + "=" + (a.value || "")));
        });
      });
    });
    function treeElems(arr, ind) { (arr || []).forEach((e) => { lines.push(ind + (e.kind === "field" ? "⨀ " + e.name : "▣ " + e.kind)); if (e.children) treeElems(e.children, ind + "  "); }); }
    card.appendChild(el("div", { class: "tree", text: lines.join("\n") }));
    return card;
  }

  function renderToolbox() {
    const left = $("#left"); left.innerHTML = "";
    const mod = el("div", { class: "card" });
    mod.appendChild(el("h2", { text: "Module" }));
    mod.appendChild(el("input", { "aria-label": t("ui.moduleTechName"), value: state.module, oninput: (e) => { state.module = e.target.value; renderOutput(); } }));
    left.appendChild(mod);
    left.appendChild(renderLayers());
    left.appendChild(renderModelsCard());
    left.appendChild(renderPalette());
    left.appendChild(renderAddButtons());
    left.appendChild(renderRegistryCard());
    left.appendChild(renderTree());
    associateLabels(left);
  }

  // ════════════ Center column: canvas (simulated Odoo view) ════════════
  function renderCanvasBar() {
    const bar = $("#canvasBar"); bar.innerHTML = "";
    const a = getActive();
    bar.appendChild(el("span", { class: "hint", text: t("ui.canvasColon") }));
    const bs = el("select", { "aria-label": t("ui.bindingSelect"), onchange: (e) => { activeB = +e.target.value; activeV = 0; rerenderAll(); } });
    state.bindings.forEach((b, i) => bs.appendChild(el("option", { value: i, text: (b.model || "?") + " / " + b.viewType, selected: i === activeB ? "selected" : null })));
    bar.appendChild(bs);
    // New view binding: a standard type or a registered custom view type (§2.1)
    const nts = el("select", { id: "newBindingType", "aria-label": t("ui.newBindingType") });
    VIEW_TYPES.forEach((vt) => nts.appendChild(el("option", { value: vt, text: vt })));
    customTypeIds().forEach((vt) => nts.appendChild(el("option", { value: vt, text: vt + t("ui.customSuffix") })));
    bar.appendChild(nts);
    bar.appendChild(el("button", { class: "sm", text: t("ui.addBinding"), title: t("ui.addBindingTitle"),
      onclick: () => {
        const cur = getActive().binding;
        state.bindings.push({
          model: (cur && cur.model) || "unknown.model", viewType: nts.value,
          views: [{ id: "base", mode: "primary", elements: [] }],
        });
        activeB = state.bindings.length - 1; activeV = 0; selectedPath = null; rerenderAll();
      } }));
    // Switch primary model: change the model bound to the current binding; the fields panel updates accordingly
    const modelKeys = Object.keys(modelRegistry);
    const cur = a.binding && a.binding.model;
    if (modelKeys.length) {
      if (cur && !modelKeys.includes(cur)) modelKeys.unshift(cur);
      const msel = el("select", { "aria-label": t("ui.switchModel"), title: t("ui.switchModelTitle"), onchange: (e) => { if (a.binding) { a.binding.model = e.target.value || null; rerenderAll(); } } });
      bar.appendChild(el("span", { class: "hint", text: t("ui.model") }));
      modelKeys.forEach((m) => msel.appendChild(el("option", { value: m, text: m, selected: m === cur ? "selected" : null })));
      bar.appendChild(msel);
    } else {
      bar.appendChild(el("span", { class: "hint", text: t("ui.modelState", { value: cur || t("ui.modelUnloaded") }) }));
    }
    const vs = el("select", { "aria-label": t("ui.currentLayer"), onchange: (e) => { activeV = +e.target.value; selectedPath = null; pickXpathFor = null; rerenderAll(); } });
    (a.binding.views || []).forEach((v, i) => vs.appendChild(el("option", { value: i, text: v.id + " (" + (v.mode || "primary") + ")", selected: i === activeV ? "selected" : null })));
    bar.appendChild(vs);
    if (isExtension(a.view)) {
      // Preview scope: along the inherit chain to the current slice / all slices overlaid (≈ effective view)
      const ps = el("select", { "aria-label": t("ui.slicePreviewScope"), title: t("ui.slicePreviewScope"), onchange: (e) => { previewScope = e.target.value; renderCanvas(); } });
      [["chain", t("ui.previewChain")], ["all", t("ui.previewAll")]].forEach(([v, label]) =>
        ps.appendChild(el("option", { value: v, text: label, selected: previewScope === v ? "selected" : null })));
      bar.appendChild(ps);
    }
    if (pickXpathFor) {
      bar.appendChild(el("span", { class: "hint pick", text: pickHint || t("ui.pickHint") }));
      bar.appendChild(el("button", { class: "sm", text: t("ui.cancelPick"), onclick: () => { pickXpathFor = null; pickHint = ""; rerenderAll(); } }));
    }
    associateLabels(bar);
  }

  function renderCanvas() {
    if (ctxToolbar) ctxHide();          // Clear stale toolbar references before rebuilding the canvas (nodes were replaced)
    renderCanvasBody();
    // Field labels/controls on the canvas are real DOM too: associate for/id explicitly and name preview controls,
    // so the page has no orphan <label> or unnamed input (modern-web-guidance forms/accessibility).
    associateLabels($("#canvas"));
    // Simulated labels still without an associated control (read-only values, embedded lists) become <div>: they are not form-control labels.
    $("#canvas").querySelectorAll("label:not([for])").forEach((lab) => {
      const div = document.createElement("div");
      div.className = lab.className;
      while (lab.firstChild) div.appendChild(lab.firstChild);
      lab.replaceWith(div);
    });
    if (selectedPath) ctxShowSelected();   // Re-anchor the toolbar to the selected element after rebuild (keyboard accessible)
  }
  function renderCanvasBody() {
    const cv = $("#canvas"); cv.innerHTML = "";
    const a = getActive();
    if (!a.view) { cv.appendChild(el("div", { class: "o_empty", text: t("ui.noView") })); return; }
    const vt = a.binding.viewType;

    if (isCustomVType(vt)) {
      cv.appendChild(renderCustomViewSheet(a));
      renderCanvasBar(); return;
    }
    if (vt === "list" || vt === "tree") { cv.appendChild(renderListSheet(a)); renderCanvasBar(); return; }
    if (vt === "search") { cv.appendChild(renderSearchSheet(a)); renderCanvasBar(); return; }

    // ── form: simulate an Odoo form (header → statusbar / sheet / footer) ──
    const fv = el("div", { class: "o_form_view o_form_editable" });
    // Slice layer (extension): render the "base layer" elements, then overlay a preview of this slice's changes
    const isSlice = (a.view.mode || "primary") === "extension";
    const baseLayer = isSlice ? layerBaseView(a.binding) : null;
    const baseIdx = baseLayer ? baseLayer.idx : activeV;
    const renderView = baseLayer ? baseLayer.view : a.view;
    const base = "bindings[" + activeB + "].views[" + baseIdx + "]";
    const rootEls = renderView.elements || [];
    const headerIdx = rootEls.findIndex((e) => e && e.kind === "header");
    const footerIdx = rootEls.findIndex((e) => e && e.kind === "footer");

    if (headerIdx >= 0) {
      fv.appendChild(renderHeaderBar(a, rootEls[headerIdx], base + ".elements[" + headerIdx + "]"));
    } else {
      // Legacy DSL compatibility: with no explicit header, root-level buttons are still hoisted into the status bar
      const statusButtons = [];
      rootEls.forEach((e, i) => { if (e.kind === "button") statusButtons.push({ e, p: base + ".elements[" + i + "]" }); });
      const hasStatus = statusButtons.length ||
        (a.modelDef && a.modelDef.fields.some((f) => f.name === "state" && f.type === "selection" && Array.isArray(f.selection)));
      if (hasStatus) fv.appendChild(renderStatusbar(a, statusButtons));
    }

    const sheetBg = el("div", { class: "o_form_sheet_bg" });
    const sheet = el("div", { class: "o_form_sheet" });
    const body = el("div", { class: "o_form_sheet_body" });
    body.setAttribute("data-path", base + ".elements");   // Root container: blank space can also receive new components
    const bodyEls = [];
    rootEls.forEach((e, i) => {
      if (e.kind === "header" || e.kind === "footer") return;   // Structural bars are rendered separately
      if (e.kind === "button" && headerIdx < 0) return;          // Legacy compatibility: already hoisted into the status bar
      bodyEls.push({ e, i });
    });
    // Root elements are rendered directly; new components are handled by the focus-following contextual toolbar.
    bodyEls.forEach(({ e, i }) =>
      body.appendChild(canvasElem(e, base + ".elements[" + i + "]", a.modelName, 0)));
    sheet.appendChild(body);
    sheetBg.appendChild(sheet);
    fv.appendChild(sheetBg);
    if (footerIdx >= 0) {
      fv.appendChild(renderFooterBar(a, rootEls[footerIdx], base + ".elements[" + footerIdx + "]"));
    }
    if (isSlice) {
      // Overlay slices along the stack: by default show ancestor slices up to the current one; "all" shows everything (≈ effective view)
      previewSlices(a.binding).forEach((s) =>
        applySlicePreview(fv, s.view, { current: s.idx === activeV, label: s.view.name || s.view.id }));
    }
    cv.appendChild(fv);
    renderCanvasBar();
  }

  // Canvas for a custom view type: show the element orchestration (OWL templates are generated by back end B,
  // the Designer produces no QWeb). Carried by <div>, so no second banner landmark is created.
  function renderCustomViewSheet(a) {
    const fv = el("div", { class: "o_form_view" });
    const tdef = viewTypeDef(a.binding.viewType);
    fv.appendChild(el("div", { class: "o_custom_type_banner", text:
      t("ui.customTypeBanner", { type: a.binding.viewType, suffix: tdef && tdef.className ? " → " + tdef.className : "" }) }));
    const sheet = el("div", { class: "o_form_sheet" });
    const base = "bindings[" + activeB + "].views[" + activeV + "]";
    sheet.setAttribute("data-path", base + ".elements");   // Root container: blank space can also receive new components
    appendChildren(sheet, base + ".elements", a.view.elements, a.modelName, 0);
    sheet.appendChild(el("div", { class: "muted", text:
      t("ui.customTypeHint") }));
    fv.appendChild(sheet);
    return fv;
  }

  // Structural-bar simulation nodes always use <div>: they are visual projections of the view being edited, not this page's
  // document regions. Real <header>/<footer> would create a second banner/contentinfo landmark.
  function structureTag(kind) {
    return el("span", { class: "o_struct_tag", text: "<" + kind + ">" });
  }
  function statusPills(a, fieldElem) {
    const f = a.modelDef && a.modelDef.fields.find((x) => x.name === (fieldElem && fieldElem.name));
    const opts = (f && Array.isArray(f.selection)) ? f.selection : [["draft", t("demo.state.draft")], ["done", t("ui.done")]];
    const st = el("div", { class: "o_statusbar_status" });
    opts.forEach((opt, i) => st.appendChild(el("span", {
      class: "o_statusbar_item" + (i === 0 ? " active" : ""), text: opt[1],
    })));
    return st;
  }
  function renderHeaderBar(a, elem, path) {
    const wrap = el("div", { class: "o_form_header_region" + (path === selectedPath ? " sel" : "") });
    mark(wrap, path, elem);
    wrap.appendChild(structureTag("header"));
    const bar = el("div", { class: "o_form_statusbar" });
    (elem.children || []).forEach((c, ci) => {
      const cp = path + ".children[" + ci + "]";
      if (c.kind === "field" && (c.widget === "statusbar" || c.name === "state")) {
        bar.appendChild(mark(statusPills(a, c), cp, c));
      } else {
        bar.appendChild(canvasElem(c, cp, a.modelName, 0));
      }
    });
    wrap.appendChild(bar);
    if (!(elem.children || []).some((c) => c.kind === "field" && (c.widget === "statusbar" || c.name === "state"))) {
      const sf = a.modelDef && a.modelDef.fields.find((f) => f.name === "state" && f.type === "selection" && Array.isArray(f.selection));
      if (sf) bar.appendChild(statusPills(a, { name: "state" }));
    }
    return wrap;
  }
  function renderFooterBar(a, elem, path) {
    const box = el("div", { class: "o_form_footer" + (path === selectedPath ? " sel" : "") });
    mark(box, path, elem);
    box.appendChild(structureTag("footer"));
    const row = el("div", { class: "o_form_footer_buttons" });
    appendChildren(row, path + ".children", elem.children, a.modelName, 0);
    box.appendChild(row);
    return box;
  }

  function renderStatusbar(a, buttons) {
    const bar = el("div", { class: "o_form_statusbar" });
    const btns = el("div", { class: "o_statusbar_buttons" });
    buttons.forEach(({ e, p }) => {
      const cls = "btn " + (e.type === "danger" ? "btn-danger" : (e.type === "secondary" ? "btn-secondary" : "btn-primary"));
      const b = mark(el("button", { class: cls, text: e.string || t("ui.button") }), p, e);
      btns.appendChild(b);
    });
    bar.appendChild(btns);
    const sf = a.modelDef && a.modelDef.fields.find((f) => f.name === "state" && f.type === "selection" && Array.isArray(f.selection));
    if (sf) {
      const st = el("div", { class: "o_statusbar_status" });
      sf.selection.forEach((opt, i) => st.appendChild(el("span", { class: "o_statusbar_item" + (i === 0 ? " active" : ""), text: opt[1] })));
      bar.appendChild(st);
    }
    return bar;
  }

  function renderListSheet(a) {
    const wrap = el("div", { class: "o_form_view" });
    const sheet = el("div", { class: "o_form_sheet" });
    const modelDef = a.modelDef;
    const view = el("div", { class: "o_list_view" });
    const table = el("table", { class: "o_list_table" });
    const thead = el("thead"); const htr = el("tr");
    const cols = modelDef ? modelDef.fields.slice(0, 7) : [{ name: "c1", string: t("ui.column1") }, { name: "c2", string: t("ui.column2") }];
    cols.forEach((c) => htr.appendChild(el("th", { text: c.string || c.name })));
    thead.appendChild(htr); table.appendChild(thead);
    const tb = el("tbody");
    for (let r = 0; r < 3; r++) { const tr = el("tr"); cols.forEach((c) => tr.appendChild(el("td", { text: listCellSample(c, r) }))); tb.appendChild(tr); }
    table.appendChild(tb); view.appendChild(table);
    view.appendChild(el("div", { class: "o_list_add", text: t("ui.addRow") }));
    sheet.appendChild(view);
    wrap.appendChild(sheet);
    return wrap;
  }
  function listCellSample(c, r) {
    const type = c.type;
    if (type === "boolean") return r % 2 ? "☑" : "☐";
    if (type === "selection") return c.selection ? c.selection[r % c.selection.length][1] : t("ui.option");
    if (type === "many2one" || type === "many2many") return (c.string || c.name) + "…";
    if (type === "monetary" || type === "float" || type === "integer") return "0.00";
    if (type === "date" || type === "datetime") return "2026-01-0" + (r + 1);
    return (c.string || c.name) + " " + (r + 1);
  }
  function renderSearchSheet(a) {
    const wrap = el("div", { class: "o_form_view" });
    const sheet = el("div", { class: "o_form_sheet" });
    const panel = el("div", { class: "o_search_panel" });
    panel.appendChild(el("div", { class: "o_search_title", text: t("ui.searchTitle") }));
    const filters = (a.view.elements || []).filter((e) => e.kind === "filter");
    const fg = el("div", { class: "o_search_filters" });
    if (!filters.length) fg.appendChild(el("div", { class: "o_alert", text: t("ui.noFilters") }));
    filters.forEach((f, i) => {
      const chip = el("span", { class: "o_search_chip", text: f.string || f.name });
      mark(chip, "bindings[" + activeB + "].views[" + activeV + "].elements[" + i + "]", f);
      fg.appendChild(chip);
    });
    panel.appendChild(fg);
    sheet.appendChild(panel);
    wrap.appendChild(sheet);
    return wrap;
  }

  // Field controls (simulated Odoo widgets)
  function oFieldControl(f, elem) {
    const type = (f && f.type) || "char";
    const w = elem.widget;
    const ctl = el("div", { class: "o_ctl" });
    const readonly = (f && f.readonly) || elem.readonly === "1";
    if (readonly) { ctl.appendChild(el("span", { class: "o_readonly_value", text: readonlySample(f, w) })); return ctl; }
    if (type === "boolean") { ctl.appendChild(el("input", { type: "checkbox", class: "o_field_boolean" })); return ctl; }
    if (type === "text" || w === "html" || w === "text") { ctl.appendChild(el("textarea", { class: "o_input", rows: "3", placeholder: t("ui.pleaseEnter") })); return ctl; }
    if (type === "selection" || w === "selection") {
      const sel = el("select", { class: "o_input" });
      const opts = (f && f.selection) || [["v1", t("ui.option1")], ["v2", t("ui.option2")]];
      opts.forEach((o) => sel.appendChild(el("option", { value: o[0], text: o[1] })));
      ctl.appendChild(sel); return ctl;
    }
    if (w === "radio" && type === "selection") {
      const rg = el("div", { class: "o_radio_group" });
      (f.selection || [["v1", t("ui.choice1")], ["v2", t("ui.choice2")]]).forEach((o) => {
        const lab = el("label", { class: "o_radio" });
        lab.appendChild(el("input", { type: "radio", name: "r" + Math.random().toString(36).slice(2) }));
        lab.appendChild(document.createTextNode(" " + o[1]));
        rg.appendChild(lab);
      });
      ctl.appendChild(rg); return ctl;
    }
    if (type === "many2many") {
      const tags = el("div", { class: "o_field_many2manytags" });
      (f && f.relation ? [t("ui.records", { name: f.relation })] : [t("ui.tag")]).forEach((tagText) => {
        const tag = el("span", { class: "o_tag" }, [document.createTextNode(tagText), el("span", { class: "x", text: "×" })]);
        tags.appendChild(tag);
      });
      tags.appendChild(el("span", { class: "add", text: "+" }));
      ctl.appendChild(tags); return ctl;
    }
    if (type === "one2many") { ctl.appendChild(renderListPreview(f && f.relation)); return ctl; }
    if (type === "date" || type === "datetime") {
      const dp = el("div", { class: "o_datepicker" });
      dp.appendChild(el("input", { class: "o_input", placeholder: type === "date" ? "YYYY-MM-DD" : "YYYY-MM-DD HH:MM" }));
      ctl.appendChild(dp); return ctl;
    }
    if (type === "binary" || w === "image" || w === "pdf_viewer") { ctl.appendChild(el("div", { class: "o_attachment", text: t("ui.fileAttachment") })); return ctl; }
    const inp = el("input", { class: "o_input", placeholder: placeholderFor(type, w) });
    if (type === "monetary" || type === "float" || type === "integer") inp.style.textAlign = "right";
    ctl.appendChild(inp);
    return ctl;
  }
  function placeholderFor(type, w) {
    if (w === "email") return "name@example.com";
    if (w === "url") return "https://";
    if (w === "phone") return "+00 000 000";
    if (type === "monetary") return "0.00";
    if (type === "integer" || type === "float") return "0";
    if (type === "char") return t("ui.pleaseEnter");
    return "";
  }
  function readonlySample(f, w) {
    const type = f && f.type;
    if (type === "boolean") return t("ui.yes");
    if (type === "selection") return (f.selection && f.selection[0] && f.selection[0][1]) || t("ui.option");
    if (type === "many2one") return t("ui.records", { name: f.relation || t("ui.related") });
    if (type === "many2many") return (f.relation || t("ui.related")) + " ×N";
    if (type === "monetary" || type === "float" || type === "integer") return "0.00";
    if (type === "date" || type === "datetime") return "2026-01-01";
    return t("ui.sampleValue");
  }
  function renderListPreview(relation) {
    const rel = getModel(relation);
    const wrap = el("div", { class: "o_list_view" });
    const table = el("table", { class: "o_list_table" });
    const thead = el("thead"); const htr = el("tr");
    const cols = rel ? rel.fields.slice(0, 6) : [{ name: "col1", string: t("ui.column1") }, { name: "col2", string: t("ui.column2") }];
    cols.forEach((c) => htr.appendChild(el("th", { text: c.string || c.name })));
    thead.appendChild(htr); table.appendChild(thead);
    const tb = el("tbody");
    for (let r = 0; r < 2; r++) { const tr = el("tr"); cols.forEach((c) => tr.appendChild(el("td", { text: listCellSample(c, r) }))); tb.appendChild(tr); }
    table.appendChild(tb); wrap.appendChild(table);
    wrap.appendChild(el("div", { class: "o_list_add", text: t("ui.addRow") }));
    return wrap;
  }

  function canvasElem(elem, path, modelName, depth) {
    const isSel = path === selectedPath;
    const modelDef = getModel(modelName);

    // Logic classes (non-visual fields) are shown as annotations
    if (["if", "foreach", "set", "slot", "call", "dynamicAttr", "raw"].includes(elem.kind)) {
      return mark(el("div", { class: "o_alert logic" + (isSel ? " sel" : ""), text: "⟨" + elem.kind + (elem.cond ? " " + elem.cond : elem.name ? " " + elem.name : elem.qweb ? " raw" : "") + "⟩" }), path, elem);
    }

    if (elem.kind === "field") {
      const f = fieldOf(modelDef, elem.name);
      const wcls = "o_field_" + ((elem.widget && elem.widget.replace(/[^a-z0-9]/gi, "_")) || (f ? f.type : "char"));
      const wrap = el("div", { class: "o_field_widget " + wcls + (isSel ? " sel" : "") + (elem.invisible === "1" ? " o_invisible_modifier" : "") });
      mark(wrap, path, elem);
      if (elem.name) wrap.setAttribute("data-field", elem.name);
      const lab = el("label", { class: "o_form_label", text: (elem.string || (f && f.string) || elem.name || t("ui.field")) });
      if (f && f.required) lab.appendChild(el("span", { class: "o_required", text: " *" }));
      wrap.appendChild(lab);
      wrap.appendChild(oFieldControl(f, elem));
      if (f) wrap.appendChild(el("div", { class: "o_typebadge", text: f.type + (f.relation ? " → " + f.relation : "") }));
      if (elem.colspan && parseInt(elem.colspan, 10) > 1) wrap.style.gridColumn = "span " + parseInt(elem.colspan, 10);
      if (f && f.readonly) wrap.classList.add("o_readonly_modifier");
      return wrap;
    }

    if (elem.kind === "button") {
      return mark(el("button", { class: "btn btn-primary o_inline_btn", text: elem.string || t("ui.button") }), path, elem);
    }

    if (elem.kind === "separator") {
      return mark(el("div", { class: "o_horizontal_separator", text: elem.string || "" }), path, elem);
    }

    if (elem.kind === "label") {
      // Simulated with <div>: an orphan <label> with no associated control would pollute the Designer page's form semantics
      const l = el("div", { class: "o_form_label o_standalone o_dsl_label" + (isSel ? " sel" : "") });
      mark(l, path, elem);
      l.appendChild(el("span", { text: elem.string || t("ui.label") }));
      if (elem.for) l.appendChild(el("span", { class: "o_label_meta", text: " for: " + elem.for }));
      if (elem.class) l.appendChild(el("span", { class: "o_label_meta", text: " ." + elem.class }));
      if (elem.invisible === "1" || elem.invisible === 1) l.classList.add("o_invisible_modifier");
      return l;
    }

    if (elem.kind === "customElement") {
      // Custom element projection: carried by <div>; tag/contract come from the registry, Odoo tags are not real DOM tags
      const d = viewElementDef(elem.ref);
      const box = mark(el("div", { class: "o_custom_element" + (isSel ? " sel" : "") }), path, elem);
      box.appendChild(el("div", { class: "o_custom_tag",
        text: "⟨" + ((d && d.tag) || elem.ref || "customElement") + "⟩" }));
      const props = elem.props || {};
      const keys = Object.keys(props);
      box.appendChild(el("div", { class: "o_custom_props", text: keys.length
        ? keys.map((k) => k + "=" + props[k]).join("  ")
        : (((d && d.props) || []).length ? t("ui.requiredPropsPending") : t("ui.noProps")) }));
      if (!d) box.appendChild(el("div", { class: "o_custom_warn", text: t("ui.notRegistered") }));
      return box;
    }

    if (elem.kind === "div") {
      // Layout block: class is only a text annotation; the user's Odoo classes are not applied to the canvas DOM
      const box = el("div", { class: "o_layout_div" + (isSel ? " sel" : "") });
      mark(box, path, elem);
      box.appendChild(el("div", { class: "o_layout_div_tag",
        text: "<div" + (elem.class ? ' class="' + elem.class + '"' : "") + ">" }));
      appendChildren(box, path + ".children", elem.children, modelName, depth);
      if (elem.colspan && parseInt(elem.colspan, 10) > 1) box.style.gridColumn = "span " + parseInt(elem.colspan, 10);
      return box;
    }

    // Structural bars in slice patch elements / non-form root positions are rendered as generic containers (selectable, droppable)
    if (elem.kind === "header" || elem.kind === "footer") {
      const box = el("div", { class: "o_struct_box o_struct_" + elem.kind + (isSel ? " sel" : "") });
      mark(box, path, elem);
      box.appendChild(el("div", { class: "o_struct_title", text: t("ui.structBar", { kind: elem.kind }) }));
      const inner = el("div", { class: "o_struct_children" });
      appendChildren(inner, path + ".children", elem.children, modelName, depth);
      box.appendChild(inner);
      return box;
    }

    if (elem.kind === "group" || elem.kind === "page") {
      const box = el("div", { class: "o_group o_inner_group" + (isSel ? " sel" : "") });
      mark(box, path, elem);
      const cols = (elem.col && parseInt(elem.col, 10) > 0) ? parseInt(elem.col, 10) : 2;
      box.style.gridTemplateColumns = "repeat(" + cols + ", minmax(0,1fr))";
      if (elem.string) box.appendChild(el("div", { class: "o_horizontal_separator", text: elem.string }));
      appendChildren(box, path + ".children", elem.children, modelName, depth);
      if (elem.colspan && parseInt(elem.colspan, 10) > 1) box.style.gridColumn = "span " + parseInt(elem.colspan, 10);
      return box;
    }

    if (elem.kind === "notebook") {
      const box = el("div", { class: "o_notebook" + (isSel ? " sel" : "") });
      mark(box, path, elem);
      const pages = elem.pages || [];
      const tabs = el("div", { class: "o_notebook_headers" });
      const activeIdx = notebookActive[path] != null ? notebookActive[path] : 0;
      pages.forEach((p, pi) => {
        const tab = el("div", { class: "o_notebook_tab" + (pi === activeIdx ? " active" : ""), text: p.string || t("ui.pageWithNo", { n: pi + 1 }) });
        tab.addEventListener("click", (e) => { e.stopPropagation(); notebookActive[path] = pi; selectElement(path + ".pages[" + pi + "]"); });
        tabs.appendChild(tab);
      });
      box.appendChild(tabs);
      const pane = el("div", { class: "tab-pane" });
      const page = pages[activeIdx];
      if (page) {
        const pagePath = path + ".pages[" + activeIdx + "]";
        const pbox = mark(el("div", { class: "o_notebook_page" }), pagePath,
                          Object.assign({ kind: "page" }, page));
        appendChildren(pbox, pagePath + ".children", page.children, modelName, depth);
        pane.appendChild(pbox);
      }
      box.appendChild(pane);
      box.addEventListener("click", (e) => { if (e.target === box) selectElement(path); });
      return box;
    }

    // Other unknown kinds
    return mark(el("div", { class: "o_alert" + (isSel ? " sel" : ""), text: "▣ " + elem.kind }), path, elem);
  }

  // Render a container's child list. New components are added via the focus-following contextual toolbar
  // (see initCtxToolbar): drop target = currently focused container; supports field picker and drag-and-drop,
  // no permanent insertion docks per child, to avoid flooding the canvas with docking bars.
  function appendChildren(box, arrPath, children, modelName, depth) {
    (children || []).forEach((c, ci) =>
      box.appendChild(canvasElem(c, arrPath + "[" + ci + "]", modelName, depth + 1)));
  }

  function selectElement(path, domXpath) {
    // Target-picking mode: write the clicked canvas element as the patch's xpath, closing the WYSIWYG loop
    if (pickXpathFor && path) {
      const xp = domXpath || xpathForElement(getPath(state, path));
      if (xp && !UNSTABLE_XPATH.test(xp)) {
        const v = (state.bindings[activeB].views || [])[pickXpathFor.viewIdx];
        const p = v && (v.patches || [])[pickXpathFor.patchIdx];
        if (p) p.xpath = xp;
        pickXpathFor = null; pickHint = ""; selectedPath = null;
        rerenderAll();
        return;
      }
      // Nameless structural containers: do not generate unstable xpath; clearly explain the alternative
      pickHint = t("ui.noUniqueXpathHint");
      renderCanvasBar(); renderRight();
      return;
    }
    selectedPath = path; renderCanvas(); renderRight();
  }

  // ════════════ Focus-following contextual toolbar ════════════
  // Requirement: the toolbar "follows mouse focus" and only appears at an editable element under focus,
  // offering "drag / pick field" contextual actions — replacing permanent docks in every area.
  // Triggers: (1) hover (mousemove) resolves the [data-path] host under the cursor; (2) selection / keyboard (selectElement)
  // anchors to the selected element so keyboard users can Tab into buttons; (3) drag (dragover/drop) resolves the drop container.
  // Content varies by context: container → show "+ Field" to expand the model field picker, and the toolbar itself is a drop target;
  // any editable element → "✎ Edit" / "🗑 Delete".
  let ctxToolbar = null, ctxHost = null, ctxPath = null, ctxAddPath = null;

  function editableTarget(path) {
    if (!path) return null;
    if (/\.elements$/.test(path)) return { isRoot: true, elem: null, addPath: path, isContainer: true };
    const elem = getPath(state, path);
    if (!elem || !elem.kind) return null;
    const def = KIND_DEFS[elem.kind] || {};
    if (def.children) {
      let addPath;
      if (elem.kind === "notebook") {
        const pages = elem.pages || [];
        const pi = notebookActive[path] != null ? notebookActive[path] : 0;
        if (!pages[pi]) return { elem, addPath: null, isContainer: true };
        addPath = path + ".pages[" + pi + "].children";
      } else {
        addPath = path + ".children";
      }
      return { elem, addPath, isContainer: true };
    }
    return { elem, addPath: null, isContainer: false };
  }
  // Slice layer: drop target redirected to patch.elements (same rule as getAddTargetPath)
  function resolveAddPath(p) {
    const a = getActive();
    const inPatch = /\.patches\[\d+\]\.elements/.test(p);
    return (isSliceSelected() && !inPatch) ? sliceAddTargetPath(a.view, a.binding) : p;
  }
  function removeAtPath(path) {
    const m = path.match(/^(.*)\[(\d+)\]$/);
    if (!m) return false;
    const parent = getPath(state, m[1]);
    if (!Array.isArray(parent)) return false;
    parent.splice(parseInt(m[2], 10), 1);
    return true;
  }
  function fieldPicker(modelDef, onPick) {
    const sel = el("select", { "aria-label": t("ui.selectField") });
    sel.appendChild(el("option", { value: "", text: t("ui.addFieldOption") }));
    if (modelDef) modelDef.fields.forEach((f) =>
      sel.appendChild(el("option", { value: f.name, text: f.name + " (" + f.type + ")" })));
    else sel.appendChild(el("option", { value: "", text: t("ui.loadModelFirst") }));
    sel.addEventListener("change", () => { if (sel.value) { onPick(sel.value); sel.value = ""; } });
    sel.addEventListener("click", (e) => e.stopPropagation());
    return sel;
  }
  function ctxBuild(host, path) {
    const target = editableTarget(path);
    if (!target) return false;
    const a = getActive();
    ctxPath = path; ctxAddPath = target.addPath;
    ctxToolbar.innerHTML = "";
    if (target.addPath) {
      ctxToolbar.classList.add("can-add");
      const addBtn = el("button", { type: "button", class: "o_ctx_add", title: t("ui.addFieldHere"), text: t("ui.addFieldShort") });
      const picker = fieldPicker(a.modelDef, (name) => {
        if (appendAtTarget(resolveAddPath(target.addPath), { kind: "field", name })) rerenderAll();
      });
      picker.style.display = "none";
      addBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        picker.style.display = picker.style.display === "none" ? "" : "none";
        if (picker.style.display !== "none") picker.focus();
      });
      ctxToolbar.appendChild(addBtn);
      ctxToolbar.appendChild(picker);
    } else {
      ctxToolbar.classList.remove("can-add");
    }
    // Root container (.elements) only offers "Add", not edit / delete
    if (!target.isRoot) {
      const xp = host.getAttribute("data-xpath");
      const editBtn = el("button", { type: "button", class: "o_ctx_edit", title: t("ui.editElement"), text: "✎" });
      editBtn.addEventListener("click", (e) => { e.stopPropagation(); selectElement(path, xp); });
      const delBtn = el("button", { type: "button", class: "o_ctx_del", title: t("ui.deleteElement"), text: "🗑" });
      delBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (removeAtPath(path)) {
          if (selectedPath && selectedPath.indexOf(path) === 0) selectedPath = null;
          rerenderAll();
        }
      });
      ctxToolbar.appendChild(editBtn);
      ctxToolbar.appendChild(delBtn);
    }
    return true;
  }
  function ctxPosition(host) {
    ctxToolbar.style.visibility = "hidden";
    ctxToolbar.style.display = "flex";
    const hr = host.getBoundingClientRect();
    const tw = ctxToolbar.offsetWidth, th = ctxToolbar.offsetHeight;
    // Flush against the host with zero gap and centered horizontally: removes the blank stretch the cursor crosses when moving from the area to the menu,
    // together with the mousemove ancestor guard and 180ms buffer, preventing inner menus from losing focus to outer areas.
    let top = hr.top - th;
    if (top < 8) top = hr.bottom;          // Not enough room above: stick below the host (also zero gap)
    let left = hr.left + (hr.width - tw) / 2;   // Center horizontally to reduce crossing outer areas
    if (left < 8) left = 8;
    if (left + tw > window.innerWidth - 8) left = window.innerWidth - tw - 8;
    ctxToolbar.style.top = top + "px";
    ctxToolbar.style.left = left + "px";
    ctxToolbar.style.visibility = "visible";
  }
  function ctxShow(host, path, isDrop) {
    // Do not rebuild for the same host: rebuilding on every mousemove would destroy open field-picker state.
    // Rebuild content only on first appearance or path change; refresh position/visibility every time (the host may scroll/move).
    if (path !== ctxPath || !ctxToolbar.classList.contains("show")) {
      if (!ctxBuild(host, path)) { ctxHide(); return; }
      if (ctxHost && ctxHost !== host) ctxHost.classList.remove("o_ctx_host");
      ctxHost = host; host.classList.add("o_ctx_host");
    }
    ctxToolbar.classList.toggle("o_ctx_drop", !!isDrop);
    ctxPosition(host);
    ctxToolbar.classList.add("show");
  }
  function ctxHide() {
    if (!ctxToolbar) return;
    ctxToolbar.classList.remove("show", "o_ctx_drop");
    ctxToolbar.style.display = "none";
    if (ctxHost) ctxHost.classList.remove("o_ctx_host");
    ctxHost = null; ctxPath = null; ctxAddPath = null;
  }
  function ctxHostFromEvent(e) {
    let host = e.target.closest ? e.target.closest("[data-path]") : null;
    if (!host && ctxToolbar && ctxToolbar.contains(e.target)) host = ctxHost;  // Drag hovering over the toolbar itself
    return host;
  }
  function initCtxToolbar() {
    ctxToolbar = el("div", { class: "o_ctx_toolbar", role: "toolbar", "aria-label": t("ui.ctxToolbar") });
    ctxToolbar.style.display = "none";
    document.body.appendChild(ctxToolbar);
    // Delayed hide: moving from the host to the toolbar (position:fixed, attached to body, so its events do not bubble to #canvas)
    // briefly crosses blank canvas; hiding immediately would make the menu unclickable. 180ms buffer; entering the toolbar cancels.
    let hideTimer = null;
    const cancelHide = () => { if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; } };
    const scheduleHide = () => { if (hideTimer) return; hideTimer = setTimeout(() => { hideTimer = null; ctxHide(); }, 180); };
    const cv = $("#canvas");
    if (!cv) return;
    cv.addEventListener("mousemove", (e) => {
      if (ctxToolbar.contains(e.target)) { cancelHide(); return; }   // Over the toolbar itself: keep it open
      const host = e.target.closest ? e.target.closest("[data-path]") : null;
      if (host) {
        const path = host.getAttribute("data-path");
        if (path === ctxPath) { cancelHide(); ctxShow(host, path, false); }   // Same host: keep and refresh position
        else if (ctxHost && ctxHost !== host && host.contains(ctxHost)) {
          // Nested case: moving from an inner area toward its floating menu briefly crosses the outer area
          // (the menu sticks above the host, so that gap lies inside the outer area). Do not switch/hide immediately; use the 180ms buffer:
          // if the toolbar is reached in time, keep the inner one; if the cursor stays outside, switch to the outer one naturally.
          scheduleHide();
        } else { cancelHide(); ctxShow(host, path, false); }   // Switch to another (sibling / child) element immediately
      } else {
        scheduleHide();   // Moved to completely blank area: delayed hide
      }
    });
    cv.addEventListener("mouseleave", (e) => { if (ctxToolbar.contains(e.relatedTarget)) return; scheduleHide(); });
    // Mouse entering / moving inside the toolbar → cancel hiding, keep it open (fixes the "disappears on move, cannot select" issue)
    ctxToolbar.addEventListener("mouseenter", cancelHide);
    ctxToolbar.addEventListener("mousemove", cancelHide);
    ctxToolbar.addEventListener("mouseleave", scheduleHide);
    // Drop target: resolve the container under the cursor and allow drop
    cv.addEventListener("dragover", (e) => {
      cancelHide();
      const host = ctxHostFromEvent(e);
      if (host) {
        const target = editableTarget(host.getAttribute("data-path"));
        if (target && target.addPath) { e.preventDefault(); ctxShow(host, host.getAttribute("data-path"), true); }
        else scheduleHide();
      }
    });
    cv.addEventListener("drop", (e) => {
      if (!ctxAddPath) return;
      const name = (e.dataTransfer && e.dataTransfer.getData("text")) || dragField;
      if (name && appendAtTarget(resolveAddPath(ctxAddPath), { kind: "field", name })) rerenderAll();
    });
    cv.addEventListener("dragend", () => { cancelHide(); ctxHide(); });
  }
  // After selecting an element (keyboard / click), anchor the toolbar to it for keyboard access
  function ctxShowSelected() {
    if (!selectedPath) { ctxHide(); return; }
    const host = document.querySelector('[data-path="' + selectedPath + '"]');
    if (host) ctxShow(host, selectedPath, false);
    else ctxHide();
  }

  // ════════════ Right column: inspector + output ════════════
  function renderRight() {
    const right = $("#right"); right.innerHTML = "";
    right.appendChild(renderInspector());
    right.appendChild(renderOutputCard());
    renderOutput();   // The card is in the document now, so refresh output and validation status
    associateLabels(right);
  }

  function renderInspector() {
    const card = el("div", { class: "card" });
    card.appendChild(el("div", { class: "insp-title" }, [el("span", { text: t("inspector.title") })]));
    if (!selectedPath) {
      const a0 = getActive();
      card.appendChild(el("div", { class: "muted", text: isExtension(a0.view)
        ? t("inspector.sliceHint")
        : t("inspector.idleHint", { target: isContainerSelected() ? t("ui.selectedContainer") : t("ui.root") }) }));
      const a = getActive();
      if (a.view) {
        card.appendChild(el("label", { text: t("inspector.viewId") }));
        card.appendChild(el("input", { value: a.view.id || "", oninput: (e) => { a.view.id = e.target.value; renderOutput(); } }));
        card.appendChild(el("label", { text: t("inspector.viewType") }));
        const vts = el("select", { onchange: (e) => { a.binding.viewType = e.target.value; rerenderAll(); } });
        VIEW_TYPES.concat(customTypeIds()).forEach((vt) => vts.appendChild(el("option", {
          value: vt, text: vt + (customTypeIds().indexOf(vt) >= 0 ? t("ui.customSuffix") : ""),
          selected: a.binding.viewType === vt ? "selected" : null })));
        card.appendChild(vts);
        // mode is managed by the layers panel: switching it directly would produce an illegal primary+patches / extension+elements combination
        card.appendChild(el("div", { class: "muted", text: t("inspector.mode", { mode: a.view.mode || "primary" }) }));
        if (isExtension(a.view)) {
          card.appendChild(el("label", { text: t("inspector.inherit") }));
          card.appendChild(el("input", { value: a.view.inherit || "", onchange: (e) => {
            a.view.inherit = e.target.value.trim(); normalizeLayerStack(a.binding); rerenderAll();
          } }));
          card.appendChild(renderPatchEditor(a.view));
        }
      }
      return card;
    }
    const elem = getPath(state, selectedPath);
    const a = getActive();
    const inPatch = /\.patches\[\d+\]\.elements/.test(selectedPath);
    if (isExtension(a.view) && !inPatch) {
      // Base-layer mirror is read-only: avoid users thinking they are editing a slice while actually changing the base layer
      const e2 = elem && elem.kind ? elem
        : (/\.pages\[\d+\]$/.test(selectedPath) ? Object.assign({ kind: "page" }, elem || {}) : (elem || {}));
      const xp = xpathForElement(e2);
      card.appendChild(el("div", { class: "insp-title" }, [
        el("span", { text: "▣ " + (e2.kind || t("inspector.elementFallback")) }),
        el("span", { class: "muted", text: t("inspector.readonlyMirror") }),
      ]));
      card.appendChild(el("div", { class: "muted", text: t("inspector.readonlyMirrorHint") }));
      if (xp && !UNSTABLE_XPATH.test(xp)) {
        card.appendChild(el("div", { class: "typebadge", text: xp }));
        card.appendChild(el("button", { class: "sm primary", text: t("inspector.addPatchForElement"), onclick: () => {
          const patches = a.view.patches || (a.view.patches = []);
          patches.push({ xpath: xp, position: "after" });
          selectedPath = null; rerenderAll();
        } }));
      } else {
        card.appendChild(el("div", { class: "typebadge warn", text:
          t("inspector.noNameHint") }));
      }
      return card;
    }
    const pm = selectedPath.match(/\.pages\[(\d+)\]$/);
    if (pm) { card.appendChild(renderPageInspector(selectedPath)); return card; }
    const def = KIND_DEFS[elem.kind] || {};
    card.appendChild(el("div", { class: "insp-title" }, [el("span", { text: "▣ " + elem.kind }), el("span", { class: "muted", text: selectedPath })]));
    if (elem.kind === "field") { card.appendChild(renderFieldEditor(elem, selectedPath, a.modelName)); }
    else if (elem.kind === "customElement") { card.appendChild(renderCustomElementEditor(elem)); }
    else {
      card.appendChild(renderGenericFields(elem, selectedPath, def));
      if (elem.kind === "label") card.appendChild(el("div", { class: "muted", text:
        t("inspector.labelHint") }));
      if (def.children) {
        if (elem.kind === "div") card.appendChild(el("div", { class: "muted", text:
          t("inspector.divHint") }));
        if (elem.kind === "notebook") {
          card.appendChild(el("button", { class: "sm", text: "+ " + t("ui.page"), onclick: () => { const pages = elem.pages || (elem.pages = []); pages.push({ string: t("ui.pageWithNo", { n: pages.length + 1 }), children: [] }); rerenderAll(); } }));
        }
        if (elem.kind === "header" || elem.kind === "footer") {
          card.appendChild(el("div", { class: "muted", text: elem.kind === "header"
            ? t("inspector.headerHint")
            : t("inspector.footerHint") }));
        }
        card.appendChild(el("div", { class: "muted", text: t("inspector.containerHint") }));
      }
    }
    // move / delete (structural bars have fixed positions by arch order, so reordering is disabled)
    const isStructure = elem.kind === "header" || elem.kind === "footer";
    const m = selectedPath.match(/(.*)\[(\d+)\]$/);
    if (m) {
      const arrPath = m[1], idx = +m[2];
      const row = el("div", { class: "row", style: "margin-top:8px" });
      if (!isStructure) {
        // Ordinary elements cannot pass the first header or the last footer (structural bars have fixed positions)
        row.appendChild(el("button", { class: "sm", text: t("inspector.moveUp"), onclick: () => {
          const arr = getPath(state, arrPath);
          if (idx > 0 && !(arr[idx - 1] && STRUCTURE_KINDS.indexOf(arr[idx - 1].kind) >= 0)) {
            [arr[idx - 1], arr[idx]] = [arr[idx], arr[idx - 1]]; rerenderAll();
          }
        } }));
        row.appendChild(el("button", { class: "sm", text: t("inspector.moveDown"), onclick: () => {
          const arr = getPath(state, arrPath);
          if (idx < arr.length - 1 && !(arr[idx + 1] && STRUCTURE_KINDS.indexOf(arr[idx + 1].kind) >= 0)) {
            [arr[idx + 1], arr[idx]] = [arr[idx], arr[idx + 1]]; rerenderAll();
          }
        } }));
      }
      row.appendChild(el("button", { class: "sm danger", text: t("inspector.delete"), onclick: () => { const arr = getPath(state, arrPath); if (Array.isArray(arr)) { arr.splice(idx, 1); selectedPath = null; rerenderAll(); } } }));
      card.appendChild(row);
    }
    return card;
  }

  function renderGenericFields(elem, path, def) {
    const frag = document.createDocumentFragment();
    const NUMERIC = new Set(["col", "colspan", "priority", "sequence", "limit"]);
    const BOOLEAN = new Set(["nolabel"]);   // The schema requires boolean; do not write "True"/"1" from a text input
    const fields = [...(def.req || []), ...(def.opt || [])];
    fields.forEach((f) => {
      const val = elem[f] != null ? elem[f] : "";
      frag.appendChild(el("label", { text: f + (def.req && def.req.includes(f) ? " *" : "") }));
      if (BOOLEAN.has(f)) {
        const sel = el("select", { onchange: (e) => {
          const v = e.target.value;
          if (v === "") delete elem[f]; else elem[f] = (v === "1");
          updateCanvas();
        }});
        [["", t("inspector.notSet")], ["1", "1 / true"], ["0", "0 / false"]].forEach(([v, label]) =>
          sel.appendChild(el("option", { value: v, text: label,
            selected: (elem[f] === undefined ? v === "" : (elem[f] ? v === "1" : v === "0")) ? "selected" : null })));
        frag.appendChild(sel);
      } else if (NUMERIC.has(f)) {
        frag.appendChild(el("input", { type: "number", min: "1", value: val, oninput: (e) => { const v = e.target.value.trim(); if (v === "") delete elem[f]; else elem[f] = parseInt(v, 10) || 1; updateCanvas(); } }));
      } else {
        frag.appendChild(el("input", { value: val, oninput: (e) => { setPath(state, path + "." + f, e.target.value); updateCanvas(); } }));
      }
    });
    return frag;
  }

  function renderCustomElementEditor(elem) {
    const frag = document.createDocumentFragment();
    frag.appendChild(el("label", { text: t("inspector.refCustom") }));
    const sel = el("select", { onchange: (e) => {
      elem.ref = e.target.value;
      const d = viewElementDef(elem.ref);
      elem.props = {};
      ((d && d.props) || []).forEach((p) => {
        if (p && p.name && p.default !== undefined) elem.props[p.name] = p.default;
      });
      rerenderAll();
    } });
    (state.viewElements || []).forEach((d) => sel.appendChild(el("option", {
      value: d.id, text: d.id + " → <" + (d.tag || d.id) + ">",
      selected: d.id === elem.ref ? "selected" : null })));
    frag.appendChild(sel);
    const d = viewElementDef(elem.ref);
    if (!d) {
      frag.appendChild(el("div", { class: "typebadge warn", text: t("inspector.refNotRegistered") }));
      return frag;
    }
    frag.appendChild(el("div", { class: "muted", text: t("inspector.propsContract") }));
    (d.props || []).forEach((p) => {
      if (!p || !p.name) return;
      frag.appendChild(el("label", { text: p.name + (p.required ? " *" : "") }));
      frag.appendChild(el("input", {
        value: (elem.props && elem.props[p.name]) != null ? elem.props[p.name] : "",
        oninput: (e) => {
          if (!elem.props) elem.props = {};
          if (e.target.value) elem.props[p.name] = e.target.value;
          else delete elem.props[p.name];
          renderOutput();
        },
      }));
    });
    if (!(d.props || []).length) frag.appendChild(el("div", { class: "muted", text:
      t("inspector.noPropsContract") }));
    frag.appendChild(el("div", { class: "muted", text:
      t("inspector.propsHint") }));
    return frag;
  }

  function renderPageInspector(selectedPath) {
    const frag = document.createDocumentFragment();
    const m = selectedPath.match(/(.*)\.pages\[(\d+)\]$/);
    if (!m) { frag.appendChild(el("div", { class: "muted", text: t("inspector.badPagePath") })); return frag; }
    const pagesPath = m[1] + ".pages";
    const pi = +m[2];
    const pages = getPath(state, pagesPath);
    const page = pages ? pages[pi] : null;
    if (!page) { frag.appendChild(el("div", { class: "muted", text: t("inspector.pageMissing") })); return frag; }
    frag.appendChild(el("div", { class: "insp-title" }, [el("span", { text: "▣ page" }), el("span", { class: "muted", text: selectedPath })]));
    frag.appendChild(el("label", { text: t("inspector.pageString") }));
    frag.appendChild(el("input", { value: page.string || "", placeholder: t("inspector.pageTitlePlaceholder"), oninput: (e) => { page.string = e.target.value; rerenderAll(); } }));
    frag.appendChild(el("div", { class: "muted", text: t("inspector.pageHint", { count: page.children ? page.children.length : 0 }) }));
    const row = el("div", { class: "row", style: "margin-top:8px" });
    row.appendChild(el("button", { class: "sm danger", text: t("inspector.deletePage"), onclick: () => { pages.splice(pi, 1); selectedPath = null; rerenderAll(); } }));
    frag.appendChild(row);
    return frag;
  }

  // ════════════ Layers / Slices ════════════
  // Concept: ViewTypeBinding.views[] is an ordered "inheritance stack" (specification §4.1).
  //   Layer 0 = base layer (primary); the rest = slice layers (extension), inheriting from a preceding layer or
  //   an external base view containing '.', making incremental changes via patches (xpath/position).
  //   At runtime Odoo merges along the inherit chain in ascending priority into an effective view.
  function layerBaseView(binding) {
    const arr = (binding && binding.views) || [];
    const i = arr.findIndex((v) => (v.mode || "primary") !== "extension");
    if (i >= 0) return { view: arr[i], idx: i };
    if (arr.length) return { view: arr[0], idx: 0 };
    return null;
  }
  // Unique slice id: increments with stack length, so rebuilding after deleting a middle layer cannot collide (it used to cause VIEW_ID_DUPLICATE)
  function nextSliceId(b) {
    const used = {};
    (b.views || []).forEach((v) => { used[v.id] = true; });
    let n = (b.views || []).length;
    while (used["slice_" + n]) n++;
    return "slice_" + n;
  }
  // Stack normalization: priority is monotonic (16 + layer index, aligned with Odoo's default 16);
  // inherit must point to a preceding layer; external base views (containing '.') are treated as chain roots and not redirected.
  function normalizeLayerStack(b) {
    const vs = b.views || [];
    vs.forEach((v, k) => { v.priority = 16 + k; });
    for (let k = 1; k < vs.length; k++) {
      const v = vs[k];
      if (!isExtension(v) || isExternalInherit(v.inherit)) continue;
      const allowed = vs.slice(0, k).map((x) => x.id);
      if (!v.inherit || allowed.indexOf(v.inherit) < 0) v.inherit = vs[k - 1].id;
    }
  }
  // Drop target for elements added in a slice layer: the last non-attributes patch.elements.
  // Never write into extension.elements — the generator only consumes patches and would silently drop the data.
  function sliceAddTargetPath(view, binding) {
    const patches = view.patches || (view.patches = []);
    let idx = -1;
    for (let i = patches.length - 1; i >= 0; i--) {
      if ((patches[i].position || "after") !== "attributes") { idx = i; break; }
    }
    if (idx < 0) {
      const base = layerBaseView(binding);
      const fname = base ? firstFieldName(base.view) : "name";
      patches.push({ xpath: '//field[@name="' + fname + '"]', position: "after", elements: [] });
      idx = patches.length - 1;
    }
    if (!patches[idx].elements) patches[idx].elements = [];
    return "bindings[" + activeB + "].views[" + activeV + "].patches[" + idx + "].elements";
  }
  function addSlice(b) {
    const base = layerBaseView(b);
    const id = nextSliceId(b);
    if (!b.views) b.views = [];
    b.views.push({ id: id, name: t("layers.sliceName", { n: id.replace("slice_", "") }), mode: "extension",
                   inherit: base ? base.view.id : undefined, patches: [] });
    normalizeLayerStack(b);
    activeV = b.views.length - 1; selectedPath = null; pickXpathFor = null; rerenderAll();
  }
  function moveLayer(b, i, dir) {
    const j = i + dir;
    if (!b.views || j < 0 || j >= b.views.length) return;
    const moving = b.views[i];
    if (!isExtension(moving) && dir > 0) return;      // The base layer cannot move down
    if (j === 0 && isExtension(moving)) return;       // A slice cannot move up to layer 0
    const tmp = b.views[i]; b.views[i] = b.views[j]; b.views[j] = tmp;
    normalizeLayerStack(b);                            // Reordering recomputes merge order + repairs inherit
    if (activeV === i) activeV = j; else if (activeV === j) activeV = i;
    selectedPath = null; pickXpathFor = null;
    rerenderAll();
  }
  function firstFieldName(view) {
    const stack = (view && view.elements) ? [].concat(view.elements) : [];
    while (stack.length) {
      const e = stack.shift();
      if (!e) continue;
      if (e.kind === "field" && e.name) return e.name;
      if (e.children) stack.push.apply(stack, e.children);
      if (e.pages) e.pages.forEach((pg) => { if (pg.children) stack.push.apply(stack, pg.children); });
    }
    return "name";
  }
  function xpathFieldName(xpath) {
    if (!xpath) return null;
    const m = String(xpath).match(/field\[@name\s*=\s*['"]([^'"]+)['"]\]/);
    return m ? m[1] : null;
  }
  function sliceBadgeText(p, tname) {
    const pos = p.position || "after";
    const label = tname ? "“" + tname + "”" : t("slice.targetFallback");
    let txt = t("slice.badge", { label: label, pos: posTextShort(pos) });
    if (pos !== "attributes") {
      const els = p.elements || [];
      if (els.length) txt += t("slice.colon") + els.map(describeElem).join(t("ui.listSep"));
    } else {
      const attrs = p.attrs || [];
      if (attrs.length) txt += t("slice.colon") + attrs.map((a) => a.name + "=" + (a.value != null ? a.value : "")).join(t("ui.listSep"));
    }
    return txt;
  }
  // Which slices to overlay: chain = up to the current slice; all = everything (≈ effective view)
  function previewSlices(b) {
    const vs = b.views || [];
    const upto = previewScope === "all" ? vs.length : activeV + 1;
    const out = [];
    for (let i = 0; i < Math.min(upto, vs.length); i++) {
      if (isExtension(vs[i])) out.push({ view: vs[i], idx: i });
    }
    return out;
  }
  // Match any element target precisely via the canvas node's data-xpath; field keeps the old data-field fallback
  function findSliceTargets(root, xpath) {
    if (!xpath) return [];
    const fname = xpathFieldName(xpath);
    const out = [];
    (function walk(n) {
      if (!n || n.nodeType !== 1) return;
      const dx = n.getAttribute && n.getAttribute("data-xpath");
      const hit = (dx && dx === xpath) ||
        (fname && n.classList && n.classList.contains("o_field_widget") &&
         n.getAttribute("data-field") === fname);
      if (hit) { out.push(n); return; }   // Stop at the first hit, to avoid nested duplicate annotations
      const ch = n.children || [];
      for (let i = 0; i < ch.length; i++) walk(ch[i]);
    })(root);
    return out;
  }
  // Reflect attributes changes on the canvas (not just badges)
  function applyAttrPreview(tn, a) {
    if (!a || !a.name) return;
    const val = a.value != null ? String(a.value) : "";
    const on = val === "1" || val === "true" || val === "True";
    const lab = tn.querySelector ? tn.querySelector(".o_form_label") : null;
    if (a.name === "invisible" && on) tn.classList.add("o_invisible_modifier");
    else if (a.name === "readonly" && on) tn.classList.add("o_readonly_modifier");
    else if (a.name === "required" && on && lab && !lab.querySelector(".o_required"))
      lab.appendChild(el("span", { class: "o_required", text: " *" }));
    else if (a.name === "string" && lab) lab.textContent = val;
  }
  function applySlicePreview(root, slice, opt) {
    const o = opt || {};
    const label = o.label || slice.name || slice.id || t("slice.fallbackLabel");
    (slice.patches || []).forEach((p, pi) => {
      const pos = p.position || "after";
      const targets = findSliceTargets(root, p.xpath);
      if (!targets.length) {
        root.appendChild(el("div", { class: "o_slice_note", text:
          t("slice.noTarget", { label: label, n: pi + 1, xpath: p.xpath || t("slice.noXpath") }) }));
      }
      targets.forEach((tn) => {
        tn.classList.add("o_slice_target");
        if (!o.current) tn.classList.add("o_slice_inherited");
        const badge = el("div", {
          class: "o_slice_badge" + (o.current ? " current" : " inherited"),
          text: (o.current ? t("slice.currentBadge") : t("slice.inheritedBadge")) + sliceBadgeText(p, targetName(p.xpath)),
        });
        const pn = tn.parentNode;
        if (pn && pn.insertBefore) pn.insertBefore(badge, tn.nextSibling || null);
        else if (pn) pn.appendChild(badge);
        if (pos === "attributes") {
          (p.attrs || []).forEach((a) => applyAttrPreview(tn, a));
        } else if (pos === "replace") {
          tn.classList.add("o_slice_replaced");
        } else if (p.elements && p.elements.length) {
          const box = el("div", { class: "o_slice_insert", text:
            t("slice.insert", { label: label, pos: posTextShort(pos), colon: t("slice.colon"), elems: p.elements.map(describeElem).join(t("ui.listSep")) }) });
          if (pn) pn.insertBefore(box, pos === "before" ? tn : (badge.nextSibling || null));
        }
      });
    });
  }
  function renderLayers() {
    const card = el("div", { class: "card" });
    const a = getActive();
    const b = a.binding;
    card.appendChild(el("h2", { text: t("layers.title") }));
    card.appendChild(el("p", { class: "muted", text: t("layers.hint") }));
    const list = el("div", { class: "layers" });
    (b.views || []).forEach((v, vi) => {
      const isBase = (v.mode || "primary") !== "extension";
      const row = el("div", { class: "layer" + (vi === activeV ? " active" : "") });
      // The inherit input covers most of the row; bind "switch layer" explicitly to the head,
      // other blank areas of the row also switch, except inputs and action buttons.
      const switchLayer = (ev) => {
        if (ev) ev.stopPropagation();
        activeV = vi; selectedPath = null; pickXpathFor = null; pickHint = ""; rerenderAll();
      };
      row.addEventListener("click", (e) => {
        if (e.target.closest && e.target.closest(".layer-ctl, .layer-inherit")) return;
        switchLayer();
      });
      // Native button provides keyboard operation / focus / role; avoid <div role="button"> or hand-written Enter/Space handlers
      const head = el("button", { type: "button", class: "layer-head", "data-layer-idx": vi });
      head.addEventListener("click", switchLayer);
      head.appendChild(el("span", { class: "layer-name", text: v.name || v.id }));
      head.appendChild(el("span", { class: "layer-badge " + (isBase ? "base" : "slice"), text: isBase ? t("layers.base") : t("layers.slice") }));
      head.appendChild(el("span", { class: "layer-meta", text: t("layers.layerMeta", { n: vi, priority: v.priority != null ? " · p" + v.priority : "" }) }));
      row.appendChild(head);
      if (!isBase) {
        // Editable inherit: accepts a preceding layer id of this binding or a cross-module base-view xml_id containing '.'
        const dlId = "inherit-opts-" + activeB + "-" + vi;
        const dl = el("datalist", { id: dlId });
        (b.views || []).slice(0, vi).forEach((o) =>
          dl.appendChild(el("option", { value: o.id, text: t("layers.preceding", { id: o.id }) })));
        row.appendChild(el("input", {
          class: "layer-inherit", list: dlId, value: v.inherit || "",
          "aria-label": t("layers.inheritAria"),
          placeholder: t("layers.inheritPlaceholder"),
          title: t("layers.inheritTitle"),
          onchange: (e) => { v.inherit = e.target.value.trim(); normalizeLayerStack(b); rerenderAll(); },
        }));
        row.appendChild(dl);
      }
      const ctl = el("div", { class: "layer-ctl" });
      ctl.appendChild(el("button", { class: "sm", text: "▲", title: t("layers.moveUpTitle"), onclick: (e) => { e.stopPropagation(); moveLayer(b, vi, -1); } }));
      ctl.appendChild(el("button", { class: "sm", text: "▼", title: t("layers.moveDownTitle"), onclick: (e) => { e.stopPropagation(); moveLayer(b, vi, +1); } }));
      ctl.appendChild(el("button", { class: "sm danger", text: "✕", title: isBase ? t("layers.deleteBaseTitle") : t("layers.deleteSliceTitle"), onclick: (e) => {
        e.stopPropagation();
        if (isBase) { showNotice(t("notice.cannotDeleteBase"), t("notice.cannotDeleteBaseBody")); return; }
        b.views.splice(vi, 1);
        normalizeLayerStack(b);
        if (activeV >= b.views.length) activeV = Math.max(0, b.views.length - 1);
        selectedPath = null; pickXpathFor = null;
        rerenderAll();
      } }));
      row.appendChild(ctl);
      list.appendChild(row);
    });
    card.appendChild(list);
    card.appendChild(el("button", { class: "sm", text: t("layers.addSlice"), onclick: () => { addSlice(b); } }));
    return card;
  }
  function renderPatchEditor(view) {
    const frag = document.createDocumentFragment();
    const a = getActive();
    frag.appendChild(el("div", { class: "insp-title" }, [
      el("span", { text: t("patch.title") }),
      el("span", { class: "muted", text: t("patch.subtitle") }),
    ]));
    const patches = view.patches || (view.patches = []);
    if (!patches.length) frag.appendChild(el("div", { class: "muted", text: t("patch.empty") }));
    const base = layerBaseView(a.binding);
    const modelDef = getModel(a.binding.model);
    const baseModelDef = base ? getModel(base.view.model || a.binding.model) : modelDef;
    patches.forEach((p, pi) => {
      const sub = el("div", { class: "patch" });
      sub.appendChild(el("div", { class: "insp-title" }, [
        el("span", { text: t("patch.number", { n: pi + 1 }) }),
        el("span", { class: "muted", text: t("patch.layerPosition", { n: a.v, pos: p.position || "after" }) }),
      ]));
      const picking = pickXpathFor && pickXpathFor.viewIdx === a.v && pickXpathFor.patchIdx === pi;
      sub.appendChild(el("button", {
        class: "sm" + (picking ? " primary" : ""),
        text: picking ? t("patch.picking") : t("patch.pickTarget"),
        onclick: () => { pickXpathFor = picking ? null : { viewIdx: a.v, patchIdx: pi }; pickHint = ""; selectedPath = null; rerenderAll(); },
      }));
      sub.appendChild(el("label", { text: t("patch.xpathLabel") }));
      const tval = xpathFieldName(p.xpath) || p.xpath || "";
      sub.appendChild(el("input", {
        value: tval, placeholder: t("patch.xpathPlaceholder"),
        list: baseModelDef ? ensureFieldDatalist(baseModelDef) : undefined,
        oninput: (e) => {
          const v = e.target.value.trim();
          p.xpath = (v.indexOf("//") >= 0 || v.indexOf("@") >= 0) ? v
                  : (v ? '//field[@name="' + v + '"]' : "");
          updateCanvas();
        },
      }));
      sub.appendChild(el("label", { text: t("patch.positionLabel") }));
      const pos = el("select", { onchange: (e) => {
        const nw = e.target.value;
        p.position = nw;
        // Switching position migrates the payload in sync, so the output always satisfies the contract (attributes↔attrs are mutually exclusive)
        if (nw === "attributes") {
          delete p.elements;
          if (!p.attrs || !p.attrs.length) p.attrs = [{ name: "invisible", value: "1" }];
        } else {
          delete p.attrs;
          if (p.elements && !p.elements.length) delete p.elements;
        }
        selectedPath = null; pickXpathFor = null; rerenderAll();
      } });
      PATCH_POSITIONS.forEach((v) => pos.appendChild(el("option", {
        value: v, text: v, selected: (p.position || "after") === v ? "selected" : null,
      })));
      sub.appendChild(pos);
      if ((p.position || "after") !== "attributes") {
        sub.appendChild(el("label", { text: t("patch.insertedLabel") }));
        const pe = p.elements || [];
        const pl = el("div", { class: "patch-elems" });
        pe.forEach((elc, ei) => {
          const ePath = "bindings[" + activeB + "].views[" + activeV + "].patches[" + pi + "].elements[" + ei + "]";
          const chip = el("span", { class: "chip sm" + (selectedPath === ePath ? " active" : ""),
            text: describeElem(elc), title: t("patch.chipTitle"),
            onclick: () => { selectedPath = ePath; renderCanvas(); renderRight(); } });
          chip.appendChild(el("span", { class: "x", text: " ×", onclick: (ev) => {
            ev.stopPropagation(); pe.splice(ei, 1);
            if (selectedPath === ePath) selectedPath = null;
            rerenderAll();
          } }));
          pl.appendChild(chip);
        });
        sub.appendChild(pl);
        if (modelDef) {
          const sel = el("select", { onchange: (e) => {
            if (!e.target.value) return;
            const f = fieldOf(modelDef, e.target.value);
            (p.elements || (p.elements = [])).push({ kind: "field", name: e.target.value, string: f ? f.string : undefined });
            e.target.value = ""; rerenderAll();
          } });
          sel.appendChild(el("option", { value: "", text: t("patch.addField") }));
          modelDef.fields.forEach((f) => sel.appendChild(el("option", { value: f.name, text: f.name + " (" + f.type + ")" })));
          sub.appendChild(sel);
        }
        const kinds = ["group", "notebook", "page", "button", "separator", "label", "filter", "if", "foreach", "raw"];
        const ksel = el("select", { onchange: (e) => {
          const k = e.target.value; if (!k) return;
          (p.elements || (p.elements = [])).push(defaultPatchElement(k, modelDef));
          e.target.value = ""; rerenderAll();
        } });
        ksel.appendChild(el("option", { value: "", text: t("patch.addOther") }));
        kinds.forEach((k) => ksel.appendChild(el("option", { value: k, text: k })));
        sub.appendChild(ksel);
      } else {
        sub.appendChild(el("label", { text: t("patch.attrsLabel") }));
        const attrs = p.attrs || (p.attrs = []);
        attrs.forEach((at, ai) => {
          const r = el("div", { class: "row" });
          r.appendChild(el("input", { "aria-label": t("patch.attrName"), value: at.name || "", placeholder: t("patch.attrName"), oninput: (e) => { at.name = e.target.value; updateCanvas(); } }));
          r.appendChild(el("input", { "aria-label": t("patch.attrValue"), value: at.value != null ? at.value : "", placeholder: t("patch.attrValuePlaceholder"), oninput: (e) => { at.value = e.target.value; updateCanvas(); } }));
          r.appendChild(el("button", { class: "sm danger", text: "×", onclick: () => { attrs.splice(ai, 1); rerenderAll(); } }));
          sub.appendChild(r);
        });
        sub.appendChild(el("button", { class: "sm", text: t("patch.addAttribute"), onclick: () => { attrs.push({ name: "", value: "" }); rerenderAll(); } }));
      }
      sub.appendChild(el("button", { class: "sm danger", text: t("patch.delete"), onclick: () => {
        patches.splice(pi, 1); pickXpathFor = null; selectedPath = null; rerenderAll();
      } }));
      frag.appendChild(sub);
    });
    frag.appendChild(el("button", { class: "sm", text: t("patch.add"), onclick: () => {
      const base = layerBaseView(a.binding);
      const fname = base ? firstFieldName(base.view) : "name";
      patches.push({ xpath: '//field[@name="' + fname + '"]', position: "after" });
      pickXpathFor = null; rerenderAll();
    } }));
    return frag;
  }

  function renderFieldEditor(elem, path, modelName) {
    const frag = document.createDocumentFragment();
    const modelDef = getModel(modelName);
    frag.appendChild(el("label", { text: t("inspector.nameField") }));
    if (modelDef) {
      const listId = ensureFieldDatalist(modelDef);
      const inp = el("input", { list: listId, value: elem.name || "", placeholder: t("inspector.namePlaceholder"),
        oninput: (e) => { elem.name = e.target.value; updateCanvas(); },
        onchange: (e) => { onFieldChosen(elem, modelDef); rerenderAll(); } });
      frag.appendChild(inp);
      const f = fieldOf(modelDef, elem.name);
      if (f) {
        const meta = [f.type]; if (f.relation) meta.push("→ " + f.relation); if (f.required) meta.push(t("inspector.required")); if (f.readonly) meta.push(t("inspector.readonly"));
        frag.appendChild(el("div", { class: "typebadge", text: meta.join(" · ") }));
      } else if (elem.name) frag.appendChild(el("div", { class: "typebadge warn", text: t("inspector.fieldNotFound", { model: modelName }) }));
    } else {
      frag.appendChild(el("input", { value: elem.name || "", oninput: (e) => { elem.name = e.target.value; updateCanvas(); } }));
    }
    frag.appendChild(el("label", { text: t("inspector.stringLabel") }));
    frag.appendChild(el("input", { value: elem.string || "", placeholder: t("inspector.stringPlaceholder"), oninput: (e) => { elem.string = e.target.value; updateCanvas(); } }));
    frag.appendChild(el("label", { text: t("inspector.widgetLabel") }));
    if (modelDef && fieldOf(modelDef, elem.name)) {
      const f = fieldOf(modelDef, elem.name); const sug = widgetSuggestions(f.type);
      const wsel = el("select", { onchange: (e) => { elem.widget = e.target.value || undefined; if (!e.target.value) delete elem.widget; rerenderAll(); } });
      wsel.appendChild(el("option", { value: "", text: t("inspector.default") }));
      sug.forEach((w) => wsel.appendChild(el("option", { value: w, text: w, selected: elem.widget === w ? "selected" : null })));
      wsel.appendChild(el("option", { value: "__custom", text: t("inspector.customEllipsis") }));
      if (elem.widget && !sug.includes(elem.widget)) wsel.value = "__custom";
      frag.appendChild(wsel);
      if (!sug.includes(elem.widget) && elem.widget) frag.appendChild(el("input", { value: elem.widget, placeholder: t("inspector.customWidget"), oninput: (e) => { elem.widget = e.target.value; updateCanvas(); } }));
    } else {
      frag.appendChild(el("input", { value: elem.widget || "", placeholder: t("inspector.widgetPlaceholder"), oninput: (e) => { elem.widget = e.target.value; updateCanvas(); } }));
    }
    const ctrl = el("div", { class: "checkrow" });
    [["invisible", t("inspector.hidden")], ["readonly", t("inspector.readonly")], ["required", t("inspector.required")]].forEach(([key, label]) => {
      const lab = document.createElement("label"); lab.className = "chk";
      const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = !!(elem[key] === "1" || elem[key] === true);
      cb.addEventListener("change", () => { if (cb.checked) elem[key] = "1"; else delete elem[key]; updateCanvas(); });
      lab.appendChild(cb); lab.appendChild(document.createTextNode(label)); ctrl.appendChild(lab);
    });
    frag.appendChild(ctrl);
    frag.appendChild(el("label", { text: t("inspector.colspan") }));
    frag.appendChild(el("input", { type: "number", min: "1", value: elem.colspan || "", placeholder: "1", oninput: (e) => { const v = e.target.value.trim(); if (v === "") delete elem.colspan; else elem.colspan = parseInt(v, 10) || 1; updateCanvas(); } }));
    ["domain", "context", "groups"].forEach((k) => {
      frag.appendChild(el("label", { text: k }));
      frag.appendChild(el("input", { value: elem[k] || "", oninput: (e) => { elem[k] = e.target.value; updateCanvas(); } }));
    });
    const extraTxt = elem.extra && typeof elem.extra === "object" ? JSON.stringify(elem.extra) : "";
    frag.appendChild(el("label", { text: t("inspector.otherFields") }));
    const ta = el("textarea", { placeholder: '{"digits":[2,3]}', oninput: (e) => { const raw = e.target.value.trim(); if (!raw) { delete elem.extra; updateCanvas(); return; } try { elem.extra = JSON.parse(raw); updateCanvas(); } catch (_) {} } });
    ta.value = extraTxt; frag.appendChild(ta);
    return frag;
  }

  // ── Output card ──
  function renderOutputCard() {
    const card = el("div", { class: "card" });
    const tb = el("div", { class: "toolbar" });
    tb.appendChild(el("strong", { text: t("output.title") }));
    tb.appendChild(el("span", { class: "grow" }));
    const sf = el("input", { type: "file", id: "schemaFile", accept: ".json", "aria-label": t("output.schemaAria"), title: t("output.schemaTitle"), style: "width:auto;font-size:12px" });
    sf.addEventListener("change", (e) => { const f = e.target.files[0]; if (!f) return; const r = new FileReader(); r.onload = () => { try { liveSchema = JSON.parse(r.result); renderOutput(); } catch (err) { showNotice(t("output.schemaParseFailed"), err.message); } }; r.readAsText(f); });
    tb.appendChild(sf);
    const dlBtn = el("button", { class: "sm", id: "dlBtn", text: t("output.download") });
    const copyBtn = el("button", { class: "sm primary", id: "copyBtn", text: t("output.copy") });
    tb.appendChild(dlBtn);
    tb.appendChild(copyBtn);
    card.appendChild(tb);
    card.appendChild(el("div", { id: "status", class: "status warn", text: t("output.notValidated") }));
    card.appendChild(el("pre", { id: "yamlOut" }));
    const det = el("details");
    det.appendChild(el("summary", { text: t("output.archSummary") }));
    det.appendChild(el("p", { class: "muted", text: t("output.archHint") }));
    det.appendChild(el("pre", { id: "archOut" }));
    card.appendChild(det);

    // The card is still a detached node here, so bind events through local references;
    // document.querySelector("#dlBtn") would return null (this once broke the script on first render).
    dlBtn.addEventListener("click", () => { const { yaml } = currentOutput(); const blob = new Blob([yaml], { type: "text/yaml" }); const a = el("a", { href: URL.createObjectURL(blob), download: (state.module || "dsl") + ".yaml" }); document.body.appendChild(a); a.click(); a.remove(); });
    copyBtn.addEventListener("click", () => { const { yaml } = currentOutput(); navigator.clipboard.writeText(yaml).then(() => { copyBtn.textContent = t("output.copied"); setTimeout(() => (copyBtn.textContent = t("output.copy")), 1200); }); });
    // renderOutput() is called by renderRight() after the card is inserted into the document
    return card;
  }

  // ── Validation / output ──
  function toCleanSpec() {
    const s = JSON.parse(JSON.stringify(state, (k, v) => (k.startsWith("_") ? undefined : v)));
    s.bindings.forEach((b) => (b.views || []).forEach((v) => { delete v._i; }));
    return s;
  }
  function leanValidate() {
    const errs = [];
    if (!state.module) errs.push(t("valid.noModule"));
    if (!Array.isArray(state.bindings) || !state.bindings.length) errs.push(t("valid.bindingsEmpty"));
    // ── Three custom registrations (§2.1): same conclusions as the back-end check_registry_refs ──
    const reservedTypes = new Set(STANDARD_TYPES.concat(["custom"]));
    const tIds = new Set(), eDefs = new Set();
    (state.viewTypes || []).forEach((td, i) => {
      const p = "viewTypes[" + i + "]";
      if (!td.id) errs.push(p + ": " + t("valid.viewTypeMissingId"));
      else if (tIds.has(td.id)) errs.push(p + ": " + t("valid.duplicateId", { id: td.id }));
      else if (reservedTypes.has(td.id)) errs.push(p + ": " + t("valid.reservedId", { id: td.id }));
      if (td.id) tIds.add(td.id);
    });
    (state.viewElements || []).forEach((d, i) => {
      const p = "viewElements[" + i + "]";
      if (!d.id) errs.push(p + ": " + t("valid.elementMissingId"));
      else if (eDefs.has(d.id)) errs.push(p + ": " + t("valid.duplicateId", { id: d.id }));
      else if (KIND_DEFS[d.id]) errs.push(p + ": " + t("valid.builtinConflict", { id: d.id }));
      if (d.id) eDefs.add(d.id);
      (d.props || []).forEach((q, j) => { if (!q || !q.name) errs.push(p + ".props[" + j + "]: " + t("valid.propMissingName")); });
    });
    state.bindings.forEach((b, i) => {
      if (b.viewType && !reservedTypes.has(b.viewType) && !tIds.has(b.viewType))
        errs.push("bindings[" + i + "]: " + t("valid.viewTypeNotRegistered", { vt: b.viewType }));
      (b.views || []).forEach((v, j) => {
        if (v.viewType && !reservedTypes.has(v.viewType) && !tIds.has(v.viewType))
          errs.push("bindings[" + i + "].views[" + j + "]: " + t("valid.viewTypeNotRegisteredShort"));
        if (isExtension(v) && (b.viewType === "custom" || tIds.has(b.viewType) || b.custom))
          errs.push("bindings[" + i + "].views[" + j + "]: " + t("valid.customNoInherit"));
      });
    });
    (state.compositions || []).forEach((c, i) => {
      (c.views || []).forEach((r, j) => {
        if (r.viewType && !reservedTypes.has(r.viewType) && !tIds.has(r.viewType))
          errs.push("compositions[" + i + "].views[" + j + "]: " + t("valid.viewTypeNotRegisteredShort"));
      });
    });
    state.bindings.forEach((b, i) => {
      const bid = "bindings[" + i + "]"; if (!b.model) errs.push(bid + ": " + t("valid.missingModel")); if (!b.viewType) errs.push(bid + ": " + t("valid.missingViewType"));
      const modelDef = getModel(b.model);
      const views = b.views || [];
      const ids = views.map((v) => v.id);
      if (ids.some((x) => !x) || new Set(ids).size !== ids.length) errs.push(bid + ": " + t("valid.duplicateLayerId"));
      const primaries = views.filter((v) => !isExtension(v));
      const slices = views.filter(isExtension);
      if (primaries.length > 1) errs.push(bid + ": " + t("valid.multiplePrimaries"));
      if (!primaries.length && !slices.every((v) => isExternalInherit(v.inherit)))
        errs.push(bid + ": " + t("valid.noPrimary"));
      if (primaries.length && views.length && isExtension(views[0]))
        errs.push(bid + ": " + t("valid.layer0"));
      views.forEach((v, j) => {
        const vid = bid + ".views[" + j + "]";
        if (!v.id) errs.push(vid + ": " + t("valid.missingId"));
        if (isExtension(v)) {
          if (!v.inherit) errs.push(vid + ": " + t("valid.sliceNeedsInherit"));
          else if (!isExternalInherit(v.inherit)) {
            if (ids.indexOf(v.inherit) < 0) errs.push(vid + ": " + t("valid.inheritMissing", { id: v.inherit }));
            else if (ids.indexOf(v.inherit) >= j) errs.push(vid + ": " + t("valid.inheritPreceding"));
          }
          if (v.elements && v.elements.length) errs.push(vid + ": " + t("valid.sliceNoElements"));
        } else {
          if (v.inherit) errs.push(vid + ": " + t("valid.baseNoInherit"));
          if (v.patches && v.patches.length) errs.push(vid + ": " + t("valid.baseNoPatches"));
        }
        (v.patches || []).forEach((p, k) => {
          const pid = vid + ".patches[" + k + "]";
          if (!p.xpath || !String(p.xpath).trim()) errs.push(pid + ": " + t("valid.missingXpath"));
          if (UNSTABLE_XPATH.test(p.xpath || "")) errs.push(pid + ": " + t("valid.unstableXpath"));
          if (PATCH_POSITIONS.indexOf(p.position) < 0) errs.push(pid + ": " + t("valid.badPosition"));
          if (p.position === "attributes") {
            if (!p.attrs || !p.attrs.length) errs.push(pid + ": " + t("valid.attrsRequired"));
            if (p.elements && p.elements.length) errs.push(pid + ": " + t("valid.attrsNotAllowed"));
            (p.attrs || []).forEach((a, ai) => { if (!a.name) errs.push(pid + ".attrs[" + ai + "]: " + t("valid.propMissingName")); });
          } else if (p.attrs && p.attrs.length) {
            errs.push(pid + ": " + t("valid.positionNoAttrs", { pos: p.position }));
          }
          // Elements inside slices follow the same rules as the main view (the back-end dsl_validate does the same)
          validateElements(p.elements || [], pid + ".elements", modelDef, errs);
          (p.elements || []).forEach((e, ei) => {
            if (e && STRUCTURE_SCOPE[e.kind] && STRUCTURE_SCOPE[e.kind].indexOf(b.viewType) < 0)
              errs.push(pid + ".elements[" + ei + "]: " + t("valid.typeNotAllowed", { kind: e.kind, vt: b.viewType }));
          });
        });
        validateElements(v.elements || [], vid + ".elements", modelDef, errs);
        if (!isExtension(v)) validateStructure(v.elements || [], vid + ".elements", b.viewType, errs);
      });
    });
    (state.compositions || []).forEach((c, i) => { if (!c.model) errs.push("compositions[" + i + "]: " + t("valid.missingModel")); if (!Array.isArray(c.views) || !c.views.length) errs.push("compositions[" + i + "]: " + t("valid.compositionsNeedView")); });
    (state.menus || []).forEach((m, i) => { if (!m.id) errs.push("menus[" + i + "]: " + t("valid.missingId")); if (!m.name) errs.push("menus[" + i + "]: " + t("valid.missingName")); });
    (state.actions || []).forEach((a, i) => {
      const aid = "actions[" + i + "]";
      if (!a.id) errs.push(aid + ": " + t("valid.missingId"));
      if (a.type === "url" && !a.url) errs.push(aid + ": " + t("valid.urlNeedsUrl"));
      if (a.type === "server" && !a.model) errs.push(aid + ": " + t("valid.serverNeedsModel"));
      if (a.type === "client" && !a.tag) errs.push(aid + ": " + t("valid.clientNeedsTag"));
    });
    return errs;
  }
  function validateElements(arr, basePath, modelDef, errs) {
    (arr || []).forEach((e, k) => {
      const eid = basePath + "[" + k + "]";
      if (!e.kind) { errs.push(eid + ": " + t("valid.missingKind")); return; }
      const def = KIND_DEFS[e.kind]; if (!def) { errs.push(eid + ": " + t("valid.unknownKind", { kind: e.kind })); return; }
      (def.req || []).forEach((r) => { if (e[r] === undefined || e[r] === "" || e[r] === null) errs.push(eid + " (" + e.kind + ") " + t("valid.missingRequired", { key: r })); });
      if (e.kind === "customElement") {
        const d = viewElementDef(e.ref);
        if (!d) errs.push(eid + ": " + t("valid.refNotRegistered", { ref: e.ref || "" }));
        else (d.props || []).forEach((p) => {
          if (p && p.required && !(e.props && e.props[p.name] !== undefined) && p.default === undefined)
            errs.push(eid + ": " + t("valid.missingRequiredProp", { name: p.name }));
        });
      }
      if (e.kind === "field" && modelDef) {
        const f = fieldOf(modelDef, e.name);
        if (!f) errs.push(eid + ": " + t("valid.fieldNotInModel", { name: e.name, model: modelDef.name }));
        else if (e.widget) { const sug = widgetSuggestions(f.type); if (sug.length && !sug.includes(e.widget)) errs.push(eid + ": " + t("valid.badWidget", { w: e.widget, type: f.type })); }
      }
      if (def.children && e.children && e.children.length) validateElements(e.children, eid + ".children", modelDef, errs);
    });
  }
  // Structural bar check: same conclusions as the back-end validator/dsl_validate.check_structure_elements
  function validateStructure(elements, basePath, viewType, errs) {
    STRUCTURE_KINDS.forEach((kind) => {
      const pos = [];
      (elements || []).forEach((e, i) => { if (e && e.kind === kind) pos.push(i); });
      if (pos.length > 1) errs.push(basePath + ": " + t("valid.duplicateStruct", { count: pos.length, kind: kind }));
      if (pos.length && STRUCTURE_SCOPE[kind].indexOf(viewType) < 0)
        errs.push(basePath + ": " + t("valid.typeNotAllowed", { kind: kind, vt: viewType }) +
          t("valid.allowedTypes", { types: STRUCTURE_SCOPE[kind].join(" / ") }) );
      pos.forEach((i) => {
        const want = kind === "header" ? 0 : elements.length - 1;
        if (i !== want) errs.push(basePath + "[" + i + "]: " + kind + " " + t(kind === "header" ? "valid.mustBeFirst" : "valid.mustBeLast", { kind: kind }));
      });
    });
    (elements || []).forEach((e, i) => {
      const walk = (x, p) => {
        if (!x || typeof x !== "object") return;
        (x.children || []).forEach((c, ci) => {
          if (c && STRUCTURE_KINDS.indexOf(c.kind) >= 0)
            errs.push(p + ".children[" + ci + "]: " + t("valid.noNesting", { kind: c.kind }));
          walk(c, p + ".children[" + ci + "]");
        });
        (x.pages || []).forEach((pg, pi) => (pg.children || []).forEach((c, ci) => {
          const cp = p + ".pages[" + pi + "].children[" + ci + "]";
          if (c && STRUCTURE_KINDS.indexOf(c.kind) >= 0)
            errs.push(cp + ": " + t("valid.noNesting", { kind: c.kind }));
          walk(c, cp);
        }));
      };
      walk(e, basePath + "[" + i + "]");
    });
  }
  function ajvCtor() {
    // Compatible with the export shapes of various Ajv 8 browser builds: 2020.bundle.js → window.ajv2020,
    // ajv.bundle.js → window.ajv; some builds hang the constructor on .Ajv / .default.
    for (const c of [window.ajv2020, window.ajv, window.Ajv]) {
      if (typeof c === "function") return c;
      if (c && typeof c.Ajv === "function") return c.Ajv;
      if (c && typeof c.default === "function") return c.default;
    }
    return null;
  }
  function fullValidate() {
    const Ctor = ajvCtor();
    if (!liveSchema || !Ctor) return null;   // Offline: fall back to lean validation
    try {
      const ajv = new Ctor({ allErrors: true, strict: false });
      const v = ajv.compile(liveSchema);
      const ok = v(toCleanSpec());
      return ok ? [] : (v.errors || []).map((e) => (e.instancePath || "/") + " " + e.message);
    } catch (e) {
      return [t("valid.schemaCompileFailed", { msg: e.message }) +
        t("valid.schemaHint")];
    }
  }
  function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function attrsOf(e) {
    const skip = new Set(["kind", "children", "pages", "extra", "_i"]);
    const out = [];
    // Aligned with the generator qweb_ir._set_if: booleans are written as "1"/"0", not "true"/"false"
    const fmt = (v) => (typeof v === "boolean" ? (v ? "1" : "0") : v);
    for (const k in e) {
      if (skip.has(k)) continue;
      const val = e[k];
      if (val === "" || val == null) continue;
      out.push(k + '="' + esc(fmt(val)) + '"');
    }
    if (e.extra && typeof e.extra === "object")
      for (const k in e.extra) out.push(k + '="' + esc(fmt(e.extra[k])) + '"');
    return out.join(" ");
  }
  function customElementAttrs(e) {
    // A customElement's arch attributes = first-class keys (excluding ref/props) + props flattened key by key,
    // Symmetric with the back-end qweb_ir customElement branch; the tag name comes from the registry tag.
    const skip = new Set(["kind", "children", "pages", "extra", "_i", "ref", "props"]);
    const out = [];
    for (const k in e) {
      if (skip.has(k) || e[k] === "" || e[k] == null) continue;
      out.push(k + '="' + esc(e[k]) + '"');
    }
    for (const k in (e.props || {})) out.push(k + '="' + esc(e.props[k]) + '"');
    return out.join(" ");
  }
  function elemToXml(e, depth) {
    const pad = "  ".repeat(depth);
    // A notebook's child structure is pages[{string, children}], not children[]:
    // the generic attrsOf would join the array into pages="[object Object]" and drop all pages.
    if (e.kind === "notebook") {
      const inner = (e.pages || []).map((pg) => {
        const ppad = "  ".repeat(depth + 1);
        const head = ppad + '<page string="' + esc(pg.string || "") + '">';
        const kids = (pg.children || []).map((c) => elemToXml(c, depth + 2)).join("\n");
        return head + (kids ? "\n" + kids + "\n" + ppad : "") + "</page>";
      }).join("\n");
      return pad + "<notebook>" + (inner ? "\n" + inner + "\n" + pad : "") + "</notebook>";
    }
    const a = e.kind === "customElement" ? customElementAttrs(e) : attrsOf(e);
    const def = KIND_DEFS[e.kind] || {};
    let open, close, selfClose = false, inner = "";
    switch (e.kind) {
      case "if": open = '<t t-if="' + esc(e.cond) + '">'; close = "</t>"; break;
      case "foreach": open = '<t t-foreach="' + esc(e.expr) + '" t-as="' + esc(e.as) + '">'; close = "</t>"; break;
      case "set": open = '<t t-set="' + esc(e.name) + '" t-value="' + esc(e.value) + '"/>'; selfClose = true; break;
      case "dynamicAttr": { const m = e.mode || "attr"; open = m === "map" ? '<t t-att="' + esc(e.value) + '"/>' : '<t t-att-' + esc(e.attr) + '="' + esc(e.value) + '"/>'; selfClose = true; break; }
      case "call": open = '<t t-call="' + esc(e.name) + '"/>'; selfClose = true; break;
      case "slot": open = '<t t-slot="' + esc(e.name || "") + '"/>'; selfClose = true; break;
      case "component": open = "<" + esc(e.name) + " " + a + "/>"; selfClose = true; break;
      case "customElement": {
        const d = viewElementDef(e.ref);
        open = "<" + esc((d && d.tag) || e.ref || "customElement") + (a ? " " + a : "") + "/>";
        selfClose = true; break;
      }
      case "raw": return pad + "<!-- raw (" + esc(e.reason) + ") -->\n" + pad + (e.qweb || "");
      default: open = "<" + esc(e.kind) + (a ? " " + a : "") + ">"; close = "</" + esc(e.kind) + ">";
    }
    if (def.children && e.children && e.children.length) inner = "\n" + e.children.map((c) => elemToXml(c, depth + 1)).join("\n") + "\n" + pad;
    if (selfClose) return pad + open; return pad + open + inner + close;
  }
  function buildArch() {
    const lines = [];
    state.bindings.forEach((b) => { (b.views || []).forEach((v) => {
      const mode = v.mode || "primary";
      if (isCustomVType(b.viewType) && mode === "primary")
        lines.push(t("arch.customTypeComment", { type: esc(b.viewType) }));
      const rootTag = b.viewType === "list" || b.viewType === "tree" ? "tree" : b.viewType;
      if (mode === "extension") {
        // The root of an extension arch is <data>, consistent with the generator backend_a
        lines.push(t("arch.sliceComment", { id: esc(v.id), inherit: esc(v.inherit || "") }));
        lines.push("<data>");
        (v.patches || []).forEach((p) => {
          const pos = p.position || "after";
          lines.push('  <xpath expr="' + esc(p.xpath || "") + '" position="' + esc(pos) + '">');
          if (pos === "attributes") {
            (p.attrs || []).forEach((at) => lines.push('    <attribute name="' + esc(at.name || "") + '">' + esc(at.value != null ? at.value : "") + "</attribute>"));
          } else {
            (p.elements || []).forEach((e) => lines.push(elemToXml(e, 2)));
          }
          lines.push("  </xpath>");
        });
        lines.push("</data>");
        return;
      }
      lines.push("<" + rootTag + ' id="' + esc(v.id) + '">');
      (v.elements || []).forEach((e) => lines.push(elemToXml(e, 1)));
      lines.push("</" + rootTag + ">");
    }); });
    return lines.join("\n");
  }
  function currentOutput() {
    const clean = toCleanSpec();
    let yaml; try { yaml = window.jsyaml ? window.jsyaml.dump(clean, { lineWidth: 120, noRefs: true }) : JSON.stringify(clean, null, 2); } catch (_) { yaml = JSON.stringify(clean, null, 2); }
    return { yaml, clean };
  }
  function renderOutput() {
    const { yaml } = currentOutput();
    const yo = $("#yamlOut"); if (yo) yo.textContent = yaml;
    const lean = leanValidate(); const full = fullValidate();
    const errs = full ? lean.concat(full.filter((x) => !lean.includes(x))) : lean;
    const st = $("#status");
    if (!st) return;
    if (errs.length) {
      st.className = "status err"; st.innerHTML = "✗ " + t("status.problems", { count: errs.length }) + (full ? t("status.schemaValidated") : t("status.leanValidated"));
      const ul = el("ul", { class: "errs" }); errs.slice(0, 20).forEach((m) => ul.appendChild(el("li", { text: m }))); st.appendChild(ul);
    } else { st.className = "status ok"; st.textContent = full ? t("status.okSchema") : t("status.okLean"); }
    const arch = $("#archOut"); if (arch) arch.textContent = buildArch() || t("status.noArch");
  }

  // ── Startup ──
  // Preload sample models so the canvas is WYSIWYG out of the box (status bar pills / real field controls)
  Object.values(SAMPLE_MODELS).forEach((d) => { modelRegistry[d.name] = d; });
  document.addEventListener("dsl-designer:i18n-change", () => rerenderAll());
  const langSwitch = $("#langSwitch");
  if (langSwitch) {
    langSwitch.value = I18N.lang;
    langSwitch.addEventListener("change", (e) => I18N.setLang(e.target.value));
  }
  rerenderStatic();
  renderToolbox();
  renderCanvas();
  renderRight();
  initCtxToolbar();   // Focus-following contextual toolbar (drop / pick field / edit / delete)

  // Canvas click delegation: hit [data-path] selects that element; clicking blank space clears selection.
  // Root containers (data-path ending in .elements) do not enter the selected state — they are drop targets, not editable elements.
  const cvEl = $("#canvas");
  if (cvEl) cvEl.addEventListener("click", (e) => {
    const target = e.target;
    const node = target && target.closest ? target.closest("[data-path]") : null;
    if (node) {
      const p = node.getAttribute("data-path");
      if (/\.elements$/.test(p)) { selectElement(null); return; }
      selectElement(p, node.getAttribute("data-xpath"));
    } else if (target === cvEl) selectElement(null);
  });
})();
