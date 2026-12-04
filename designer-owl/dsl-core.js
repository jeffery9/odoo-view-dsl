/* Odoo View DSL · framework-agnostic DSL kernel (reused by the OWL component designer)
 *
 * This file depends on no UI framework; it provides only:
 *   - data contracts (KIND_DEFS / WIDGETS / STRUCTURE_* / VIEW_TYPES)
 *   - validation (leanValidate + buildArch, consistent with the back-end validator)
 *   - export serialization (elemToXml / buildArch / toCleanSpec)
 *   - id-tree utilities (injectIds / findNode / insertChild / removeNode / updateNode)
 *
 * Same contract and same output as the designer/ prototype: YAML output is byte-for-byte
 * equivalent (apart from one internal _id field, stripped on export).
 * Key architectural change (vs the prototype):
 *   - prototype: state addressed by path strings + full rerenderAll().
 *   - this kernel: every node has a stable _id; the store only performs local id-tree changes,
 *     and components subscribe to local subtrees by _id.
 */
(function (global) {
  "use strict";

  const I18N = window.DSL_OWL_DESIGNER_I18N;
  const t = I18N.t;

  // ---- kind definitions (identical to designer/app.js, keeping the contract equivalent) ----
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
  const STANDARD_TYPES = VIEW_TYPES.filter((t) => t !== "custom");
  // Order-sensitive structural bars: at most one each, only as the first / last root element
  const STRUCTURE_KINDS = ["header", "footer"];
  const STRUCTURE_SCOPE = { header: ["form", "list"], footer: ["form"] };

  const WIDGETS = {
    char: ["text", "email", "url", "phone", "password"], text: ["text", "html"], boolean: ["boolean", "boolean_toggle"],
    integer: ["integer", "handle", "priority"], float: ["float", "percentage", "progressbar"], monetary: ["monetary"],
    date: ["date"], datetime: ["datetime"], selection: ["selection", "radio", "statusbar"],
    many2one: ["many2one", "many2one_avatar", "many2one_button"], one2many: ["one2many", "list", "kanban", "form"],
    many2many: ["many2many", "many2many_tags", "many2many_binary", "kanban"], binary: ["binary", "image", "pdf_viewer"],
  };

  // ---- id utilities ----
  let _seq = 0;
  function freshId(prefix) { return (prefix || "n") + "_" + (++_seq); }

  // Inject a stable _id into every node of the tree (idempotent: existing _ids are kept)
  function injectIds(node, seen) {
    seen = seen || new Set();
    if (!node || typeof node !== "object") return;
    if (!node._id) node._id = freshId(node.kind || "node");
    if (seen.has(node._id)) return; seen.add(node._id);
    if (Array.isArray(node.children)) node.children.forEach((c) => injectIds(c, seen));
    if (Array.isArray(node.pages)) node.pages.forEach((p) => { injectIds(p, seen); if (Array.isArray(p.children)) p.children.forEach((c) => injectIds(c, seen)); });
    if (Array.isArray(node.elements)) node.elements.forEach((c) => injectIds(c, seen));
    if (Array.isArray(node.patches)) node.patches.forEach((p) => {
      if (!p._id) p._id = freshId("patch");   // the patch itself is a drop container and must be addressable
      if (Array.isArray(p.elements)) p.elements.forEach((c) => injectIds(c, seen));
    });
  }
  function injectStateIds(state) {
    (state.bindings || []).forEach((b) => (b.views || []).forEach((v) => { injectIds(v); }));
    (state.viewTypes || []).forEach((t) => { if (!t._id) t._id = freshId("vt"); });
    (state.viewElements || []).forEach((d) => { if (!d._id) d._id = freshId("ve"); });
    (state.actions || []).forEach((a) => { if (!a._id) a._id = freshId("act"); });
  }

  // Depth-first node lookup; returns { node, parent, index, path, container }
  function findNode(root, id, ctx) {
    ctx = ctx || { parent: null, index: -1, path: "", container: null };
    if (!root || typeof root !== "object") return null;
    if (root._id === id) return { node: root, parent: ctx.parent, index: ctx.index, path: ctx.path, container: ctx.container };
    const walk = (arr, parent, basePath, container) => {
      if (!Array.isArray(arr)) return null;
      for (let i = 0; i < arr.length; i++) {
        const r = findNode(arr[i], id, { parent, index: i, path: basePath + "[" + i + "]", container: container || parent });
        if (r) return r;
      }
      return null;
    };
    let r;
    if (Array.isArray(root.children)) { r = walk(root.children, root, ctx.path + ".children", root); if (r) return r; }
    if (Array.isArray(root.pages)) {
      for (let pi = 0; pi < root.pages.length; pi++) {
        const pg = root.pages[pi];
        r = findNode(pg, id, { parent: root, index: pi, path: ctx.path + ".pages[" + pi + "]", container: root });
        if (r) return r;
        if (Array.isArray(pg.children)) { r = walk(pg.children, pg, ctx.path + ".pages[" + pi + "].children", pg); if (r) return r; }
      }
    }
    // View-root elements (base layer) and slice patches[].elements (extension layer)
    if (Array.isArray(root.elements)) { r = walk(root.elements, root, ctx.path + ".elements", root); if (r) return r; }
    if (Array.isArray(root.patches)) {
      for (let pk = 0; pk < root.patches.length; pk++) {
        const pch = root.patches[pk];
        // The patch itself can also be the parent container (new components land in patch.elements)
        if (pch._id === id) return { node: pch, parent: root, index: pk, path: ctx.path + ".patches[" + pk + "]", container: root };
        if (Array.isArray(pch.elements)) { r = walk(pch.elements, pch, ctx.path + ".patches[" + pk + "].elements", pch); if (r) return r; }
      }
    }
    return null;
  }

  // Look up a node by id in the state (starting from each view root)
  function locate(state, id) {
    for (const b of (state.bindings || [])) {
      for (const v of (b.views || [])) {
        const r = findNode(v, id, { parent: null, index: -1, path: "", container: null });
        if (r) return Object.assign({ binding: b, view: v }, r);
      }
    }
    return null;
  }

  // "footer always last" invariant: insert before it when the last element is a footer
  function appendBeforeFooter(arr, obj) {
    if (!Array.isArray(arr)) return false;
    const last = arr[arr.length - 1];
    if (last && last.kind === "footer") arr.splice(arr.length - 1, 0, obj);
    else arr.push(obj);
    return true;
  }
  function insertChild(state, parentId, index, node) {
    injectIds(node);
    const loc = locate(state, parentId);
    if (!loc) return false;
    const p = loc.node;
    let arr;
    // notebook: land in the children of the currently active page
    if (p.kind === "notebook") {
      const pages = p.pages || (p.pages = []);
      const pi = (state._notebookActive && state._notebookActive[p._id] != null) ? state._notebookActive[p._id] : 0;
      const page = pages[pi] || (pages[pi] = { string: t("demo.pageN", { n: pi + 1 }), children: [] });
      if (!page.children) page.children = [];
      arr = page.children;
    } else if (p.kind === "page") {
      if (!p.children) p.children = [];
      arr = p.children;
    } else if (!p.kind && p.elements) {
      // View root (no kind, but holds elements): land in root elements, keeping footer last
      arr = p.elements || (p.elements = []);
    } else {
      arr = p.children || (p.children = []);
    }
    if (index == null || index >= arr.length) return appendBeforeFooter(arr, node);
    if (arr[index] && arr[index].kind === "footer") return appendBeforeFooter(arr, node);
    arr.splice(index, 0, node);
    return true;
  }
  function removeNode(state, id) {
    const loc = locate(state, id);
    if (!loc || !loc.parent) return false;
    const p = loc.parent;
    // A node may live in one of four arrays: container children, notebook pages, view-root
    // elements, or a slice's patch.elements. Compare by reference to find the real owner.
    const candidates = [p.children, p.pages, p.elements];
    for (const arr of candidates) {
      if (!Array.isArray(arr)) continue;
      const i = arr.indexOf(loc.node);
      if (i >= 0) { arr.splice(i, 1); return true; }
    }
    if (Array.isArray(p.patches)) {
      for (const pch of p.patches) {
        if (!Array.isArray(pch.elements)) continue;
        const i = pch.elements.indexOf(loc.node);
        if (i >= 0) { pch.elements.splice(i, 1); return true; }
      }
    }
    return false;
  }
  function updateNode(state, id, patch) {
    const loc = locate(state, id);
    if (!loc) return false;
    Object.assign(loc.node, patch);
    return true;
  }
  function getChildren(loc) {
    if (!loc || !loc.node) return [];
    const n = loc.node;
    if (n.kind === "notebook") {
      const pages = n.pages || [];
      const pi = 0; // callers choose via state._notebookActive; here the first page is a placeholder
      return pages.length ? (pages[pi].children || []) : [];
    }
    return n.children || [];
  }

  // ---- Locating iron rule: only @name is a stable, unique key (in sync with back-end PATCH_XPATH_UNSTABLE) ----
  const XPATH_KINDS = new Set(["field", "filter", "button", "group", "div", "label",
    "separator", "page", "notebook", "header", "footer", "subview"]);
  function xpathForElement(e) {
    if (!e || !e.kind || !e.name || !XPATH_KINDS.has(e.kind)) return null;
    const q = (s) => '"' + String(s).replace(/"/g, '\\"') + '"';
    return "//" + e.kind + "[@name=" + q(e.name) + "]";
  }
  const UNSTABLE_XPATH = /@\s*(?:string|for)\b/i;
  function targetName(xpath) {
    if (!xpath) return null;
    const m = String(xpath).match(/@name\s*=\s*['"]([^'"]+)['"]/);
    return m ? m[1] : null;
  }
  function fieldOf(modelDef, name) { return modelDef ? modelDef.fields.find((f) => f.name === name) || null : null; }
  function widgetSuggestions(type) { return WIDGETS[type] || []; }
  function describeElem(e) { return e && e.kind === "field" ? (e.name || "field") : (e && e.kind) || "?"; }
  function posTextShort(pos) {
    return {
      after: t("pos.after"), before: t("pos.before"), inside: t("pos.inside"),
      replace: t("pos.replace"), attributes: t("pos.attributes")
    }[pos] || pos;
  }
  function defaultPatchElement(kind, modelDef) {
    const f = modelDef && modelDef.fields && modelDef.fields[0];
    switch (kind) {
      case "field": return { kind, name: f ? f.name : "name" };
      case "button": return { kind, string: t("demo.button"), type: "object" };
      case "group": return { kind, string: t("demo.group"), children: [] };
      case "notebook": return { kind, pages: [{ string: t("demo.pageN", { n: 1 }), children: [] }] };
      case "page": return { kind, string: t("demo.page"), children: [] };
      case "separator": return { kind, string: t("demo.separator") };
      case "label": return { kind, string: t("demo.label") };
      case "div": return { kind, class: "oe_title", children: [] };
      case "filter": return { kind, name: "my_filter", string: t("demo.myFilter") };
      case "if": return { kind, cond: "records", children: [] };
      case "foreach": return { kind, expr: "records", as: "rec", children: [] };
      case "raw": return { kind, qweb: "<span/>", reason: t("demo.rawReason") };
      default: return { kind };
    }
  }

  // ---- Validation (lean, consistent with back-end dsl_validate) ----
  function customTypeIds(spec) { return (spec.viewTypes || []).map((t) => t.id).filter(Boolean); }
  function isCustomVType(spec, vt) { return vt === "custom" || customTypeIds(spec).indexOf(vt) >= 0; }
  function viewTypeDef(spec, id) { return (spec.viewTypes || []).find((d) => d.id === id) || null; }
  function viewElementDef(spec, id) { return (spec.viewElements || []).find((d) => d.id === id) || null; }
  function isExtension(v) { return !!v && (v.mode || "primary") === "extension"; }
  function isExternalInherit(ref) { return typeof ref === "string" && ref.indexOf(".") >= 0; }

  function validateElements(spec, arr, basePath, modelDef, errs) {
    (arr || []).forEach((e, k) => {
      const eid = basePath + "[" + k + "]";
      if (!e.kind) { errs.push(eid + ": " + t("validate.missingKind")); return; }
      const def = KIND_DEFS[e.kind]; if (!def) { errs.push(eid + ": " + t("validate.unknownKind", { kind: e.kind })); return; }
      (def.req || []).forEach((r) => { if (e[r] === undefined || e[r] === "" || e[r] === null) errs.push(eid + " " + t("validate.missingRequired", { kind: e.kind, name: r })); });
      if (e.kind === "customElement") {
        const d = viewElementDef(spec, e.ref);
        if (!d) errs.push(eid + ": " + t("validate.refNotRegistered", { name: e.ref || "" }));
        else (d.props || []).forEach((p) => {
          if (p && p.required && !(e.props && e.props[p.name] !== undefined) && p.default === undefined)
            errs.push(eid + ": " + t("validate.missingProp", { name: p.name }));
        });
      }
      if (e.kind === "field" && modelDef) {
        const f = fieldOf(modelDef, e.name);
        if (!f) errs.push(eid + ": " + t("validate.fieldNotInModel", { name: e.name, model: modelDef.name }));
        else if (e.widget) { const sug = widgetSuggestions(f.type); if (sug.length && !sug.includes(e.widget)) errs.push(eid + ": " + t("validate.widgetMismatch", { name: e.widget, model: f.type })); }
      }
      if (def.children && e.children && e.children.length) validateElements(spec, e.children, eid + ".children", modelDef, errs);
    });
  }
  function validateStructure(elements, basePath, viewType, errs) {
    STRUCTURE_KINDS.forEach((kind) => {
      const pos = [];
      (elements || []).forEach((e, i) => { if (e && e.kind === kind) pos.push(i); });
      if (pos.length > 1) errs.push(basePath + ": " + t("validate.tooManyStructural", { n: pos.length, kind: kind }));
      if (pos.length && STRUCTURE_SCOPE[kind].indexOf(viewType) < 0)
        errs.push(basePath + ": " + t("validate.structuralScope", { kind: kind, viewType: viewType, scope: STRUCTURE_SCOPE[kind].join(" / ") }));
      pos.forEach((i) => {
        const want = kind === "header" ? 0 : elements.length - 1;
        if (i !== want) errs.push(basePath + "[" + i + "]: " + t("validate.structuralPosition", { kind: kind, want: t(kind === "header" ? "validate.firstElement" : "validate.lastElement") }));
      });
    });
    (elements || []).forEach((e, i) => {
      const walk = (x, p) => {
        if (!x || typeof x !== "object") return;
        (x.children || []).forEach((c, ci) => {
          if (c && STRUCTURE_KINDS.indexOf(c.kind) >= 0)
            errs.push(p + ".children[" + ci + "]: " + t("validate.structuralNested", { kind: c.kind }));
          walk(c, p + ".children[" + ci + "]");
        });
        (x.pages || []).forEach((pg, pi) => (pg.children || []).forEach((c, ci) => {
          const cp = p + ".pages[" + pi + "].children[" + ci + "]";
          if (c && STRUCTURE_KINDS.indexOf(c.kind) >= 0)
            errs.push(cp + ": " + t("validate.structuralNested", { kind: c.kind }));
          walk(c, cp);
        }));
      };
      walk(e, basePath + "[" + i + "]");
    });
  }
  function leanValidate(spec) {
    const errs = [];
    if (!spec.module) errs.push(t("validate.missingModule"));
    if (!Array.isArray(spec.bindings) || !spec.bindings.length) errs.push(t("validate.emptyBindings"));
    const reservedTypes = new Set(STANDARD_TYPES.concat(["custom"]));
    const tIds = new Set(), eDefs = new Set();
    (spec.viewTypes || []).forEach((vt, i) => {
      const p = "viewTypes[" + i + "]";
      if (!vt.id) errs.push(p + ": " + t("validate.missingTypeId"));
      else if (tIds.has(vt.id)) errs.push(p + ": " + t("validate.duplicateId", { name: vt.id }));
      else if (reservedTypes.has(vt.id)) errs.push(p + ": " + t("validate.reservedTypeId", { name: vt.id }));
      if (vt.id) tIds.add(vt.id);
    });
    (spec.viewElements || []).forEach((d, i) => {
      const p = "viewElements[" + i + "]";
      if (!d.id) errs.push(p + ": " + t("validate.missingRefId"));
      else if (eDefs.has(d.id)) errs.push(p + ": " + t("validate.duplicateId", { name: d.id }));
      else if (KIND_DEFS[d.id]) errs.push(p + ": " + t("validate.kindNameConflict", { name: d.id }));
      if (d.id) eDefs.add(d.id);
      (d.props || []).forEach((q, j) => { if (!q || !q.name) errs.push(p + ".props[" + j + "]: " + t("validate.missingPropName")); });
    });
    spec.bindings.forEach((b, i) => {
      if (b.viewType && !reservedTypes.has(b.viewType) && !tIds.has(b.viewType))
        errs.push("bindings[" + i + "]: " + t("validate.viewTypeNotRegistered", { name: b.viewType }));
      (b.views || []).forEach((v, j) => {
        if (v.viewType && !reservedTypes.has(v.viewType) && !tIds.has(v.viewType))
          errs.push("bindings[" + i + "].views[" + j + "]: " + t("validate.viewTypeNotRegisteredShort"));
        if (isExtension(v) && (b.viewType === "custom" || tIds.has(b.viewType) || b.custom))
          errs.push("bindings[" + i + "].views[" + j + "]: " + t("validate.customNoInherit"));
      });
    });
    (spec.compositions || []).forEach((c, i) => {
      (c.views || []).forEach((r, j) => {
        if (r.viewType && !reservedTypes.has(r.viewType) && !tIds.has(r.viewType))
          errs.push("compositions[" + i + "].views[" + j + "]: " + t("validate.viewTypeNotRegisteredShort"));
      });
    });
    spec.bindings.forEach((b, i) => {
      const bid = "bindings[" + i + "]"; if (!b.model) errs.push(bid + ": " + t("validate.missingModel")); if (!b.viewType) errs.push(bid + ": " + t("validate.missingViewType"));
      const modelDef = spec._modelRegistry && spec._modelRegistry[b.model] || null;
      const views = b.views || [];
      const ids = views.map((v) => v.id);
      if (ids.some((x) => !x) || new Set(ids).size !== ids.length) errs.push(bid + ": " + t("validate.layerIdDuplicate"));
      const primaries = views.filter((v) => !isExtension(v));
      const slices = views.filter(isExtension);
      if (primaries.length > 1) errs.push(bid + ": " + t("validate.onePrimary"));
      if (!primaries.length && !slices.every((v) => isExternalInherit(v.inherit)))
        errs.push(bid + ": " + t("validate.noPrimaryExternal"));
      if (primaries.length && views.length && isExtension(views[0]))
        errs.push(bid + ": " + t("validate.layer0Primary"));
      views.forEach((v, j) => {
        const vid = bid + ".views[" + j + "]";
        if (!v.id) errs.push(vid + ": " + t("validate.missingId"));
        if (isExtension(v)) {
          if (!v.inherit) errs.push(vid + ": " + t("validate.sliceNeedsInherit"));
          else if (!isExternalInherit(v.inherit)) {
            if (ids.indexOf(v.inherit) < 0) errs.push(vid + ": " + t("validate.inheritMissing", { name: v.inherit }));
            else if (ids.indexOf(v.inherit) >= j) errs.push(vid + ": " + t("validate.inheritOrder"));
          }
          if (v.elements && v.elements.length) errs.push(vid + ": " + t("validate.sliceNoElements"));
        } else {
          if (v.inherit) errs.push(vid + ": " + t("validate.primaryNoInherit"));
          if (v.patches && v.patches.length) errs.push(vid + ": " + t("validate.primaryNoPatches"));
        }
        (v.patches || []).forEach((p, k) => {
          const pid = vid + ".patches[" + k + "]";
          if (!p.xpath || !String(p.xpath).trim()) errs.push(pid + ": " + t("validate.missingXpath"));
          if (UNSTABLE_XPATH.test(p.xpath || "")) errs.push(pid + ": " + t("validate.unstableXpath"));
          if (PATCH_POSITIONS.indexOf(p.position) < 0) errs.push(pid + ": " + t("validate.invalidPosition"));
          if (p.position === "attributes") {
            if (!p.attrs || !p.attrs.length) errs.push(pid + ": " + t("validate.attributesNeedAttrs"));
            if (p.elements && p.elements.length) errs.push(pid + ": " + t("validate.attributesNoElements"));
            (p.attrs || []).forEach((a, ai) => { if (!a.name) errs.push(pid + ".attrs[" + ai + "]: " + t("validate.missingPropName")); });
          } else if (p.attrs && p.attrs.length) {
            errs.push(pid + ": " + t("validate.positionNoAttrs", { viewType: p.position }));
          }
          validateElements(spec, p.elements || [], pid + ".elements", modelDef, errs);
          (p.elements || []).forEach((e, ei) => {
            if (e && STRUCTURE_SCOPE[e.kind] && STRUCTURE_SCOPE[e.kind].indexOf(b.viewType) < 0)
              errs.push(pid + ".elements[" + ei + "]: " + e.kind + " " + t("validate.notForViewType", { viewType: b.viewType }));
          });
        });
        validateElements(spec, v.elements || [], vid + ".elements", modelDef, errs);
        if (!isExtension(v)) validateStructure(v.elements || [], vid + ".elements", b.viewType, errs);
      });
    });
    (spec.compositions || []).forEach((c, i) => { if (!c.model) errs.push("compositions[" + i + "]: " + t("validate.missingModel")); if (!Array.isArray(c.views) || !c.views.length) errs.push("compositions[" + i + "]: " + t("validate.compositionNeedsView")); });
    (spec.menus || []).forEach((m, i) => { if (!m.id) errs.push("menus[" + i + "]: " + t("validate.missingId")); if (!m.name) errs.push("menus[" + i + "]: " + t("validate.missingName")); });
    (spec.actions || []).forEach((a, i) => {
      const aid = "actions[" + i + "]";
      if (!a.id) errs.push(aid + ": " + t("validate.missingId"));
      if (a.type === "url" && !a.url) errs.push(aid + ": " + t("validate.urlNeedsUrl"));
      if (a.type === "server" && !a.model) errs.push(aid + ": " + t("validate.serverNeedsModel"));
      if (a.type === "client" && !a.tag) errs.push(aid + ": " + t("validate.clientNeedsTag"));
    });
    return errs;
  }

  // ---- Serialization ----
  function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function attrsOf(e) {
    const skip = new Set(["kind", "children", "pages", "extra", "_i", "_id"]);
    const out = [];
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
  function customElementAttrs(spec, e) {
    const skip = new Set(["kind", "children", "pages", "extra", "_i", "_id", "ref", "props"]);
    const out = [];
    for (const k in e) {
      if (skip.has(k) || e[k] === "" || e[k] == null) continue;
      out.push(k + '="' + esc(e[k]) + '"');
    }
    for (const k in (e.props || {})) out.push(k + '="' + esc(e.props[k]) + '"');
    return out.join(" ");
  }
  function elemToXml(spec, e, depth) {
    const pad = "  ".repeat(depth);
    if (e.kind === "notebook") {
      const inner = (e.pages || []).map((pg) => {
        const ppad = "  ".repeat(depth + 1);
        const head = ppad + '<page string="' + esc(pg.string || "") + '">';
        const kids = (pg.children || []).map((c) => elemToXml(spec, c, depth + 2)).join("\n");
        return head + (kids ? "\n" + kids + "\n" + ppad : "") + "</page>";
      }).join("\n");
      return pad + "<notebook>" + (inner ? "\n" + inner + "\n" + pad : "") + "</notebook>";
    }
    const a = e.kind === "customElement" ? customElementAttrs(spec, e) : attrsOf(e);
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
        const d = viewElementDef(spec, e.ref);
        open = "<" + esc((d && d.tag) || e.ref || "customElement") + (a ? " " + a : "") + "/>";
        selfClose = true; break;
      }
      case "raw": return pad + "<!-- raw (" + esc(e.reason) + ") -->\n" + pad + (e.qweb || "");
      default: open = "<" + esc(e.kind) + (a ? " " + a : "") + ">"; close = "</" + esc(e.kind) + ">";
    }
    if (def.children && e.children && e.children.length) inner = "\n" + e.children.map((c) => elemToXml(spec, c, depth + 1)).join("\n") + "\n" + pad;
    if (selfClose) return pad + open; return pad + open + inner + close;
  }
  function buildArch(spec) {
    const lines = [];
    spec.bindings.forEach((b) => { (b.views || []).forEach((v) => {
      const mode = v.mode || "primary";
      if (isCustomVType(spec, b.viewType) && mode === "primary")
        lines.push(t("validate.archCustomTypeComment", { viewType: esc(b.viewType) }));
      const rootTag = b.viewType === "list" || b.viewType === "tree" ? "tree" : b.viewType;
      if (mode === "extension") {
        lines.push(t("validate.archSliceComment", { name: esc(v.id), model: esc(v.inherit || "") }));
        lines.push("<data>");
        (v.patches || []).forEach((p) => {
          const pos = p.position || "after";
          lines.push('  <xpath expr="' + esc(p.xpath || "") + '" position="' + esc(pos) + '">');
          if (pos === "attributes") {
            (p.attrs || []).forEach((at) => lines.push('    <attribute name="' + esc(at.name || "") + '">' + esc(at.value != null ? at.value : "") + "</attribute>"));
          } else {
            (p.elements || []).forEach((e) => lines.push(elemToXml(spec, e, 2)));
          }
          lines.push("  </xpath>");
        });
        lines.push("</data>");
        return;
      }
      lines.push("<" + rootTag + ' id="' + esc(v.id) + '">');
      (v.elements || []).forEach((e) => lines.push(elemToXml(spec, e, 1)));
      lines.push("</" + rootTag + ">");
    }); });
    return lines.join("\n");
  }
  // Export: strip internal _id / _i / _notebookActive
  function toCleanSpec(spec) {
    const clone = JSON.parse(JSON.stringify(spec, (k, v) =>
      (k.startsWith("_") ? undefined : v)));
    return clone;
  }

  // ---- Model registry (designer context, not written into the DSL) ----
  const SAMPLE_MODELS = {
    "res.partner": {
      name: "res.partner", label: t("demo.model.res.partner"),
      fields: [
        { name: "name", type: "char", string: t("demo.rp.name"), required: true },
        { name: "email", type: "char", string: t("demo.rp.email"), widget: "email" },
        { name: "phone", type: "char", string: t("demo.rp.phone"), widget: "phone" },
        { name: "website", type: "char", string: t("demo.rp.website"), widget: "url" },
        { name: "is_company", type: "boolean", string: t("demo.rp.isCompany") },
        { name: "active", type: "boolean", string: t("demo.rp.active") },
        { name: "category_id", type: "many2many", string: t("demo.rp.tags"), relation: "res.partner.category" },
        { name: "company_id", type: "many2one", string: t("demo.rp.company"), relation: "res.company" },
        { name: "country_id", type: "many2one", string: t("demo.rp.country"), relation: "res.country" },
        { name: "street", type: "char", string: t("demo.rp.street") },
        { name: "city", type: "char", string: t("demo.rp.city") },
        { name: "zip", type: "char", string: t("demo.rp.zip") },
        { name: "comment", type: "text", string: t("demo.rp.comment") },
        { name: "customer_rank", type: "integer", string: t("demo.rp.customerRank") },
        { name: "credit_limit", type: "monetary", string: t("demo.rp.creditLimit"), relation: "res.currency" },
        { name: "create_date", type: "datetime", string: t("demo.rp.createDate") }
      ]
    },
    "sale.order": {
      name: "sale.order", label: t("demo.model.sale.order"),
      fields: [
        { name: "name", type: "char", string: t("demo.so.name"), readonly: true },
        { name: "partner_id", type: "many2one", string: t("demo.so.partner"), relation: "res.partner", required: true },
        { name: "company_id", type: "many2one", string: t("demo.rp.company"), relation: "res.company" },
        { name: "date_order", type: "datetime", string: t("demo.so.dateOrder") },
        { name: "validity_date", type: "date", string: t("demo.so.validityDate") },
        { name: "state", type: "selection", string: t("demo.so.state"), readonly: true, selection: [["draft", t("demo.state.draft")], ["sent", t("demo.state.sent")], ["sale", t("demo.state.sale")], ["done", t("demo.state.done")], ["cancel", t("demo.state.cancel")]] },
        { name: "user_id", type: "many2one", string: t("demo.so.user"), relation: "res.users" },
        { name: "pricelist_id", type: "many2one", string: t("demo.so.pricelist"), relation: "product.pricelist" },
        { name: "order_line", type: "one2many", string: t("demo.so.orderLine"), relation: "sale.order.line" },
        { name: "note", type: "text", string: t("demo.so.note") },
        { name: "client_order_ref", type: "char", string: t("demo.so.customerRef") },
        { name: "amount_total", type: "monetary", string: t("demo.so.amountTotal"), readonly: true, relation: "res.currency" }
      ]
    },
    "sale.order.line": {
      name: "sale.order.line", label: t("demo.model.sale.order.line"),
      fields: [
        { name: "sequence", type: "integer", string: t("demo.sol.sequence") },
        { name: "name", type: "text", string: t("demo.sol.name") },
        { name: "order_id", type: "many2one", string: t("demo.sol.order"), relation: "sale.order", readonly: true },
        { name: "product_id", type: "many2one", string: t("demo.sol.product"), relation: "product.product", required: true },
        { name: "product_uom_qty", type: "float", string: t("demo.sol.qty"), required: true },
        { name: "product_uom", type: "many2one", string: t("demo.sol.uom"), relation: "uom.uom" },
        { name: "price_unit", type: "float", string: t("demo.sol.priceUnit") },
        { name: "discount", type: "float", string: t("demo.sol.discount") },
        { name: "tax_id", type: "many2many", string: t("demo.sol.tax"), relation: "account.tax" },
        { name: "customer_lead", type: "float", string: t("demo.sol.lead") },
        { name: "price_subtotal", type: "monetary", string: t("demo.sol.subtotal"), readonly: true, relation: "res.currency" },
        { name: "price_total", type: "monetary", string: t("demo.sol.total"), readonly: true, relation: "res.currency" },
        { name: "qty_delivered", type: "float", string: t("demo.sol.delivered"), readonly: true },
        { name: "qty_invoiced", type: "float", string: t("demo.sol.invoiced"), readonly: true },
        { name: "state", type: "selection", string: t("demo.so.state"), readonly: true, selection: [["draft", t("demo.state.draft")], ["sale", t("demo.state.sale")], ["cancel", t("demo.state.cancel")]] },
        { name: "currency_id", type: "many2one", string: t("demo.sol.currency"), relation: "res.currency", readonly: true },
        { name: "company_id", type: "many2one", string: t("demo.rp.company"), relation: "res.company" }
      ]
    }
  };
  // Default initial spec (equivalent to the designer/ prototype, for output comparison)
  function defaultSpec() {
    return {
      module: "dsl_gen",
      viewTypes: [], viewElements: [],
      bindings: [{
        model: "sale.order", viewType: "form",
        views: [
          { id: "base", mode: "primary", elements: [
            { kind: "header", children: [
              { kind: "button", name: "action_confirm", string: t("demo.confirmOrder"), type: "object" },
              { kind: "button", name: "action_quotation_send", string: t("demo.sendQuotation"), type: "object" },
              { kind: "field", name: "state", widget: "statusbar" },
            ]},
            { kind: "div", class: "oe_title", children: [
              { kind: "label", for: "name", string: t("demo.so.name"), class: "o_form_label" },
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
              { string: t("demo.orderLines"), children: [ { kind: "field", name: "order_line" } ] },
              { string: t("demo.notes"), children: [ { kind: "field", name: "note" } ] },
            ] },
            { kind: "footer", children: [
              { kind: "button", name: "action_save", string: t("demo.save"), type: "object" },
              { kind: "button", name: "action_cancel", string: t("demo.cancel"), type: "object" },
            ]},
          ]},
          { id: "slice_hide_amount", name: t("demo.hideAmountSlice"), mode: "extension", inherit: "base",
            patches: [
              { xpath: "//field[@name='amount_total']", position: "attributes", attrs: [{ name: "invisible", value: "1" }] },
              { xpath: "//field[@name='note']", position: "after", elements: [{ kind: "field", name: "client_order_ref", string: t("demo.customerRef") }] },
            ] },
        ],
      }],
      compositions: [{ kind: "act_window", id: "action_sale", model: "sale.order", name: t("demo.salesOrder"), views: [{ viewType: "form" }, { viewType: "list" }], target: "current" }],
      actions: [],
      menus: [{ id: "sale_root", name: t("demo.sales") }, { id: "sale_menu", name: t("demo.salesOrder"), action: "action_sale", parent: "sale_root" }],
      _modelRegistry: {},
    };
  }

  global.DslCore = {
    KIND_DEFS, KINDS, PATCH_POSITIONS, VIEW_TYPES, CONTAINER_KINDS, STANDARD_TYPES,
    STRUCTURE_KINDS, STRUCTURE_SCOPE, WIDGETS,
    XPATH_KINDS, UNSTABLE_XPATH,
    injectIds, injectStateIds, freshId,
    findNode, locate, insertChild, removeNode, updateNode, getChildren, appendBeforeFooter,
    xpathForElement, targetName, fieldOf, widgetSuggestions, describeElem, posTextShort, defaultPatchElement,
    customTypeIds, isCustomVType, viewTypeDef, viewElementDef, isExtension, isExternalInherit,
    validateElements, validateStructure, leanValidate,
    attrsOf, customElementAttrs, elemToXml, buildArch, toCleanSpec,
    SAMPLE_MODELS, defaultSpec,
  };
})(window);
