# Firefly III 对标笔记

> 2026-12-30 · 参考仓：`reference/firefly-iii`（firefly-iii/firefly-iii，commit `37a3ffe`，`--depth 1`）
> 许可证：AGPL-3.0 —— **只学数据模型与做法，不搬代码**
> 技术栈：PHP 8 + Laravel + Blade/Vue（不引入我们的技术栈）

## 1. 它是什么

自托管个人/家庭复式记账：多账户、交易分组、预算、账单（Bill）、储蓄目标（PiggyBank）、
标签、自动规则（Rules）、报表、REST API、Webhook。官方向来主张「无 AI、无云」。

## 2. 核心数据模型（`app/Models`）

| Firefly III | 含义 | MoneyHelper 对应 |
|---|---|---|
| `Account`（asset/liability/expense/revenue/cash…） | 账户 + 类型体系 | `transactions` 单表（收入/支出）；企业域另有一套 `gl_accounts` |
| `TransactionGroup` → `TransactionJournal` → `Transaction`（可拆分行） | 交易组 / 分录 / 拆分行 | `transactions`（date / item / category / amount） |
| `Budget` + `BudgetLimit` | 预算与按周期限额 | `budgets`（user_id, month, category, amount） |
| `RuleGroup` → `Rule` → `RuleTrigger` / `RuleAction` | 规则引擎 | `categorize.py` 内置规则 + `attribution_rules`（归因候选） |
| `Bill` / `Recurrence` | 定期账单 / 重复交易 | `subscriptions` / 订阅识别 |
| `PiggyBank` | 储蓄目标 | `goals` |
| `Tag` / `notes` / `currency` | 标签 / 备注 / 币种 | 暂无 tags / notes 列（币种为 CNY 单币） |

## 3. 规则引擎（本次重点逐行对照）

**文件（都读过）**
- `app/Models/Rule.php`（178 行）：`title / order / active / strict / stop_processing`；`hasMany(RuleAction)`、`belongsTo(RuleGroup)`
- `app/Models/RuleTrigger.php`：`rule_id / trigger_type / trigger_value / order / active / stop_processing`
- `app/Models/RuleAction.php`：`rule_id / action_type / action_value / order / active / stop_processing`
- `app/Models/RuleGroup.php`：组也有 `order / active / stop_processing`
- `app/TransactionRules/Engine/SearchRuleEngine.php`（612 行）：
  - `findStrictRule()`：把所有 trigger 拼成一条搜索查询（多个条件 **AND**）
  - `findNonStrictRule()`：每个 trigger 单独搜一次再合并（**OR**）
  - `fireRule()`：inactive 直接跳过；按 `strict` 分派
  - `fire()` 外层按组/顺序走，规则命中且 `stop_processing` 时停后续
  - trigger 类型以 `-` 开头即取反（`-description_contains`）
- `config/firefly.php` → `rule-actions`（33 个动作）与 `context-rule-actions`
- `config/search.php` → `operators`（触发类型全集，含 `needs_context` 标志）
- `app/TransactionRules/Actions/*.php`：33 个动作，`actOnArray()` / `actOnJournal()`
- `app/Http/Controllers/Rule/SelectController.php::testTriggers()`：规则试跑（返回命中的前 20 条）
- `app/Rules/IsDuplicateTransaction.php`：占位（TODO 未用）

**触发类型（举例）**
`description_is / description_contains / description_starts / description_ends`、
`amount_more / amount_less / amount_is`、`type`（交易方向）、`category`、`tag_*`、`budget`、
`source_account_*`、`destination_account_*`、`currency_is`、`notes_*`、`date_*`、`bill`、`reconciled`、`user_action`…

**动作（举例）**
`set_category`、`clear_category`、`set_budget`、`add_tag`、`remove_tag`、`remove_all_tags`、
`set_description`、`set_notes`、`set_source_account`、`set_destination_account`、`link_to_bill`、
`convert_withdrawal / convert_deposit / convert_transfer`、`set_amount`、`set_transaction_date`、`delete_transaction`…

**语义要点**
- 规则顺序是显式的 `order`（不是「具体度」排序），可拖动；
- `strict=true` 时全部 trigger 都满足才命中；`false` 时任一 trigger 满足即命中；
- `stop_processing` 命中后不再执行后面的规则；
- trigger 前加 `-` 是取反；
- 触发时机：`store-journal`（新建交易）/ `update-journal`（更新）/ `manual-activation`（手动跑）；
- 规则可以「试跑」看会命中哪些历史交易，再决定是否保存。

## 4. 我们已有的（对照）

- `app/categorize.py`（256 行）：分类规则 `Rule(peer / item / category_match / type / min_amount / max_amount / tags)`
  → 按**具体度**排序而非用户顺序、可解释（`rule_id` / `matched` / `fallback`）、正则缓存与 ReDoS 上限、
  fallback 打标 `needs_review`；`/api/connect/categorize/rules`、`/api/connect/categorize/preview`（兜底率）。
- `app/finance_attribution.py` + `attribution_rules` 表：用户自定义归因规则（keyword / merchant /
  direction / 金额区间 / priority / enabled），**只产候选不改账**。
- 写入链路：`db/ledger_write.add_transaction`、`db/ledger_batch.add_transactions_batch`；
  CSV 导入另有 `csvimport.classify()`（简单关键词）。

## 5. 缺什么（本轮补上的）

1. **动作概念**：我们只有「给分类」，没有「命中后改哪些字段」。
2. **strict / 非 strict**：我们现在所有维度默认为 AND，没有 OR 模式。
3. **取反条件**：无法表达「摘要含 X 但不含 Y」。
4. **用户可控顺序 + stop_processing**：我们按具体度自动排，用户管不了先后、也停不下来。
5. **规则试跑**：没有「这条规则会命中哪些流水」的预览（只有批量 classify preview）。
6. **入账时自动执行**：现有规则只在导入预览里用，正式入账并没有跑规则。

## 6. 本轮改造（不照搬，按 MoneyHelper 的字段/命名映射）

新模块 `app/ledger_rules.py`（纯函数）+ `app/db/ledger_rules.py`（表 `ledger_rules`）+
`app/routes/ledger_rules.py`（`/api/ledger-rules*`）：

| Firefly III | MoneyHelper 映射 |
|---|---|
| `description_*` × 4 | `description_*` × 4 → 匹配 `transactions.item` |
| `category_is/contains/ends/starts` | 同四类 → 匹配 `transactions.category` |
| `amount_more / amount_less / amount_is` | 同 `amount_*`，比较 `abs(amount)` |
| `type` | `type_is`（`收入` / `支出`，按 amount 正负） |
| `date_on / date_before / date_after` | `date_is / date_before / date_after`（`YYYY-MM-DD` 或 `today` / `yesterday` / `tomorrow`） |
| `-` 前缀 | 同：`-description_contains` 取反 |
| `set_category` | `set_category`（≤20 字） |
| `clear_category` | `clear_category`（分类清回「其他」） |
| `set_description` | `set_item`（≤80 字，对应我们的 `item` 列） |
| `set_amount` | `set_amount`（改绝对金额，保留收支方向） |
| `set_transaction_date` | `set_transaction_date`（`YYYY-MM-DD` 或 `today` / `yesterday` / `tomorrow`） |
| `convert_deposit` / `convert_withdrawal` | 同 → 改成收入 / 支出方向（amount 取正 / 取负） |
| `strict` / `stop_processing` / `order` | `strict` / `stop_processing` / `priority`（小者先，同 priority 按 id） |
| `RuleGroup` | 暂不做组（单层 priority 够用；需要时再加） |
| 33 个动作 | 做有字段落点的 7 个；账号/标签/备注/预算/账单/储蓄罐类动作我们无对应列，不做假动作 |

**行为**
- `apply_rules(tx, rules)`：按 priority 升序逐条判断，命中执行动作，`stop_processing=True` 即停；
  不修改入参，返回 `{"transaction": 更新后的 tx, "hits": [...], "stopped": bool}`，
  `hits` 含每条命中规则的 `rule_id / name / actions`（可解释）。
- 入账自动跑：`db.add_transaction` 调 `apply_for_current_user`；`db.add_transactions_batch`
  一次取启用规则、`compile_rules` 后逐条 `apply_rules` 再入库（无启用规则时不改动 transaction）。
- 接口：`GET/POST /api/ledger-rules`、`PUT/DELETE /api/ledger-rules/{rule_id}`、
  `POST /api/ledger-rules/preview`（给一条假想交易，看会命中什么、变成什么）、
  `POST /api/ledger-rules/{rule_id}/test`（历史试跑，对标 Firefly `testTriggers`：扫最近 500 条流水返回命中的前 N 条与执行后的字段；试跑不看 enabled）。
- 单测：`backend/tests/test_ledger_rules.py`（18 条：归一化校验、AND/OR、取反、金额/方向、
  category_*/date_*、7 个动作、priority + stop、compile、CRUD + 单笔/批量入账联动 + 试跑 + 历史试跑）。

## 7. 后续批次

**已做（2026-12-30 第二批）：自动预算**（对照 `app/Jobs/CreateAutoBudgetLimits.php` + `AutoBudgetType`）

| Firefly III | MoneyHelper 映射 |
|---|---|
| `auto_budget_type` = reset / rollover / adjusted | 同名三模式（`budget_autobudgets.mode`） |
| `auto_budget_amount` / 周期 `monthly` | `amount`；我们的 `budgets.month` 是自然月，只做 monthly（daily/weekly/quarterly/half_year/yearly 在月度模型里没有落点，不做假动作） |
| 周期开始日若该周期无 BudgetLimit 则生成 | 打开某月预算（`GET /api/budgets?month=`）时 `generate_autobudgets` 补缺：该月已有预算不动 |
| rollover：上周期结余 > 0 才加进来 | 同：`amount + (prev_budget − prev_spent)`，≤0 回落 `amount` |
| adjusted：上周期限额 + 设定 − 上周期支出 | 同；可用额 < 0 时我们回落到设定金额（Firefly 写 1，这里不跟） |
| Firefly 按币种、按用户跑 job | 我们按当前用户懒生成（打开预算即补） |

新增：`calculations/budget_auto.py`（`compute_next_budget`）+ 表 `budget_autobudgets` + `db.list_autobudgets/save_autobudgets/generate_autobudgets` + `GET/PUT /api/budgets/auto` + 设置页「预算」区自动预算规则编辑；单测 `test_budget_auto.py` 6 条。

**已做（2026-12-30 第三批）：订阅到期自动入账**（对照 `app/Models/Recurrence.php` + `Bill.php`）

| Firefly III | MoneyHelper 映射 |
|---|---|
| `Recurrence` 按周期自动生成交易 | 订阅 `auto_post=1`：到 `due_day` 自动记一笔（`date=扣款日 / item=订阅名 / category=订阅 / amount=-monthly`） |
| `repeat_freq`（weekly/monthly/quarterly/yearly） | 我们的 `monthly` 字段就是「月支出」，所以只做 monthly（due_day 每月；不足 31 天的月份夹到月末） |
| 幂等：同一期不重复生成 | `last_posted=YYYY-MM` 同月只记一次；库里已有同名同日同额流水（手工记过）只标已记、不重复入账 |
| 定时任务跑 | 每日调度 `subs_auto_post`（与订阅到期巡检同一触发时间）+ 手动 `POST /api/subscriptions/post-due` |
| `Bill` 的到期前提醒 | 已有：`_check_subscriptions_due` 7 天内到期写 user_memory（早于 Firefly，保留） |
| 金额区间 amount_min/max、跳过某期 | 未做（我们订阅金额是固定月费，区间无落点） |

新增：`subscriptions.auto_post / last_posted`（老库迁移补列）+ `db.post_due_subscriptions` + 调度任务 + API + 录入页订阅表单勾选；单测 `test_subscription_auto_post.py` 4 条。

**待做（下一批）**

- 对账（reconcile）与 `reconciled` 标记；
- 多币种/汇率（`currency_exchange_rates`）；
- JSON:API 响应规范（`Transformers`）与 Webhook；
- CSV 列映射预设（Firefly 的导入已拆到独立仓 `firefly-iii/data-importer`，要看需另克隆）。