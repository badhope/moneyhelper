# ERP 能力差异清单（D-08：ERPNext / Odoo / Akaunting / Invoice Ninja / Dolibarr 对标）

对齐日期：2026-12-31。对照对象为五个主流开源/商业 ERP 的**企业总账 / 采购 / 发票流**三大域；
只列可核验的接口与存储能力（以 `docs/openapi-routes.snapshot.json` 与 `backend/app/db` 为准），
不把「计划做」写成「已具备」。状态口径：✅ 已具备（有接口 + 有测试）；🟡 部分具备；⬜ 未做（列入后续，不在本清单里伪报）。

## 一、能力矩阵

| # | 能力域 | 能力项 | 五个参考的普遍做法 | MoneyHelper 现状 | 状态 | 证据 / 缺口说明 |
|---|---|---|---|---|---|---|
| 1 | 总账 | 会计科目表（资产/负债/收入/费用/权益，启用停用） | ERPNext Account、Odoo account.account、Akaunting accounts | 有科目 CRUD、类型与启用校验 | ✅ | `GET/POST /api/gl/accounts`、`calculations/gl.py` |
| 2 | 总账 | 会计期间 + 月结关闭 | 五家都有期间锁定，Odoo 有 lock date | 有期间创建与关闭 | ✅ | `/api/gl/periods`、`/api/gl/periods/{id}/close` |
| 3 | 总账 | 凭证录入 / 过账 / 冲销 / 查询过滤 | 均有 journal entry + reverse | status/q 过滤、借贷平衡校验、反向冲销、试算平衡 | ✅ | `C2-02`：`/api/gl/entries?status=&q=`、`/api/gl/entries/{id}/reverse`、`/api/gl/trial-balance` |
| 4 | 总账 | 科目余额表 / 多口径报表 | ERPNext 报表体系、Odoo 财务报表 | 报表中心 + 报表生成 + **公式报表设计器**（安全公式求值、模板 CRUD、按总账期间取数、同比/环比 mom/qoq/yoy） | ✅ | `C2-04` ReportHub；`/api/reports/formulas*`、`calculations/formula_report.py`、`db/formula_report.py`；`test_formula_reports.py` |
| 5 | 总账 | 总账完整性校验（借贷/断号/异常余额） | 五家有账套健康检查或审计日志 | `GET /api/gl/integrity` + 审计哈希链 | ✅ | `app/calculations/gl.py`、`/api/audit/verify` |
| 6 | 总账 | 双式记账导入导出（Beancount） | 无（多为 CSV/OFX） | 额外支持 Beancount 导出/导入 | ✅（超出） | `/api/gl/beancount/export`、`/api/gl/beancount/import` |
| 7 | 总账 | 会计科目/凭证附件 | 五家均支持附件归档 | 附件上传/OCR 队列/自动标签 | ✅ | `/api/attachments*`、D-05 `auto_tags.py` |
| 8 | 采购 | 供应商主数据 | 五家都有 vendor/supplier | 供应商列表 + 新建（含税号/联系人扩展位） | ✅ | `/api/procurement/vendors` |
| 9 | 采购 | 采购订单（PO）提交 → 审核 | PO 有 draft/submit/approve 状态机 | 已具备（提交/审核分离，禁自审的权限点） | ✅ | `/api/procurement/orders*`、`routes/authz.py` |
| 10 | 采购 | 采购收货单（GRN）/ 库存联动 | ERPNext/Odoo/Dolibarr 有收货与库存 | **有收货单 GRN + 收货行 + 超收校验**（可部分收货、按行累计不超过采购数量、生成 `GR-YYYYMM-NNNN` 单号与收货金额），不引入库存台账 | 🟡 | `goods_receipts`/`goods_receipt_lines`、`/api/procurement/orders/{po_id}/receipts`、`/api/procurement/receipts/{grn_id}`、`db/procurement_match.py`；库存台账明确范围外 |
| 11 | 采购 | 应付单（供应商发票）→ 审批 → 付款 | 五家都有 vendor bill + payment | 应付单创建/提交/审批/付款，生成 GL 凭证 | ✅ | `/api/procurement/payables*` |
| 12 | 采购 | 三单匹配（PO/GRN/发票） | ERPNext/Odoo 强项 | **明细行级三单匹配**：采购单明细行、收货单累计数量、应付单明细行逐行核对数量/加权单价，支持数量/单价容差，输出差异码（NO_PO/NO_RECEIPT/NO_PAYABLE_LINES/QTY_MISMATCH/PRICE_MISMATCH/OVER_BILLED/AMOUNT_MISMATCH）与合计对比 | ✅ | `purchase_order_lines`/`payable_lines`、`/api/procurement/orders*` 明细、`/api/procurement/receipts*`、`GET /api/procurement/payables/{id}/match`、`db/procurement_match.py`；`test_erp_three_way_match.py` |
| 13 | 销售 | 销售发票 + 收入确认 + 部分收款 + 作废红冲 | 五家都有 Sales Invoice + Payment | draft→submitted→open→partial→paid→void，确认即过账、收款冲应收、未收款红冲 | ✅ | `C2-03`：`/api/sales-invoices*`、`db/sales_invoice.py` |
| 14 | 销售 | 应收/应付汇总（余额、逾期） | 五家有 AR/AP 汇总或 dashboard | `/api/ar-ap/summary` | ✅ | `db/sales_invoice.py::ar_ap_summary` |
| 15 | 销售 | 账龄表（current/1-30/31-60/61-90/90+） | ERPNext/Odoo/Akaunting 都有 AR/AP Aging | **本轮补齐**：分桶 + 往来单位汇总 + 明细排序 | ✅ | `calculations/aging.py`、`GET /api/ar-ap/aging?as_of=` |
| 16 | 销售 | 客户主数据（客户档案、信用额度） | 五家都有 Customer | `customers` 表 + CRUD + 信用额度/已占用/可用额度 + 发票挂 `customer_id`（自动带出客户名与账期到期日；超额度拒绝；停用客户不可开新发票） | ✅ | `/api/sales/customers*`、`db/customer.py`；`test_erp_sales_extensions.py` |
| 17 | 销售 | 报价单 / 销售订单 → 发票 | ERPNext/Odoo/Invoice Ninja 有 Quote→SO→Invoice | `quotes`（draft→sent→accepted/rejected/expired→converted）+ `sales_orders`（draft→confirmed→fulfilled/cancelled）+ 订单开票生成销售发票并关联 `sales_order_id` | ✅ | `/api/sales/quotes*`、`/api/sales/orders*`、`db/sales_pipeline.py`；`test_erp_sales_extensions.py` |
| 18 | 销售 | 贷项通知单（Credit Note/红字） | 五家都有，可对部分收款开红字 | 独立 `credit_notes` 实体：对 open/partial 发票按未收余额开红字（税额可按比例折算），过账「借收入/借应交税费、贷应收」，冲减发票金额并累计 `credited_cents`；全额红冲转 `credited` | ✅ | `/api/sales-invoices/{id}/credit-notes`、`/api/credit-notes*`、`db/credit_note.py`；`test_erp_sales_extensions.py` |
| 19 | 销售 | 定期/循环发票 | Invoice Ninja/Odoo 支持 recurring | `recurring_invoices` 模板（周/月/季/年 + 间隔 + 结束日 + 账期 + auto_confirm），手动出票/批量补跑/暂停恢复结束；每日 03:00 后台任务自动生成 | ✅ | `/api/recurring-invoices*`、`db/recurring_invoice.py`、`scheduler_background.py::_run_recurring_invoices`；`test_erp_sales_extensions.py` |
| 20 | 费用 | 费用报销（提交/审批/驳回） | 五家有 Expense Claim | `/api/expenses*` 三态 | ✅ | `routes/expenses.py` |
| 21 | 税务 | 增值税/企业所得税/个税/工资税计算与声明参数 | ERPNext/Odoo 有税表模板 | 四税种 + YAML 参数化 + 变量 DAG + 边界用例 | ✅（超出） | `C4-02~04`：`/api/tax/*`、`/api/finance/tax/*` |
| 22 | 税务 | 发票文本/版式解析与入账 | Invoice Ninja/Akaunting 有 OCR 导入 | 模板化文本抽取 + 表格/小票版式解析 + 附件 OCR 队列 | ✅（超出） | `D-06 invoice_templates.py`、`D-07 text_tables.py` |
| 23 | 平台 | 多租户 + RBAC + 审计 | 五家均有（部分需插件） | 租户隔离、权限点、哈希链审计日志 | ✅ | `/api/org/tenants`、`/api/authz/*`、`/api/audit` |
| 24 | 平台 | 多币种 | Odoo/ERPNext 有本位币折算 | 币种表 + 汇率刷新 + 本位币 + **销售发票级多币种**（入账汇率/原币金额/本位币金额）+ 收款结算汇兑损益（支持指定损益科目与结算汇率）+ 外币应收敞口期末重估预览 | ✅ | `/api/currency*`、`GET /api/currency/fx-exposure`、`db/sales_invoice.py`（currency/fx_rate/orig_amount_cents/fx_gain_*）、`db/fx_exposure.py`；`test_fx_invoices.py` |
| 25 | 平台 | 报表导出 CSV/报告 | 五家均支持 | `/api/export/csv`、`/api/export/report`、Beancount | ✅ | `routes/export.py` |
| 26 | 平台 | 库存/生产/HR 全模块 | ERPNext/Odoo/Dolibarr 全模块 | 不做 | ⬜（范围外） | 明确定位为轻量财务 + 税务 + 投资，不做库存/生产/HR |

统计（2026-12-31 三轮补齐后）：✅ 24 项（含 3 项超出参考）、🟡 1 项（#10 收货单 GRN 已具备、库存台账范围外）、⬜ 1 项（#26 库存/生产/HR，明确范围外）。

## 二、本轮补齐（D-08 代码改动）

1. **AR/AP 账龄表**（对标 ERPNext Accounts Receivable/Payable Ageing、Odoo Partner Aging、Akaunting Receivables/Payables Ageing）：
   - `backend/app/calculations/aging.py`：纯函数 `aging_buckets(items, as_of)`，桶 `current / 1_30 / 31_60 / 61_90 / 90_plus`，按逾期天数（当日到期=current，1–30、31–60、61–90、>90），支持 `outstanding`（元）与 `outstanding_cents`（分），忽略已结清（≤0），按往来单位汇总（按合计降序），明细按逾期天数降序。
   - `backend/app/db/sales_invoice.py::ar_ap_aging`：应收取 `sales_invoices` 状态 open/partial 的 `amount_cents - paid_cents`（按 `customer_name` 归集）；应付取 `payables` 状态 approved 的 `amount_cents`（按供应商名称归集）。
   - `GET /api/ar-ap/aging?as_of=YYYY-MM-DD`（`sales:read` 权限点，非法日期 400），返回 `{as_of, ar:{buckets,total,by_counterparty,items}, ap:{...}}`。
   - 测试 `backend/tests/test_ar_ap_aging.py` 2 条：桶边界（当日/1/30/31/60/61/90/91 天/无到期日/零余额/元与分输入/排序）+ 真实销售发票流程（未收逾期进 90+、已收款排除、无应付、非法 as_of 400、未登录 401）。

## 三、二轮补齐（2026-12-31：ERP 销售链闭环）

1. **客户主数据（#16）**：`schema_enterprise_sales.py` 建 `customers` 表（编码唯一、税号/联系人/电话/邮箱/地址、`credit_limit_cents`、`payment_terms_days`、状态），`db/customer.py` 提供 CRUD/停用/占用统计/额度校验；`sales_invoices` 增 `customer_id/credited_cents/sales_order_id`（旧库由 `migrate_columns.py` 补列）。销售发票传 `customer_id` 时校验客户启用、自动带出客户名与账期到期日，并按「已占用未收余额 + 新发票金额 ≤ 信用额度」拒绝超额（0 表示不限额）。
2. **贷项通知单（#18）**：`credit_notes` 表 + `db/credit_note.py`；只对 `open/partial` 且仍有未收余额的发票开具，金额 ≤ 未收余额，税额缺省按原发票税率折算；过账「借 营业收入 / 借 应交税费 / 贷 应收账款」；同事务冲减原发票金额、累计 `credited_cents`，状态收敛为 `open/partial/paid/credited`。列表/详情/按发票过滤，全额红冲后退出发票作废并退出应收账龄。
3. **报价单 → 销售订单 → 发票（#17）**：`quotes` / `sales_orders` 表 + `db/sales_pipeline.py`。报价单 `draft→sent→accepted/rejected/expired→converted`，转单生成草稿销售订单并回写 `order_id`；订单 `draft→confirmed→fulfilled`（或 `cancelled`），开票复用 `sales_invoice_create`（含信用额度与客户关联），失败回退 `confirmed`，成功回写 `invoice_id` 与发票 `sales_order_id`。
4. **循环发票（#19）**：`recurring_invoices` 表 + `db/recurring_invoice.py`；周/月/季/年 + 1–12 间隔、结束日、账期、`auto_confirm`；`next_run_date` 月末收敛（1/31 → 2/28），抢占 `last_run_date` 防重跑；`run-due` 批量补跑到指定日、单条失败只进 `errors`；`scheduler_background.py::_run_recurring_invoices` 每日 03:00 扫描到期租户自动生成。
5. **路由与契约**：新增 29 条端点（`/api/sales/customers*`、`/api/sales/quotes*`、`/api/sales/orders*`、`/api/credit-notes*`、`/api/sales-invoices/{id}/credit-notes`、`/api/recurring-invoices*`），路由快照 516 → 545；新测试 `tests/test_erp_sales_extensions.py` 5 条覆盖信用额度/红字 GL/报价转单开票/循环收敛/后台调度。

## 四、三轮补齐（F 批，2026-12-31：公式报表 / 三单匹配 / 发票多币种）

1. **同比/环比公式报表设计器（#4）**：`calculations/formula_report.py` 安全公式引擎（只允许数字/标识符/`+ - * / ( )`，无 `eval`，Decimal 递归下降求值；非法字符、括号不配对、未知变量、除零均报可读错误）；`formula_reports` 表 + `db/formula_report.py` 模板 CRUD、按总账期间取三表变量、前一行结果按 key 供后续行引用、`compare=mom/qoq/yoy` 给出 previous/delta/pct（上期为 0 时 pct 为 null）；路由 `/api/reports/formulas*`（列表/新建/预览/变量/详情/修改/删除/评估）。
2. **采购三单匹配（#12）**：`schema_procurement_match.py` 建 `purchase_order_lines` / `goods_receipts` / `goods_receipt_lines` / `payable_lines`；`procurement_po.py` 采购单可带明细行（金额缺省取明细合计，不一致拒绝），`procurement_payable_*.py` 应付单可带明细行（校验行属于关联采购单、单价缺省取采购单价）；`db/procurement_match.py::grn_create` 收货单（仅已审核 PO、累计收货不超过订购数量、`GR-YYYYMM-NNNN`）；`match_payable` 逐行核对数量（容差 `qty_tolerance_pct`）、加权单价（容差 `price_tolerance_pct`，默认 2%）、超量开票与应付总额一致性。路由：`GET /api/procurement/orders/{po_id}`、`POST/GET /api/procurement/orders/{po_id}/receipts`、`GET /api/procurement/receipts/{grn_id}`、`GET /api/procurement/payables/{payable_id}/match`。
3. **发票级多币种与汇兑损益（#24）**：`sales_invoices` 增 `currency/fx_rate/orig_amount_cents/orig_tax_cents`，`sales_invoice_payments` 增 `orig_amount_cents/fx_rate/fx_gain_cents/fx_gain_loss_account_id`（旧库 `migrate_columns.py` 补列）；创建发票可传 `currency` 与 `fx_rate`（缺省按发票日取汇率，缺汇率拒绝，基准币发票保持原语义）；收款按发票币种金额入账，按入账汇率冲应收、按结算汇率折算银行入账，差额计入用户指定的收入/费用科目（借损失/贷收益），GL 自动平衡；`db/fx_exposure.py` + `GET /api/currency/fx-exposure?as_of=` 输出未收外币原币、账面本位币、期末汇率、重估收益/损失及按币种汇总；贷项通知单同步按比例缩减原币未收金额。

## 五、仍未补齐（明确范围外）

- **库存台账（#10 的库存联动部分）**：收货单 GRN 与超收校验已具备，但明确不引入库存余额/成本核算台账（定位轻量财务 + 税务 + 投资）。
- **生产 / HR（#26）**：明确范围外。
