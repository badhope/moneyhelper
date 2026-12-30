# Firefly III 能力覆盖矩阵（参考 ↔ MoneyHelper）

> 2026-12-30 · 参考仓 `reference/firefly-iii`（commit `37a3ffe`，AGPL-3.0，PHP/Laravel）
> 只学数据模型与做法，不搬代码；逐项对照后：Firefly 的核心能力我们**覆盖且不少**，缺的列在最后一列，按批补齐。

| Firefly III 核心能力 | MoneyHelper 对应能力 | 本轮补齐（2026-12-30） | 超出 Firefly 的地方 |
|---|---|---|---|
| **规则引擎** Rules / RuleGroup / RuleTrigger / RuleAction / SearchRuleEngine / testTriggers | 原先只有 `categorize.py` 关键词分类 + `attribution_rules`（只产候选） | `ledger_rules`：15 种触发（description×4、category×4、amount×3、type_is、date×3）、取反（`-` / negate）、strict AND/OR、priority、stop_processing、7 个动作（set/clear_category、set_item、set_amount、set_transaction_date、convert_deposit/withdrawal）、单条试跑 + 历史试跑 `/test`、单笔/批量入账自动执行、设置页 UI | 入账时自动执行（Firefly 是 store-journal 时触发，同样有）；中文收入/支出语义；历史试跑上限 500 条可配 |
| **自动预算** AutoBudget（reset / rollover / adjusted）+ BudgetLimit | budgets（月 + 分类 / `__total`）+ AI 建议预算 | `budget_autobudgets` + `compute_next_budget` + `GET/PUT /api/budgets/auto` + 打开月份时自动补缺 + 设置页 UI | 懒生成（无需常驻 job）；AI 建议预算（Firefly 无） |
| **定期账单自动生成交易** Recurrence / Bill | subscriptions（月费、due_day、7 天到期提醒入 user_memory） | `subscriptions.auto_post / last_posted` + `db.post_due_subscriptions` + 每日任务 `subs_auto_post` + `POST /api/subscriptions/post-due` + 表单勾选 | 到期提醒（早于 Firefly 已有）；同月幂等 + 手工同名同日已记不重复 |
| **预算** Budget / BudgetLimit 周期限额 | budgets（月）+ budget_usage（进度/日均/超支） | 同上 | 剩余日均；总预算 + 分类预算 + 实时占比预览 |
| **交易流水** Transaction | transactions（date / item / category / amount / owner_id / is_shared） | 规则接入入账（单笔 / 批量） | 成员归属 + 共享、撤销快照、批量入账、流水合并 |
| **分类** Category | transactions.category + `categorize.py`（具体度排序、可解释、needs_review） | — | 关键词分类 + AI 建议规则 |
| **储蓄目标** PiggyBank | goals（目标进度、月供建议） | — | 目标缺口与月供确定性计算 |
| **报表** Reports | 总览仪表盘、健康评分、月度复盘、三表分析、税算、现金流预测 | 口径修正：月收入 12 月均值、应急金 3 月均值、集中度告警合并 | 财务健康评分、月度复盘、企业域报表、税算（Firefly 无） |
| **导入** Import（Firefly 已拆到独立仓 data-importer，B-02 已对标） | `/api/import` CSV + 平台账单解析（支付宝 / 微信 / 银行 / PDF）+ 同批 + 跨库去重；`/api/import/generic` 通用 CSV（分隔符嗅探、借贷分列、币种列、英文表头、文件内重复行、疑似重复标记）+ `/api/import/commit` 重复跳过/409 拒绝 + `import_presets` 列映射预设 | ✅ 2026-12-30（B-02） | 多平台账单解析、去重、导入审计、撤销；自动识别列 + 预设覆盖两层（data-importer 是手配 20+ SEPA 角色）；重复判定带币种并按换算后基准币比较 |
| **多用户 / 多租户** UserGroup / User / Role | 多租户 tenants + members + family + authz | — | 成员权限、审计、租户切换 |
| **附件** attachments | attachments + 知识库（BM25 检索）+ 图片转文字 | — | AI 问答引用附件片段（Firefly 无） |
| **API** JSON:API REST | FastAPI REST + JWT/Token/远程设备 cookie + 审计 + MCP 工具 | — | Agent 工具调用（Firefly 无） |
| **多账户** Account（资产/负债/收入/支出/现金） | positions（股票/基金/理财/现金）+ debts + gl_accounts（企业总账科目） | — | 行情、盈亏、集中度（Firefly 无） |
| **标签 Tag** | `transactions.tags`（逗号分隔小写去重 ≤10 个）+ 规则 `tag_is/tag_contains` 触发、`add_tag/remove_tag/remove_all_tags` 动作 + 流水编辑表单 | ✅ 2026-12-30 | — |
| **备注 notes**（交易级） | `transactions.note`（≤300 字）+ 规则 `notes_is/contains/starts/ends` 触发、`set_note/clear_note` 动作 + 流水编辑表单 | ✅ 2026-12-30 | — |
| **多币种 / 汇率** currency_exchange_rates / currencies | `currencies`（15 种内置 + 自定义）+ `exchange_rates`（按生效日历史、UPSERT）+ 流水 `currency/orig_amount/fx_rate`（`amount` 恒为基准币）+ 换算内核（直连→反向→经基准币/CNY/USD 三角；缺汇率绝不 1:1）+ 切基准币按各流水日期重算（缺汇率整体拒绝）+ `/api/currency*` 6 端点（含联网刷新带超时降级）+ 设置页「币种与汇率」分区 + 记账页原币展示/编辑币种/CSV 币种列 + 备份导出恢复含币种与汇率 | ✅ 2026-12-30 | 汇率联网刷新一键拉取（Firefly 是手工/CLI 维护）；切基准币整表重算保留原始币种与原始金额；外币 CSV 导入自动折算并参与去重；缺汇率 409 列出缺哪几条 |
| **对账 reconcile / reconciled 标记** | `transactions.reconciled`（0/1，流水编辑表单可勾选「已对账」） | ✅ 2026-12-30 | 总账期间 + 试算平衡（Firefly 无复式总账体系） |
| **Webhook** | `webhooks` + `webhook_deliveries`；交易/预算事件入队 → 每分钟投递（HMAC 签名，失败重试 3 次）+ 测试端点 | ✅ 2026-12-30 | 入队与投递解耦（不阻塞记账） |

**本轮结论**：Firefly III 的记账核心闭环（规则 / 预算与自动预算 / 订阅自动入账 / 报表 / 导入 / 标签 / 备注 / 对账标记 / Webhook / **多币种与汇率** / **data-importer 列映射预设与重复检测**）能力覆盖已不少于参考项目，Firefly 仓与 data-importer 仓收尾完成；下一项参考仓：Beancount + Fava（轨 C1）。