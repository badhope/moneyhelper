# Beancount + Fava 对标笔记（轨 C1）

> 2026-12-30 · 参考仓：
> - `reference/beancount`（beancount/beancount，commit `73451b1`，2026-12-25，`--depth 1`）· 许可证 **GPL-2.0** · Python >= 3.10 ·（纯文本复式记账语言 + 校验/查询工具链）
> - `reference/fava`（beancount/fava，commit `66b218e`，2026-12-29，`--depth 1`）· 许可证 **MIT** · Python >= 3.11 + Flask/beanquery（Beancount 的 Web UI）
> 只学数据模型、校验规则与查询/报表做法，**不搬代码**（GPL 代码不复制进本项目）。

## 1. 它们是什么

- **Beancount**：纯文本（`.beancount`）复式记账语言。账本是一串「指令（directive）」：
  `open / close / commodity / pad / balance / transaction / note / document / price / event / query / custom`，
  每条分录 posting 带 `单位数量` + 可选 `{成本} / @价格`；配套 parser / booking（批次核算）/ ops（校验）/ plugins / tools（`bean-check`、`bean-query` 等）。
- **Fava**：基于 Beancount 的 Web 前端：总览 / 资产负债表 / 利润表 / 试算平衡 / 流水日志 / 账户 / 持仓 / 净资产 / 统计等报表，
  以及 **BQL 查询壳**（依赖 `beanquery`：`SELECT ... FROM ... WHERE ... GROUP BY ...`，支持在账本里用 `# query` 保存命名查询）。

## 2. 读过的关键文件（Beancount）

| 文件 | 要点 |
|---|---|
| `beancount/core/data.py` | 指令类型 NamedTuple：`Open/Close/Commodity/Pad/Balance/Transaction/Note/Document/Price/Event/Query/Custom`；`Posting(account, units, cost, price, flag, meta)`；`CostSpec`/`Cost` |
| `beancount/core/account.py` / `account_types.py` | 账户五类：`Assets / Liabilities / Equity / Income / Expenses`；根类型决定正常余额方向（资产/费用借正，负债/权益/收入贷正） |
| `beancount/parser/booking_method.py` | 批次核算方法：`STRICT / STRICT_WITH_SIZE / FIFO / LIFO / HIFO / AVERAGE / NONE` |
| `beancount/ops/balance.py` | `balance` 余额断言：按科目累计到指定日期与期望余额比较；**容差** = 期望金额小数位的 `tolerance_multiplier * 2`（可被该条断言显式容差覆盖）；不平就记 BalanceError |
| `beancount/ops/pad.py` | `pad` 指令：为满足后续 `balance` 断言，在 pad 与原币种范围内**自动插一笔补齐交易**（只在同币种、不做父子科目汇总） |
| `beancount/ops/validation.py` | 校验：`validate_open_close`（账户只能用 open 之后 / close 之前）、`validate_duplicate_balances`、`validate_active_accounts`、`validate_check_transaction_balances`、`validate_currency_constraints`、`validate_documents_paths`… |
| `beancount/ops/find_prices.py` / `summarize.py` / `compress.py` | `price` 指令建价格库（隐含货币对的反向/三角价）；`summarize` 按周期汇总；`compress` 历史压缩为期初余额 |
| `beancount/parser/printer.py` | 把指令打印回转账 `.beancount` 文本（Number / Cost / Price / 日期格式规范），保证「导出 → 工具链可再读」 |
| `beancount/plugins/check_*.py` | 插件化检查（check_commodity/check_average_cost/check_closing…），本质都是「读取指令 → 输出错误清单」 |

## 3. 读过的关键文件（Fava）

| 文件 | 要点 |
|---|---|
| `src/fava/core/query_shell.py` | BQL 查询壳：`QueryShell` / `FavaBQLShell`；错误分层 `QueryParseError` / `QueryCompilationError` / `QueryNotFoundError` / `TooManyRunArgsError`；支持命名查询与参数、表格/文本两种结果 |
| `src/fava/core/query.py` | 查询结果结构：`QueryResultTable(types, rows)` / `QueryResultText(contents)`；列类型 `DecimalColumn / IntColumn / StrColumn / DateColumn / PositionColumn / BoolColumn` |
| `src/fava/core/accounts.py` / `tree.py` | 账户树（父子层级）与各账户余额/持仓汇总 |
| `src/fava/core/charts.py` | 净资产时间线（`net_worth`）、资产/负债/收支分月序列 |
| `src/fava/core/query.py` 等 | 报表口径都建立在「直接对指令流做确定性汇总」之上，不依赖外部服务 |

## 4. 对照我们的企业域总账（`gl_*`）

| Beancount / Fava 能力 | MoneyHelper 现状（进入 C1 前） | C1 落地项 |
|---|---|---|
| 借贷平衡校验（每笔分录借=贷）、试算平衡 | 已有：`calculations/gl.py::assert_balanced`（整数分）、`/api/gl/trial-balance`（单期间发生额） | **C1-02**：试算平衡补齐**期初/期末余额**（Beancount 式累计视角）+ `/api/gl/integrity` 全量凭证平衡校验（扫全部已过账凭证，列出不平衡明细） |
| `balance` 余额断言 + 容差 + 差异报告 | 无 | **C1-03**：`gl_balance_assertions` 表 + `/api/gl/assertions`（建/列/删）+ 差异报告（期望 vs 截至日实际 vs 差额 vs 是否在容差内；容差规则学 Beancount：`0.5 * 10^-小数位 * 2`，可显式覆盖） |
| `cost` / booking（FIFO/LIFO/HIFO/AVG）与 `price` 价格库 | 持仓只用加权平均成本（`positions.cost`）；无批次明细/成本法对照 | **C1-04**：`calculations/cost_basis.py` 纯计算：FIFO / LIFO / 移动加权平均 三种成本法，算剩余持仓、已实现盈亏、平均成本；`/api/positions/cost-basis` 对照接口；`price` 指令 → 用 `exchange_rates`（B-01）做价格换算参考 |
| `.beancount` 导出/导入（printer 互通） | 无 | **C1-05**：`/api/gl/beancount/export` 导出总账为 `.beancount` 文本（`open` + 已过账 `transaction`，金额符号：借正贷负，`CNY`）；`/api/gl/beancount/import` 解析 `.beancount`（严格子集）→ 校验借贷平衡 → 生成凭证草稿（可 `dry_run` 预览） |
| Fava BQL 查询壳（SQL 式查询报表） | 无 | **C1-06**：`/api/gl/query` 只读 SQL 查询（内存 SQLite 装 `accounts/entries/entry_lines/periods` 四张表；SQLite authorizer 只放行 SELECT/READ/FUNCTION；单语句校验 + 行数上限），附 3 条对照报表 SQL 预设 |

## 5. 明确不学 / 不做

- 不引入 Beancount 语法全套（parser/booking 插件体系/货币约束/事件指令）——我们是数据库记账，不是文本账本；
- 不做 `.beancount` 全语法支持：只做**导出全量 + 导入严格子集**（open / 交易分录），保证与 Fava 能互相读懂核心账目即可；
- 不做 `pad` 自动补账（自动生成调整凭证会改账，越合规边界；只做断言 + 差异报告，由人决定是否补凭证）；
- 不引入 beanquery/Fava 依赖（只读其表结构思路，自己用标准库 sqlite3 实现只读查询）。

## 6. C1 完成证据

- **C1-02**：`db/gl_entries_report.py`（试算平衡期初+本期+期末、`gl_integrity_check`）、`GET /api/gl/integrity`；测试 `test_gl_beancount.py::test_trial_balance_opening_and_closing` / `test_gl_integrity_ok_then_detects_dirty_entry`
- **C1-03**：`db/gl_assertions.py`、`calculations/gl.py::to_signed_cents / balance_tolerance_cents`、`/api/gl/assertions*`；测试 `test_signed_cents_and_tolerance_rules` / `test_balance_assertion_report_and_crud`
- **C1-04**：`calculations/cost_basis.py`、`POST /api/positions/cost-basis`；测试 `test_cost_basis_four_methods` / `test_cost_basis_hifo_tie_and_full_close` / `test_cost_basis_api`
- **C1-05**：`calculations/beancount_text.py`、`db/gl_beancount.py`、`GET /api/gl/beancount/export`、`POST /api/gl/beancount/import`；测试 `test_beancount_export_and_roundtrip_import` / `test_beancount_import_rejections` / `test_parse_beancount_ignores_other_directives`
- **C1-06**：`db/gl_query.py`、`GET /api/gl/query/presets`、`POST /api/gl/query`；测试 `test_gl_sql_query_presets_and_selects` / `test_gl_sql_query_is_readonly`
- 路由快照：`docs/openapi-routes.snapshot.json` 477 → 481 条（C1-02..06 合计 +8 条，C1-01 时 473）
- 文档：`CHANGELOG.md`、`docs/reference/PROGRESS.md`、计划书 C1 表全部 ✅
- 未引入任何 Beancount/Fava 依赖、未复制 GPL 代码（只学做法）。