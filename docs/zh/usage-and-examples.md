# Odoo 统一视图 DSL · 用法与示例

> 语言：[English](../en/usage-and-examples.md) | 中文（当前）

## 工作流概览

统一视图 DSL 把声明式 YAML 描述落地为 Odoo 视图。设计器只把意图编译成 DSL，Python 管线再把 DSL 编译成 Odoo 产物，校验器对结果把关。

```mermaid
flowchart LR
    A[设计器<br/>index.html] -->|导出 DSL| B[DSL YAML]
    B --> C[oview.pipeline]
    C --> D[校验器<br/>dsl_validate → arch → rng_validate]
    D --> E[产物<br/>dsl_generated.xml / OWL 三件套]
```

- **设计器** —— 纯前端画布，只产出 DSL（YAML/JSON），不产出 QWeb。
- **DSL** —— 唯一事实来源，契约见 `schema/dsl_schema.yaml` / `.json`。
- **oview 管线** —— 两个后端：标准视图 → `ir.ui.view` + `act_window`；自定义视图 → OWL 三件套加注册。
- **校验器** —— `dsl_validate`（IR 快筛）→ 生成 arch → `rng_validate`（RNG 终审）；`schema/validate.py` 是离线结构门禁。

## 前置条件 / 安装

- Python 3 及 `pip`。
- 现代浏览器即可打开设计器（无需构建、无需服务器）。

```bash
pip install pyyaml lxml
```

> 联网时设计器从 CDN 加载 `js-yaml` 与 Ajv 8（Draft 2020-12）；离线时退化为 JSON 导出加 lean 校验。

## 示例目录

全部示例位于 [`../../examples/`](../../examples/)，用途写在各自的文件头注释里。

| 示例 | 用途 |
| :--- | :--- |
| [`sale_order.yaml`](../../examples/sale_order.yaml) | 标准视图 + 组合：sale.order 的 form/list/search 经 `act_window` 组合成最终屏幕。 |
| [`custom_widget.yaml`](../../examples/custom_widget.yaml) | 自定义视图：res.partner 的 `custom` 类型（OWL 组件），后端 B 生成 `.js`/`.xml`/`.scss` 并注册。 |
| [`partner_combo.yaml`](../../examples/partner_combo.yaml) | 组合示例：res.partner 标准 list + 自定义 OWL 视图经同一个 `act_window` 组合，含显式动作与菜单。 |
| [`sale_order_layers.yaml`](../../examples/sale_order_layers.yaml) | 图层 / 切片端到端样例：三层继承链加跨模块外部基视图切片。 |
| [`custom_registry.yaml`](../../examples/custom_registry.yaml) | 三类自定义的一等注册表样例：view type / view element / action。 |

## 常用命令

以下命令从仓库根目录运行。

逐个编译示例：

```bash
python3 -m oview.pipeline examples/sale_order.yaml --out outputs
python3 -m oview.pipeline examples/custom_widget.yaml --out outputs
python3 -m oview.pipeline examples/partner_combo.yaml --out outputs
python3 -m oview.pipeline examples/sale_order_layers.yaml --out outputs
python3 -m oview.pipeline examples/custom_registry.yaml --out outputs
```

结构校验（[`../../schema/validate.py`](../../schema/validate.py)）：

```bash
python3 schema/validate.py
python3 schema/validate.py examples/partner_combo.yaml
python3 schema/validate.py --schema schema/dsl_schema.json examples/partner_combo.yaml
```

反向转换 —— 已有 Odoo 视图 / arch 片段 → DSL：

```bash
python3 -m oview.to_dsl views.xml --model sale.order --out sale_dsl.yaml
python3 -m oview.to_dsl form_fragment.xml --model sale.order
python3 -m oview.to_dsl views.xml --json
python3 -m oview.to_dsl views.xml --model sale.order --view-type form
python3 -m oview.to_dsl views.xml --registries examples/custom_registry.yaml --out sale_dsl.yaml
```

打开设计器：在浏览器中直接打开 [`../../designer/index.html`](../../designer/index.html) —— 无需构建、无需服务器。顶栏语言选择器默认英文，可切换为中文；OWL 版本入口在 [`../../designer-owl/index.html`](../../designer-owl/index.html)。

## 产物

- 标准视图产物在 `outputs/<module>/views/dsl_generated.xml`（`ir.ui.view` 基础/继承 + `act_window`）。
- 自定义视图产出 OWL 三件套 `.js` / `.xml`（QWeb） / `.scss` 及注册。
- 设计器通过右栏的「下载 .yaml / 复制」把 DSL 导出为 `.yaml`。
- 反向转换写出 `sale_dsl.yaml`，带 `--json` 时输出 JSON。

## 编写清单

- YAML 是主语言，`.json` 仅用于兼容或程序生成。
- `@name` 是唯一稳定的 xpath 定位键，不允许用 `@string` / `@for`。
- form 根 `elements` 中 `header` 放第一项、`footer` 放最后一项。
- 切片（`mode: extension`）只承载 `patches`，不写 `elements`。
- 注册项（`viewTypes`、`viewElements`、client `actions`）先声明后引用。

## 语言链接

- [English](../en/usage-and-examples.md)
- [README](./README.md)
- [DSL / QWeb / OWL 规范](./dsl_qweb_owl_specification.md)
- [设计器](./designer.md)
