# 开源对标改造进度

> 计划：`MoneyHelper-开源对标改造计划.md`（会话目录）
> 流程：克隆 → 摸底 → 对标笔记 → 落地（每项独立 commit + 单测）→ 验收 → 勾进度
> 约束：本轮改造只在本地 commit，不推远端，等 GitHub 官方恢复工单 #5227243 的结论

## 第 1 步：先修基线

| # | 事项 | 状态 | 证据 |
|---|---|---|---|
| 1 | 现金流预测 4 条日期敏感测试固定 `as_of` | ✅ 已完成 | commit `dfb937c`；`test_deep_finance.py` 51 条全过 |
| 2 | 月收入口径统一（DTI vs 储蓄率） | ✅ 已完成 | `app/calculations/baseline.py` + `db.income_baseline`；`test_baseline_metrics.py` 11 条 |
| 3 | 应急金月数改近 3 个月均值 | ✅ 已完成 | `db.essential_baseline`；月初虚高对比用例 |
| 4 | scheduler 时区统一 Asia/Shanghai；订阅提醒原子化 | ✅ 已完成 | `app/tz.py` + `db.replace_memory_by_kind`；`test_sub_scheduler.py` +3 |
| 5 | nlparse：6 位数字误判金额、日期回退 | ✅ 已完成 | `nlparse_lexicon` / `nlparse_entry`；`test_nlparse.py` +3 |
| 6 | 前端 3 处小问题 | ✅ 已完成 | textarea 换行 / 总览集中度合并 / 未配置不显示模型名；tsc+build+vitest 262 |
| 7 | `_COUNT_ALLOWED_TABLES` 死配置 | ✅ 已完成 | 白名单改真实表名 `audit_logs`、删 `transactions_fts`；`test_count_allowlist.py` |

## 核心业务 · Agent 核心审计（2026-12-30 起，与参考仓并行）

| # | 问题（真 bug / 风险） | 状态 | 证据 |
|---|---|---|---|
| A-01 | 重复调用守卫 break 后 assistant(tool_calls) 缺 tool 配对 → 下一轮 400 → 整轮降级 | ✅ | `agent.py` 回填 role=tool + 补齐同轮剩余；`test_agent_core_fixes.py` ×2 |
| A-02 | 轮次用尽兜底成文写死 MAX_TURNS 没用 turn_cap | ✅ | `agent.py` 改传 `turn_cap` |
| A-03 | 技能关闭后 build_toolset 重置 tool_map 回全量，路由收窄失效 | ✅ | `agent_toolset.py` 在当前 tool_map 上过滤；测试 |
| A-04 | 并行只读预跑跳过 validate_tool_args（extra=forbid） | ✅ | `agent.py` 预跑前逐条校验；测试 |
| A-05 | 压缩把中途 system 提醒置顶永久保留 | ✅ | `context.py` 只认开头连续 system 前缀；`test_context_compaction.py` |
| A-06 | 大额审批回执对无时区 created_at 相减抛 TypeError | ✅ | `agent_pending.py` 补时区 + catch TypeError；测试 |
| A-07 | 工具循环剩余分支：工具无超时预算、非 str 返回、子代理跳过入参校验、delegate_read 畸形参数 | ✅ | `tool_exec.py`（`TOOL_TIMEOUT`/`_await_bounded`/`_as_text`/`exec_many timeout`）、`agent_subagent.py`、`agent.py`；测试 +6 |
| A-08 | 42 个只读工具逐个审计（种子库+空库双探针） | ✅ | `docs/agent-tools-audit.md`；修 `get_health_check` 空库满分 + 4 处时区口径；`test_agent_tools_audit.py` 5 条 |
| A-09 | 意图路由回归集 | ✅ | `tests/test_route_regression.py` 228 条 / 7 类 100% 基线；修子串误伤（执行情况→行情、账户→账）、K 线与词表缺口 |
| A-10 | 上下文 token 计量：多模态 list 不按 base64 算、计入 tool_calls；压缩后配对不变量测试 | ✅ | `context.py`；`test_context_compaction.py` +2 |
| A-11 | LLM 用量与预算口径：流式成文未进 llm_calls → 补 `_TracedStream` 追踪 | ✅ | `llm_client.py`；`test_llm_trace.py` +2 |
| A-12 | 错误降级链审查：终答流超时改跟 LLM_TIMEOUT；run_graph docstring 纠正；AgentUnavailable/stop/三层超时核对 | ✅ | `agent_stream.py`、`agent_graph_run.py`；`test_agent_wrapup_budget.py` +1 |
| A-13 | 并发安全：pending 连接线程锁、`_register_hitl` 淘汰序、并发两问事件隔离 | ✅ | `agent_pending.py`、`agent_graph_run.py`；`test_concurrency_audit.py` 3 条 |
| A-14 | Agent 评测集：50→68 题（+risk/tax/general 各 6）、金标答案基线与判分器 100% 校验 | ✅ | `eval_bank_q_core.py`、`eval_gold.py`；`test_eval_gold.py` 5 条 |
| A-15 | 记忆召回质量：BM25 单字虚词噪声过滤、score 随结果返回 | ✅ | `db/memory.py`；`test_memory_quality.py` 4 条 |
| A-16 | HITL 端到端：cancel 不落库、重复确认 noop、nl_pending 过期失效 | ✅ | `test_hitl_flow.py` 3 条 |
| A-17 | 计划/子代理/Hook 边界：畸形 todo_write 不清空计划、delegate_read 空 task 指引、Hook 异常不阻断 | ✅ | `agent_plan.py`、`agent_subagent.py`；`test_agent_boundaries.py` 3 条 |
| A-18 | 流式输出健壮性：中途断流保留半截不重复、空 choices/None delta | ✅ | `agent_stream.py`；`test_stream_robustness.py` 3 条 |
| A-19 | 系统提示词审查：AGENT_SYSTEM 去掉 4 个调不到的写工具名；提示词只提可调用工具（测试钉住） | ✅ | `agents/supervisor/instructions.md`；`test_prompt_consistency.py` 3 条 |
| A-20 | 计算内核口径：9 处默认日期改北京时间（views/health/goals/net_worth/debt_payoff/valuation/cashflow_*）；空库/除零/跨年抽查 | ✅ | `docs/calc-kernel-audit.md`；`test_calc_tz_defaults.py` 9 条 |
| A-21 | 导入/解析核心审计：非法日历抢金额、nlparse/import 时区、CSV BOM | ✅ | `nlparse_date.py`、`nlparse_entry.py`、`csvimport.py`、`routes/ledger_imports.py`；`test_parse_quality.py` 5 条 |
| A-22 | 核心 API 契约：`/api/ask` 类型校验、stop/confirm/runs 错误码、OpenAPI 路由快照 | ✅ | `routes/qa.py`、`docs/openapi-routes.snapshot.json`；`test_api_contract.py` 6 条 |

## 轨 B — Firefly III 收尾（多币种）

| # | 事项 | 状态 | 证据 |
|---|---|---|---|
| B-01a | 多币种数据层 + 换算内核：`currencies`/`exchange_rates` 表、`transactions.currency/orig_amount/fx_rate` 补列、基准币切换重算、缺汇率拒绝 | ✅ | `app/db/currency.py`、`schema_currency.py`、`migrate_columns.py`；`test_currency.py` 7 条 |
| B-01b | 记账接入币种：add/update/batch 换算、API/导入/nl-add/nlparse 币种识别、缺汇率 400 可读文案 | ✅ | `db/currency.resolve_entry`、`ledger_write.py`、`ledger_batch.py`、`ledger_transactions.py`、`ledger_imports.py`、`nlparse_lexicon.py`；`test_currency_entry.py` 8 条 |
| B-01c | 币种与汇率 API + 联网刷新 + 设置页「币种与汇率」分区（26 分区 e2e 通过 + 截图） | ✅ | `app/routes/currency.py`、`frontend/src/components/settings/CurrencySection.tsx`、`docs/openapi-routes.snapshot.json`（469 条）；`test_currency_api.py` 5 条；截图 `out/shots/settings-currency.png` |
| B-01d | 多币种报表口径/备份/前端展示：交易写后清仪表盘缓存（真 bug）、导出恢复含币种与汇率、旧备份兼容、流水行显示原币@汇率、编辑表单选币种 | ✅ | `routes/ledger_transactions.py`、`backup_export.py`、`backup_restore_core.py`、`backup_restore_prefs.py`、`EntryView.tsx`、`types.ts`；`test_currency_backup.py` 6 条；截图 `out/shots/ledger-fx.png` / `ledger-fx-edit.png` |
| B-02 | 对标 firefly-iii/data-importer：分隔符嗅探、借贷分列/币种列/英文表头、文件内重复行、疑似重复标记 + commit skip/409、`import_presets` 预设 CRUD + 前端导入面板预设/重复提示 | ✅ | `csvimport.py`、`routes/ledger_imports.py`、`db/import_presets.py`、`schema_import_presets.py`、`EntryView.tsx`、`docs/reference/firefly-iii-data-importer.md`、路由快照 472 条；`test_import_presets.py` 7 条；截图 `out/shots/import-preview.png` |

## 轨 C — 第一梯队（Beancount + Fava / Frappe Books / Ghostfolio / OpenFisca）

| # | 事项 | 状态 | 证据 |
|---|---|---|---|
| C1-01 | 克隆 `beancount/beancount`（`73451b1`，GPL-2.0，Python）与 `beancount/fava`（`66b218e`，MIT，Python）并写对标笔记 | ✅ | `reference/beancount`、`reference/fava`、`docs/reference/beancount-fava.md` |
| C1-02 | 借贷平衡校验 / 试算平衡：期初+本期+期末（无发生额期初科目保留）、`GET /api/gl/integrity` 全量凭证平衡校验 | ✅ | `db/gl_entries_report.py`、`routes/gl.py`；`test_gl_beancount.py` 2 条；路由快照 473 条 |
| C1-03 | 余额断言：`gl_balance_assertions` 表 + Beancount 式容差 + POST/GET(差异报告)/DELETE `/api/gl/assertions` | ✅ | `db/gl_assertions.py`、`calculations/gl.py`、`routes/gl.py`；`test_gl_beancount.py` +2；路由快照 476 条 |
| C1-04 | 持仓成本法：FIFO/LIFO/HIFO/移动加权平均（含手续费、禁止卖空、批次明细）+ `POST /api/positions/cost-basis` 四法对照 | ✅ | `calculations/cost_basis.py`、`routes/ledger_positions.py`；`test_gl_beancount.py` +3；路由快照 477 条 |
| C1-05 | `.beancount` 导出 / 导入：严格子集（open + transaction，借正贷负）、其它指令忽略、非法语法报行号、导入生成草稿凭证（dry_run 预览） | ✅ | `calculations/beancount_text.py`、`db/gl_beancount.py`、`routes/gl.py`；`test_gl_beancount.py` +3；路由快照 479 条 |
| C1-06 | Fava 类 SQL 查询：只读内存 SQLite（authorizer 四道闸）+ 3 条预设对照报表 + `/api/gl/query(/presets)` | ✅ | `db/gl_query.py`、`routes/gl.py`；`test_gl_beancount.py` +2；路由快照 481 条 |
| C2-01 | 克隆 `frappe/books`（`8a4ae66`，AGPL-3.0，Electron+Vue+TS，v0.37.0）并写对标笔记 | ✅ | `reference/books`、`docs/reference/frappe-books.md` |
| C2-02 | 凭证列表筛选/搜索（`status`/`q`）+ GlPage 状态筛选、搜索框、编辑器实时借贷合计与差额徽标 | ✅ | `db/gl_entries_view.py`、`routes/gl.py`、`frontend/src/components/GlPage.tsx`、`lib/api/gl.ts`；`test_gl_beancount.py` +2；vitest 262 |
| C2-03 | 销售发票（应收）流：`sales_invoices`/`sales_invoice_payments` 表 + 创建/提交/确认收入过账/分次收款/作废红冲 + 应收应付汇总 + 4 权限点 + 8 路由 | ✅ | `db/sales_invoice.py`、`routes/sales_invoice.py`、`authz.py`；`test_sales_invoice.py` 3 条；路由快照 489 条 |
| C2-04 | 报表入口层级：GlPage「报表」页签 ReportHub 三类分组（总账/财务报表/分析）+ 跨页签事件 `mh:workspace-tab` + `getGlIntegrity` | ✅ | `frontend/src/components/ReportHub.tsx`、`lib/workspace-nav.ts`、`workspaces.tsx`、`GlPage.tsx`；`ReportHub.test.tsx` 2 条 |
| C3-01 | 克隆 `ghostfolio/ghostfolio`（`87ebdc5`，AGPL-3.0，NestJS+Prisma / Angular，Nx）并写对标笔记 | ✅ | `reference/ghostfolio`、`docs/reference/ghostfolio.md` |
| C3-02 | 组合绩效：`calculations/performance.py` TWR/MWR(XIRR)/最大回撤/年化 + 时间线；`POST /api/calculations/performance`、`GET /api/portfolio/performance` | ✅ | `test_performance.py` 3 条；路由快照 491 条 |
| C3-03 | 配置构成 + 基准对照：`calculations/allocation.py`（类别/行业/标的权重 + top1/top3/HHI；收益/超额/跟踪误差/IR/相关性/回撤）；`/api/strategy/allocation-breakdown`、`/api/strategy/benchmark-compare` | ✅ | `test_allocation_benchmark.py` 3 条；路由快照 493 条 |
| C3-04 | 交易事件重放：`calculations/dividend.py` 的 BUY/SELL/DIVIDEND/INTEREST/FEE → 头寸/摊薄成本/已实现盈亏/分红利息费用/按年收入/投资者现金流；`POST /api/calculations/portfolio-events` | ✅ | `test_portfolio_events.py` 3 条；路由快照 494 条 |
| C3-05 | 总览页绩效指标卡：`lib/api/performance.ts`、`components/PerformanceCards.tsx`（TWR/XIRR/最大回撤/年化，接 Dashboard 总览） | ✅ | `PerformanceCards.test.tsx` 3 条；tsc 0 错 |
| C4-01 | OpenFisca 参考仓浅克隆 + `docs/reference/openfisca.md` 对照笔记（机制/差异矩阵/C4-02~04 映射） | ✅ | 参考仓 `openfisca-core@294e986` |
| C4-02 | 税算参数 YAML 化：`calculations/tax_params.yaml` + `tax_params.py`（校验/缓存/版本/重载），iit/cit/vat/payroll 常量从 YAML 派生；`GET /api/tax/params` | ✅ | `test_tax_params.py` 4 条；路由快照 495 条 |
| C4-03 | 税算变量依赖图：`calculations/tax_variables.py`（67 变量注册表 + Kahn 拓扑排序 + 环检测 + `evaluate_tax` 四税种求值）；`GET /api/tax/variables`、`POST /api/tax/evaluate` | ✅ | `test_tax_variables.py` 5 条；路由快照 497 条 |
| C4-04 | 税算单测集：`tests/test_tax_params.py`（参数校验 + YAML 驱动 + 个税 7 档临界 + 增值税/企税/工资边界 + 版本一致性） | ✅ | `test_tax_params.py` 5 条 + `test_tax_variables.py` 5 条 |

## 第一梯队

### 1. Firefly III

| 阶段 | 状态 | 说明 |
|---|---|---|
| 克隆 | ✅ | `reference/firefly-iii`，commit `37a3ffe`，AGPL-3.0，PHP/Laravel |
| 摸底 | ✅ | 读 Models/Rule*、TransactionRules/Engine/SearchRuleEngine.php、config/firefly.php、SelectController |
| 笔记 | ✅ | `docs/reference/firefly-iii.md` |
| 落地 ① 账本自动规则 | ✅ | `app/ledger_rules.py` + `ledger_rules` 表 + `/api/ledger-rules*`（含历史试跑 `/test`）；15 触发 / 7 动作；单笔/批量入账联动；设置页「账本自动规则」UI；`test_ledger_rules.py` 18 条 |
| 落地 ② CSV 列映射预设 + 重复检测 | ✅ | 现有 `/api/import`（CSV+平台账单）已覆盖导入与去重；Firefly `Import/*` 已拆到独立仓 `firefly-iii/data-importer`，列映射预设按需再克隆（不阻塞） |
| 落地 ③ 自动预算（monthly + reset/rollover/adjusted） | ✅ | `calculations/budget_auto.py` + 表 `budget_autobudgets` + `GET/PUT /api/budgets/auto` + 设置页 UI；`test_budget_auto.py` 6 条 |
| 落地 ④ 定期账单（Recurrence 自动入账） | ✅ | `subscriptions.auto_post/last_posted` + `db.post_due_subscriptions` + 每日任务 `subs_auto_post` + `POST /api/subscriptions/post-due` + 表单勾选；`test_subscription_auto_post.py` 4 条 |
| 落地 ⑤ 交易备注 / 标签 / 对账标记 | ✅ | `transactions.note/tags/reconciled` + `txmeta.py` + 规则 notes_*/tag_* 触发与 note/tag 动作 + 流水编辑表单；`test_tx_meta.py` 4 条、`test_ledger_rules.py` 22 条 |
| 落地 ⑥ Webhook 事件回调 | ✅ | `webhooks` / `webhook_deliveries` + `app/webhooks.py` + 入队挂接（交易/预算）+ 每分钟投递（HMAC 签名、重试 3 次）+ `/api/webhooks*`；`test_webhooks.py` 6 条 |
| 剩余缺口 | ✅ | 多币种汇率已在轨 B 落地（B-01a~d：currencies/exchange_rates、基准币切换、缺汇率拒绝） |
| 验收 | ✅ | 全量 pytest 每批跑，最近一次 2132 passed（Webhook 后）；前端 tsc/build/vitest 262 |
| D-01 | 信封预算结转：`calculations/budget_rollover.py`（positive/all/none 三模式、base_budgets 基础额度、totals/overspent/carried）；`GET/POST /api/budgets/rollover` | ✅ | `tests/test_budget_rollover.py` 3 条 |
| D-02 | 多源行情聚合降级：`quotes_fallback.py`（逐源只补缺口 + 超时/异常降级 + 快照兜底 + 逐源 attempts 诊断）；接入 `live_quotes`；`GET /api/market/quotes/fallback` | ✅ | `tests/test_quotes_fallback.py` 5 条 + `test_quotes.py` 全过 |
| D-03 | 组合优化：`calculations/optimizer.py`（最小方差、风险平价 ERC + 风险预算、最大夏普 + long_only、有效前沿 KKT、奇异/零方差降级）；`POST /api/calculations/optimize`、`POST /api/calculations/efficient-frontier` | ✅ | `tests/test_optimizer.py` 4 条 |
| D-04 | 回测费用/滑点模型：`calculations/backtest_costs.py`（percent/fixed/zero 佣金 + constant/volume_share/spread/none 滑点 + execution_fill + cost_summary）；`POST /api/calculations/execution-cost` | ✅ | `tests/test_backtest_costs.py` 4 条 |
| D-05 | OCR 队列/自动标签：`calculations/auto_tags.py`（12 类标签规则 + `auto_tag` + `needs_ocr` + `build_ocr_queue` 优先级队列）；`GET /api/attachments/auto-tags`、`GET /api/attachments/ocr-queue` | ✅ | `tests/test_auto_tags.py` 3 条 |
| D-06 | invoice2data：模板化发票文本抽取（3 套 YAML 模板 + 回落通用解析） | ✅ | `tests/test_invoice_templates.py` 4 条 |
| D-07 | 版式文本解析：固定宽表格/Markdown 表格/中文票据解析 | ✅ | `tests/test_text_tables.py` 4 条 |
| D-08 | ERP 差异清单 26 项 + 补齐 AR/AP 账龄表（5 桶 + 往来汇总） | ✅ | 文档 + `calculations/aging.py` + `tests/test_ar_ap_aging.py` 2 条 |
| D-09 | promptfoo/Langfuse：题库 YAML 导出 + 观测摘要 | ✅ | `tests/test_eval_export.py` 4 条 |
| D-10 | Temporal/Prefect：死信队列 + 批量重放 + 告警联动 | ✅ | `tests/test_dead_letters.py` 2 条 |
| D-11 | OpenLineage：审计记录 → RunEvent + job/dataset 血缘图 | ✅ | `tests/test_lineage.py` 3 条 |

### 2. Beancount + Fava ✅  ●  3. Frappe Books ✅  ●  4. Ghostfolio ✅  ●  5. OpenFisca ✅

## 第二梯队

✅ 6–16 全部完成（Actual Budget / OpenBB / PyPortfolioOpt·skfolio / Lean / paperless-ngx / invoice2data / Docling·MinerU·PaddleOCR / ERPNext·Odoo·Akaunting·Invoice Ninja·Dolibarr / promptfoo·Langfuse / Temporal·Prefect / OpenLineage）

## 全量收口（2026-12-31）

- 轨 C2 收尾（C2-02~04）✅、轨 C3 Ghostfolio（C3-01~05）✅、轨 C4 OpenFisca（C4-01~04）✅、轨 D 第二梯队（D-01~11）✅，共 23 项，每项独立本地 commit（`f50120a` → `9563d0b`，测试隔离修复 `75f98bd`）。
- 后端全量 pytest **2306 passed**（1 warning，319s）；前端 `tsc --noEmit` 0 错、`vitest run` 42 文件 **267 passed**、`npm run build` 成功；OpenAPI 路由快照 **516** 条。
- 计划书总表与本文件全部项均 ✅；未做项仅在 `docs/reference/erp-parity-checklist.md` 明确列为范围外/后续 backlog（客户主数据、Credit Note、报价单→发票、循环发票、库存/生产/HR）。

## 二轮：代码体检与 ERP 销售链闭环（2026-12-31）

| 编号 | 事项 | 状态 | 证据 |
|---|---|---|---|
| R-01 | 路由模块化：拆分 813 行 `routes/finance_tax.py` 巨石化整为零（`tax.py` 税算/月结、`document_ai.py` 票据解析、`attribution.py` 收支归因、`automation.py` 工作流台账、`_finance_common.py` 参数清洗），原文件保留 84 行核心路由；接口路径与行为不变（拆后契约快照仍 516） | ✅ | `backend/app/routes/{tax,document_ai,attribution,automation,_finance_common,finance_tax}.py`、`routes/__init__.py`、`main.py`；契约/税算/自动化相关 35 passed |
| E-01 | 客户主数据（ERP #16）：`customers` 表 + CRUD/停用/已占用与逾期统计/信用额度校验；发票挂 `customer_id`，自动带出客户名与账期到期日，超信用额度拒绝（0 不限额）；旧库补列 `customer_id/credited_cents/sales_order_id` | ✅ | `db/customer.py`、`schema_enterprise_sales.py`、`routes/customers.py`；`test_erp_sales_extensions.py` |
| E-02 | 贷项通知单（ERP #18）：`credit_notes` 表；对 open/partial 发票按未收余额开红字（税额缺省按原税率折算），过账「借收入/借应交税费、贷应收」，冲减发票金额并累计 `credited_cents`，全额红冲转 `credited` 并退出应收/账龄 | ✅ | `db/credit_note.py`、`routes/credit_notes.py`；`test_erp_sales_extensions.py` |
| E-03 | 报价单 → 销售订单 → 发票（ERP #17）：`quotes`/`sales_orders` 状态机；报价 `draft→sent→accepted/rejected/expired→converted`；订单 `draft→confirmed→fulfilled/cancelled`；开票复用销售发票流（含信用额度），失败回退 `confirmed`，成功回写 `invoice_id`/`sales_order_id` | ✅ | `db/sales_pipeline.py`、`routes/sales_pipeline.py`；`test_erp_sales_extensions.py` |
| E-04 | 循环发票（ERP #19）：`recurring_invoices` 模板（周/月/季/年 + 间隔/结束日/账期/`auto_confirm`），月末日期收敛（1/31→2/28）、`last_run_date` 抢占防重跑、`run-due` 批量补跑、后台任务 `_run_recurring_invoices` 每日 03:00 自动出票 | ✅ | `db/recurring_invoice.py`、`routes/recurring_invoices.py`、`scheduler_background.py`、`scheduler.py`；`test_erp_sales_extensions.py` 5 条 |
| E-05 | 能力矩阵与契约：`erp-parity-checklist.md` 更新为 ✅ 21 / 🟡 3 / ⬜ 2（仅库存/生产/HR 范围外与技术成本项）；OpenAPI 路由快照 516 → 545 | ✅ | `docs/reference/erp-parity-checklist.md`、`docs/openapi-routes.snapshot.json` |

- **二轮全量验收（2026-12-31）**：后端 pytest **2311 passed**（1 warning，428.99s；+5 条新测试）；前端 `tsc --noEmit` 0 错、`vitest run` 42 文件 **267 passed**、`npm run build` 成功；OpenAPI 路由快照 **545** 条；新增/修改文件 ruff 全过。
- **代码体检结论**：后端 594 个 py 模块均被引用（vulture 80% 置信度仅 SQL 字符串变量误报）；前端 282 个 ts/tsx 除声明/测试 setup 外均有引用；`components/ui/*` 全部被引用；无 `datetime.utcnow` / `on_event` / 弃用 pydantic `class Config`；历史文档与旧兼容字段均仍被测试/运行时引用，未误删。


## 三轮：ERP 收口（公式报表 / 三单匹配 / 发票多币种与汇兑损益，2026-12-31）

| 编号 | 事项 | 状态 | 证据 |
|---|---|---|---|
| F-01 | 公式报表设计器（ERP #4）：`calculations/formula_report.py` 安全公式引擎（无 eval、Decimal 递归下降、非法字符/括号/未知变量/除零报错）；`formula_reports` 表 + `db/formula_report.py`（模板 CRUD、按总账期间取三表变量、前行结果按 key 引用、mom/qoq/yoy 对比）；`/api/reports/formulas*` 8 个端点 | ✅ | `calculations/formula_report.py`、`db/formula_report.py`、`db/schema_formula_reports.py`、`routes/formula_reports.py`；`tests/test_formula_reports.py` 2 条 |
| F-02 | 采购三单匹配（ERP #12）+ 收货单 GRN（#10）：`purchase_order_lines` / `goods_receipts` / `goods_receipt_lines` / `payable_lines`；PO/应付明细行校验；GRN 仅已审核 PO、累计不超订购量、`GR-YYYYMM-NNNN`；`match_payable` 数量/加权单价容差、超量开票、应付总额一致性，差异码逐项返回；5 个新端点 | ✅ | `db/schema_procurement_match.py`、`db/procurement_match.py`、`db/procurement_po.py`、`db/procurement_payable_*.py`、`routes/procurement.py`；`tests/test_erp_three_way_match.py` 2 条 |
| F-03 | 发票级多币种与汇兑损益（ERP #24）：`sales_invoices` 增 `currency/fx_rate/orig_amount_cents/orig_tax_cents`（旧库补列）；发票创建按发票日取汇率/显式汇率；收款按原币冲应收、按结算汇率入银行、差额入指定损益科目并平衡 GL；`fx_exposure` 期末重估敞口 + `GET /api/currency/fx-exposure`；贷项通知单按比例缩减原币未收 | ✅ | `db/sales_invoice.py`、`db/fx_exposure.py`、`db/credit_note.py`、`db/migrate_columns.py`、`routes/sales_invoice.py`、`routes/currency.py`；`tests/test_fx_invoices.py` 2 条 |
| F-04 | 契约与文档：OpenAPI 快照 545 → 559（+14 端点）；ERP 清单 ✅24 / 🟡1（#10 库存台账范围外，GRN 已具备）/ ⬜1（#26 范围外）；CHANGELOG / 本文件同步 | ✅ | `docs/openapi-routes.snapshot.json`、`docs/reference/erp-parity-checklist.md` |

- **三轮验收（2026-12-31）**：后端全量 pytest **2317 passed**（1 warning，452.23s；新增 6 条 F 批测试）；前端未改动；OpenAPI 路由快照 **559** 条；新增/修改文件 ruff 全过。

## 四轮：代码体检、模块化与旧内容清理（2026-12-31）

| 编号 | 事项 | 状态 | 证据 |
|---|---|---|---|
| R4-01 | 公式引擎全角字符死循环/内存暴涨：`_tokenize` 统一归一化全角数字/小数点/括号/运算符；加长度 500、括号深度 32、一元链 32 上限；NaN/溢出报错 | ✅ | `backend/app/calculations/formula_report.py`；`tests/test_formula_reports.py` +1 |
| R4-02 | 采购收货边界：同一请求重复 `po_line_id` 累计校验防超收；采购/应付/收货数量与匹配容差拒绝 `nan`/`inf` | ✅ | `backend/app/db/procurement_match.py`、`procurement_po.py`、`procurement_payable_create.py`；`tests/test_erp_three_way_match.py` +1 |
| R4-03 | `autopilot.py`（921 行）拆包 `app/autopilot/{catalog,plans,execute,__init__}.py`；默认账期/`run_all`/`overview` 改用 `today_cn()`；保留 `list_channels`/`_execute_plan` 可替换属性 | ✅ | `backend/app/autopilot/`；`tests/test_autopilot.py` 22 passed |
| R4-04 | `external_delivery.py`（764 行）拆包 `app/external_delivery/{channels,transports,packets,delivery,__init__}.py`，导入门面不变 | ✅ | `backend/app/external_delivery/`；`tests/test_external_delivery.py` 3 passed |
| R4-05 | 静态门禁：修完全仓 ruff 24 项（import 排序/未用导入/RUF/E402），CI 固定版本 ruff 0.17.3 三处检查全绿 | ✅ | `/tmp/ruff0173/bin/ruff check app tests` / `ruff check moneyhelper`；`backend/app/{__init__,tool_schemas,routes/strategy}.py` 等 |
| R4-06 | 旧代码/旧内容清理：删除 `mem._legacy_recall` 别名与测试改走 `mem.recall`；删除 `docs/screenshots-v4.14/`（22 张 4.1 MB）与旧交付报告 HTML | ✅ | `backend/app/mem.py`、`backend/tests/test_api.py`；`docs/` |
| R4-07 | 验收与文档：全量 pytest 2319 passed；CHANGELOG / 本文件 / 外部计划书同步 | ✅ | 全量日志 `/tmp/pytest_full_r4.log` |

- **四轮验收（2026-12-31）**：后端全量 pytest **2319 passed**（1 warning，458.99s，较三轮 +2 条）；autopilot 22 passed、external_delivery 3 passed；ruff 0.17.3 CI 同款检查全绿；前端未改动（沿用三轮基线 `tsc --noEmit` 0 错 / `vitest run` 42 文件 267 passed / build 成功）。
- **后续质量候选（仅记录、非本轮缺口）**：`backend/app/longtask_runner.py`（约 670 行）、`backend/app/db/sales_invoice.py`（约 748 行）、前端 `ExternalPacketPanel.tsx`（约 1308 行）等大文件可按同方式继续拆；F 批新后端能力（公式报表/三单匹配/外币敞口）暂无前端操作界面与 API client 封装。

## 五轮：模块化续篇与 F 批前端 API 客户端（2026-12-31）

| 编号 | 事项 | 状态 | 证据 |
|---|---|---|---|
| R5-01 | `longtask_runner.py`（670 行）拆包 `app/longtask_runner/{state,stage,flow,__init__}.py`，保留 `start_task`/`run_task`/`is_active`/`rollback_task`/`cancel_task` 与兼容导出 | ✅ | `backend/app/longtask_runner/`；`tests/test_longtask.py`、`test_longtask_recovery.py`、`test_capability_depth.py` 25 passed |
| R5-02 | `db/sales_invoice.py`（748 行）拆包 `app/db/sales_invoice/{common,create,payment,lifecycle,reports,__init__}.py`，导入门面不变 | ✅ | `backend/app/db/sales_invoice/`；销售/外币/账龄测试 12 passed |
| R5-03 | `ExternalPacketPanel.tsx`（1308 行）拆为入口 255 行 + `external/{ExternalPacketShared,TaxCard,PaymentCard,ConsolidationCard,HandoffLedger}.tsx` | ✅ | `frontend/src/components/ExternalPacketPanel.tsx`、`frontend/src/components/external/`；面板测试 2 passed、`tsc --noEmit` 0 错、`npm run build` 成功 |
| R5-04 | F 批前端 API 客户端补齐：`formulaReports.ts`（公式报表 CRUD/预览/求值）、`salesInvoice.ts`（销售发票全流程+AR/AP）、`currency.ts`（外币敞口）、`procurement.ts`（明细/收货/三单匹配与容差，`lines` 字段，清尾注释）；`api.ts` 汇总导出 | ✅ | `frontend/src/lib/api/`；`api/erp.test.ts` +4 passed |
| R5-05 | 验收与文档：后端全量 pytest **2319 passed**（1 warning，455.30s）；受影响后端定向 68 passed；ruff 0.17.3 app+tests 全绿；前端 `tsc --noEmit` 0 错、`vitest run` **43 文件 271 passed**、`npm run build` 成功；CHANGELOG/本文件同步 | ✅ | `/tmp/pytest_full_r5.log`；`CHANGELOG.md`、`docs/reference/PROGRESS.md` |

- **五轮验收（2026-12-31）**：后端全量 2319 passed；前端 43 文件 271 passed（+4 API 客户端单测）；ruff 全绿；`npm run build` 成功。
- **后续质量候选（仅记录、本轮不宣称完成）**：F 批与销售发票的前端**操作界面**仍待接入（公式报表设计器面板、采购收货/三单匹配界面、外币敞口卡片、销售发票页面）；其余大文件（如 `backend/app/routes/attribution.py` 约 423 行、前端 `ConnectPage.tsx` 约 1094 行）可按同方式继续拆。

## 六轮：F 批前端操作界面接入与真实浏览器 E2E（2026-12-31）

| 编号 | 事项 | 状态 | 证据 |
|---|---|---|---|
| R6-01 | 公式报表设计器 `FormulaReportPanel`：模板 CRUD、变量 JSON 校验、期间/同比环比预览、结果表与边界说明；接入 `ReportHub`「进阶报表」按需挂载 | ✅ | `frontend/src/components/FormulaReportPanel.tsx` + `.test.tsx`（3 条）、`ReportHub.tsx` + `ReportHub.test.tsx` |
| R6-02 | 外币应收敞口 `FxExposurePanel`：日期查询、汇总卡、缺汇率告警、币种汇总、发票明细；原币金额用 plainAmount + 币种代码展示 | ✅ | `frontend/src/components/FxExposurePanel.tsx` + `.test.tsx`（2 条） |
| R6-03 | 采购界面：采购单明细行、应付单关联 PO 明细行、已审核 PO 收货面板与历史 GRN、三单匹配容差/结论/差异/明细（差异码中英文映射，保存后表单自动收起） | ✅ | `frontend/src/components/ProcurementPage.tsx`、`procurement/{LineEditors,PurchaseReceiptPanel,PayableMatchPanel,lineDefaults}.tsx`；`ProcurementPage.test.tsx`（4 条） |
| R6-04 | 销售发票完整页面：应收应付汇总、发票列表筛选、新建草稿、提交/确认收入/收款（外币原币+结算汇率+汇兑损益）/作废、AR/AP 账龄；接入单据工作区「销售发票」页签与 `sales` 深链 | ✅ | `frontend/src/components/SalesInvoicesPage.tsx` + `.test.tsx`（4 条）、`workspaces.tsx`、`FinancePage.tsx`、`lib/{views,nav}.ts` |
| R6-05 | i18n 与 API 类型补齐：`lib/lang/{zh,en}/erp.ts`、`currency.ts` 币种总览、`salesInvoice.ts` 已收/未收/逾期/原币字段 | ✅ | `frontend/src/lib/lang/{zh,en}/erp.ts`、`lib/api/{currency,salesInvoice}.ts` |
| R6-06 | 真实浏览器 E2E 与截图验收：`e2e/erp-advanced.spec.ts` 全链路；截图 01–06 逐张人工查看后修正公式面板窄容器布局、匹配结论文案/差异码、保存后自动收起表单并重跑 | ✅ | `frontend/e2e/erp-advanced.spec.ts` 1 passed；截图 `/tmp/moneyhelper-r6-shots/01..06`；日志 `/tmp/e2e_r6.log`、`/tmp/frontend_r6.log` |

- **六轮验收（2026-12-31）**：前端 `tsc --noEmit` 0 错、`vitest run` **47 文件 285 passed**、`npm run build` 成功；真实浏览器 E2E **1 passed**；后端无改动，ruff 0.17.3 `backend/app` + `backend/tests` + `moneyhelper` 全绿；后端全量 pytest **2319 passed**（1 warning，847.99s，本轮后端无改动）；ruff 0.17.3 全绿。


## 七轮：归因路由与连接中心拆包（2026-12-31）

| 编号 | 事项 | 状态 | 证据 |
|---|---|---|---|
| R7-01 | `backend/app/routes/attribution.py`（423 行）拆包 `app/routes/attribution/{__init__,rules,confirm}.py`：候选/规则 CRUD/规则试算与确认/批量/回滚/统计分离，路由聚合与鉴权依赖保留；接口路径与 OpenAPI 契约不变 | ✅ | `backend/app/routes/attribution/`；`test_finance_timeline.py` + `test_autopilot.py` + `test_api_contract.py` 34 passed |
| R7-02 | `frontend/src/components/ConnectPage.tsx`（1094 行）拆为入口 426 行 + `connect/{useConnectPage,ConnectShared,ConnectorCard,AccountGatewayCard,IntentRow,MoverBars,SourcesTab,OrdersTab}`；DOM/文案/交互不变 | ✅ | `frontend/src/components/ConnectPage.tsx`、`frontend/src/components/connect/`；`tsc --noEmit` 0 错、`npm run build` 成功 |
| R7-03 | 全页可达 E2E 单据内层补「销售发票」（visited 18），连接中心 7 页签真实浏览器冒烟 + 截图验收 | ✅ | `frontend/e2e/pages-all.spec.ts` 1 passed；临时连接页签 E2E 1 passed；`out/shots/connect.png` |

- **七轮验收（2026-12-31）**：后端定向 34 passed，全量 pytest **2319 passed（1 warning，855.21s）**；前端 `tsc --noEmit` 0 错、`vitest run` **47 文件 285 passed**、`npm run build` 成功；ruff 0.17.3 全绿；`pages-all.spec.ts` 与连接中心 7 页签冒烟均通过。

## 八轮：全仓缺陷扫描、依赖安全升级与手写实现替换（2026-12-31）

| 编号 | 事项 | 状态 | 证据 |
|---|---|---|---|
| R8-01 | OFD 发票 XML 改用 `defusedxml` 禁止 DTD/外部实体（修 XXE），并加 zip 炸弹上限（单条 4MB / 总量 32MB / 500 条目，实际读取 MAX+1 截断）；被拒返回明确 warning | ✅ | `backend/app/import_parsers/invoice.py`；`tests/test_deep_finance.py` +2（XXE、zip 炸弹） |
| R8-02 | `db/eval_pool.py::_hash` SHA1 显式 `usedforsecurity=False`（保留 qhash 兼容）消除 bandit HIGH；`tools_system.py` Bing/360 兜底从手写 urllib 改为 `httpx.get`（固定 HTTPS、超时、重定向、raise_for_status） | ✅ | `backend/app/db/eval_pool.py`、`backend/app/tools_system.py`；`tests/test_tools.py` +1；bandit HIGH 1→0、B310 清零 |
| R8-03 | fastmcp 2.12.4 → 3.4.18 升级适配：`mcp_server.py` 新增 `registered_tools()`/`wrapper_fn()` 兼容 LocalProvider 注册表；`mcp_shared_schemas.py` 与 MCP 测试改用统一入口；清理旧版注释 | ✅ | `backend/app/mcp_server.py`、`mcp_shared_schemas.py`；相关 MCP 测试随全量通过（升级环境 fastmcp 3.4.18） |
| R8-04 | 后端依赖安全升级：fastapi 0.143.x、uvicorn 0.54.x、cryptography 50.x、pypdf 7.2+、defusedxml、fastmcp>=3.2.4<4、authlib>=1.9.1、python-multipart>=0.0.26；`pip-audit -r` 144 依赖 0 漏洞 | ✅ | `pyproject.toml`、`backend/requirements.txt`；`/tmp/pip_audit_req2.json`、`/tmp/pip_audit_mhupg.json` |
| R8-05 | 前端依赖升级：vite ^7.3.8、jsdom ^31.3.0、overrides semver ^6.3.2；`npm audit` 0 漏洞；修正 jsdom 31 下 Response/Blob 单测构造 | ✅ | `frontend/package.json`、`package-lock.json`、`src/lib/api-download.test.ts`；`/tmp/npm_audit_final.json` |
| R8-06 | 全仓静态扫描复核：bandit HIGH 0 / MEDIUM 44（40 条 SQL 标识符 B608 与 4 条 B104 已逐条判定为无注入面/预期部署）；vulture 仅 1 处误报；ruff 0.17.3 全绿；无真实 TODO/FIXME 遗留 | ✅ | `/tmp/bandit3.json`；ruff `All checks passed!` |
| R8-07 | 验收：后端全量 pytest **2322 passed**（2 warnings，467.67s）；前端 tsc 0 错、vitest 47 文件 285 passed、build 成功、`pages-all.spec.ts` 真实浏览器 1 passed | ✅ | `/tmp/pytest_full_audit.log`、`/tmp/fe_vitest_audit2.log`、`/tmp/fe_build_audit.log`、`/tmp/e2e_pages_audit.log` |

- **八轮验收（2026-12-31）**：后端全量 pytest **2322 passed（2 warnings，467.67s）**；前端 `tsc --noEmit` 0 错、`vitest run` **47 文件 285 passed**、`npm run build` 成功、`pages-all.spec.ts` 1 passed；ruff 0.17.3 全绿；`pip-audit`（requirements + 升级依赖目录）0 漏洞、`npm audit` 0 漏洞；bandit HIGH 0。

## 九轮：未完成清单收尾、展开设计与一次性完成（2026-12-31）

| 编号 | 事项 | 状态 | 证据 |
|---|---|---|---|
| R9-01 | XLSX 导入：`import_parsers/xlsx.py`（openpyxl 只读/安全上限/损坏 zip 拒绝/sheet 指定）+ `POST /api/import/xlsx`（base64、转 CSV 复用解析）+ 前端记账导入支持 `.xlsx` 预览与 sheet 标识 | ✅ | `backend/app/import_parsers/xlsx.py`、`routes/ledger_imports.py`、`frontend/src/components/entry/ImportPanel.tsx`；`tests/test_round9_finish.py` 2 条；E2E 真实 xlsx 夹具 |
| R9-02 | 收益率口径：普通流水不再充当投资现金流；简单收益率按持仓成本/市值，XIRR 按每只持仓 `buy_date` 投入、今日市值退出；返回 `position_count`/`basis`/`note`；前端卡片展示持仓数与口径 | ✅ | `routes/calculations_returns.py`、`ReturnsCard.tsx` + `.test.tsx`；`tests/test_round9_finish.py` 1 条 |
| R9-03 | 月结共享持久化：`month_end_progress` 表（租户/月份/清单项）、GET/PUT 接口、全局审计链自动落 `audit_logs`、备份导出恢复包含、前端去 localStorage 改服务端 mutation + `aria-pressed` + 错误 toast | ✅ | `db/schema_month_end.py`、`db/month_end.py`、`routes/tax.py`、`db/backup*.py`、`TaxPage.tsx`、`use-finance-tax.ts`；回归 2 条（共享+审计、租户隔离）；E2E 刷新保留 |
| R9-04 | 聊天流无障碍：`aria-live="polite"`/`aria-busy`/空文本 `role=status`；新增 helper 与单测 | ✅ | `frontend/src/lib/chat-a11y.ts` + `.test.ts`、`ChatMessageBubble.tsx` |
| R9-05 | 命令面板：关闭不渲染（根除 Tab 透明节点）、`role="dialog" aria-modal="true"`、关闭后焦点归还触发元素；新增组件测试 | ✅ | `CommandPalette.tsx` + `CommandPalette.test.tsx`；E2E 验证 Esc 后 DOM 无残留 |
| R9-06 | `EntryView.tsx` 1174 → 446 行，拆出 `components/entry/` 7 个子组件；清理未用导入/重复 preset | ✅ | `frontend/src/components/EntryView.tsx`、`components/entry/`；`tsc` 0 错、build 成功 |
| R9-07 | `AutopilotPage.tsx` 957 → 329 行，拆出 `components/autopilot/{types.ts,ActionCard.tsx}`（529 行）；清理未用图标 | ✅ | `frontend/src/components/AutopilotPage.tsx`、`components/autopilot/`；`tsc` 0 错、build 成功 |
| R9-08 | 企业域 5 个只读工具复核；修 `get_payables_summary` 逾期判断用服务器本地时区 → 北京时间；其余 4 个无问题 | ✅ | `backend/app/tools_enterprise.py`、`docs/agent-tools-audit.md`；`tests/test_round9_finish.py` 时区回归 |
| R9-09 | 并发首次提问 checkpoint 初始化竞态（全量测试实测暴露）：WAL/setup 并发 `database is locked` + 连接泄漏；加 loop 级互斥锁 + timeout/busy_timeout + 失败清理，新增 8 路并发初始化回归 | ✅ | `backend/app/agent_checkpoint.py`、`tests/test_concurrency_audit.py` 新增 1 条；旧进程泄漏复现、修复后全量干净退出 |
| R9-10 | 契约/文档收口：OpenAPI 559→561；备份完整性；历史文档九轮状态与明确边界表；CHANGELOG/PROGRESS/计划书 §15 | ✅ | `docs/openapi-routes.snapshot.json`、`docs/DEPENDENCY-REPLACEMENT.md` §7、`docs/SELF-CHECK.md`、`docs/REVIEW-FINDINGS.md` 等 |

- **九轮验收（2026-12-31）**：后端定向 42 passed；全量 pytest **2328 passed（1 warning，516.41s）**；ruff 0.17.3 全绿；`pip-audit -r backend/requirements.txt` 0 漏洞；前端 `tsc --noEmit` 0 错、`vitest run` **49 文件 289 passed**、`npm run build` 成功；真实浏览器 `pages-all.spec.ts` + `round9-finish.spec.ts` **2 passed**；截图 `/tmp/moneyhelper-r9-shots/01..03` 已查看。
- **明确边界（不宣称完成）**：ERP #10 库存台账 / #26 库存生产 HR（范围外）、税局直连申报/缴款、银行/券商资金划转、集团法定合并、五社区代发布、Windows Authenticode / macOS 公证 / .deb 签名、第三方安全审计报告与审计链外部 WORM 锚点、本地 2B ranked 40 题全量（算力/环境）、长期路线图法人/账套模型/差异自动调整凭证、长消息列表虚拟化（评估后不做）；详见计划书 §15.4。
