# Frappe Books 对标笔记（轨 C2）

> 2026-12-30 · 参考仓：`reference/books`（frappe/books，commit `8a4ae66`，2026-10-02，`--depth 1`）
> 许可证 **AGPL-3.0** · 技术栈 Electron + Vue 3 + TypeScript + SQLite（`fyo` ORM）· 版本 0.37.0
> 只学信息架构、发票流与报表入口做法，**不搬代码、不引入 Electron/Vue 技术栈**。

## 1. 它是什么

面向小商家的离线桌面记账：复式总账（AccountingLedgerEntry）+ 销售/采购发票（SalesInvoice / PurchaseInvoice）+
付款（Payment / PaymentFor）+ 日记账（JournalEntry）+ 科目表 + 报表（资产负债表 / 利润表 / 试算平衡 / 总账 / 明细账）+
区域税（regionalModels）+ 打印模板。单机 SQLite，同步靠 ERPNext / 云盘。

## 2. 读过的关键文件

| 文件 | 要点 |
|---|---|
| `models/baseModels/Invoice/Invoice.ts` | 发票公共逻辑：`submitted` 后才产生总账分录与应收应付；`outstandingAmount`（未收/未付）随付款递减；`party.updateOutstandingAmount()` 维护往来方余额；红冲（return）冲减 outstanding |
| `models/baseModels/SalesInvoice/SalesInvoice.ts` / `PurchaseInvoice/PurchaseInvoice.ts` | 销售/采购分别继承 Invoice；提交 = `submitted: true` + 过账 + 关联付款；状态（草稿/已提交/已付款/部分付款）由 outstanding 推出 |
| `models/baseModels/Party` / `Payment` / `PaymentFor` | 客户/供应商统一 Party（role 区分）+ 收款/付款单按发票分摊（PaymentFor） |
| `models/Transactional/LedgerPosting.ts` / `AccountingLedgerEntry` | 提交后写总账分录；每笔 posting 有 account / debit / credit / party / reference |
| `models/baseModels/JournalEntry` | 手工凭证（借贷多行） |
| `reports/` | 报表族：`TrialBalance`、`BalanceSheet`、`ProfitAndLoss`、`GeneralLedger`、`LedgerReport`、`AccountReport`；统一 `Report.ts` 基类（列定义 + 行生成 + 导出） |
| `src/pages/ListView` / `src/pages/CommonForm` / `src/pages/Report.vue` / `PrintView` | UI 信息架构：桌面 = ListView（列表：筛选/排序/分页/列宽）+ 侧滑 CommonForm（分区 = CommonFormSection，行内编辑 RowEditForm，关联单 LinkedEntries）；报表独立页 + 打印视图 |
| `src/pages/Dashboard` | 首页：图表卡片 + 快捷入口（新建销售发票/采购发票/收款/付款/日记账） |
| `models/baseModels/Defaults` / `AccountingSettings` | 默认科目与默认账户设置（销售/采购/税/应收/应付默认科目） |

## 3. 对照 MoneyHelper 企业域现状（进入 C2 前）

| Frappe Books 能力 | MoneyHelper 现状 | C2 落地项 |
|---|---|---|
| 发票流：销售发票（应收）+ 采购发票（应付）+ 付款分摊 | 采购侧已有：`vendors` / `purchase_orders` / `payables`（draft→submitted→approved→paid + 付款 + GL 凭证）；**销售侧（应收/销售发票）没有**；付款单 `payments` 已支持报销/应付 | **C2-03**：补齐销售发票（应收）流：`sales_invoices` 表 + 客户名称/税/金额/状态（draft/submitted/partial/paid/void）+ 提交生成 GL（借应收 / 贷收入 / 贷应交税费）+ 收款登记（部分/全额）+ outstanding 计算 + 逾期标记；与 `payables` 合成「应收应付」汇总视角 |
| 凭证列表 / 编辑器 UX | 企业总账只有 API + 简单路由，没有专门的企业域前端页面（`gl_*` 无 UI 页） | **C2-02**：前端企业账务页新增「凭证列表」视图（筛选：期间/状态/状态筛选；列：凭证号/日期/摘要/借/贷/状态；行内过账/反冲/删除草稿）+ 「凭证编辑器」（多行借贷分录行内编辑，实时借贷平衡校验与差额提示，与后端 `assert_balanced` 同口径）；对照文档记录 Books 的 ListView + CommonForm 布局取舍 |
| 报表入口层级与信息架构 | 企业域报表路由（试算平衡 / 三大报表 / 归因）分散在设置/账务 pill 里 | **C2-04**：账务页报表入口按 Books 的信息架构收敛（报表分组：总账 → 试算平衡/明细账/总账；财务报表 → 资产负债表/利润表；分析 → 归因），并补齐 `docs/reference/frappe-books.md` 里的导航对照表 |

## 4. 明确不学 / 不做

- 不引入 Electron / Vue / fyo ORM / 打印模板系统 / POS / 区域税表（印度 GST 等）。
- 不做 ERPNext / 云同步。
- 不照搬发票提交即全自动出报表的「薄校验」：我们的发票提交仍走 `assert_balanced`（整数分）+ 期间锁 + 权限点。

## 5. 导航对照表（Books → MoneyHelper）

| Frappe Books | MoneyHelper | 说明 |
|---|---|---|
| Desk 首页快捷入口 | 对话首页 / 工作区 | 对话触发记账，不照搬卡片仪表盘 |
| ListView（单号/日期/状态/金额列 + 筛选排序） | GlPage 记账记录列表（期间 + 状态筛选 + 关键词搜索） | C2-02 |
| CommonForm 分区行内编辑 + 借贷实时校验 | GlPage 折叠式凭证编辑器 + 借方合计/贷方合计/差额徽标 | C2-02 |
| Sales Invoice / Purchase Invoice 提交即过账 + outstanding | 采购应付既有（payables）；销售应收 C2-03 新增（sales_invoices + 收款核销 + 逾期） | 提交与过账拆开：草稿→提交→确认收入（过账），多一道期间与科目校验 |
| Reports 族：Trial Balance / Balance Sheet / P&L / General Ledger | GlPage「报表」页签三类分组 → 核对表 / 财务报表页签 / 复盘 / 财税 | C2-04 |

## 6. 证据

- 克隆：`reference/books`（commit `8a4ae66`，AGPL-3.0，v0.37.0）
- **C2-02**：`GET /api/gl/entries` 加 `status`/`q`（`db/gl_entries_view.py`、`routes/gl.py`）；`GlPage.tsx` 状态筛选/搜索防抖/编辑器实时借贷合计；测试 `test_gl_beancount.py::test_gl_entries_filter_status_and_search` / `test_gl_entries_filter_entry_no_match`；tsc 0 错误、vitest 262 passed
- **C2-03**：`schema_enterprise_proc.py`（`sales_invoices` / `sales_invoice_payments`）、`app/db/sales_invoice.py`、`routes/sales_invoice.py`、`authz.py`（4 权限点）；测试 `tests/test_sales_invoice.py` 3 条；路由快照 489 条
- **C2-04**：`frontend/src/components/ReportHub.tsx`、`lib/workspace-nav.ts`、`workspaces.tsx`、`GlPage.tsx`；测试 `ReportHub.test.tsx` 2 条
- 文档：`CHANGELOG.md`、`docs/reference/PROGRESS.md`、计划书 C2 表全部 ✅
- 未引入 Electron / Vue / fyo ORM / 打印模板 / 区域税表（印度 GST 等），未复制 GPL 代码。