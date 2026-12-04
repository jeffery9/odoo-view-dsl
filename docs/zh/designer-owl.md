# OWL 设计器（原型）

> **语言：** 简体中文 | [English](../en/designer-owl.md)

OWL 组件化设计器是一个**纯前端原型**，**只产出 DSL**。它是 `designer/` 原型的 OWL 版本：DSL 契约与输出相同，组件架构不同。产出的 DSL 由 `oview.pipeline` 消费，用于生成 Odoo 视图。

## 运行

直接在浏览器中打开 `designer-owl/index.html`。无需构建步骤，也无需服务器。所有运行时依赖都自托管在 `designer-owl/vendor/` 中。

> 权威 Ajv 校验会读取 `../schema/dsl_schema.json`；当该请求不可用（例如从 `file://` 打开）时，原型会自动回退到内置的 lean 校验。

## 本目录中的文件

| 文件 | 作用 |
|---|---|
| `index.html` | 页面外壳、三栏布局样式、顶部语言切换、脚本加载顺序 |
| `i18n.js` | `window.DSL_OWL_DESIGNER_I18N`：英文/中文目录、`t()`、`setLang()`、`lang`、`catalogs` |
| `dsl-core.js` | 与框架无关的 DSL 内核：数据契约、id 树工具、lean 校验、arch/DSL 序列化、示例模型与默认 spec |
| `app.js` | OWL 组件、store/actions、画布、检查器、输出面板与应用启动 |
| `odoo.css` | 仿真 Odoo 表单样式（`.o_form_view`、`.o_group`、`.o_notebook`、`.o_field_widget` 等） |
| `vendor/owl.iife.min.js` | OWL 2.3.0 浏览器构建 |
| `vendor/js-yaml.min.js` | 用于 YAML 导出的 js-yaml 浏览器构建 |
| `vendor/ajv2020.bundle.js` | 用于权威 schema 校验的 Ajv 2020-12 浏览器构建 |
| `README.md` | 本文档 |

## 组件

`app.js` 是一个 IIFE，把单个 `DesignerApp` 组件挂载到 `#app`。store 本身就是 DSL spec，并用 OWL `useState` 包装；仅用于 UI 的元数据以 `_` 开头，导出时会被剥离。每个节点携带稳定的 `_id`，因此组件订阅的是局部子树，而不是通过路径字符串做全量重渲染。

组件树包含 `DropZone`、`NodeToolbar`、`FieldWidget`、`NodeList`、`Node`、`FormCanvas`、`PlainCanvas`、`ViewCanvas`、`CanvasBar`、`FieldPalette`、`AddButtons`、`LayerPanel`、`RegistryEditor`、`StructTree`、`Toolbox`、`PatchEditor`、`Inspector`、`OutputPanel`、`RightPanel`、`NoticeDialog` 以及根组件 `DesignerApp`。界面是三栏画布：左侧工具箱、中间视图画布、右侧检查器与 DSL 输出。

## 导出与校验

- **导出：** `dsl-core.js` 构建干净的 spec（剥离内部 `_` 字段），`app.js` 用 `js-yaml.dump(...)` 序列化（js-yaml 不可用时回退到 JSON）。输出面板提供 YAML / JSON / arch 预览三个标签页和**复制**按钮。
- **Lean 校验：** `dsl-core.js` 中的 `Core.leanValidate()` 检查图层、绑定、注册表、patch、结构条与元素契约。它完全在浏览器内运行，不依赖网络。
- **权威校验：** `vendor/ajv2020.bundle.js` 编译 `../schema/dsl_schema.json`（Draft 2020-12）。若无法获取 schema，则回退到 lean 校验结果。最终权威仍是 `python3 -m oview.pipeline`。

## 语言切换

顶部有一个紧凑的 **Language** 选择器，包含 `English` 和 `中文`。`i18n.js` 定义 `window.DSL_OWL_DESIGNER_I18N`，包含以点分名称为键的 `en` / `zh` 平铺目录、带英文回退与 `{name}` 插值的 `t(key, vars)`，以及 `setLang(lang)`。

`setLang()` 把选择保存到 `dsl-owl-designer-lang` 这个 localStorage 键，把 `document.documentElement.lang` 设为 `en` 或 `zh-CN`，并派发 `dsl-owl:i18n-change` 事件。应用监听该事件，刷新 store 并重新渲染。默认语言为**英文**。写入 DSL 的示例内容通过 `t("demo.*")` 生成，因此在所选语言下创建的 store 会导出该语言的字符串。

## 与仓库其他部分的关系

```
designer-owl/   （本原型：OWL 组件 → DSL）
    │  产出 DSL（YAML / JSON）
    ▼
schema/         （../schema/dsl_schema.json 契约）
    │
    ▼
oview/          （python3 -m oview.pipeline：DSL → Odoo 视图 / OWL 组件）
```

设计器不生成权威的 QWeb 或 OWL 模板；该转换由 `oview.pipeline` 完成。
