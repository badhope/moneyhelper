# 计算内核口径审计表（A-20）

> 2026-12-30 · 范围：`analysis_views` / `analysis_dashboard` / `analysis_health` / `budget_usage` / `forecast` 及 `calculations/*`（goals / net_worth / debt_payoff / valuation / cashflow_detect / cashflow_forecast）

## 结论

- **时区口径不一致（已修 9 处）**：默认「今天 / 本月」用服务器本机 `datetime.now()` / `date.today()`，服务器跑 UTC 时月初/月末边界与调度器（Asia/Shanghai）差一天。全部改为 `app.tz` 的 `now_cn()` / `today_cn()`，并由 `tests/test_calc_tz_defaults.py` 9 条钉住（把北京时间钉在 2026-01-01、系统时间不在 1 月；修复前 9 条全挂）。

| # | 位置 | 旧写法 | 新写法 |
|---|---|---|---|
| 1 | `analysis_views._month_prefix`（账本视图当月） | `datetime.now()` | `now_cn()` |
| 2 | `analysis_health.goal_progress`（距截止月） | `datetime.now()` | `now_cn()` |
| 3 | `calculations/goals.calculate_goal_progress` | `date.today()` | `today_cn()` |
| 4 | `calculations/net_worth.calculate_net_worth` | `date.today()` | `today_cn()` |
| 5 | `calculations/debt_payoff.plan_payoff`（起始年月） | `date.today()` | `today_cn()` |
| 6 | `calculations/valuation.next_run_date` | `date.today()` | `today_cn()` |
| 7 | `calculations/cashflow_detect.detect_subscriptions` | `datetime.now().astimezone().date()` | `today_cn()` |
| 8 | `calculations/cashflow_detect.detect_anomalies` | 同上 | `today_cn()` |
| 9 | `calculations/cashflow_forecast.cashflow_forecast` | 同上 | `today_cn()` |

（同批 A-08 已修工具层的 4 处：get_budget / get_monthly_review 默认月份、get_fire_plan 当月、get_now 输出。）

## 核对通过（抽查）

- **空数据**：`market_view([])` / `ledger_view([], …)` 返回零值结构不抛异常（finalize 的 has_data 守卫在空库时改走记账引导，不给假分数）；`get_health_check` 空库假满分已在 A-08 修复。
- **除零**：`pnl_pct`（cost 0 → 0.0）、`progress_pct`（target>0 才除）、`savings_rate`（income>0 才除）、`health_check` 各项均带分母守卫。
- **单月 / 跨年**：月度 key 统一 `YYYY-MM` 字符串；`_ym` 的 `total // 12 / total % 12 + 1` 跨年正确（2026-12 +1 → 2027-01）。
- **四舍五入**：对外金额统一 `round(x, 2)`、百分比 `round(x, 1/2)`，未见混用「分/元」两套单位。
- **未改**：`pretrade_check` 的 `datetime.now()`（与委托时间戳比较，涉及存储格式混用 naive/aware，另行处理）；`db/*` 的 `created_at` 仍用 `datetime.now().astimezone()`（与 `runs` 同源，自洽）。