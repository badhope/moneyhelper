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
| 4 | 总账 | 科目余额表 / 多口径报表 | ERPNext 报表体系、Odoo 财务报表 | 报表中心（ReportHub 分层入口）+ 报表生成 | 🟡 | `C2-04` ReportHub、`/api/reports/generate`、`/api/export/report`；缺「同比/环比公式报表设计器」 |
| 5 | 总账 | 总账完整性校验（借贷/断号/异常余额） | 五家有账套健康检查或审计日志 | `GET /api/gl/integrity` + 审计哈希链 | ✅ | `app/calculations/gl.py`、`/api/audit/verify` |
| 6 | 总账 | 双式记账导入导出（Beancount） | 无（多为 CSV/OFX） | 额外支持 Beancount 导出/导入 | ✅（超出） | `/api/gl/beancount/export`、`/api/gl/beancount/import` |
| 7 | 总账 | 会计科目/凭证附件 | 五家均支持附件归档 | 附件上传/OCR 队列/自动标签 | ✅ | `/api/attachments*`、D-05 `auto_tags.py` |
| 8 | 采购 | 供应商主数据 | 五家都有 vendor/supplier | 供应商列表 + 新建（含税号/联系人扩展位） | ✅ | `/api/procurement/vendors` |
| 9 | 采购 | 采购订单（PO）提交 → 审核 | PO 有 draft/submit/approve 状态机 | 已具备（提交/审核分离，禁自审的权限点） | ✅ | `/api/procurement/orders*`、`routes/authz.py` |
| 10 | 采购 | 采购收货单（GRN）/ 库存联动 | ERPNext/Odoo/Dolibarr 有收货与库存 | 无库存模块、无收货单 | ⬜ | 非记账范围（本项目以个人/小团队财务为主），暂不引入库存台账 |
| 11 | 采购 | 应付单（供应商发票）→ 审批 → 付款 | 五家都有 vendor bill + payment | 应付单创建/提交/审批/付款，生成 GL 凭证 | ✅ | `/api/procurement/payables*` |
| 12 | 采购 | 三单匹配（PO/GRN/发票） | ERPNext/Odoo 强项 | 应付单可挂 PO 号，但无数量/单价自动匹配 | 🟡 | `payables.po_id`；缺明细行级匹配（无库存明细行） |
| 13 | 销售 | 销售发票 + 收入确认 + 部分收款 + 作废红冲 | 五家都有 Sales Invoice + Payment | draft→submitted→open→partial→paid→void，确认即过账、收款冲应收、未收款红冲 | ✅ | `C2-03`：`/api/sales-invoices*`、`db/sales_invoice.py` |
| 14 | 销售 | 应收/应付汇总（余额、逾期） | 五家有 AR/AP 汇总或 dashboard | `/api/ar-ap/summary` | ✅ | `db/sales_invoice.py::ar_ap_summary` |
| 15 | 销售 | 账龄表（current/1-30/31-60/61-90/90+） | ERPNext/Odoo/Akaunting 都有 AR/AP Aging | **本轮补齐**：分桶 + 往来单位汇总 + 明细排序 | ✅ | `calculations/aging.py`、`GET /api/ar-ap/aging?as_of=` |
| 16 | 销售 | 客户主数据（客户档案、信用额度） | 五家都有 Customer | 仅发票上的 `customer_name` 文本字段 | 🟡 | 缺独立 customers 表与信用额度（见下「未补齐」） |
| 17 | 销售 | 报价单 / 销售订单 → 发票 | ERPNext/Odoo/Invoice Ninja 有 Quote→SO→Invoice | 无 | ⬜ | 后续可加 Quote 状态机（成本高，未在本轮） |
| 18 | 销售 | 贷项通知单（Credit Note/红字） | 五家都有，可对部分收款开红字 | 仅「未收款可 void 红冲」，部分收款不可红冲 | 🟡 | `sales_invoice_void`；缺独立 credit_note 实体（见下） |
| 19 | 销售 | 定期/循环发票 | Invoice Ninja/Odoo 支持 recurring | 无 | ⬜ | 后续可接现有 automation/longtask 调度 |
| 20 | 费用 | 费用报销（提交/审批/驳回） | 五家有 Expense Claim | `/api/expenses*` 三态 | ✅ | `routes/expenses.py` |
| 21 | 税务 | 增值税/企业所得税/个税/工资税计算与声明参数 | ERPNext/Odoo 有税表模板 | 四税种 + YAML 参数化 + 变量 DAG + 边界用例 | ✅（超出） | `C4-02~04`：`/api/tax/*`、`/api/finance/tax/*` |
| 22 | 税务 | 发票文本/版式解析与入账 | Invoice Ninja/Akaunting 有 OCR 导入 | 模板化文本抽取 + 表格/小票版式解析 + 附件 OCR 队列 | ✅（超出） | `D-06 invoice_templates.py`、`D-07 text_tables.py` |
| 23 | 平台 | 多租户 + RBAC + 审计 | 五家均有（部分需插件） | 租户隔离、权限点、哈希链审计日志 | ✅ | `/api/org/tenants`、`/api/authz/*`、`/api/audit` |
| 24 | 平台 | 多币种 | Odoo/ERPNext 有本位币折算 | 币种表 + 汇率刷新 + 本位币 | 🟡 | `/api/currency*`；缺发票级多币种与汇兑损益 |
| 25 | 平台 | 报表导出 CSV/报告 | 五家均支持 | `/api/export/csv`、`/api/export/report`、Beancount | ✅ | `routes/export.py` |
| 26 | 平台 | 库存/生产/HR 全模块 | ERPNext/Odoo/Dolibarr 全模块 | 不做 | ⬜（范围外） | 明确定位为轻量财务 + 税务 + 投资，不做库存/生产/HR |

统计：✅ 17 项（含 3 项超出参考）、🟡 5 项、⬜ 4 项（其中 2 项明确范围外）。

## 二、本轮补齐（D-08 代码改动）

1. **AR/AP 账龄表**（对标 ERPNext Accounts Receivable/Payable Ageing、Odoo Partner Aging、Akaunting Receivables/Payables Ageing）：
   - `backend/app/calculations/aging.py`：纯函数 `aging_buckets(items, as_of)`，桶 `current / 1_30 / 31_60 / 61_90 / 90_plus`，按逾期天数（当日到期=current，1–30、31–60、61–90、>90），支持 `outstanding`（元）与 `outstanding_cents`（分），忽略已结清（≤0），按往来单位汇总（按合计降序），明细按逾期天数降序。
   - `backend/app/db/sales_invoice.py::ar_ap_aging`：应收取 `sales_invoices` 状态 open/partial 的 `amount_cents - paid_cents`（按 `customer_name` 归集）；应付取 `payables` 状态 approved 的 `amount_cents`（按供应商名称归集）。
   - `GET /api/ar-ap/aging?as_of=YYYY-MM-DD`（`sales:read` 权限点，非法日期 400），返回 `{as_of, ar:{buckets,total,by_counterparty,items}, ap:{...}}`。
   - 测试 `backend/tests/test_ar_ap_aging.py` 2 条：桶边界（当日/1/30/31/60/61/90/91 天/无到期日/零余额/元与分输入/排序）+ 真实销售发票流程（未收逾期进 90+、已收款排除、无应付、非法 as_of 400、未登录 401）。

## 三、明确未补齐（写入后续 backlog，不伪报）

- **客户主数据表**（客户档案 + 信用额度 + 默认科目/账期）：当前只存发票 `customer_name`；改动需迁移 `sales_invoices` 加 `customer_id` 并兼容旧接口，留待下一轮。
- **贷项通知单（Credit Note）**：部分收款发票红冲需新增实体与 GL 凭证模板，留待下一轮。
- **报价单 / 销售订单 → 发票**、**循环发票**：需新状态机与调度接入，留待下一轮。
- **三单匹配 / 库存 / 生产 / HR / 多币种发票**：明确范围外或成本过高，暂不引入。
