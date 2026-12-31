# Agent 只读工具审计表（A-08）

> 2026-12-30 · 对象：`READ_TOOLS` 全部 **42 个**只读工具（`app/agent_tooling.py` 的白名单，也是 Agent 在财务分支能调到的全部工具面）
> 方法：程序化枚举 `READ_TOOLS` → 对每个 `ALLOWED_IMPL[name]` 真实调用两遍（① `temp_db` 种子库 ② 清空 positions/transactions/subscriptions/debts/goals 等后的空库），记录 `ok / EXC / TIMEOUT`、耗时、输出长度 → 再人工复核可疑实现（除零、空列表取下标、时区口径、假数据）。

## 结论速览

- 42/42 工具在种子库与空库都**不抛异常、不超时**，空数据场景基本都有 `empty:true` / `available:false` 明确提示。
- 本轮找出并修复 **5 个问题**（1 个空库假数据 + 4 处时区口径）：
  1. `get_health_check` 空库返回 **score=100 / grade=A**「配置较为分散」→ 空库改为 `{"empty": true, "hint": …}`，与 finalize 确定性体检的「空库走记账引导，不给假分数」同口径。
  2. `get_budget` 默认月份 `datetime.now()`（服务器本地时区）→ `tz.now_cn()`。
  3. `get_monthly_review` 默认月份同上 → `tz.now_cn()`。
  4. `get_fire_plan` 当月统计 `date.today()` → `tz.today_cn()`。
  5. `get_now` 回「服务器本地时间」→ 北京时间（UTC+8）。
- 回归测试：`tests/test_agent_tools_audit.py` 5 条（均验证过修复前失败）。

## 全表

| # | 工具 | 种子库 | 空库表现 | 结论 |
|---|---|---|---|---|
| 1 | get_market_view | ok 547B | `empty:true` + 提示去添加持仓 | ✅ |
| 2 | get_ledger_view | ok 587B | `empty:true` + 提示先记账 | ✅ |
| 3 | get_financial_identity | ok 1.7KB | 仍返回身份卡（mode 来自 settings.data_note） | ✅ |
| 4 | get_monthly_review | ok 3.4KB | 返回当月复盘骨架 | ⚠️→✅ 默认月份改北京时间 |
| 5 | get_risk_flags | ok 119B | count 0 | ✅ |
| 6 | get_budget | ok 187B | 空预算 0 | ⚠️→✅ 默认月份改北京时间 |
| 7 | get_trend | ok 76B | `[]` | ✅ |
| 8 | get_kline | ok（行情源不可用提示） | 同左 | ✅ |
| 9 | get_goals | ok（empty hint） | `empty:true` | ✅ |
| 10 | get_user_memory | ok（empty hint） | `empty:true` | ✅ |
| 11 | get_lessons | ok（empty hint） | `empty:true` | ✅ |
| 12 | get_health_check | ok 736B score 50/D | **❌ score 100 / grade A** | ⚠️→✅ 空库返回 empty hint |
| 13 | search_symbol | ok | ok（外网） | ✅ |
| 14 | get_quote | ok（新浪备源） | ok | ✅ |
| 15 | get_watchlist | ok（空列表提示） | 同左 | ✅ |
| 16 | get_portfolio_risk | 历史不足提示 | 无非现金持仓提示 | ✅ |
| 17 | get_rebalance_plan | 未设目标配置提示 | 同左 | ✅ |
| 18 | get_valuation | 行情不可用提示 | 无持仓提示 | ✅ |
| 19 | get_dca_plans | 无定投计划提示 | 同左 | ✅ |
| 20 | get_fire_plan | ok 289B | 无本月收支提示 | ⚠️→✅ 当月口径改北京时间 |
| 21 | research_analyze | 行情不可用提示 | 同左 | ✅ |
| 22 | research_backtest | 行情不可用提示 | 同左 | ✅ |
| 23 | statements_analyze | 无效 payload 提示 | 同左 | ✅ |
| 24 | research_forecast | 行情不可用提示 | 同左 | ✅ |
| 25 | paper_overview | ok（empty hint） | `empty:true` | ✅ |
| 26 | connect_catalog | ok 6.7KB（目录） | 同左 | ✅ |
| 27 | connect_fund_nav | ok（净值） | ok | ✅ |
| 28 | tax_calc | ok 568B（全 0 汇总） | 同左 | ✅ |
| 29 | debt_payoff_plan | ok 926B | `available:false` + 提示 | ✅ |
| 30 | cashflow_forecast | `available:false` 月数不足 | 同左 | ✅ |
| 31 | scan_subscriptions | 0 items | 同左 | ✅ |
| 32 | scan_anomalies | 0 items | 同左 | ✅ |
| 33 | pretrade_check | ok（拉行情价） | ok | ✅ |
| 34 | market_breadth | `available:false`（接口不可用） | 同左 | ✅ |
| 35 | stock_profile | ok 620B | ok | ✅ |
| 36 | broker_status | ok 2.5KB | 同左 | ✅ |
| 37 | invoice_vision_status | ok 201B（能力探测） | 同左 | ✅ |
| 38 | get_gl_summary | 空总账 ok | 同左 | ✅ |
| 39 | get_payables_summary | 空 ok | 同左 | ✅ |
| 40 | get_expense_queue | 空 ok | 同左 | ✅ |
| 41 | get_org_overview | 空 ok | 同左 | ✅ |
| 42 | list_longtasks | `{"tasks": []}` | 同左 | ✅ |

## 仍需后续（不在本轮范围）

- 联网类工具（kline/quote/search/research_*/market_breadth/stock_profile/connect_fund_nav）在沙箱里全部走到各自「行情源不可用」的优雅提示，未抛出异常。

## 九轮收尾：企业域 5 个工具口径复核（2026-12-31）

已逐个复核企业域只读工具（`get_gl_summary` / `get_payables_summary` / `get_expense_queue` / `get_org_overview` / `list_longtasks`）：

- 发现并修复 **`get_payables_summary` 逾期判断用服务器本地时间**（`time.strftime("%Y-%m-%d")`）：
  改为 `app.tz.today_cn().isoformat()` 北京时间，与其余只读工具及调度器口径一致；
  已付（`paid`）应付单不计入未付/逾期。
- 回归测试：`backend/tests/test_round9_finish.py::test_payables_overdue_uses_beijing_today`
  以 `2026-01-15` 为北京“今天”断言仅 `2026-01-10` 到期单逾期，`2026-01-20` 未逾期、`paid` 不计入未付。
- 其余 4 个工具：`get_expense_queue` 仅统计 `submitted/approving` 待审；`get_gl_summary` 最新期间试算借贷平衡取真实 `gl_trial_balance`；
  `get_org_overview` 按当前租户统计部门/岗位/成员；`list_longtasks` 只读最近 20 个任务，无写操作面。
