# OpenFisca 对照笔记（轨 C4）

> 参考仓：本地浅克隆 `/home/user/Doubao/chats/38462509693462018/reference/openfisca-core`
> （`openfisca/openfisca-core`，commit `294e986`，2026-11-30，AGPL-3.0，版本 46.1.1，Python + NumPy）。
> 只作对照与概念借鉴，**不引入其代码依赖**（AGPL 且需 NumPy 向量化运行期）。

## 1. OpenFisca 是什么

面向公共政策 / 税制的**微观模拟引擎**：把法规写成「变量（Variable）+ 公式（formula）+ 参数（Parameter / ParameterScale）」，给定人/户等实体输入，按期间（月/年）计算任意规则输出；支持改革（Reform）覆盖公式、追溯期计算、Web API 暴露变量与参数。

核心目录（来自参考仓实际结构）：

| 目录 | 作用 |
| --- | --- |
| `openfisca_core/variables/variable.py` | `Variable` 基类：`dtype`、`label`、`definition_period`、`set_input`/`calculate_output`、`set_formulas`、`get_formula` 等 |
| `openfisca_core/parameters/` | `ParameterNode` / `Parameter` / `ParameterScale`（分档税率表）/ `helpers.load_parameter_file`（YAML 参数） |
| `openfisca_core/taxscales/` | 税阶计算：`MarginalRateTaxScale`（超额累进）、`LinearAverageRateTaxScale`、`SingleAmountTaxScale` 等 |
| `openfisca_core/simulations/` | `Simulation`（`set_input` / `calculate` / `calculate_add`）、`SimulationBuilder`（从字典/实体/变量构图） |
| `openfisca_core/reforms/` | 改革：在既有体系上替换/新增变量与参数 |
| `openfisca_core/tracers/` | 计算追踪：每次 `calculate` 记录依赖链（`types.py` 中 `dependencies: list[NodeKey]`），用于解释与 web API 调试 |
| `openfisca_core/periods/` | 期间（`Period`、`Instant`）语义 |
| `openfisca_core/experimental/` | 实验能力（内存配置、参数值历史 `parameters/values_history.py` 等） |

## 2. 关键机制与 MoneyHelper 的差异

| 维度 | OpenFisca | MoneyHelper 现状（C4 之前） | C4 落地 |
| --- | --- | --- | --- |
| 参数 | YAML 参数树 + `ParameterScale` 分档表 + `load_parameter_file`，可按 instant 取历史值 | 四个模块里的 Python 常量（`IIT_BRACKETS`、`CIT_RATES`、`VAT_GENERAL_RATES`、`DEFAULT_EMPLOYEE_RATES`…），改口径必须改代码 | **C4-02**：`calculations/tax_params.yaml` 单一事实来源 + `tax_params.py` 加载/校验/版本号/缓存；`tax_iit / tax_cit / tax_vat / tax_payroll` 模块常量在 import 时从 YAML 派生；`GET /api/tax/params` 暴露参数与版本 |
| 变量与依赖 | 公式运行时通过 `Simulation.calculate` 递归触发上游变量，tracer 记录依赖；**没有**静态的依赖图注册表 | 每个税种是一个大函数（`vat()` / `corporate_income_tax()` / `individual_income_tax()` / `payroll()`），模块之间是普通 Python import | **C4-03**：`calculations/tax_variables.py` 静态变量注册表（输入 / 派生 / 依赖列表 / 单位 / 分组/ 公式），`topo_order()` 做 Kahn 拓扑排序并检测环与缺失依赖；`evaluate_tax(group, inputs)` 按拓扑序调用原函数填充各变量；`GET /api/tax/variables` 返回 DAG（节点/边/拓扑序/版本）；`POST /api/tax/evaluate` 按 DAG 求值 |
| 分档税阶 | `MarginalRateTaxScale` 通用类 + 上界/税率 | 个税 `IIT_BRACKETS` 手写 7 档 + 速算扣除数 | 参数 YAML 直接存分档（`up_to / rate / quick_deduction`），`_build_brackets()` 还原成 `(low, high, rate)` 元组供 `_iit_annual` 使用；保持原速算扣除口径兼容既有输出 |
| 改革 / 追溯 | `Reform` + 按期间取参数 | 无 | 不在本期范围（脚本化参数可通过 YAML 改写 + `reload_tax_params()` 模拟） |
| 测试 | `tests/core/` 大量单测 + country package | 既有 `tests/test_deep_finance.py`、`tests/test_audit_regressions_v416.py` 覆盖税算数值 | **C4-04**：新增 `tests/test_tax_params.py`：参数完整性/版本/校验错误、YAML 驱动生效（临时 YAML + reload）、DAG 拓扑序/环检测/缺失依赖、税算数值与模块函数一致、边界（0、负、上限档、小微临界 300 万）、三个 API 路由与鉴权 |

## 3. 落地优先级对应

- **C4-01**（本文件）：参考仓浅克隆 + 对照笔记。
- **C4-02**：参数 YAML 化 + 版本号 + `GET /api/tax/params`。
- **C4-03**：变量依赖图（DAG 注册表）+ 税规模块函数化求值 + `GET /api/tax/variables` / `POST /api/tax/evaluate`。
- **C4-04**：`tests/test_tax_params.py` 税算单测集。

## 4. 证据

- 参考仓文件位置均以上表路径为准（`openfisca_core/variables/variable.py` 第 102 行 `Variable.__init__`；`openfisca_core/taxscales/marginal_rate_tax_scale.py` 第 17 行 `MarginalRateTaxScale`；`openfisca_core/parameters/helpers.py` 第 20 行 `load_parameter_file`；`openfisca_core/simulations/simulation.py` 第 107 行 `calculate`、第 409 行「Handle circular dependencies in a calculation」）。
- 实现提交见 `CHANGELOG.md` 对应 `C4-02 / C4-03 / C4-04` 条目与 `docs/reference/PROGRESS.md`。
