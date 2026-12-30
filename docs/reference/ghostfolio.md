# Ghostfolio 对标笔记（轨 C3）

> 2026-12-31 · 参考仓：`reference/ghostfolio`（ghostfolio/ghostfolio，commit `87ebdc5`，2026-12-30，`--depth 1`）
> 许可证 **AGPL-3.0** · Nx monorepo：`apps/api`（NestJS + Prisma + PostgreSQL）+ `apps/client`（Angular）+ `libs/common`、`libs/ui`
> 只学指标口径、配置视图与仪表盘信息架构，**不搬代码、不引入 Nest/Angular/Postgres**。

## 1. 它是什么

开源个人财富/投资组合追踪器：多账户、多币种持仓；活动流水（BUY/SELL/DIVIDEND/INTEREST/FEE/LIABILITY）；
按市场价 + 汇率逐日重估；绩效计算器族（ROI / TWR / MWR / ROAI）；基准对比；配置分布；分红视图；导入导出（Ghostfolio JSON）。

## 2. 读过的关键文件（`apps/api/src`）

| 位置 | 要点 |
|---|---|
| `services/portfolio/calculator/portfolio-calculator.ts`（基类，约 2000+ 行） | 活动流 → 持仓时间线；按日取市场价与汇率折算；`DIVIDEND` 作为独立活动类型计入收益现金流；`PerformanceCalculationType` 区分 ROI / TWR / MWR / ROAI |
| `services/portfolio/calculator/{roi,twr,mwr,roai}/portfolio-calculator.ts` | 四个计算器子类：ROI（累计投入回报）、TWR（时间加权，剔除现金流时机）、MWR（资金加权 = XIRR）、ROAI（年化） |
| `app/endpoints/portfolio/*` | `get-performance.dto`（区间收益 + 基准）、`get-holdings`（持仓 + 权重）、`get-details`（资产配置细项）、`get-dividends`（分红）、`get-investments`（投入/收益） |
| `app/endpoints/benchmarks/*` | 基准（如 SPY）区间行情，`benchmark` 查询参数回填到绩效接口做同区间对比 |
| `app/endpoints/activities/*` | 流水 CRUD，类型枚举 BUY/SELL/DIVIDEND/INTEREST/FEE/LIABILITY |
| `app/endpoints/export`、`import/*` | 整账本 JSON 导出 + 导入 DTO 校验 |
| `libs/common/src/lib/chart-helper.ts`、`config.ts` | 图表对齐工具、默认基准与币种常量 |

## 3. 对照 MoneyHelper 现状（进 C3 前）

| Ghostfolio 能力 | MoneyHelper 现状 | C3 落地项 |
|---|---|---|
| TWR / MWR(XIRR) / ROI | `calculations/returns.py` 已有 `calculate_xirr`（牛顿迭代）、`calculate_twr`（估值点 + 现金流式）、`calculate_simple_return`；`GET /api/calculations/returns` 按月汇总 | **C3-02**：新增 `calculations/performance.py`：日级**净资产/组合时间线** + 区间 TWR（`r_t=(V_t-F_t)/V_{t-1}-1` 几何连乘）+ MWR=XIRR（自动把外部现金流并入）+ 最大回撤 + 年化；`GET /api/portfolio/performance`（读 `net_worth_snapshots`）+ `POST /api/calculations/performance`（任意序列） |
| 目标配置 + 漂移 + 调仓 | `GET/PUT /api/strategy/allocation` 已有（`allocation_targets` 表 + `compute_rebalance`，band 阈值） | **C3-03**：补「配置构成 / 基准对照」：`calculations/allocation.py::allocation_breakdown`（按资产类别 / 行业 / 单标的集中度 / 现金占比）+ `benchmark_compare`（组合同区间收益 vs 基准超额 + 信息比率简化口径）；`GET /api/strategy/allocation-breakdown`、`GET /api/strategy/benchmark-compare` |
| 分红 / 交易模型 | `transactions` 只是个人收支流水（date/item/category/amount），**没有证券分红/费用活动模型** | **C3-04**：`calculations/dividend.py` 分红/交易事件模型（BUY/SELL/DIVIDEND/INTEREST/FEE）+ 持仓事件重建（加仓摊薄成本、卖出实现盈亏、分红入收益）+ `POST /api/calculations/portfolio-events` 重放 |
| 仪表盘 | 前端有总览/持仓页，但没有 TWR/MWR 指标卡 | **C3-05**：`lib/api/performance.ts` + 总览页/持仓页指标卡（TWR / XIRR / 最大回撤 / 年化）组件 `PerformanceCards.tsx` + 单测 |

## 4. 明确不学 / 不做

- 不引入 NestJS / Angular / Prisma / PostgreSQL。
- 不接外部数据提供源聚合（我们已有 `quotes_sources` 多源降级，见 D-02）。
- 不做 Ghostfolio 的 SaaS 多租户订阅/管理后台。
- 不复制 GPL 代码；指标公式自己实现并用解析解用例验证。

## 5. 证据

- 克隆：`reference/ghostfolio`（commit `87ebdc5`，AGPL-3.0）
- C3-02 / C3-03 / C3-04 / C3-05 见 `CHANGELOG.md`、`docs/reference/PROGRESS.md`、计划书 C3 表。