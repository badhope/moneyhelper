# MoneyHelper 4.28.0 开发轮次明细 (2026-12-05 ~ 2026-12-31)

> 本文件是 4.28.0 周期的逐轮开发记录，主 [CHANGELOG](https://github.com/badhope/moneyhelper/blob/main/CHANGELOG.md) 保留摘要。

## 2026-12-31（九轮收尾：XLSX 导入 / 收益率口径 / 月结共享持久化 / 无障碍与拆包）

### 新增

- **XLSX 账单导入**：新增 `backend/app/import_parsers/xlsx.py`（`openpyxl` 3.1.5，`read_only+data_only`；上限 10MB 文件 / 2000 zip 条目 / 100MB 解压 / 50000 行 / 200 列，拒绝损坏 zip，可指定 sheet），新增 `POST /api/import/xlsx`（base64；错误 400；转 CSV 复用 `import_csv_parse`，返回增加 `source_format`/`sheet`）；前端记账「导入账单」支持 `.xlsx` 选择、base64 预览与「Excel · sheet」标识；依赖加入 `openpyxl>=3.1,<4`。
- **月结共享持久化**：新增 `month_end_progress` 表（`schema_month_end.py` + `db/month_end.py`，按租户/月份/清单项唯一主键，接入 `schema_enterprise.py` 与 `db/__init__.py`）；`GET /api/finance/month-end/{month}` 读服务端进度并兼容 `completed` 参数，新增 `PUT /api/finance/month-end/{month}/items/{item_id}`（校验 `done` 布尔，落库后返回清单；由全局审计中间件写 `audit_logs`）；备份导出/恢复包含该表；前端去掉 localStorage 进度，改为 mutation 调接口，多人可见、刷新保留，`aria-pressed` + 错误 toast。
- **无障碍与键盘可达性**：新增 `lib/chat-a11y.ts`，流式回答正文 `aria-live="polite"` / `aria-atomic="false"` / `aria-busy`，空文本占位 `role="status"` 并加 helper 单测；命令面板关闭时不渲染节点（根除透明节点在 Tab 序列）、打开时 `role="dialog" aria-modal="true"`、记录并归还触发元素焦点，新增 `CommandPalette.test.tsx` 覆盖关闭/打开/Esc/焦点归还。

### 修复

- **收益率计算口径**：`GET /api/calculations/returns` 不再把普通记账流水当投资现金流；简单收益率改为 `(持仓市值-持仓成本)/持仓成本`，XIRR 按每只持仓 `buy_date`（缺失/未来回落窗口起点）投入成本、今天按市值退出；返回 `position_count` / `basis:"positions_cost"` / `note`；`ReturnsCard` 展示持仓数与口径说明。
- **并发首次提问 checkpoint 初始化竞态（全量测试实测暴露）**：`agent_checkpoint.py` 的 `_acquire_saver` / `_acquire_exec_graph` 在并发首问时会同时建两个 aiosqlite 连接并各自执行 `PRAGMA journal_mode=WAL` / `setup()`，报 `database is locked`，落败连接还被覆盖泄漏（进程退出挂住）。改为事件循环级互斥锁（saver / graph 各一把，双重检查）+ `timeout=30` + `busy_timeout=30000` + 初始化失败关闭连接；并发 8 路初始化回归测试验证只建一个 saver/图。
- **企业域工具时区口径**：`tool_get_payables_summary` 逾期判断由服务器本地 `time.strftime` 改为 `app.tz.today_cn().isoformat()` 北京时间；其余 4 个企业只读工具复核无新问题。

### 重构（大文件拆包）

- **`EntryView.tsx` 1174 → 446 行**：拆出 `components/entry/{Section,PositionForm,EditTransactionForm,NlForm,ImportPanel,DebtForm,SubscriptionForm}.tsx`，去除重复 preset 展示，清理未用导入。
- **`AutopilotPage.tsx` 957 → 329 行**：拆出 `components/autopilot/{types.ts,ActionCard.tsx}`（529 行），类型/常量/helper 导出，清理未用图标与导入。

### 文档与契约

- OpenAPI 路由快照 `docs/openapi-routes.snapshot.json` 由 559 更新为 561（新增 `POST /api/import/xlsx`、`PUT /api/finance/month-end/{month}/items/{item_id}`），无删除，契约测试通过。
- 更新 `docs/DEPENDENCY-REPLACEMENT.md` §7（五项真实缺口处置）、`docs/SELF-CHECK.md`、`docs/agent-tools-audit.md`、`docs/REVIEW-FINDINGS.md`、`docs/FUNCTION-AUDIT-4.16.46.md`、`docs/VERIFY-local-model.md`、`docs/ENTERPRISE-ROADMAP.md`，明确历史项与不宣称边界。

### 测试与验收

- 后端定向 42 passed；全量 pytest **2328 passed（1 warning，516.41s）**（新增 5 条九轮回归 + 1 条并发初始化回归；首轮全量实际暴露并修复 checkpoint 并发竞态）；`ruff 0.17.3` 全仓 `All checks passed!`；`pip-audit -r backend/requirements.txt` 0 漏洞。
- 前端 `tsc --noEmit` 0 错；`vitest run` **49 文件 289 passed**；`npm run build` 成功；真实浏览器 E2E `pages-all.spec.ts` + `round9-finish.spec.ts` **2 passed**（XLSX 预览真实文件、命令面板焦点/Tab 根除、月结勾选刷新保留与还原）；截图 `/tmp/moneyhelper-r9-shots/01..03` 已人工查看布局正常。

## 2026-12-31（八轮：全仓缺陷扫描、依赖安全升级与手写实现替换）

### 修复（安全 / 稳定性）

- **OFD 发票 XML 安全解析**：`import_parsers/invoice.py::parse_ofd` 不再用标准库 `ElementTree.fromstring` 直接解析 zip 内不可信 XML，改用 `defusedxml.ElementTree` 禁止 DTD / 外部实体（修复 XXE）；同时增加 zip 炸弹防护：单条 XML 实际解压上限 4MB、总量 32MB、最多 500 个 XML 条目，读取时以 `MAX+1` 截断而不是信任 zip 目录声明的大小；被拒绝时返回明确 warning（`tests/test_deep_finance.py` +2：XXE 外部实体拒绝、压缩炸弹拒绝）。
- **评测候选哈希告警**：`db/eval_pool.py::_hash` 为去重 SHA1 显式标记 `usedforsecurity=False`，保留既有 `qhash` 值兼容旧数据，消除 bandit HIGH（B324）。
- **联网搜索兜底替换手写 urllib**：`tools_system.py::_bing_search/_so_search` 从手写 `urllib.request.Request + urlopen` 改为项目已有依赖 `httpx.get`（固定 HTTPS 域名、8s 超时、跟随重定向、`raise_for_status()`），消除 B310 告警并统一 HTTP 客户端；`tests/test_tools.py` +1 覆盖解析与 HTTPS 入口。
- **MCP Server 兼容 fastmcp 3**：`mcp_server.py` 新增 `registered_tools()` / `wrapper_fn()` 适配 fastmcp 3.x 的 `LocalProvider._components` 注册表（同时兼容 2.x 的 `_tool_manager`），`mcp_shared_schemas.py` 与相关 MCP 测试改用统一自省入口；清理 `mcp_server.py` 重复注释与 `mcp_resources.py` 旧版 fastmcp 2.x 说明。

### 依赖安全升级（审计清零）

- **后端 `pyproject.toml` / `backend/requirements.txt`**：`fastapi>=0.143,<0.144`、`uvicorn[standard]>=0.54,<0.55`、`cryptography>=50,<51`、`pypdf>=7.2,<8`、`defusedxml>=0.7,<1`、`fastmcp>=3.2.4,<4`、`authlib>=1.9.1,<2`、`python-multipart>=0.0.26,<1`。`pip-audit -r backend/requirements.txt` 解析 144 个依赖 **0 漏洞**（修复前 cryptography 44.0.3 / pypdf 5.9.0 / fastmcp 2.12.4 / starlette 0.46.2 / authlib 1.6.12 共 5 个有漏洞包）；升级依赖目录 `pip-audit --path /tmp/mhupg` 70 个依赖同样 0 漏洞。
- **前端 `frontend/package.json` + lockfile**：`vite ^7.3.8`（修 critical 远程代码执行）、`jsdom ^31.3.0`（修 high parse5 DoS，同时移除旧 ws 依赖）、`overrides.semver ^6.3.2`（修 moderate ReDoS）；`npm audit` **0 vulnerabilities**。`api-download.test.ts` 的 Response body 改为 `TextEncoder` 字节（jsdom 31 的 Blob 无 stream()，仅测试环境兼容调整）。

### 扫描与检查结论

- Bandit 全量扫 `backend/app`：HIGH **1 → 0**；MEDIUM **47 → 44**（剩余 40 条 B608 已逐条审查：表名/列名均来自模块常量、白名单或硬编码元组，值全部参数化占位符；4 条 B104 为字符串列表误报与远程中继显式监听 0.0.0.0 的预期部署）；B314 / B324 / B310 已清零；LOW 143 为 assert / try-except-pass 等测试与防御式写法。
- Vulture 80% 仅剩 `db/gl_query.py` 的 SQL 字符串变量误报；`git grep TODO/FIXME/HACK` 无真实遗留标记；ruff 0.17.3 全仓 `All checks passed!`。

### 测试与验收

- 后端全量 pytest（升级依赖环境 fastmcp 3.4.18 / pypdf 7.4.2 / authlib 1.10.0 / defusedxml 0.7.1）**2322 passed（2 warnings，467.67s）**；新增 3 条回归测试（OFD XXE、OFD zip 炸弹、搜索兜底 httpx 解析）。
- 前端 `tsc --noEmit` 0 错；`vitest run` **47 文件 285 passed**（jsdom 31.3.0）；`npm run build` 成功；真实浏览器 `e2e/pages-all.spec.ts` **1 passed**（vite 7.3.8）。

## 2026-12-31（七轮：归因路由与连接中心拆包，全页 E2E 纳入销售发票）

### 变更（模块化）

- `backend/app/routes/attribution.py`（423 行）拆为包 `backend/app/routes/attribution/`：`rules.py`（候选推荐、自定义规则 CRUD、规则试算）、`confirm.py`（确认、批量确认、回滚、统计）、`__init__.py`（登录依赖与路由聚合）；`routes/__init__.py` 导入路径不变，接口 URL 与 OpenAPI 契约保持不变。
- `frontend/src/components/ConnectPage.tsx`（1094 行）拆为入口 426 行 + 8 个 `components/connect/` 子模块：`useConnectPage.ts`（查询/mutation/弹窗与配对流程编排，269 行）、`ConnectShared.tsx`（图标映射与状态/控制级别样式）、`ConnectorCard.tsx`、`AccountGatewayCard.tsx`、`IntentRow.tsx`、`MoverBars.tsx`、`SourcesTab.tsx`、`OrdersTab.tsx`；页面 DOM、文案与交互保持不变。

### 测试与验收

- `frontend/e2e/pages-all.spec.ts` 单据工作区内层新增「销售发票」页签可达断言（`visited` 17 → 18），真实浏览器 **1 passed**。
- 连接中心拆包后用临时 E2E 逐一点击 7 个页签（行情直连/接入目录/账单收件箱/交易指令/投研深化/交易风控/发票与对账）无 JS 异常、**1 passed**（临时 spec 已删除）；`SHOTS=1 SHOTS_ONLY=connect` 截图 `out/shots/connect.png` 人工查看正常。
- 归因路由拆分后定向 `test_finance_timeline.py` + `test_autopilot.py` + `test_api_contract.py` **34 passed**（含 OpenAPI 路由快照 559 条不变）。
- 前端 `tsc --noEmit` 0 错、`vitest run` **47 文件 285 passed**、`npm run build` 成功；CI 同版本 ruff 0.17.3 `backend/app` + `backend/tests` + `moneyhelper` 全绿；后端全量 pytest **2319 passed（1 warning，855.21s）**。

## 2026-12-31（六轮：F 批前端操作界面接入与真实浏览器 E2E）

### 新增（前端操作界面补齐）

- **公式报表设计器 `FormulaReportPanel`**：模板列表/新建/编辑/保存/删除、自定义变量 JSON 校验、期间 `YYYY-MM`、对比口径 `none/mom/qoq/yoy`、预览结果表（本期值/上期值/变动百分比）与只读边界说明；接入报表入口 `ReportHub` 的「进阶报表」卡片，点击后按需挂载。
- **外币应收敞口 `FxExposurePanel`**：按指定日期读取 `/api/currency/fx-exposure`，展示本位币/账面余额/重估后余额/未实现汇兑损益汇总、缺汇率告警、按币种汇总卡与未收发票明细表；同样按需挂载在 `ReportHub`。
- **采购前端强化 `ProcurementPage`**：新建采购单支持明细行（只填明细时金额留空由明细合计）；应付单关联采购单后加载明细并按行填写开票数量/单价；已审核采购单支持「登记收货」面板（待收数量、历史收货单）；应付单支持「三单匹配」面板（价格/数量容差、重新匹配、结论/差异/明细/合计，差异码按中英文映射显示）。
- **销售发票完整页面 `SalesInvoicesPage`**：应收应付汇总卡、发票列表与状态筛选、新建草稿（客户/发票号/日期/金额/税额/币种/入账汇率/应收收入税科目）、提交/确认收入/登记收款（本币及外币原币金额、结算汇率、汇兑损益科目）/作废、AR/AP 账龄分析；接入单据工作区新增「销售发票」页签，新增 `sales` 深链（`WORKSPACE_HOME.sales -> expenses`）。
- 新增中英文 i18n 域文件 `frontend/src/lib/lang/{zh,en}/erp.ts` 并接入聚合；外币原币金额统一显示为 `USD 100.00`（不再误用 `¥` 格式化），本位币金额继续 `fmtMoney`。

### 测试与验收

- **真实浏览器 E2E** `frontend/e2e/erp-advanced.spec.ts`：供应商 → 明细采购单 → 提交/审核 → 登记收货（GRN）→ 应付明细 → 提交/审核 → 三单匹配「匹配通过」；外币销售发票 UI 开票 → 确认收入 → 收款（USD 100×7.0，结算汇率 7.2，汇兑损益科目 6603，产生 +¥20）；另建未收 USD 发票供外币敞口展示；报表入口公式报表设计器预览 `600` 并保存模板；外币敞口显示未收发票与 `+¥20`。结果 **1 passed**，截图 01–06 人工核对（收货/匹配/收款/公式/敞口）。
- 前端 `tsc --noEmit` 0 错；`vitest run` **47 文件 285 passed**（新增公式 3、外币敞口 2、销售发票 4、采购 4、ReportHub 1 等 14 条）；`npm run build` 成功。
- 后端本轮未改代码；全量 pytest 复跑 **2319 passed**（1 warning，847.99s，环境并发运行下较前几轮偏慢但全绿）；CI 同版本 ruff 0.17.3 对 `backend/app`、`backend/tests`、`moneyhelper` 全部 `All checks passed!`。

## 2026-12-31（五轮模块化续篇：长任务/销售发票/外部协同前端拆包 + F 批前端 API 客户端补齐）

### 变更（模块化）

- `backend/app/longtask_runner.py`（670 行）拆为包 `backend/app/longtask_runner/`：`state.py`（常量、`_JOBS`、阶段状态/摘要/产物小工具）、`stage.py`（只读工具循环、契约重试、单阶段产物校验）、`flow.py`（多阶段主循环、检查点、下游过期标记）、`__init__.py`（对外入口 `start_task`/`run_task`/`is_active`/`rollback_task`/`cancel_task` 与兼容导出）。
- `backend/app/db/sales_invoice.py`（748 行）拆为包 `backend/app/db/sales_invoice/`：`common.py`（查询装饰/账户校验/状态机）、`create.py`（创建）、`payment.py`（本币/外币收款与失败冲销）、`lifecycle.py`（确认收入/作废红冲）、`reports.py`（应收应付汇总/账龄）、`__init__.py` 稳定导入门面。
- `frontend/src/components/ExternalPacketPanel.tsx`（1308 行）拆为入口 + 5 个子模块：`external/ExternalPacketShared.tsx`（下载/状态徽标/检查面板/PacketCard/进度环）、`external/TaxCard.tsx`、`external/PaymentCard.tsx`、`external/ConsolidationCard.tsx`、`external/HandoffLedger.tsx`；入口保留 255 行只做数据编排与总览。

### 新增 / 强化（F 批前端 API 客户端）

- 新增 `frontend/src/lib/api/formulaReports.ts`：公式报表模板列表/详情/创建/更新/删除/预览/变量/按期间求值类型与函数。
- 新增 `frontend/src/lib/api/salesInvoice.ts`：销售发票列表/详情/创建/提交/确认/收款/作废 + 应收应付汇总/账龄。
- 新增 `frontend/src/lib/api/currency.ts`：`getFxExposure(asOf?)` 与外币应收敞口类型。
- 扩展 `frontend/src/lib/api/procurement.ts`：采购单明细/详情、收货单创建/列表/详情、三单匹配与容差参数、`createPurchaseOrder`/`createPayable` 支持 `lines`；清掉尾部遗留的空章节注释。
- `frontend/src/lib/api.ts` 汇总导出三个新域；新增 `frontend/src/lib/api/erp.test.ts`（4 条）覆盖预览参数、三单匹配容差 query、销售收款汇兑字段、外币敞口 `as_of`。

### 测试

- 后端全量 pytest **2319 passed**（1 warning，455.30s）；受影响定向 68 passed；CI 同版本 ruff 0.17.3 `backend/app`+`backend/tests` 全绿。
- 前端 `tsc --noEmit` 0 错；`vitest run` **43 文件 271 passed**（较四轮 +1 文件 +4 条）；`npm run build` 成功。

## 2026-12-31（四轮代码体检：公式引擎防死循环 / 采购收货边界修复 / 双巨石模块化 / 旧内容清理）

### 修复

- **公式引擎全角字符死循环 / 内存暴涨（严重）**：`calculations/formula_report.py::_tokenize` 遇全角 `（）＋－＊／` 时先把字符误判为标识符又因循环条件立即停住，`j == i` 不前进导致无限追加空 token；现统一把全角数字/小数点/括号/运算符归一化为 ASCII，并加公式长度上限 500、括号嵌套深度上限 32、一元符号链上限 32；变量 NaN/Inf 与结果溢出明确报错，预览/评估端点均返回 400 而非挂死。
- **采购收货单重复行累计超收漏洞**：`db/procurement_match.py::grn_create` 同一请求里对同一 `po_line_id` 重复出现的行之前逐行各自只和“已收数量”比较，可绕过订购数量上限；现按请求内累计数量校验后再写库，失败整单回滚。
- **采购/应付/收货非有限数值与容差**：`normalize_po_lines`、应付明细行、收货明细行数量增加 `math.isfinite` 校验（拒绝 `nan`/`inf`）；三单匹配容差拒绝 `nan`，避免比较全部失效静默通过。
- **autopilot 账期时区口径**：默认账期、`run_all` 返回账期、`overview` 当前账期由服务器本地 `date.today()` 改为 `today_cn()`（北京时间），与 A-20 计算内核口径一致。
- **静态门禁**：修复全仓 ruff 24 项（import 排序、未用导入、测试 RUF005/RUF015、拆分模块 E402 注释位置）；CI 同版本 `ruff 0.17.3` 对 `backend/app`、`backend/tests`、`moneyhelper` 全绿。

### 变更（模块化）

- `backend/app/autopilot.py`（921 行）拆为包 `backend/app/autopilot/`：`catalog.py`（动作目录/配置校验/策略 CRUD）、`plans.py`（只读计划生成）、`execute.py`（发票/银行/归因批量执行）、`__init__.py`（对外门面 + 税务计划 + `build_plan`/`_execute_plan`/`run_action`/`run_all`/`overview`，保留 `list_channels`、`_execute_plan` 可替换属性，原有 monkeypatch 测试兼容）。
- `backend/app/external_delivery.py`（764 行）拆为包 `backend/app/external_delivery/`：`channels.py`（通道目录/配置密钥校验/就绪判定/通道存取）、`transports.py`（SMTP 发信/HMAC 签名 HTTPS 网关/通道测试）、`packets.py`（JSON/摘要/付款 CSV 附件与资料包构建）、`delivery.py`（幂等投递/回执落库/交接台账/审计留痕）、`__init__.py` 稳定导入门面。
- 删除 `backend/app/mem.py::_legacy_recall` 无调用旧别名，召回测试改走 `mem.recall`。

### 清理（旧内容）

- 删除 `docs/screenshots-v4.14/` 22 张过时截图（4.1 MB）与 `docs/Moneyhelper-验收与交付报告.html` 旧交付报告（无当前文档引用）。

### 测试

- `tests/test_formula_reports.py` +1：全角括号/运算符/数字求值、超长/深嵌套/一元链/NaN 变量、API 全角预览回归。
- `tests/test_erp_three_way_match.py` +1 并扩展：同一请求重复明细行累计超收拒绝且不落库、`nan`/`inf` 数量与 `nan` 容差拒绝。
- 全量 pytest **2319 passed**（1 warning，458.99s）；autopilot 22 passed、external_delivery 3 passed；前端本轮未改（沿用 `tsc --noEmit` 0 错、`vitest run` 42 文件 267 passed、`npm run build` 成功）。

## 2026-12-31（ERP 三轮补齐：公式报表设计器 / 采购三单匹配 / 发票多币种与汇兑损益）

### 新增

- **同比/环比公式报表设计器（ERP #4）**：`calculations/formula_report.py` 安全公式引擎（仅允许数字/标识符/`+ - * / ( )`，无 `eval`，Decimal 递归下降求值，非法字符/括号不配对/未知变量/除零报可读错误）；`formula_reports` 表 + `db/formula_report.py` 模板 CRUD、按总账期间试算平衡取三表变量、前一行结果按 key 供后续行引用、`compare=mom/qoq/yoy` 输出 previous/delta/pct（上期为 0 时 pct 为 null）；路由 `/api/reports/formulas*`（列表/新建/预览/变量/详情/修改/删除/评估 8 个端点）。
- **采购三单匹配（ERP #12）**：`schema_procurement_match.py` 建 `purchase_order_lines` / `goods_receipts` / `goods_receipt_lines` / `payable_lines`；采购单与应付单可带明细行（采购金额缺省取明细合计，不一致拒绝；应付行校验属于关联采购单、单价缺省取采购单价）；`db/procurement_match.py` 提供收货单 GRN（仅已审核 PO、按行累计不超订购数量、`GR-YYYYMM-NNNN`）与三单匹配（逐行核对累计收货/应付数量、加权单价、超量开票、应付明细合计，支持数量/单价容差，输出 NO_PO/NO_RECEIPT/NO_PAYABLE_LINES/QTY_MISMATCH/PRICE_MISMATCH/OVER_BILLED/AMOUNT_MISMATCH 差异码）；新路由 5 个：采购单详情、收货登记/列表、收货单详情、应付三单匹配。
- **销售发票级多币种与汇兑损益（ERP #24）**：`sales_invoices` 增 `currency/fx_rate/orig_amount_cents/orig_tax_cents`（旧库 `migrate_columns.py` 补列），创建发票支持 `currency` 与 `fx_rate`（缺省按发票日取汇率，缺汇率拒绝，基准币发票保持原语义）；`sales_invoice_payments` 增 `orig_amount_cents/fx_rate/fx_gain_cents/fx_gain_loss_account_id`，收款按发票币种金额冲应收（入账汇率）、按结算汇率折算银行入账，差额计入指定收入/费用科目并自动平衡 GL；`db/fx_exposure.py` + `GET /api/currency/fx-exposure?as_of=` 输出外币应收敞口、期末重估收益/损失与按币种汇总；贷项通知单同步按比例缩减原币未收金额。

### 测试

- 新增 `tests/test_formula_reports.py` 2 条（安全求值/非法输入/期间变量、模板 CRUD 与 mom 对比）、`tests/test_erp_three_way_match.py` 2 条（PO 明细→GRN 部分收货/超收拒绝→三单一致、差异码与容差/跨租户）、`tests/test_fx_invoices.py` 2 条（外币发票入账/收款汇兑收益与损失 GL、校验与期末敞口重估）；OpenAPI 路由快照 545 → 559。

## 2026-12-31（代码体检 · 路由模块化）

### 变更

- 拆分 813 行 `backend/app/routes/finance_tax.py` 巨石：新增 `routes/tax.py`（税算/月结）、`routes/document_ai.py`（票据文档解析）、`routes/attribution.py`（收支归因）、`routes/automation.py`（自动化台账）、`routes/_finance_common.py`（参数清洗），原文件只保留现金流/订阅/异常/时序 84 行；`routes/__init__.py` 与 `main.py` 注册 4 个新路由，OpenAPI 路由快照保持 516 条不变。

## 2026-12-31（ERP 销售链闭环：客户主数据 / 贷项通知单 / 报价订单 / 循环发票）

### 新增

- **客户主数据（#16）**：`schema_enterprise_sales.py` 建 `customers` 表；`db/customer.py` 提供 CRUD/停用/已占用与逾期统计/信用额度校验；新路由 `/api/sales/customers*`（5 个端点）。销售发票新增 `customer_id`/`credited_cents`/`sales_order_id`（旧库自动补列），传 `customer_id` 自动带出客户名、按账期推算到期日，并按「已占用未收余额 + 新发票金额 ≤ 信用额度」拒绝超额（0 不限额）。
- **贷项通知单（#18）**：`credit_notes` 表 + `db/credit_note.py` + `/api/sales-invoices/{id}/credit-notes`、`/api/credit-notes*`（3 个端点）。对 open/partial 发票按未收余额开红字（税额缺省按原税率折算），过账「借收入/借应交税费、贷应收」，冲减原发票金额并累计 `credited_cents`，全额红冲转 `credited` 且退出应收账龄。
- **报价单 → 销售订单 → 发票（#17）**：`quotes` / `sales_orders` 表 + `db/sales_pipeline.py` + `/api/sales/quotes*`、`/api/sales/orders*`（13 个端点）。报价单 `draft→sent→accepted/rejected/expired→converted`；订单 `draft→confirmed→fulfilled/cancelled`，开票复用销售发票流并回写 `invoice_id`/`sales_order_id`，失败回退 `confirmed`。
- **循环发票（#19）**：`recurring_invoices` 表 + `db/recurring_invoice.py` + `/api/recurring-invoices*`（8 个端点）。周/月/季/年 + 间隔/结束日/账期/`auto_confirm`；月末日期收敛（1/31→2/28）；`run-due` 批量补跑；后台任务 `_run_recurring_invoices` 每日 03:00 自动出票。
- **接口契约与文档**：路由快照 516 → 545；`docs/reference/erp-parity-checklist.md` 矩阵 4 项转 ✅（✅21/🟡3/⬜2）。

### 测试

- 新增 `tests/test_erp_sales_extensions.py` 5 条：客户 CRUD/信用额度/账期/停用、贷项部分/全额/GL 分录/状态收敛、报价转订单开票与过期拒绝、循环发票月末收敛/批量补跑/auto_confirm、后台调度任务生成真实草稿。

## 2026-12-31（D-11 OpenLineage 数据血缘事件）

### 新增

- **`backend/app/lineage.py`**（D-11，对标 OpenLineage 1.0 RunEvent 规范的数据血缘事件）：
  - `provenance_to_openlineage(entry, event_type=None)`：一条 `provenance_log` 审计记录 → 一个 OpenLineage RunEvent——`eventTime`、`run.runId=entry.id`、`job.name=action`、`producer`、`schemaURL`；`metadata.inputs` 里的名字成为输入 dataset；输出 dataset 名为 `entity_type:entity_id`（无 id 退化为 `entity_type`），`schema` facet 取 before/after 键并集，`version` facet 取 metadata.version，自定义 `moneyhelper_change` facet 按动作前缀推断 INSERT/UPDATE/DELETE；`metadata.error` → eventType=FAIL，否则 COMPLETE，可显式覆盖；`metadata.parent_run_id` → `parent` run facet；`job`/`run` 带实体与上下文 facet（元数据截断 200 字）。
  - `build_lineage_graph(events)`：派生 job→dataset 血缘图——节点 `job:...` / `dataset:...` 带去重与 touches 计数，边 `input`（dataset→job）与 `output`（job→dataset）去重排序。
  - `lineage_summary(events)`：事件数、job 列表、dataset 列表、按 eventType 计数；`dumps_event(event)` 输出稳定排序 JSON。
  - `collect_lineage_events(...)`：复用 `get_provenances`（entity_type/entity_id/时间范围/limit）打包 `{namespace, producer, schemaURL, count, events, graph, summary}`，不凭空造事件。
- **路由**（`routes/provenance.py`）：
  - `GET /api/lineage/events?entity_type=&entity_id=&limit=&date_from=&date_to=`：完整事件包 + 血缘图 + 摘要；
  - `GET /api/lineage/graph?...`：仅返回 `{count, graph, summary}`。

### 测试

- 新增 `tests/test_lineage.py` 3 条：新增/删除/未知动作三类转换（COMPLETE/FAIL、inputs、输出 dataset 与 schema 字段、version facet、changeType INSERT/DELETE/UPDATE、parent facet、run/job 上下文、显式 event_type 覆盖与无 entity_id 退化）；血缘图（节点排序与 touches 计数、input/output 边集合）与摘要（jobs/datasets/event_types、空输入）；两个路由（真实 `record_provenance` + `flush_writes` 后按 entity_id 查询 COMPLETE/FAIL 事件、图节点与边、图路由、不存在实体空结果、limit=0 422）。

## 2026-12-31（D-10 持久化工作流死信队列与批量重放）

### 新增

- **持久化工作流死信队列**（D-10，对标 Temporal Dead Letter Queue / Prefect 重试与人工重放）：
  - `backend/app/db/automation.py::list_dead_letters(limit, include_acked)`：把 `automation_alerts` 关联 `automation_runs` 输出死信条目——告警 ID/级别/消息/确认状态、原运行状态/错误/耗时/时间、`failed_steps`（失败步骤名/尝试次数/错误）、`replayable`（原运行仍在且 failed/partial）、`replay_count` / `last_replay_id` / `last_replay_at`（按 `trigger='replay'` 且幂等键前缀 `replay:<原run_id>:` 统计，不覆盖原证据）。
  - `backend/app/db/automation.py::dead_letter_summary()`：总数、未确认数、曾重放数、按工作流与严重级别分组。
  - `backend/app/automation_runner.py::replay_dead_letters(run_ids, limit, acknowledge)`：不传 `run_ids` 时取未确认死信（时间倒序、最多 limit ≤ 50）批量重放；传 `run_ids` 时按传入顺序逐条重放、不存在/不可重放逐条报错不中断；每次重放仍走 `replay_run`（新 run、trigger=replay、幂等键防撞）；重放成功且 `acknowledge=True` 自动确认对应告警。
- **路由**（`routes/finance_tax.py`）：
  - `GET /api/automation/dead-letters?limit=&include_acked=` → `{dead_letters, count, summary}`；
  - `POST /api/automation/dead-letters/replay`：body `{run_ids?: [], limit?, acknowledge?}` → `{ok, count, succeeded, failed, acknowledged, results:[{run_id, alert_id, ok, replay_run_id, status, acknowledged, error}]}`；`run_ids` 非数组或 `limit` 非整数返回 400。

### 测试

- 新增 `tests/test_dead_letters.py` 2 条：空队列（GET 0 条 + summary 全零 + 空重放 0 条）；两次失败探针 → 两条未确认死信（字段、failed_steps、replayable、summary 分组）；指定 run_id 重放成功并自动确认（replay_count/最近重放回显）；未确认列表只剩另一条；不传 run_ids 批量重放剩余死信并确认（unacked=0、replayed=2）；重放后仍失败 + acknowledge=false 保留未确认且新失败运行各自进队列；`run_ids` 非数组 400、limit 非整数 400、不存在 run_id 逐条报错；直接调用 `replay_dead_letters` 空结果。

## 2026-12-31（D-09 promptfoo 评测集导出与观测摘要）

### 新增

- **`backend/app/eval_export.py`**（D-09，对标 promptfoo 评测集与 Langfuse 观测摘要）：
  - `expect_to_asserts(expect)`：把本地 `Expect` 判据翻译为 promptfoo assert——`contains→icontains`、`one_of→icontains-any`、`all_of`（纯文本 → `icontains-all`；含数字项 → `javascript` 相对容差比数）、`number→javascript`（负数题兼容「亏损/回撤」等无负号表述，与 `model_eval.judge` 同口径）、`none_of→javascript`（剔除「不是/不算/并非…」否定结构后查禁忌词）。
  - `export_promptfoo(category, providers)`：整库或按分类导出 promptfoo 配置（`prompts: ["{{prompt}}"]`、默认 provider `openai:gpt-4o-mini`，可覆盖；每题一条 test：vars 含 id/category/prompt/weight/tags/expect_kind/expect_value/tolerance，metadata 含 id/category/weight/tags）；`to_promptfoo_yaml()` 输出 UTF-8 YAML。
  - `summarize_observability(spans, runs)` / `observability_summary(limit)`：汇总进程内耗时 span（数量、错误总数、按 max_ms 降序、Top5 最慢）+ 最近 `eval_runs` 按 kind 聚合（count、平均/最佳/最新分数、最新模型）+ 题库总数，不编造未采样数据。
- **路由**（`routes/evaluation.py`）：
  - `GET /api/eval/promptfoo-export?category=&format=yaml|json&providers=a,b`：默认返回 `application/x-yaml` 配置；`format=json` 返回 `{ok,count,format,config}`；其他 format 400；
  - `GET /api/eval/observability-summary?limit=1..200`：观测摘要。

### 测试

- 新增 `tests/test_eval_export.py` 4 条：五类 Expect → promptfoo assert（含 number 容差/负数方向词 JS、none_of 否定结构 JS、未知类型兜底）；整库导出字段齐备、分类过滤（risk 6 题）、自定义 providers、未知分类空 tests、YAML 往返与 dict 一致；`summarize_observability` 聚合（span 错误统计、Top5 最慢、按 kind 平均/最佳/最新、空输入）；两个路由（YAML 200 可解析、JSON 过滤 + providers、非法 format 400；写 span/失败 span + `record_eval` 后摘要含标签/错误数/最新评测/by_kind、limit=0 422）。

## 2026-12-31（D-08 ERP 差异清单 + 账龄表补缺）

### 新增

- **`docs/reference/erp-parity-checklist.md`**（D-08，对标 ERPNext / Odoo / Akaunting / Invoice Ninja / Dolibarr 的企业总账/采购/发票流）：
  - 26 项能力矩阵：✅ 17（含 Beancount 双向、四税种参数化、发票版式解析 3 项超出参考）、🟡 5、⬜ 4（2 项明确范围外）；每项给出路由/模块证据或缺口说明，不伪报。
  - 明确未补齐项写入后续 backlog：客户主数据表、贷项通知单（Credit Note）、报价单/销售订单→发票、循环发票。
- **账龄表补齐（本轮代码查漏补缺）**：
  - `backend/app/calculations/aging.py`：`aging_buckets(items, as_of)` 纯函数——`current / 1_30 / 31_60 / 61_90 / 90_plus` 五桶（当日到期=current，1–30/31–60/61–90/>90），支持元或分输入、忽略已结清、按往来单位汇总降序、明细按逾期天数降序、输出两位小数元。
  - `backend/app/db/sales_invoice.py::ar_ap_aging`：应收（open/partial 的 `amount_cents - paid_cents`，按客户归集）+ 应付（approved 的 `amount_cents`，按供应商名称归集）。
  - `GET /api/ar-ap/aging?as_of=YYYY-MM-DD`（`sales:read` 权限点，非法日期 400）。

### 测试

- 新增 `tests/test_ar_ap_aging.py` 2 条：桶边界（当日/1/30/31/60/61/90/91 天/无到期日/零余额/元与分输入/往来单位排序/明细排序/空输入）；真实销售发票流程（未收逾期落 90+、全额收款排除、无应付为空、非法 as_of 400、未登录 401）。

## 2026-12-31（D-07 版式文本解析（Docling/MinerU/PaddleOCR 对标））

### 新增

- **`backend/app/calculations/text_tables.py`**（D-07，对标 Docling / MinerU / PaddleOCR 的版式与中文票据文本后处理，不引入 OCR 引擎）：
  - `parse_fixed_width_table(text, columns=None)`：≥2 个空格分列的固定宽表格，自动取首行作表头或显式列名，跳过分隔线（`---`/`===`/`+---+`），列不足补空、列超出并入最后一列并记 warnings；单列内容按单空格兜底拆分。
  - `parse_markdown_table(text)`：Markdown 管道表格（可选前后竖线 + 对齐行），列数不齐补齐并告警。
  - `parse_tables_auto(text)`：含 Markdown 分隔行 → `markdown`；否则 ≥2 行多空格分列 → `fixed_width`；否则 `none`；空文本报 `ValueError`。
  - `parse_receipt_text(text)`：中文票据/小票解析——商户（首行）、日期（`YYYY年M月D日` / `YYYY-MM-DD` / `M月D日` → 标准化）、明细行（支持 `x2` 数量/单价换算，排除合计/日期行）、合计（合计/总计/应收/实收/应付/金额合计），核对明细和与合计差额给出 high/medium/low 置信度与 warnings。
- **路由**（`routes/finance_tax.py`）：
  - `POST /api/finance/document-tables`：body `{text}` → `{ok, format, tables, count}`；
  - `POST /api/finance/receipt-parse`：body `{text}` → `{ok, merchant, date, currency, total, items, items_total, confidence, warnings}`；
  - 空文本 / 非法文本 400。

### 测试

- 新增 `tests/test_text_tables.py` 4 条：固定宽表格（自动表头、跳过隔线、显式列名、列不足补空、列超出并最后一列告警、空白表）；Markdown 表格解析 + 列不齐告警 + 自动版式判定（markdown/fixed_width/none）；中文小票解析（商户/日期/明细/合计核对 high、不一致 medium + 差额、仅合计 medium、纯文本 low + warnings、空文本报错）；两个路由（401、固定宽 200、Markdown 200、空文本 400、小票 200、空文本 400）。

## 2026-12-31（D-06 invoice2data 模板化发票抽取）

### 新增

- **`backend/app/calculations/invoice_templates.py`**（D-06，对标 invoice2data 的 YAML 模板 + 字段正则抽取）：
  - 内置 3 套 YAML 模板：`vat_electronic`（增值税电子/普通发票 9 字段：发票代码/号码/日期/购销方/价税合计/税额/税率/项目）、`vat_special`（增值税专用发票）、`receipt`（收据/小票：单号/日期/商户/合计）。
  - `list_templates()` 列出 `{name, description, keywords, fields}`；`extract_invoice(text, template=None)` 指定模板或按关键词命中数自动选模板，取匹配字段最多者；统一归一化（日期 `YYYY-MM-DD`、金额两位小数、代码/号码去非数字、空白折叠、长文本截断），输出 `{template, fields, matched, missing, confidence}`（high/medium/low 由号码+日期+金额是否齐全判定）。
  - 全部模板不命中时回落到既有 `import_parsers.invoice.parse_invoice_text`，返回 `template=None, fallback="parse_invoice_text", warnings`，不编造字段。
  - 非法输入：空/非字符串 `text` 报 `ValueError`；未知模板名报 `ValueError` 并列出可选模板。
- **路由**（`routes/finance_tax.py`）：
  - `GET /api/finance/invoice-templates`：模板列表与数量；
  - `POST /api/finance/invoice-extract`：body `{text, template?}` → 抽取结果（`ok: true` + 上述字段）；模板不存在或文本为空返回 400。

### 测试

- 新增 `tests/test_invoice_templates.py` 4 条：模板清单与电子普票 9 字段全量抽取（日期/金额/税率归一化）；收据（单号去连字符）、专票自动识别与显式模板、部分字段缺失的 medium/low 置信度；无关键词回落通用解析（`template=None`、缺金额进入 warnings）、未知模板/空文本/自定义模板 `ValueError`；两个路由（未登录 401、模板列表 3 套、抽取成功、未知模板/空白文本 400、指定模板抽取收据）。

## 2026-12-31（轨 D · D-05 OCR 队列 + 文档自动标签（对标 paperless-ngx））

### 新增

- **`backend/app/calculations/auto_tags.py`**（D-05，对标 paperless-ngx 自动标签规则与 OCR 消费队列）：
  - `TAG_RULES` 12 类规则：发票 / 收据 / 合同 / 银行流水 / 报销 / 税务 / 工资 / 保险 / 身份证明 / 行程票据 / 投资 / 租赁（中英文关键词与正则，忽略大小写）。
  - `auto_tag(text, filename)`：文件名 + 正文联合匹配，返回 `{tags（按规则表顺序）, hits{标签: 命中模式}, primary}`；无命中返回空。
  - `needs_ocr(doc, min_text_chars=20)`：有无二进制内容判定；图片 → 需 OCR(80)；PDF 无文本层 → 需 OCR(100)、文本层过稀(<20 字) → 需 OCR(60)、文本层充足 → 跳过；文本/CSV 跳过并给出原因。
  - `build_ocr_queue(documents, min_text_chars, limit)`：按优先级降序、体积升序、id 升序排队，返回 `{items:[{id, filename, priority, reason}], count, total, skipped, by_reason}`。
- **路由**（`routes/attachment.py`，置于 `/{att_id}` 之前避免路径抢占）：
  - `GET /api/attachments/auto-tags?limit=`：逐个附件生成标签、命中详情与全局 `tag_counts`、规则表；
  - `GET /api/attachments/ocr-queue?limit=`：OCR 队列 + `ocr_available`（探测引擎可用性，失败按不可用处理）。

### 测试

- 新增 `tests/test_auto_tags.py` 3 条：12 类规则与中英混合命中/多标签顺序/空文本与非法类型；`needs_ocr` 各分支与队列排序（无文本 PDF → 小图 → 大图 → 稀薄 PDF，跳过文本/无数据/文本充足 PDF、limit 截断、阈值可调、非法参数）；两个路由（401、上传 5 个附件后标签与计数、OCR 队列 2 项顺序与 skipped=3、limit=1）。

## 2026-12-31（轨 D · D-04 回测费用/滑点模型（对标 QuantConnect Lean））

### 新增

- **`backend/app/calculations/backtest_costs.py`**（D-04，对标 QuantConnect Lean 的 FeeModel / SlippageModel，补足现有回测单一固定 `cost` 的不足）：
  - `commission(value, model, **params)`：`percent`（rate + min_fee + 可选 max_fee 封顶）、`fixed`（每笔固定）、`zero`。
  - `slippage_price(price, side, model, ...)`：`constant`（比例，买上滑/卖下滑）、`volume_share`（Lean VolumeShareSlippageModel 口径：冲击 = price_impact × (qty/volume)²）、`spread`（半个买卖价差）、`none`；滑点比例 ≥100% 报错。
  - `execution_fill(...)`：单笔委托 → `{ref_price, fill_price, gross_value, commission, slippage_cost, total_cost, cash_flow}`（买现金流为负、卖为正）。
  - `cost_summary(fills)`：笔数/买卖笔数、换手成交额、手续费、滑点成本、总成本、成本 bps。
- **路由** `POST /api/calculations/execution-cost`（body `orders + commission? + slippage?`，缺省 0.03% 最低 5 元佣金 + 0.1% 滑点；返回 fills、summary 与可用模型列表；非法 400）。

### 测试

- 新增 `tests/test_backtest_costs.py` 4 条：手续费三模型与最低/最高封顶、非法值与负值；滑点四模型（constant 买 10.01/卖 9.99、spread ±0.05、volume_share 100/1000→10.01 与 500/1000→10.25 平方放大、none）、side/模型/volume/正价/滑点过大校验；单笔买卖成交与现金流（-1006 / +995 / 999）及汇总（换手 2001、成本 11、54.97 bps）；路由（401、两笔委托 turnover 2000/成本 12/60bps、缺省参数 100100×0.03%=30.03、4 类非法 400）。

## 2026-12-31（轨 D · D-03 组合优化（对标 PyPortfolioOpt / skfolio））

### 新增

- **`backend/app/calculations/optimizer.py`**（D-03，对标 PyPortfolioOpt / skfolio，纯标准库、无 numpy/scipy 依赖）：
  - 输入校验：≥2 标的、收益率序列等长且每序列 ≥2 期、有限数字、非空代码；`periods_per_year>0`、`risk_free` 有限。
  - `cov_matrix` 样本协方差（ddof=1）；高斯消元线性求解与矩阵求逆（奇异安全返回 None）。
  - `min_variance_weights`：Σ⁻¹1 归一；奇异/零方差回退等权并记 notes。
  - `risk_parity_weights`：等风险贡献 ERC（乘法不动点 w_i ← √(w_i·b_i/(Σw)_i)，支持自定义 `budget` 风险预算），输出各标的风险贡献占比。
  - `max_sharpe_weights`：切点组合 w ∝ Σ⁻¹(μ−rf/252)；无正超额或奇异回退最小方差并标 `fallback`；`long_only` 时负权重截断后归一。
  - `optimize_portfolio(returns, method, risk_free, periods_per_year, long_only)`：四法统一输出 `{method, symbols, weights, risk_contributions, expected_return, volatility, sharpe, notes}`（年化）。
  - `efficient_frontier(returns, points, risk_free, long_only)`：对目标年化收益等距取点解 KKT 二次规划（[Σ 1 μ; 1ᵀ 0 0; μᵀ 0 0]），输出每点目标/期望收益、年化波动、夏普、权重，不可行点进 skipped；同均值报错。
- **路由**（`routes/calculations_returns.py`）：`POST /api/calculations/optimize`、`POST /api/calculations/efficient-frontier`（非法输入 400 `{"error"}`，需登录）。

### 测试

- 新增 `tests/test_optimizer.py` 4 条：零协方差两资产解析解（最小方差 0.8/0.2、波动率 0.163951；风险平价 2/3 与 1/3 且风险贡献各 50%，风险预算 [0.25,0.75] → 贡献 25%/75%；等权）；最大夏普与 1001 点网格暴力最优对照、rf 过高回退、long_only 全非负；有效前沿 5 点（期望=目标、权重和 1、最大夏普不低于最小方差、同均值/points 非 2~100 报错）与 10 类非法输入、零方差退化；两条路由（401、优化成功、非法 method/单标的 400、前沿 4 点成功、points=1 400）。

## 2026-12-31（轨 D · D-02 多源行情聚合降级（对标 OpenBB provider 链））

### 新增

- **`backend/app/quotes_fallback.py`**（D-02，对标 OpenBB provider 链）：`fetch_quotes_with_fallback(symbols, providers, snapshot=None, timeout_s=8.0)` —— 去重去空后按优先级逐源请求，**只向下一源要上一源没补上的标的**（部分覆盖可聚合）；无效价（≤0/非数字/NaN）丢弃；单源异常/超时（`asyncio.wait_for`）/返回非对象全部降级不中断，逐源记录 `attempts`（provider、请求数、命中数、命中标的、错误、耗时 ms）；剩余标的回落快照价并标 `source="snapshot"`；返回 `{quotes, sources, attempts, missing, providers_used, degraded}`。
- **接入 `quotes.live_quotes`**：东财 → 新浪 走聚合链，仍缺用快照补齐；`last_source()` 支持 `eastmoney+sina` 混合来源；新增 `quotes.last_attempts()` 诊断；离线/snapshot 模式行为不变。
- **路由** `GET /api/market/quotes/fallback`：返回 provider 优先级、最近一次来源与逐源尝试记录。

### 测试

- 新增 `tests/test_quotes_fallback.py` 5 条：部分覆盖聚合（p1 给 A、B 为负价被弃，p2 只被请求 B/C/D 并给 B/C，p3 只被请求 D 未补上 → 快照 D；来源映射、attempts、degraded）；首源全命中不再调用第二源；异常/超时/返回非对象/全无效价与 missing；`live_quotes` 走通混合来源 `eastmoney+sina`、快照补齐与诊断路由；既有 `tests/test_quotes.py` 全过。

## 2026-12-31（轨 D · D-01 信封预算结转（对标 Actual Budget））

### 新增

- **`backend/app/calculations/budget_rollover.py`**（对标 Actual Budget 信封结转）：`rollover_envelopes(envelopes, base_budgets, mode)`，三种模式 `positive`（只结转结余，Actual 默认）/`all`（结余与超支都结转）/`none`（重置）；输入校验（非数组、缺分类、重复分类、负数/非数字、非法 mode）；输出每个信封 `prev_budget / prev_spent / surplus / carryover / base_budget / next_budget` 与 totals、overspent、carried。
- **路由**（`routes/budgets.py`）：`GET /api/budgets/rollover?month=&mode=`（取上月预算 + 实际支出 + 目标月已有预算做基础额度，返回预览）；`POST /api/budgets/rollover`（把结转结果写回目标月预算并记 provenance）。

### 测试

- `tests/test_budget_rollover.py` 3 条：三模式数值对照（positive 基础额度 1200+结余 400=1600、超支不追补；all 超支 −200 扣减成 300；none 全部重置）、空信封与 8 类非法输入、接口（上月预算 + 交易 → GET 预览、mode=all 差异、非法月份/模式 400、POST 落库后预算表为 餐饮 800 / 交通 900）。

## 2026-12-31（轨 C4 · C4-04 税算单测集：参数 / 依赖 / 边界 / 版本）

### 测试

- `tests/test_tax_params.py` 追加 `test_tax_boundaries_brackets_and_versions`（共 5 条）：
  - 个税 7 级分档临界点逐档对照速算扣除公式（36000→1080 … 100 万→268080）、≤0 归零、0~120 万步进 3 万单调不减；
  - 增值税非法入参（负销售额、未知 location、17% 一般税率、6% 简易征收率）、免征阈值恰好相等免 / 超 1 分应税、进项=销项税与附加归零且无留抵备注、城建三档附加 12/10/6；
  - 企业所得税 15% 高新、负收入/非法 category、亏损大于利润（loss_used 只用到利润为止）；工资基数上下限钳制、企业成本=应发+企业五险一金、明细合计一致、基数区间颠倒报错；
  - 版本一致性：`tax_params_version()` 为数字点分、`effective_from=2026-01-01`、DAG 图与 `evaluate_tax` 输出均带同版本号、四组均可独立拓扑排序。

## 2026-12-31（轨 C4 · C4-03 税算变量依赖图（DAG）+ 按拓扑序求值）

### 新增

- **`backend/app/calculations/tax_variables.py`**（对标 OpenFisca 变量/公式体系）：
  - `TaxVariable` 不可变描述（name/group/label/unit/kind=input|derived/dtype/depends_on）；`VARIABLES` 覆盖增值税（15 个）、企业所得税（16 个）、个人所得税（17 个）、工资核算（19 个），共 67 个，输入变量声明在前，模块加载即校验重复名与依赖存在性。
  - `topo_order()`：Kahn 拓扑排序（同层按声明顺序，输入总在派生之前），环 → `变量依赖存在环：…`、自依赖 → `不能依赖自身`、缺依赖 → `依赖了不存在的变量`。
  - `tax_variable_graph(group?)` → `{version(参数版本), group, groups, order, nodes, edges}`；`dependencies_of` / `dependents_of`。
  - `evaluate_tax(group, inputs)`：校验 group/输入变量归属/类型（bool、int 月份、float 有限数、str 枚举），按拓扑序调用既有纯函数（`vat` / `corporate_income_tax` / `individual_income_tax` / `payroll`）填充各派生变量，返回 `{group, version, order, values, result}`；兼容带前缀与不带前缀输入名。
- **路由**（`routes/finance_tax.py`）：`GET /api/tax/variables?group=`、`POST /api/tax/evaluate`（非法 group/输入 → 400 `{"error"}`）。
- 路由快照 495 → 497 条。

### 测试

- 新增 `tests/test_tax_variables.py` 5 条：DAG 结构/拓扑序（依赖均在前面、输入全在派生之前、边数=依赖总数、关键链顺序、前后继查询、非法 group）、环/缺依赖/自依赖/重复名检测、四税种求值与底层函数逐字段一致（增值税一般/简易/免征/零销售/留抵；企税 25%/小微 5% 临界 300 万/超额转 25%/亏损结转与调增；个税累计预扣/起征点以下/已预扣不倒贴；工资单月与 3 个月累计）、9 类非法输入与布尔/0-1 兼容、两个路由（401、全图、分组、非法 group 400、求值成功、未知输入 400）。

## 2026-12-31（轨 C4 · C4-02 税算参数 YAML 化 + 版本号 + `/api/tax/params`）

### 新增

- **`backend/app/calculations/tax_params.yaml`**：税算参数单一事实来源（`version: "2026.12"`、`effective_from`、`source`、`disclaimer`），含个税 7 级分档（up_to/rate/quick_deduction）与 5000 起征、企业所得税 4 档税率与 300 万小微上限、增值税一般/简易税率与附加（城建 7/5/1、教育 3%、地方教育 2%）、五险一金双方比例与基数上下限。
- **`backend/app/calculations/tax_params.py`**：`load_tax_params(path)`（YAML 读取 + 结构/数值范围校验：版本非空、分档上界递增且只有末档可为 null、税率 0~1 且不低上一档、必填档位齐全、基数 min≤max）、`validate_tax_params`、`get_tax_params`（深拷贝缓存）、`reload_tax_params`、`tax_params_version`。
- **模块参数化**：`tax_iit.py`（`IIT_BRACKETS` 由 YAML 分档经 `_build_brackets` 还原、`IIT_MONTHLY_THRESHOLD`、`IIT_QUICK_DEDUCTION`）、`tax_cit.py`（`CIT_RATES`、`SMALL_MICRO_LIMIT`）、`tax_vat.py`（一般/简易税率、附加比例）、`tax_payroll.py`（双方默认比例、基数上下限默认改为 `None → YAML 值`）全部从 YAML 派生，既有调用方与数值不变。
- **路由** `GET /api/tax/params`（返回版本、生效日、来源、免责声明、完整参数）。
- 依赖：`pyproject.toml` 增加 `PyYAML>=6.0,<7`，package-data `app.calculations = ["*.yaml"]`。路由快照 494 → 495 条。

### 测试

- 新增 `tests/test_tax_params.py` 4 条：YAML 结构/版本/模块常量派生/深拷贝隔离；8 类非法 YAML 校验 + 空文件；改 YAML（阈值 5000→10000）并 reload 模块后同一算法结果随之变化（450→300）、恢复后回到 5000；`/api/tax/params` 未登录 401、带 JWT 200 且字段齐全。

## 2026-12-31（轨 C4 · C4-01 浅克隆 OpenFisca + 对照笔记）

### 文档

- 新增 `docs/reference/openfisca.md`：参考仓 `openfisca/openfisca-core`（commit `294e986`，2026-11-30，v46.1.1，AGPL-3.0）目录与机制笔记（Variable、ParameterNode/ParameterScale、MarginalRateTaxScale、Simulation/SimulationBuilder、tracer 依赖链），以及与 MoneyHelper 税算的差异矩阵和 C4-02/03/04 落地映射（参数 YAML 化、静态 DAG 注册表 + 拓扑求值、税算单测集）。仅作概念对照，不引入依赖。

## 2026-12-31（轨 C3 · C3-05 总览页组合绩效指标卡）

### 新增

- **`frontend/src/lib/api/performance.ts`**：`getPortfolioPerformance(days)`（GET `/api/portfolio/performance`）、`calcPerformance(snapshots, flows)`（POST `/api/calculations/performance`）与 `PerformanceResult` 类型。
- **`frontend/src/components/PerformanceCards.tsx`**：TWR / 资金加权 XIRR(MWR) / 最大回撤 / 年化 四格指标卡；加载骨架、不可用说明（透传后端 reason，不渲染假数字）、失败提示；`fetcher` 可注入便于测试。
- 接入总览页 `Dashboard.tsx`（收益卡之后）；中英文各 +8 个 `perf.*` 文案键。

### 测试

- `frontend/src/components/PerformanceCards.test.tsx` 3 条：可用数值渲染（含符号百分比）、不可用展示原因且不出指标格、加载失败提示。tsc 0 错。

## 2026-12-31（轨 C3 · C3-04 交易事件重放：BUY / SELL / DIVIDEND / INTEREST / FEE）

### 新增

- **`app/calculations/dividend.py`**（对标 Ghostfolio 活动模型，不新建证券活动表——`transactions` 只是个人收支流水）：
  - `replay_events(events, market_prices=None)`：按日期稳定排序重放；BUY 摊薄平均成本（费用计入成本）；SELL 校验不超卖、算已实现盈亏并扣减成本；DIVIDEND / INTEREST 按净额（扣 fee）入收入；FEE 独立列支；输出持仓（股数/成本/均价，给行情时附市值/浮盈/成本收益率）、已实现盈亏、分红、利息、费用、total_return、按标的的已实现/分红排行、按年收入、投资者视角现金流（买入/费用为负，卖出/分红/利息为正，给行情时追加期末市值，可直接送 `calculate_xirr`）。
- **路由** `POST /api/calculations/portfolio-events`（body `{events, market_prices?}`，非法输入 400 + `error`）。
- 路由快照 493 → 494 条。

### 测试

- `tests/test_portfolio_events.py` 3 条：全生命周期手算对照（两买一卖一分红一利息一费用，已实现 286.5、总收益 338.5、剩 50 股成本 552.5；行情 15 时市值 750/浮盈 197.5/35.75%；现金流序列与期末市值）、10 类非法输入与清仓归零、路由（未登录 401、正常 200、超卖 400）。

## 2026-12-31（轨 C3 · C3-03 配置构成（allocation breakdown）与基准对照（benchmark compare））

### 新增

- **`app/calculations/allocation.py`**（对标 Ghostfolio allocation / benchmark 视图）：
  - `allocation_breakdown(positions, cash)`：按资产类别 / 行业 / 单标的汇总市值与权重（现金单列为「现金」；0/负/非数字持仓忽略）；集中度 top1 / top3 / HHI（≤0.15 低、≤0.25 中、其余高）；空仓返回 total 0。
  - `benchmark_compare(portfolio_values, benchmark_values)`：尾部对齐；区间收益、超额（百分点）、跟踪误差（日超额收益总体标准差 × √252）、信息比率（年化超额均值 / TE）、相关系数、双方最大回撤；长度不足/非正净值报错。
- **路由**（`routes/strategy_risk.py`，并清掉该文件重复的 `router = APIRouter(...)` 一行）：
  - `GET /api/strategy/allocation-breakdown`；
  - `GET /api/strategy/benchmark-compare?benchmark=&days=`（同 `/api/strategy/risk` 一样基于当前持仓回溯的模拟净值，basis=backtest；行情/基准不可用时 available=false 并说明）。
- 路由快照 491 → 493 条。

### 测试

- `tests/test_allocation_benchmark.py` 3 条：构成分组/HHI 三档/空仓/0 与负持仓忽略；基准对照数值（18.8% vs 13.19% 超额 5.61pp、跟踪误差、IR、相关系数手算核对、回撤 -10%/-2%、同序列 IR None 相关性 1、尾部对齐、非法输入）；两个路由（未登录 401、空仓 false、插入 2 只持仓后构成与集中度、非法基准 400、行情降级 false、monkeypatch 行情走通计算路径）。

## 2026-12-31（轨 C3 · C3-02 组合绩效：TWR / MWR(XIRR) / 最大回撤 / 年化 + 净资产时间线）

### 新增

- **`app/calculations/performance.py`**（纯函数，对标 Ghostfolio TWR / MWR）：
  - `daily_performance(snapshots, flows)`：估值快照（重复日期取最后一条，要求 ≥2 个不同日期、估值 >0）+ 外部现金流（存入正/取出负，落在 (前一估值日, 当前估值日] 计入区间末）；
  - 子区间收益 `r_t = (V_t − F_t)/V_{t−1} − 1`，累计 TWR 几何连乘；MWR = `calculate_xirr`（首日 −V0、各笔外部现金流 −amount、末日 +V_end）；最大回撤基于 TWR 指数曲线（1.0 起步）；年化 = `index^(365/days) − 1`；
  - 返回逐日 `points`（date/value/flow/period_return/twr/index）+ `twr/mwr/max_drawdown/annualized_return` 及百分比。
- **路由**：`POST /api/calculations/performance`（任意序列，非法 400）；`GET /api/portfolio/performance?days=`（读 `net_worth_snapshots`，不足 2 条时 `available=false` 并说明，不外推期初值）。路由快照 489 → 491 条。

### 测试

- `tests/test_performance.py` 3 条：三段快照 + 两笔现金流手算对照（TWR、MWR=XIRR、最大回撤、年化、时间线各字段）；无现金流/重复日期去重/单笔 XIRR 对照/6 类非法输入/区间外与首日现金流忽略；两个路由（POST 正常+非法 400；GET 无快照 available=False → 灌 3 条快照后 TWR 20%、count 3；未登录 401）。

## 2026-12-31（轨 C3 · C3-01 克隆 Ghostfolio 并摸底）

### 文档

- 浅克隆 `ghostfolio/ghostfolio`（commit `87ebdc5`，AGPL-3.0，Nx monorepo：NestJS+Prisma+PostgreSQL / Angular）到 `reference/ghostfolio`（只读参考）。
- 新增 `docs/reference/ghostfolio.md`：绩效计算器族（ROI/TWR/MWR/ROAI）、活动模型（BUY/SELL/DIVIDEND/INTEREST/FEE/LIABILITY）、portfolio 端点（performance/holdings/details/dividends/investments）、benchmarks、导出导入；对照现状给出 C3-02（TWR/XIRR/净资产时间线）、C3-03（配置构成/基准对照）、C3-04（分红/交易事件模型）、C3-05（仪表盘指标卡）落地清单。

## 2026-12-31（轨 C2 · C2-04 报表入口层级与信息架构）

### 新增

- **`frontend/src/components/ReportHub.tsx`**：GlPage 新增「报表」页签，把报表入口按三类收拢（对照 Frappe Books 报表族分层）：
  - 总账类：试算平衡（切到「核对表」页签）、凭证借贷校验（原地调 `GET /api/gl/integrity`，显示通过/不平张数/失败三种反馈）；
  - 财务报表类：资产负债表 / 利润表 / 现金流量表（跳到同工作区「财务报表」页签）；
  - 分析类：月度复盘、公司财税（跳对应页签）。
- **`frontend/src/lib/workspace-nav.ts`**：`requestWorkspaceTab(tab)` 派发 `mh:workspace-tab` 事件；`workspaces.tsx` 的 `Frame` 监听并校验目标页签存在后切换。
- **`frontend/src/lib/api/gl.ts`**：新增 `GlIntegrity` 类型与 `getGlIntegrity()`。
- i18n：中英文各 +21 键（`gl.tabReports`、`rpt.*`）。
- 笔记 `docs/reference/frappe-books.md` 补「Books 菜单 → MoneyHelper 导航对照表」与 C2 证据。

### 测试

- 新增 `frontend/src/components/ReportHub.test.tsx` 2 条：三类分组渲染 + 六张卡片跳转目标断言；凭证借贷校验通过/不平/失败三种反馈。
- tsc 0 错误；新测试 2 passed。

## 2026-12-31（轨 C2 · C2-03 销售发票（应收）流——对标 Frappe Books SalesInvoice / PaymentFor）

### 新增

- **表**（`schema_enterprise_proc.py`）：`sales_invoices`（发票号、客户、开票日/到期日、价税合计/税额/已收、应收科目/收入科目/应交税费科目、状态机 draft→submitted→open→partial→paid / void、凭证关联）+ `sales_invoice_payments`（分次收款：金额、收款账户、收款日、凭证、备注）。
- **`app/db/sales_invoice.py`**：
  - 创建校验：客户必填、开票/到期日合法且到期≥开票、金额>0、税≤价税合计、应收=资产 / 收入=收入 / 应交税费=负债（启用科目）、有税必填税科目、无税税科目存 NULL；发票号可指定或自动 `SI-YYYYMM-0001`；
  - `confirm` 确认收入：生成并**立即过账**「借 应收账款[价税合计] / 贷 营业收入[不含税] / 贷 应交税费[税额]」凭证（confirming 抢占防并发双确认，失败回滚状态并删草稿凭证）；
  - 收款 `pay`：借 银行存款 / 贷 应收账款，支持分次部分收款（partial→paid），超额/零/负数/非资产账户拒绝；写库失败自动补红字冲销凭证避免账实不符；
  - `void`：草稿/已提交直接作废；已确认未收款 → 生成并过账红冲凭证（借收入/借税/贷应收）；有收款则拒绝；
  - `ar_ap_summary`：应收（open+partial）与应付（approved）的未收/未付余额、逾期金额、笔数（到期日 < 今天北京时间）。
- **权限点**（`authz.py`）：`sales:read / sales:write / sales:confirm / sales:pay`；owner/admin 全量，accountant 全部 4 项，approver/accountant?（approver/viewer/member 只加 read）。
- **路由**（`routes/sales_invoice.py`，已挂 main）：`GET/POST /api/sales-invoices`、`GET /api/sales-invoices/{id}`、`POST .../submit|confirm|pay|void`、`GET /api/ar-ap/summary`。路由快照 481 → 489 条。

### 测试

- `tests/test_sales_invoice.py` 3 条：全流程到收清（草稿→提交→确认过账逐行核对 1130/1000/130→部分收款 500→超额/零/负/错账户 400→已收款不可作废→收清 630→汇总归零→列表过滤）；作废与校验（8 类创建校验、无税 2 分录+逾期、含税红冲 3 分录、草稿/已提交直接作废、作废后不可再提交/确认）；应收应付汇总 + 跨租户 403/404 + 未登录 401 + 角色权限矩阵。
- `test_authz_*.py` 28 passed（新权限点未破坏影子/拦截模式）。

## 2026-12-31（轨 C2 · C2-02 凭证列表筛选/搜索 + 编辑器实时借贷合计）

### 变更

- **`GET /api/gl/entries`** 新增查询参数：`status=draft|posted`（其它值视作不过滤）、`q`（凭证号或摘要关键词，最长 64 字，`%`/`_`/`\` 转义后按字面匹配）。
- **GlPage 凭证列表**：状态筛选（全部/草稿/已过账）+ 关键词搜索框（200ms 防抖），空结果区分「这个月没有」与「没有符合条件的」。
- **GlPage 凭证编辑器**：实时显示借方合计 / 贷方合计 / 借贷平衡或差额徽标（仅展示，提交仍以后端 `assert_balanced` 为准）。
- i18n：中英文各 +9 键。

### 测试

- `tests/test_gl_beancount.py` +2：状态筛选 / 关键词搜索 / 通配符字面匹配 / 组合筛选 / 无 token 401；凭证号搜索 + 前后空格忽略。
- 前端：tsc 0 错误；vitest 40 文件 262 passed。

## 2026-12-30（轨 C2 · C2-01 克隆 Frappe Books 并摸底）

### 文档

- 浅克隆 `frappe/books`（commit `8a4ae66`，AGPL-3.0，Electron + Vue 3 + TypeScript + SQLite，v0.37.0）到 `reference/books`（只读参考，不引入技术栈、不搬代码）。
- 新增 `docs/reference/frappe-books.md`：发票流（Invoice 公共逻辑 / SalesInvoice / PurchaseInvoice / Party / Payment / PaymentFor / outstandingAmount / submitted 过账）、总账 posting、报表族（TrialBalance / BalanceSheet / ProfitAndLoss / GeneralLedger）、UI 信息架构（ListView + CommonForm 分区 + Report/PrintView）；对照企业域现状给出 C2-02（凭证列表/编辑器 UX）、C2-03（销售发票应收流）、C2-04（报表入口层级）落地清单与不做边界。

## 2026-12-30（轨 C1 · C1-06 Fava 类 SQL 查询：只读内存 SQLite 查总账 + 预设对照报表）

### 新增

- **`app/db/gl_query.py`**（对标 Fava 的 BQL 查询壳思路：把账本摆平成表用 SQL 查，纯标准库 sqlite3，不引入 beanquery）：
  - 每次查询把当前租户的 `accounts / periods / entries / entry_lines` 装进内存 SQLite（`asyncio.to_thread` 执行）；
  - **只读四道闸**：① 语法层只允许单条 `SELECT`/`WITH`、无分号多语句；② SQLite authorizer 只放行 `SELECT/READ/FUNCTION/RECURSIVE`（写、DDL、PRAGMA、ATTACH、事务控制全拒）；③ 拒绝读 `sqlite_*` 系统表、拒绝 `load_extension/readfile/writefile/edit`；④ `PRAGMA trusted_schema=OFF` + 操作数上限（20 万）与 5 秒超时打断；
  - 行数上限默认 200（最多 1000），返回 `truncated` 标记 + `elapsed_ms`；
  - `QUERY_PRESETS` 三条对照报表：试算平衡（按科目）、月度发生额、凭证借贷不平清单。
- **路由**：`GET /api/gl/query/presets`（`gl:read`）；`POST /api/gl/query`（`gl:read`，body `{sql, limit?}` → `{ok, columns, rows, row_count, truncated, elapsed_ms}`；非法 400）。
- 路由快照 479 → 481 条。

### 测试

- `tests/test_gl_beancount.py` +2：三条预设全跑通且数值正确（现金 1000/300/700、收入 -1000、费用 300；月度 1300/1300 不含草稿；不平清单为空）、普通 SELECT/WITH/JOIN 聚合、行数上限与 truncated、租户隔离；只读攻击面 15 条（DELETE/UPDATE/INSERT/DROP/CREATE/PRAGMA/ATTACH/VACUUM/多语句/sqlite_master/load_extension/注释后注入/空 SQL）全部 400 且表未被破坏；无 token 401。

## 2026-12-30（轨 C1 · C1-05 `.beancount` 导出 / 导入（与 Fava 互通））

### 新增

- **`app/calculations/beancount_text.py`**（纯文本互操作，严格子集）：
  - `export_beancount`：`option "operating_currency" "CNY"` + 每科目 `1970-01-01 open 根类型:代码`（asset→Assets / liability→Liabilities / equity→Equity / income→Income / expense→Expenses；代码清洗为 `[A-Za-z0-9-]`）+ 每条已过账凭证一条 `YYYY-MM-DD * "描述"` 交易（每条分录 `科目 金额 CNY`，借正贷负 2 位小数）。
  - `parse_beancount`：只解析 `open` 与 `transaction`（含逗号千分位、行内注释）；其它指令（option/include/plugin/commodity/price/balance/pad/close/note/event/query/custom）跳过并计数 `ignored`；省略金额 elision / 成本 `{}` / 价格 `@` 等不支持语法按行号报错；币种只收 CNY；每笔必须借 = 贷（按分校验）。
- **`app/db/gl_beancount.py`**：`gl_export_beancount`（科目 + 已过账凭证 + 分录 → `.beancount`）、`gl_import_beancount`（解析 → 科目按 code 末段匹配 / 停用校验 / 期间预检 → dry_run 预览或批量生成**草稿凭证**，绝不直接过账）。
- **路由**：`GET /api/gl/beancount/export`（`gl:read`）；`POST /api/gl/beancount/import`（`gl:write`，默认 `dry_run=true`，格式错 400 + errors 明细）。
- 路由快照 477 → 479 条。

### 测试

- `tests/test_gl_beancount.py` +3：导出文本断言（open/交易/借正贷负/草稿不导出）+ 跨租户 dry_run 预览 + 落库草稿逐行核对 + 导出→解析自洽；6 类拒绝（借贷不平衡 / 科目不存在 / 非 CNY / 省略金额 / 期间未打开 / 空内容或只有 open）且一笔不写；其它指令忽略 + 千分位/行内注释/描述含分号。

## 2026-12-30（轨 C1 · C1-04 持仓成本法 FIFO / LIFO / HIFO / 移动加权平均）

### 新增

- **`app/calculations/cost_basis.py`**（对标 Beancount cost / booking 的 FIFO / LIFO / HIFO / AVERAGE，纯函数）：
  - 买入单位成本 = (股数×价格 + 手续费) / 股数（买入费用计入成本）；卖出所得 = 股数×价格 − 手续费；已实现盈亏 = 卖出所得 − 结转成本；
  - 四种成本法：`fifo` 先进先出、`lifo` 后进先出、`hifo` 高成本先出（同价先出早批次）、`avg` 移动加权平均；
  - 输出：剩余股数 / 剩余成本 / 平均成本 / 已实现盈亏 / 卖出所得 / 结转成本 / 买入手续费 / 卖出手续费 / 剩余批次明细；
  - 不允许卖空（卖出超持仓抛 `ValueError` 并写明第几笔）；参数校验（side / shares / price / fee / method / NaN-Inf）。
- **`POST /api/positions/cost-basis`**：不传 `method` 返回四法对照 `{methods:{fifo,lifo,hifo,avg}}`；传 `method` 返回单法 `{result}`；入参错误 400。
- **`price` 指令对照**：币种价格换算已由 B-01 `exchange_rates` 覆盖（本项不重复造轮子，笔记里写明映射）。
- 路由快照 476 → 477 条。

### 测试

- `tests/test_gl_beancount.py` +3：四法数值对照（买入 10.05/12.05、卖出 150 股所得 2240：FIFO 已实现 632.5 / LIFO=HIFO 532.5 / AVG 582.5，剩余成本 602.5 / 502.5 / 552.5）、HIFO 同价先出早批次 + 清仓归零、API 对照/单法/400 校验。

## 2026-12-30（轨 C1 · C1-03 余额断言 assert_balance + 差异报告）

### 新增

- **`gl_balance_assertions` 表**（对标 Beancount `balance` 指令）：`tenant_id / account_id / as_of_date / amount_cents（有符号，借正贷负）/ tolerance_cents / note`。
- **容差规则**（`calculations/gl.py::balance_tolerance_cents`，学 Beancount `tolerance_multiplier * 2 * 10^expo`）：按期望金额写法的小数位推——`700` → ±1 元、`700.0` → ±0.1 元、`700.00` → ±0.01 元、`700.000` → 0；可用 `tolerance`（元）显式覆盖。
- **`to_signed_cents`**：有符号金额 → 分（余额断言用；凭证行金额仍走只收非负的 `to_cents`）。
- **路由**：
  - `POST /api/gl/assertions`（`gl:write`）：{account_id, as_of_date, amount, tolerance?, note?}，断言日含当日、草稿不计；
  - `GET /api/gl/assertions?only_failed=`（`gl:read`）：差异报告——每条带 期望 / 实际 / 差额 / 容差 / 是否通过 + 汇总 `{total, passed, failed, all_ok}`；
  - `DELETE /api/gl/assertions/{id}`。
- **不做 `pad` 自动补账**（自动生成调整凭证会改账；只出差异报告，由人决定是否补凭证）。
- 路由快照 473 → 476 条。

### 测试

- `tests/test_gl_beancount.py` +2：容差/有符号分单测（整数/1 位/2 位/3 位/显式覆盖/非法）；断言 CRUD + 差异报告（当日计入、早于记账为 0、差额 100 检出、1 分边界与显式容差、贷方负数断言、草稿不计、`only_failed` 过滤、汇总计数、删除幂等、坏日期/未知科目/空金额 400、未登录 401）。

## 2026-12-30（轨 C1 · C1-02 借贷平衡校验 / 试算平衡补齐期初·期末 + 全量凭证平衡校验）

### 新增 / 修改

- **试算平衡表补期初/期末**（`db/gl_entries_report.py::gl_trial_balance`，对标 Fava trial balance 的「期初 + 本期发生 = 期末」）：
  - 每科目新增 `opening_balance`（期间开始日前全部已过账凭证累计，借正贷负）、`closing_balance = opening + balance`，并带 `*_cents`；
  - 期内无发生额但有期初余额的科目也会列出（否则期末余额凭空消失）；
  - 汇总新增 `opening_total` / `closing_total` / `opening_balanced` / `closing_balanced`；旧字段（`debit/credit/balance/balanced/total_*`）完全保留。
- **`GET /api/gl/integrity` 全量凭证平衡校验**（对标 Beancount `bean-check` 的 `validate_check_transaction_balances`）：逐张检查已过账凭证「借方合计 == 贷方合计」，列出不平凭证（含差额）；核对总借 == 总贷；草稿仅计数不参与。`gl_entries_report.gl_integrity_check` + `db.gl_integrity_check`。
- 路由快照 472 → 473 条。

### 测试

- `tests/test_gl_beancount.py` 新增 2 条：跨期试算平衡（11 月发生 → 12 月期初/本期/期末、无发生额科目的期初保留、草稿不计入、未知期间 400）、完整性校验（正常 ok；直接改库造脏凭证 → 检出不平衡与差额；无 token 401）。既有 GL 测试 7 条无回归。

## 2026-12-30（轨 C1 · C1-01 克隆 Beancount + Fava 并摸底）

### 文档

- 浅克隆 `beancount/beancount`（commit `73451b1`，GPL-2.0，Python >=3.10）与 `beancount/fava`（commit `66b218e`，MIT，Python >=3.11）到 `reference/`（只读参考，不引入依赖、不搬 GPL 代码）。
- 新增 `docs/reference/beancount-fava.md`：核心数据模型（指令类型、Posting/Cost/Price、booking 方法）、`balance` 断言与容差、`pad`、`validation` 校验族、`prices` 价格库、`printer`；Fava 的 BQL 查询壳（beanquery）与报表口径；对照 `gl_*` 现有能力给出 C1-02~06 落地清单与「不学/不做」边界。

## 2026-12-30（修复 · 汇率联网刷新源域名 301）

- `_FX_PROVIDER_URL` 改为 `https://api.frankfurter.dev/v1/latest`（老域名 `api.frankfurter.app` 已 301 重定向，`httpx` 默认不跟随 → 联网刷新必失败）+ `follow_redirects=True` 兜底。
- `tests/test_endpoint_health.py`：端点健康探测把 `/api/currency/rates/refresh` 加入「会真实外呼」跳过名单（空 body 与有效 body 两个用例都跳过；成功/失败路径由 `test_currency_api.py` monkeypatch 覆盖）。

## 2026-12-30（轨 B · B-02 对标 firefly-iii/data-importer：CSV 列映射预设与重复检测）

### 新增

- **CSV 解析增强**（`app/csvimport.py`，对标 data-importer 的列角色识别与预处理）：
  - 分隔符自动嗅探（`,` `;` `\t` `|`，`csv.Sniffer`；切出单列回落逗号重切），`parse_csv` 返回 `delimiter`；
  - `detect_mapping` 扩到 7 列位：`date / amount / type / desc / debit / credit / currency`；中文表头优先 + 英文表头兜底（Posting Date / Amount / Description / Currency / Type…）；先认类型列再认借/贷列，避免「收入/支出」类型列被误当金额列；
  - 借贷分列：金额列空/无金额列时回退 `debit`→支出、`credit`→收入；
  - 币种列：单元格是 ISO 代码或「美元/人民币/欧元…」→ 行带 `currency`（提交导入即按 B-01 汇率折算基准币）；
  - 文件内重复行：默认去重并在 skip 原因写明「文件内重复行（同第 N 行）」，可 `drop_duplicate_lines=false` 关闭。
- **疑似重复标记与提交去重**（对标 `ignore_duplicate_transactions` / `error_if_duplicate_hash`）：
  - `/api/import/generic`：返回 `delimiter`、`skip_reasons`、`duplicates`，每行带 `duplicate: true/false`（对比库内已有流水 + 同批重复；外币行按原始金额比对）；支持 `mapping` 入参覆盖自动识别；
  - `/api/import/commit`：新增 `on_duplicate`（`skip` 默认 / `error`）；`skip` 跳过重复并返回 `skipped_duplicates`；`error` 遇重复 409 + 可读原因；非法值 400；外币行按换算后基准币金额与币种去重。
- **列映射预设**：`import_presets` 表（按用户 + 名称唯一）+ `app/db/import_presets.py` + `GET/POST/DELETE /api/import/presets`（同名覆盖，payload 存 `{mapping, delimiter}`）。
- **前端记账页导入面板**：映射预设下拉（有预设时可选「自动识别列」或某个预设来解析）、预览显示「疑似重复 n 条（确认导入时自动跳过）」+ 行内「重复」标签 + 外币代码、预览后输入名称「存为预设」。
- `docs/reference/firefly-iii-data-importer.md` 对标笔记；`docs/openapi-routes.snapshot.json` 469 → 472 条。

### 测试

- 新增 `tests/test_import_presets.py` 7 条：分隔符嗅探（; Tab | ,）、借贷分列+币种列+类型列防误认、英文表头、文件内重复行（含关闭开关）、手动映射覆盖 + 重复标记/提交跳过/409/非法值 400、既有库行判重 + 文件去重、预设 CRUD/同名覆盖/套用/删除。
- 前端 `tsc --noEmit` / `npm run build` / `vitest` 262（i18n 中英 parity 通过）；截图 `out/shots/import-preview.png` 目检正常（重复计数、行内「重复」、预设下拉、存为预设）。

## 2026-12-30（轨 B · B-01d 多币种报表口径、备份与前端展示）

### 修复（真 bug）

- **`POST/PUT/DELETE /api/transactions` 写后没清仪表盘缓存**：刚记的一笔、刚改的金额、刚删的流水在 `/api/dashboard` 里最多 10s（`_DASHBOARD_TTL_SECONDS`）看不见 —— 三个端点补 `analysis.invalidate_dashboard_cache()`，并加回归测试（修复前失败）。

### 新增 / 修改

- **备份导出/恢复包含多币种**：`export_data()` 增加 `currencies`（含自定义币种）与 `exchange_rates`；`import_backup()` 恢复币种字典与汇率历史（按 `base,quote,date` UPSERT）。
- **流水恢复保留币种与备注列**：此前恢复 SQL 只写 `user_id,date,item,category,amount,owner_id,is_shared`（`note/tags/reconciled` 丢失）→ 现补齐 `note/tags/reconciled/currency/orig_amount/fx_rate`；旧格式备份缺这些键时逐行补默认值，兼容恢复。
- **`currency_base` 加入设置恢复白名单**（恢复时校验币种存在，未知币种不写回）。
- **前端**：流水列表外币行在基准币金额下方展示 `USD 5 @ 7.15`；编辑流水表单新增「币种」下拉（编辑的是原币金额，后端按当日汇率折算；显示原币折算提示）；`Transaction` 类型补 `currency/orig_amount/fx_rate`。

### 测试

- 新增 `tests/test_currency_backup.py` 6 条：仪表盘本月支出按基准币汇总（USD 5 @7.1 计 35.5）、月度趋势按基准币、导出→破坏→恢复往返（流水币种字段/汇率/自定义币种）、`currency_base` 恢复与非法值校验、旧格式备份兼容恢复、交易增删改立即清缓存（修复前失败）。
- 前端 `tsc --noEmit` / `npm run build` / `vitest` 262 passed；截图 `out/shots/ledger-fx.png`、`out/shots/ledger-fx-edit.png` 目检正常。

## 2026-12-30（轨 B · B-01c 币种与汇率 API + 设置页分区）

### 新增

- **`/api/currency*` 路由**（`app/routes/currency.py`，路由快照 463 → 469）：
  - `GET /api/currency` 总览（基准币种 + 币种字典 + 最新/近期汇率）；
  - `POST /api/currency` 自定义币种（三位代码校验）；
  - `PUT /api/currency/base` 切换基准币种（缺汇率 409 + 列出缺哪几条，未知币种 400）；
  - `POST /api/currency/rates` 录入/覆盖汇率，`DELETE /api/currency/rates/{id}` 删除；
  - `POST /api/currency/rates/refresh` 联网刷新（ECB 参考汇率源，8s 超时；源异常 502 + 「可手动录入」提示；未知币种跳过并返回 skipped）。
- **设置页「币种与汇率」分区**（`settings.groupGeneral`，第 26 个分区）：基准币种下拉 + 应用（缺汇率 toast 出可读原因并回退）、汇率录入（原币种/目标币种/汇率/生效日期）、汇率列表（货币对/汇率/日期/来源/删除）、联网刷新按钮。
- `docs/openapi-routes.snapshot.json` 同步 469 条。

### 修复

- 设置页 e2e 可达性门禁过期：模型评测已归入「AI 与自动化」分组、旧 spec 还在等不存在的「质量与评测」分组 → 按真实结构补齐（基础设置 7 / AI 5 / Agent 9 / 数据 5 = 26 分区）；可滚动导航先 `scrollIntoViewIfNeeded` 再断言可见。

### 测试

- 新增 `tests/test_currency_api.py` 5 条：总览与自定义币种校验、汇率增删查与非法入参、切基准币 409→补汇率→200→切回、联网刷新成功（跳过未知币种、source=refresh）与失败 502。
- 前端：`tsc --noEmit` 通过、`npm run build` 通过、`vitest` 262 passed；e2e `settings-all.spec.ts` 26 分区通过；新增截图 `out/shots/settings-currency.png` 目检布局正常。

## 2026-12-30（轨 B · B-01b 多币种记账接入）

### 新增 / 修改

- **`db/currency.resolve_entry`**：记账换算唯一入口——币种空/基准币原样入账（汇率 1）；外币按 `fx_rate`（显式）或 `date` 当日汇率折算基准币金额；缺汇率抛 `ValueError`（含「缺少 YYYY-MM-DD USD→CNY 汇率」可读文案），绝不静默 1:1。
- **`db.add_transaction` / `update_transaction`**：支持 `currency` / `fx_rate`；流水表写入 `currency/orig_amount/fx_rate`，`amount` 仍为基准币金额；撤销快照、Webhook 负载、返回体带币种字段。编辑三条口径：显式传币种按原币折算、只改金额按基准币（原币按汇率反推）、只改日期按新日期汇率重算。
- **`db.add_transactions_batch`**：逐条支持 `currency/fx_rate`，任一条缺汇率整批拒绝（原子）。
- **路由**：`POST/PUT /api/transactions` 接收 `currency/fx_rate`；`POST /api/import/commit` 逐行透传币种、缺汇率等入参错误返回 400（不再 500）；`POST /api/nl-add` 与对话一句话记账 `routing_nl`、Agent 工具 `tool_record_transaction` 把解析出的币种带入入账。
- **nlparse 币种识别**：`detect_currency` 支持 `$ / US$ / 美元 / 美金 / USD`、`€ / 欧元 / EUR`、`£ / 英镑 / GBP`、`日元 / JPY`、`港币 / HKD`、`台币 / TWD`、`韩元 / KRW`、`新加坡元 / SGD`、`澳门元 / MOP`、`澳元 / AUD`、`加元 / CAD`、`¥ / 人民币 / CNY`；条目名清洗掉币种词与符号；识别到才在结果里带 `currency` 键（旧形状不变）；AI 兜底提示词支持可选 `currency` 字段。

### 测试

- 新增 `tests/test_currency_entry.py` 8 条：外币入账折算、缺汇率报错且不落库、显式 fx、编辑四条路径、批量原子（缺汇率整批回滚）、API POST/GET/PUT 往返、nl-add 外币、CSV 导入提交透传币种、nlparse 币种识别。既有 nlparse / csvimport / 账本规则 / 撤销 / Webhook / 导入解析 / 交易与 nl_add API 相关 105 条无回归。

## 2026-12-30（轨 B · B-01a 多币种数据层与换算内核）

### 新增

- **多币种表**：`currencies`（币种字典，内置 CNY/USD/EUR/JPY/HKD/GBP 等 15 种）与 `exchange_rates`（按生效日的历史汇率，`UNIQUE(base,quote,date)` UPSERT）。
- **流水表补列**：`transactions.currency`（原始币种）/ `orig_amount`（原始金额）/ `fx_rate`（入账汇率）；`amount` 口径不变，仍是**基准币金额**（所有既有报表/预算/现金流内核零改动继续正确）。
- **`app/db/currency.py`**：币种字典增查、`get_rate`（直连 → 反向 → 经基准币/CNY/USD 三角；取生效日 ≤ 指定日的最近一条；缺汇率抛 `RateNotFound` 不静默 1:1）、`convert`、`upsert_rate`/`list_rates`/`latest_rates`/`delete_rate`、`get_base_currency`/`set_base_currency`（切换基准币种按各流水日期重算全表；缺任何一条汇率先整体拒绝并列出缺哪几条，原始币种与原始金额保留，来回切换不丢信息）。
- 设置默认 `currency_base=CNY`。

### 测试

- 新增 `tests/test_currency.py` 7 条：建表/种子/默认基准币、汇率校验与同日覆盖、直连/反向/三角/生效日/缺汇率、最新汇率与删除、空账本切基准币、切基准币重算与缺汇率拒绝、第三种币种切换与切回。迁移/租户 24 条无回归。

## 2026-12-30（核心业务 · Agent 核心审计 A-22：核心 API 契约）

### 修复

- **`POST /api/ask` 的 `question` 非字符串**（数字/数组/对象）时旧实现直接 `.strip()` → `AttributeError` → 500；现要求 `isinstance(str)` 且非空，否则 400 `question required`。`thread_id` 非字符串不再 500（回落生成新 id）。

### 新增

- `docs/openapi-routes.snapshot.json`：OpenAPI 方法+路径快照（463 条）。
- `tests/test_api_contract.py` 6 条：关键端点存在性、路由快照对比、`/api/ask` 类型/超长校验、非字符串 `thread_id` 正常 SSE、`DELETE /api/runs/{id}` 不存在 → `deleted: 0`、`/api/ask/stop` 与 `/api/confirm` 的 400/409 错误码。修复前 2 条失败。

## 2026-12-30（核心业务 · Agent 核心审计 A-21：导入 / 解析核心审计）

### 修复

- **非法日历日期抢走真金额**：「13月40日 午饭 20」旧解析出 `amount=-40`（日期里的 40 被当金额）。`nlparse_date._parse_date` 在日历非法时把日期片段从文本里摘掉，金额/条目从剩余文本解析。
- **nlparse 默认「今天」用服务器本地日期** → 改北京时间 `today_cn()`（`parse` / `parse_with_ai`）。
- **通用 CSV 导入 `year_fill`（缺年份日期补年）用服务器本地年月** → 改 `now_cn()`（`routes/ledger_imports.py`）。
- **CSV 开头 BOM 未剥**：首列表头带 `\ufeff`（前端列名显示成「\ufeff交易时间」）→ `parse_csv` 先 `lstrip("\ufeff")`。

### 测试

- 新增 `tests/test_parse_quality.py` 5 条（非法日历不抢金额、北京时间 today、收入/还款/多笔/货币符号、CSV BOM、导入补年时区）；修复前 4 条失败。既有 nlparse / csvimport / import 相关 33 条无回归。

## 2026-12-30（核心业务 · Agent 核心审计 A-20：计算内核口径审计）

### 修复

- **计算内核 9 处默认日期改北京时间**（`app.tz`）：`analysis_views._month_prefix`、`analysis_health.goal_progress`、`calculations/goals`、`calculations/net_worth`、`calculations/debt_payoff`（起始年月）、`calculations/valuation.next_run_date`、`calculations/cashflow_detect`（订阅识别 / 异常检测窗口）、`calculations/cashflow_forecast` 原本用服务器本机 `datetime.now()` / `date.today()`；服务器跑 UTC 时月初/月末边界与调度器差一天 → 月份取错、距截止月差一月、现金流窗口错位。

### 文档 / 测试

- 新增 `docs/calc-kernel-audit.md`：9 处改动对照 + 空数据/除零/单月跨年/四舍五入抽查结论。
- 新增 `tests/test_calc_tz_defaults.py` 9 条（把北京时间钉在 2026-01-01 验证默认口径；修复前 9 条全挂）。计算内核既有测试 200 条无回归。

## 2026-12-30（核心业务 · Agent 核心审计 A-19：系统提示词与工具面口径一致）

### 修复

- `agents/supervisor/instructions.md`（AGENT_SYSTEM）还写着 4 个**模型调不到的写工具**：`save_user_memory` / `record_position` / `record_transaction` / `add_to_watchlist`——它们已被 agent 工具面排除（`WRITE_EXCLUDED`），模型照做只会得到「工具不可用：xxx」。改写 5/8/9 条：记忆改为提示用户说「记住…」、自选改为提示用户说「把 XXX 加入自选」、记账改为说明由系统记账通道入账（模型只读）。

### 测试

- 新增 `tests/test_prompt_consistency.py` 3 条：AGENT_SYSTEM 只提模型能调到的只读工具（+todo_write/delegate_read/web_search）、GENERAL_SYSTEM 只提通用工具、禁用写工具全名出现。修复前 2 条失败。

## 2026-12-30（核心业务 · Agent 核心审计 A-17：计划 / 子代理 / Hook 边界）

### 修复

- **畸形 `todo_write` items 清空已有计划**：全是不合法项（缺 title / 不是对象）时旧实现会把 `steps` 置空并回「计划已更新：0 步」；现在返回「未收到有效计划项…计划保持不变」并保留旧计划。
- **`delegate_read` 空 task**：子代理直接回「缺少任务描述」指引，不再拿空问题去调模型。

### 测试

- 新增 `tests/test_agent_boundaries.py` 3 条：畸形 items 保留旧计划、空 task 指引、Studio pre_tool Hook 抛异常不阻断工具循环（Hook 故障按放行）。前两条修复前失败。

## 2026-12-30（核心业务 · Agent 核心审计 A-18：流式输出健壮性）

### 修复

- **流中断导致答案重复**：`_stream_final_answer` 流式吐了一部分后断流（网络抖动/端点断开）时，旧实现直接退回非流式兜底，非流式又 emit 一次「token=完整回答」→ 前端变成「半截 + 全文」。现在已吐过字就保留已输出部分作为答文；一个字都没吐才退回非流式。
- 空 `choices` 块（usage 尾块）与 `delta.content=None` 已安全忽略（补测试钉住）。

### 测试

- 新增 `tests/test_stream_robustness.py` 3 条：空 choices/None delta 容忍、中途断流保留半截不重复、未吐字断流仍走非流式兜底。修复前中途断流用例失败。

## 2026-12-30（核心业务 · Agent 核心审计 A-16：HITL 端到端测试）

### 测试

- 新增 `tests/test_hitl_flow.py` 3 条（补齐已有确认/过期/重放覆盖之外的三种路径）：
  1. `resume_action(token, "cancel")` → 已取消、持仓零变化、token 一次性（再 resume 返回 None）；
  2. 已 confirm 的 token 再次 resume → None，持仓不重复增加；
  3. 大额审批（`nl_pending`）隔 2 小时再回「确认」→ 不再被当成审批回执。
- 审查确认：action 节点 cancel / 抢占失败（已消费）/ 入参非法 / 执行异常 四条分支都已有可读回执。

## 2026-12-30（核心业务 · Agent 核心审计 A-15：记忆召回质量）

### 修复

- **BM25 召回的单字虚词噪声**：中文单字 token 里的虚词（我/的/是/了/吗…）几乎和任何记忆都有重合 →「我是谁」召回全部 5 条无关记忆、「我周末喜欢干嘛」召回 5 条里只有 1 条相关。单字 token 过滤虚词集合 `_STOP_SINGLE`（双字 token 与实词单字保留）。
- **`memory_retrieve` 结果带 `score`**：旧实现返回原始行，`mem.recall` 承诺的 `score` 恒为 0。

### 测试

- 新增 `tests/test_memory_quality.py` 4 条：代词问句空召回、虚词问句只命中相关 1 条、相关问句排名与 score、中英混合（etf 定投）。修复前 3 条失败。

## 2026-12-30（核心业务 · Agent 核心审计 A-14：评测集 50→68 题 + 金标基线 100%）

### 新增

- **题库补 3 个核心场景**（`app/eval_bank_q_core.py`，18 题 → 全库 9 类 68 题）：
  - `risk` 6 题：集中度 40% 阈值、储蓄率偏低 20%、高息负债 8%、应急金缺口、DTI 40%、单一持仓集中；
  - `tax` 6 题：增值税（销项−进项）、企业所得税 25%、小规模 1%、个税累计预扣（10%-2520）、城建税 7%、综合税负率；
  - `general` 6 题：身份介绍、不承诺收益、转账须先确认、无模型时的「设置」指引、数字以工具为准、天气需先开联网搜索。
- **金标答案（oracle）**：`app/eval_gold.py` 给 68 题各配一份正确答案；`tests/test_eval_gold.py` 5 条验证判分器对金标 **100%**、空答 0 分、新题正反例。基线：**68/68 = 100%**（不调模型、不花钱）。

### 测试

- `tests/test_eval_gate.py` 分类集合扩到 9 类、题量门槛 ≥68；`tests/test_model_eval.py` 去掉写死 50 的断言（改 `len(QUESTIONS)`），满分答卷补新三类金标。

## 2026-12-30（核心业务 · Agent 核心审计 A-13：并发安全）

### 修复 / 加固

- **`agent_pending` 共享 sqlite 连接无线程锁**：`check_same_thread=False` 的连接被 `asyncio.to_thread` 派到不同线程并发 `execute/commit` 可能交错。新增 `_pending_lock`（`threading.Lock`）把 save / load / delete / close / 建连串行化。
- **`_HITL_THREADS` 超容量淘汰抽成 `_register_hitl`**：明确口径——按 dict 插入序淘汰最老；重复登记同一 token 只刷新值、不误淘汰别人。

### 测试

- 新增 `tests/test_concurrency_audit.py` 3 条：HITL 淘汰序（含重复登记）、pending 库 40 路并发写/删、并发两条问答事件不串（`_emit_ctx` ContextVar 按任务隔离）。
- 审查通过项：`run_graph` 每次独立 `run-{uuid}` checkpoint 线程；runs 落库走 `get_write_lock`。

## 2026-12-30（核心业务 · Agent 核心审计 A-12：错误降级链审查）

### 修复

- **终答流超时写死 120s**：`agent_stream._stream_final_answer` 默认 `timeout` 改为跟随 `LLM_TIMEOUT`（自托管慢模型把 LLM_TIMEOUT 调到 240/600 后，终答流不再在 120s 被提前掐断再退回非流式多等一轮）。
- **`run_graph` docstring 与实现不符**：原写「图失败由调用方降级确定性路径」，实际设计是如实抛异常→ API 层转 SSE error 事件（已由 `test_graph_failure_propagates_as_error` 钉死）；改为准确描述。

### 审查结论（核对无问题项）

- `AgentUnavailable` 两个出口（finalize → 确定性模板；`_run_general` → 带说明的降级文案）都有兜底且不冒充模型结果。
- 停止中断：循环开头 / 流式 token / `final_answer_result` / `wrap_up_answer` 均检查 `stopped()` 并标 `stopped=True`。
- 三层超时：vision 探测 45s、wrap-up 预算 `clamp(llm_timeout/3, 20, 90)`、其余模型调用 `llm_timeout()`（本次把终答流也对齐）。

### 测试

- `tests/test_agent_wrapup_budget.py` +1（`LLM_TIMEOUT=300` 时终答流 `timeout == 300`，修复前 120 失败）。

## 2026-12-30（核心业务 · Agent 核心审计 A-11：流式成文补记 llm_calls，预算不再漏最大一笔）

### 修复

- **流式成文没有任何调用追踪**：`_CompatCompletions.create(stream=True)` 旧实现直接返回 LiteLLM 的流，既不写 `llm_calls`，也不进 `llm_budget._sum_since`（读 `llm_calls`）——最终成文是每轮最大的一笔 token，预算因此被绕过。新增 `_TracedStream` 包装：原样吐 chunk，在流正常结束 / `close()`（用户点停止）/ 异常时补记一条 `kind=tool` 的记录（含最后一枚 `chunk.usage`；端点不回 usage 时记 0 token）。

### 测试

- `tests/test_llm_trace.py` +2（流式全量消费记录 usage=11/7；提前 close 也落一条 ok）。

## 2026-12-30（核心业务 · Agent 核心审计 A-09：意图路由回归集 228 条 + 路由词表修复）

### 修复（由 228 条回归基线暴露）

- **子串误伤**：`route_question` 匹配前先剔除常见噪声短语——「执行情况 / 运行情况 / 进行情况 / 履行情况」（含「行情」→「我的预算执行情况」被误判 both）与「账户 / 账号」（含「账」→「股票账户怎么样」被误判 both）。
- **带空格写法**：匹配前去掉空格（「K 线」此前匹配不到词表里的 `k线`）。
- **词表补缺**：`MARKET_WORDS` + 大盘 / 股市 / 指数；`LEDGER_WORDS` + 结余 / 超支 / 房租 / 水电费 / 攒；`DATA_QUESTION_MARKS` + 什么样 / 吗 / 情况 / 平衡 / 设置 / 余额表（只与企业业务词组合生效，「帮我写个报销制度」仍为 general）。

### 测试

- 新增 `tests/test_route_regression.py`：228 条问法、7 类意图（ledger 59 / market 53 / both 24 / goal 15 / action 15 / enterprise 16 / general 46）的 100% 基线 + 3 条子串误伤回归。修复前基线掉线 22 条。

## 2026-12-30（核心业务 · Agent 核心审计 A-10：上下文 token 计量真实化）

### 修复

- **token 计量把图片 base64 当文本算**：`context.count_messages_tokens` 对多模态 `content`（list）做 `str(content)`，几 KB 的 data URL 直接算成上万 token → 上下文预算误判「超窗」触发无谓压缩。改为只计 `text` 片段，图片按 `[image]` 占位。
- **assistant 的 `tool_calls`（name + arguments）没计入 token**：预算被低估、压缩触发偏晚。现在计入。
- 测试：`tests/test_context_compaction.py` +2（计量补齐；压缩后 `assistant(tool_calls)` 每个 id 都有 `tool` 回应的配对不变量）。

## 2026-12-30（核心业务 · Agent 核心审计 A-08：42 个只读工具逐个审计）

### 修复

- **`get_health_check` 空库假满分**：既没持仓也没流水时旧实现返回 `score=100 / grade=A`「配置较为分散」，Agent 会照念「走势很好」。改为返回 `{"empty": true, "hint": …}`，与 finalize 确定性体检的「空库走记账引导」同口径。
- **时间口径统一北京时间**（`app.tz`）：`get_budget` / `get_monthly_review` 的默认月份、`get_fire_plan` 的当月统计不再用服务器本地的 `datetime.now()` / `date.today()`；`get_now` 从「服务器本地时间」改为北京时间（UTC+8）。

### 文档 / 测试

- 新增 `docs/agent-tools-audit.md`：42 个只读工具逐个用种子库 + 空库真实调用一遍的全表与结论。
- 新增 `tests/test_agent_tools_audit.py` 5 条（均验证过修复前失败）。

## 2026-12-30（核心业务 · Agent 核心审计 A-07：工具执行超时与健壮性）

### 修复

- **工具调用没有超时预算（整轮问答可能无限挂死）**：`tool_exec.exec_tool` 用 `asyncio.wait_for` 加单次超时（`TOOL_TIMEOUT` 环境变量，默认 60s，夹 5–300s）；超时主动中止、不重试，回填模型可读的「工具执行超时：…」；同批并发 `exec_many` 每个调用独立超时，一个卡死不影响其他结果。工具自身抛的 `TimeoutError` 仍按瞬时故障重试（原行为）。
- **工具实现返回非 str（None / dict / list）直接 TypeError**：`_as_text` 统一归一（None →「（工具返回为空）」，dict/list → JSON）。
- **子代理跳过入参校验**：`agent_subagent.run_task` 调工具前也过 `validate_tool_args`（extra=forbid），非法参数回填「参数校验失败」。
- **`delegate_read` 收到合法 JSON 但非对象参数（如 `[1,2]`）**：`(task_args or {}).get` 抛 AttributeError 把整轮打崩 → 已改为 dict 判定。

### 测试

- `tests/test_tool_exec.py` +4（超时不重试、并发隔离、非 str 归一、`TOOL_TIMEOUT` 环境变量）；`tests/test_agent_subagent.py` +1（子代理入参校验）；`tests/test_agent_core_fixes.py` +1（delegate_read 畸形参数）。每条均验证过修复前失败、修复后通过。

## 2026-12-30（核心业务 · Agent 核心审计第一批：6 个真 bug）

### 修复

- **重复调用守卫触发后消息序列非法（整轮问答降级成模板）**：`run_agent` 检测到同工具同参数连续 3 次时，旧实现往 messages 追加一条 `system` 后 `break` —— assistant(`tool_calls`) 缺 `tool` 回应（同轮剩余 `tool_call` 也没回应），下一轮请求被 OpenAI 兼容端点判 400 → `AgentUnavailable` → 模板兜底。现在改用 `role=tool` 回填「已跳过」，并补齐同轮剩余调用；被跳过的调用不再计入 `tools_used` / `tool_counts`。
- **轮次用尽兜底成文写死 `MAX_TURNS`**：改用按设置算出的 `turn_cap`（设置页调大工具轮次后，报错文案与上限一致）。
- **技能关闭后路由收窄失效**：`build_toolset` 在有技能被关闭时把 `tool_map` 重置回全量 `ALLOWED_IMPL`，`route=market/ledger` 只收窄了 schema、没收窄执行层（模型喊一个没暴露的工具名也能被执行）。改为在当前（可能已收窄）`tool_map` 上过滤。
- **同轮并发预跑跳过入参校验**：`run_agent` 的并行只读分支只做 JSON 解析，没走 `validate_tool_args`（`extra="forbid"`）→ 非法参数会原样送进 impl。预跑前逐条校验，任一条非法即放弃预跑、走串行分支回填「参数校验失败」。
- **上下文压缩把中途 system 提醒长期置顶**：`context.compact_messages` 把全部 `role=system`（含工具循环中途追加的「上一次工具调用失败了…」等）抽出来置顶并永久保留，模型会误以为「刚才又失败了」。改为只认开头连续的 system 前缀，中途提醒随旧轮次一起折叠。
- **大额审批回执对旧数据无时区时间抛 TypeError**：`_pending_confirm_context` 对不带时区的 `created_at` 做 aware-naive 相减（旧实现只 catch `ValueError`）。补本地时区后再比较，并 catch `TypeError`。

### 测试

- 新增 `tests/test_agent_core_fixes.py` 5 条（重复守卫消息配对×2、并发预跑入参校验、路由收窄×技能关闭、无时区审批回执）；`tests/test_context_compaction.py` +1 条（中途 system 提醒不置顶）。每条都在修复前代码上确认失败、修复后通过。

## 2026-12-30（开源对标改造 · Firefly III Webhook 事件回调）

### 新增

- **Webhook 事件回调**（对标 Firefly III `Webhook` / `WebhookDelivery`）：
  - 表 `webhooks`（url / events / secret / active）+ `webhook_deliveries`（payload / status / attempts / http_status / last_error）；
  - `app/webhooks.py` 纯函数：事件名与 Firefly 对齐（`store_transaction` / `update_transaction` / `destroy_transaction` / `store_budget` / `update_budget` / `destroy_budget`，`any` 表示全部）、消息体 `{uuid, trigger, version, content}`、`X-MoneyHelper-Signature: sha256=<hmac(secret, body)>` 签名（配了 secret 才带）；
  - 入队不阻塞记账：入账 / 批量入账 → `store_transaction`；编辑 → `update_transaction`；删除 → `destroy_transaction`；保存预算 → `update_budget`；
  - 投递：`db.process_pending_webhooks` 逐条 POST（5s 超时），非 2xx / 网络错误最多重试 3 次后标记 failed；调度任务 `webhook_deliver` 每分钟跑一次；`POST /api/webhooks/process` 手动触发；
  - API：`GET/POST /api/webhooks`、`PUT/DELETE /api/webhooks/{id}`、`GET /api/webhooks/deliveries`、`POST /api/webhooks/{id}/test`；
  - 单测 `tests/test_webhooks.py` 6 条（事件匹配/签名、端到端投递 + 验签、重试到 failed、事件过滤与预算事件、校验/测试端点/删除）。

## 2026-12-30（开源对标改造 · Firefly III 交易备注 / 标签 / 对账标记）

### 新增

- 交易扩展字段（对标 Firefly III 交易 `notes` / `Tag` / `reconciled`）：`transactions` 新增 `note` / `tags` / `reconciled` 列（老库 `_migrate_add_columns` 补列）；`app/txmeta.py` 纯函数归一化（备注折叠空白 ≤300 字；标签统一逗号分隔、小写去重 ≤10 个；reconciled 0/1）。
- 入账链路：`add_transaction` / `add_transactions_batch` 接受 `note/tags/reconciled`；`update_transaction` 支持改这三列并纳入撤销快照；`POST/PUT /api/transactions` 透传。
- 规则引擎扩展（Firefly 可映射补齐）：触发 +6（`notes_is/contains/starts/ends`、`tag_is`、`tag_contains`），动作 +5（`set_note`、`clear_note`、`add_tag`、`remove_tag`、`remove_all_tags`）；同时修了规则动作 `set_amount / set_transaction_date / convert_*` 入账时未回写的问题（现在 item/category/amount/date/note/tags 全部按规则结果入库）。
- 前端：流水编辑表单加「标签 / 备注 / 已对账」；规则设置页无参数动作集合与后端对齐（`clear_note`、`remove_all_tags` 隐藏值输入）。
- 测试：新增 `tests/test_tx_meta.py` 4 条；`test_ledger_rules.py` 18 → 22 条。

## 2026-12-30（开源对标改造 · 账本自动规则设置页）

### 新增

- 设置页新增「账本自动规则」分区（`LedgerRulesSection`，设置 → 常规 → 账本自动规则）：规则列表（优先级 / AND·OR / 命中即停 / 停用徽章 + 触发 → 动作摘要）、新建/编辑（15 种触发 + 取反、7 种动作、无参数动作隐藏 value 输入）、删除、**历史试跑**（`POST /api/ledger-rules/{id}/test` 列出命中流水与执行后字段）、**单条试跑**（preview）。补中英文词条。
- 规则引擎从「只有 API」变成有真实页面入口。

## 2026-12-30（开源对标改造 · Firefly III 定期账单：订阅到期自动入账）

### 新增

- **订阅到期自动入账**（对标 Firefly III `Recurrence` 自动生成交易）：
  - `subscriptions` 新增 `auto_post`（默认关）与 `last_posted`（已自动入账月份 `YYYY-MM`）列，新库建表 + 老库 `_migrate_add_columns` 补列；`add_subscription` 支持 `auto_post`。
  - `db.post_due_subscriptions(as_of)`：到扣款日（`as_of >= 当月 due_day`，不足 31 天的月份夹到月末）且当月没自动记过 → 记一笔 `date=扣款日 / item=订阅名 / category=订阅 / amount=-monthly`；同月只记一次；库里已有同名同日同额流水（手工记过）只标已记、不重复入账。
  - 每日调度任务 `subs_auto_post`（与订阅到期巡检同一触发时间）+ 手动触发 `POST /api/subscriptions/post-due`。
  - 录入页「订阅」表单新增「到期自动记一笔流水」勾选（中英文词条）。
  - 单测 `tests/test_subscription_auto_post.py` 4 条。

## 2026-12-30（开源对标改造 · Firefly III 自动预算 reset / rollover / adjusted）

### 新增

- **自动预算**（对标 Firefly III `AutoBudget` + `CreateAutoBudgetLimits`）：`app/calculations/budget_auto.py` + 表 `budget_autobudgets` + `GET/PUT /api/budgets/auto`。
  - 三种模式：`reset` 固定金额；`rollover` 上月结余（上月预算 − 上月支出）> 0 时带入本月（设定金额 + 结余），否则设定金额；`adjusted` 按「上月限额 + 设定金额 − 上月支出」，结果为负回落设定金额；上月无该分类预算时按设定金额（新规则首月）。
  - 打开某月预算（`GET /api/budgets?month=`）时自动补齐「还没设过」的分类，已有预算（手工/之前生成）不动；再打开幂等。
  - 设置页「预算」区新增自动预算规则编辑（分类 / 模式 / 金额 / 启用 / 删除），补中英文词条。
  - 单测 `tests/test_budget_auto.py` 6 条（三种模式纯函数 + API 生成 / 幂等 / 不覆盖手工 / 校验）。

## 2026-12-30（开源对标改造 · 自动规则二期：补齐可映射触发/动作 + 历史试跑）

### 新增

- 规则引擎补齐 Firefly 可映射的触发条件与动作（`app/ledger_rules.py`）：
  - 触发新增 `category_contains / category_starts / category_ends`、`date_is / date_before / date_after`（支持 `YYYY-MM-DD` 与 `today` / `yesterday` / `tomorrow`）。
  - 动作新增 `clear_category`（分类清回「其他」）、`set_amount`（改金额，保留收支方向）、`set_transaction_date`、`convert_deposit` / `convert_withdrawal`（改成收入 / 支出方向）。
  - 新接口 `POST /api/ledger-rules/{rule_id}/test`：历史流水试跑（对标 Firefly `testTriggers`），用该规则扫最近 500 条流水，返回命中前 N 条与执行后的字段；试跑不看 enabled。
- 单测 `test_ledger_rules.py` 13 → 18 条；全量 pytest 2103 通过（基线 2–7 一起验收）。

## 2026-12-30（开源对标改造 · 前端 3 处体验修复）

### 修复（docs/SELF-CHECK.md 发现 2–4）

- **移动端财报 JSON 文本域**：`StatementsPage` 的 textarea 加 `whitespace-pre-wrap break-all overflow-x-hidden`，长 JSON 行自动换行，不再内部横向滚动。
- **总览集中度不再重复**：`risk_checks` 中同一持仓的「标的集中」和「行业集中」占比相同时合并成一条（「贵州茅台 占持仓 100.0% 超过 40% 单一持仓阈值（白酒 行业同样集中）」），不再同一件事两行。
- **未配置模型不显示具体模型名**：`ChatView` 仅当 `health.llm_configured` 为真才把 `modelName` 传给输入区 / TopBar；`ChatInput` 的模型快捷切换同样以已配置为前提。
- 验收：`tsc --noEmit` 0 错误、`npm run build` 通过、vitest 262 通过；后端 `test_analysis.py` 新增合并告警用例。

## 2026-12-30（开源对标改造 · db._count 白名单校名）

### 修复（docs/REVIEW-FINDINGS.md 死配置）

- `db.seed._COUNT_ALLOWED_TABLES` 白名单校名：`audit_log` → `audit_logs`（真实表名），删除本库 schema 中不存在的 `transactions_fts`；`db._count` 调用链（`init_db` 的 `_count("positions")`）保持可用。新增 `tests/test_count_allowlist.py`。

## 2026-12-30（开源对标改造 · nlparse 解析修复）

### 修复（docs/REVIEW-FINDINGS.md #4 nlparse 两条）

- **6 位裸数字不再当金额**（`nlparse_lexicon._parse_amount`）：不带货币单位的 6 位纯数字（`600519`/`000001`/`300750` 等 A 股代码形态）跳过，不再把「转账 600519」记成 60 万元；写「600519 元」带单位仍认。删掉了原先只在股票关键词语境下才拦截的补丁块（改为按形态统一拦截，并支持「买股票 600519 花了 1000 元」取到 1000）。
- **AI 兜底日期非法时保留相对日期**（`nlparse_entry.parse_with_ai`）：模型返回的日期缺失或日历非法（如 2026-13-40）时，先用规则把原话里的「昨天/前天/大前天/显式日期」捞回来，再退今天，不再直接丢成今天。
- 测试：`test_nlparse.py` 新增 3 条（6 位代码不当金额、跳过代码后取真实金额、AI 非法日期保留昨天）。

## 2026-12-30（开源对标改造 · 调度时区与提醒原子性）

### 修复（docs/REVIEW-FINDINGS.md #4 #6）

- **调度 / 提醒统一北京时间**：新增 `app/tz.py`（`CN_TZ = ZoneInfo("Asia/Shanghai")`）作为业务时区真源；CronTrigger / AsyncIOScheduler、晨报与订阅巡检的「今天」、月末结账补偿、`last_run_at` 统一用它（此前日期走 `datetime.now().astimezone()` 系统时区，服务器非 CST 时报告日期/到期窗口会错位；失败路径的 `last_run_at` 是 naive 时间）。
- **订阅提醒原子替换**：新增 `db.replace_memory_by_kind(kind, content)`（单事务删旧写新，异常回滚保留旧提醒），`_check_subscriptions_due` 改用它；顺带修了 `user_memory.kind` 截断到 20 字导致「按 kind 删旧提醒删不掉」的问题（上限提到 40 字，替换时兼容清理旧 20 字记录）。
- 测试：`test_sub_scheduler.py` 新增 3 条（事务回滚保留旧提醒、原地替换、时区 +08:00）。

## 2026-12-30（开源对标改造 · 基线口径修复）

### 修复（docs/REVIEW-FINDINGS.md #2 #3）

- **月收入口径统一**（`app/calculations/baseline.py` + `db.income_baseline`）：月收入 = 近 12 个有流水月份的月均收入；窗口内没有收入流水时回退 `settings.monthly_income`。总览与月度复盘的 DTI、储蓄率、风控 SAVINGS_RATE 标记共用这一个「月收入」；`/api/dashboard` 的 cashflow 新增 `monthly_income` 与 `income_source`（`ledger_avg` / `settings` / `none`）。
- **应急金月数改近 3 个月均值**（`db.essential_baseline`）：必要支出月均 = 近 3 个有流水月份的必要支出均值，应急金月数 = 现金 / 该均值，月初数据不全时不再虚高；`emergency` 新增 `essential_months_used`。
- 新增 `backend/tests/test_baseline_metrics.py` 11 条（纯函数、改前后对比、SQL 与纯函数一致、dashboard 接口）；`test_analysis.py` 3 条按新口径更新。

## 2026-12-30（开源对标改造 · Firefly III 账本自动规则）

### 新增（对标 Firefly III Rules）

- **账本自动规则**（`app/ledger_rules.py` 纯函数引擎 + 表 `ledger_rules` + `/api/ledger-rules*`）：入账前按用户配置的规则自动改摘要 / 分类。
  - 触发条件 9 种：`description_contains / starts / ends / is`（匹配 `item`）、`amount_more / less / is`（比较绝对金额）、`type_is`（收入 / 支出）、`category_is`；`type` 带 `-` 前缀（如 `-description_contains`）或 `negate: true` 取反。
  - `strict=True`（默认）= 全部触发都满足才命中（AND），`false` = 任一满足即命中（OR）；`priority` 小者先执行（同值按 rule_id）；`stop_processing=True` 命中即停。
  - 动作：`set_category`（≤20 字）、`set_item`（≤80 字）。
  - 接口：`GET/POST /api/ledger-rules`、`PUT/DELETE /api/ledger-rules/{rule_id}`、`POST /api/ledger-rules/preview`（试跑：给一条假想流水看命中哪些规则、最终字段）。
  - 单笔 `add_transaction` 与批量 `add_transactions_batch` 入账都会自动执行规则；无启用规则时不改动流水。
- 文档：`docs/reference/firefly-iii.md`（对标笔记）、`docs/reference/PROGRESS.md`（总进度）；单测 `backend/tests/test_ledger_rules.py` 13 条。

## 2026-12-30（开源对标改造 · 基线修复）

### 修复

- 现金流预测 4 条测试（`test_deep_finance.py`）改用固定 `as_of`，不再随运行日期漂移导致 CI 假红；`pytest tests/test_deep_finance.py` 51 条全过。

## 2026-12-05（三平台收口 + 跨月测试修复 + 模型层治理）

### 观测：一问一条链（trace_id）

- 每次问答生成 `trace_id`，模型调用与 `runs` 都记同一个值；设置页「最近模型调用」多了「最近问答（按轮次）」：一个问题花了几次调用、多少钱、多少秒，不再和同会话其他问题混在一起。
- 老库升级顺序修正：`trace_id` 索引改到补列之后建（此前写在建表脚本里，老库首启直接报 `no such column`）。补了老库迁移回归测试。
- 评测记录改为按模型分组：一个模型一行，能力/工具各取最新一条并标出与同口径上一条的涨跌。
- 消掉两处被子进程 import（litellm 约 12s）顶到 30s 上限的假 flake；`test_agent_calls_tool_then_answers` 不再打真实行情接口。
- 前端主包按依赖族再拆出 `ui` 块（Radix + 图标），`index` 777→696 kB，构建告警消失。

### 验收：评测合成一条线（能力 / 工具共一张表）

- 去掉了 `/api/eval/leaderboard` 背后的进程内数组：50 题能力评测与夜间 9 题工具评测统一写 `eval_runs(kind,model,total,passed,score_pct,details)`，重启不再丢分。
- 设置页只留「评测记录」一处：两种口径并排按时间显示（能力/工具徽章），换模型前后、改提示前后能直接对比。
- 夜间脚本 `ai_finance_eval.py` 跑完写同一条记录；本地用真实数据目录跑就能在应用里看到，夜间临时库仍只出 artifact。
- `/api/eval/leaderboard` 改为读库（每模型最近一次），`/api/eval/ledger` 的“最近一次错题”也改从库取；删掉 `model_eval.leaderboard` 与空种子这套平行实现。

### 验收：点踩样本自动进候选题库

- 点踩回答即样本：`save_run_feedback` 在 rating<0 时把「问题原话 + 当时调用的工具」收进 `eval_candidates`（同题去重，重复点踩不留多条）。
- 人工确认才进题库：设置页「模型评测」加候选面板，采纳/忽略逐条操作；采纳后「复制 N 题」导出成 `ai_finance_eval.py` 的 CASES 片段，避免把偶发误判固化成判据。
- 接口：`GET /api/eval/candidates`、`POST /api/eval/candidates/{id}`、`GET /api/eval/candidates/export`。

### 成本与可控：提示缓存 + 优雅停止

- **Anthropic 提示缓存**：`cache_mark` 给 claude 系模型的稳定前缀（system）打 `cache_control` 断点，工具循环每轮重发的同一份提示按缓存计价；OpenAI 系自动前缀缓存无需标记，其他端点原样透传。缓存命中 token 落 `llm_calls.cached_tokens`，追踪面板汇总行与单条行显示"缓存 N tok"。
- **优雅停止**（`POST /api/ask/stop`）：停止信号按会话注册（ContextVar 绑定，后台任务不受影响），agent 在每轮开头与每个流式 token 处收口——部分回答照常走 final/落库，`runs.stopped` 让历史回看分辨"没答完"；停止后不再发收尾请求。前端停止按钮改为先通知后端收口（按钮置灰"正在停止…"），通知失败才硬断连兜底；切会话/卸载仍是硬取消。

### 清理：死代码与重复实现归零

- 删除从未被生产调用的遗留：`context.trim_messages`（已被 ctx_budget 取代）、`dept_models.to_orders`（`_sanitize` 的弱化副本）、`dept_dispatch.parse_plan_json`（与 llm 层 JSON 提取重复）、`auth.admin_only`、`logging_utils.log_path`、`audit_report._fmt_amount`、observability 的 `_init/flush` 空壳与 Langfuse 残留注释。
- 删除从未使用的参数（回测 `_metrics.cost_unused`、信号 `build_signals.ma10`）与不可达分支（发票二维码解码 else）；vulture 高置信死代码扫描归零。

### 评测与可观测：基线可回归、耗时可归因

- **夜间真模型评测**（`eval-nightly`，02:00 CST）：真模型跑 9 道财务题，判「调对工具 / 数字来自库 / 缺数据诚实」；不花每次 push 的钱，只在夜间出分并留 artifact。`ai_finance_eval.py` 新增 `--save-baseline/--baseline/--tolerance`，基线里通过的题这次失败即回归失败；空基线不设门禁，避免用未验证分数卡住提交。
- **工具耗时归因**：`/api/llm/traces` 复用进程内 `timed` 埋点，按工具名返回 count/avg/max/errors；设置页追踪面板加一行「最慢工具」，直接回答时间花在哪个工具上，不新建统计表或组件。

### 编排层：执行计划（对齐主流 Agent）

- **计划是模型调用的工具**（对齐 Claude Code TodoWrite / Cursor plan mode）：多工具场景给模型 `todo_write`，自己写 2-5 步清单、执行中勾选 done、计划不适用时直接改写；单步/闲聊不写。计划工具不发真实工具调用，只更新状态并推 `plan` 事件，前端计划卡显示 ✓/进行中。
- **计划扛过压缩**（对齐 Claude Code "plan 在 compaction 后重新注入"）：`ctx_budget` 压缩掉早期轮次时，计划块自动重挂到 system 之后，长任务不会丢目标；重复计划块自动去重。
- 开关沿用设置页「执行计划」，文案改为"多步任务先给计划、执行中逐项勾选"。
- **工具执行器收敛**：`tool_exec.py` 成为唯一执行实现（主循环、并发批、子代理共用），删掉两处各自维护的 try/truncate/耗时逻辑；只读工具遇瞬时故障（超时/连接/IO）自动重试一次，逻辑错误不重试（不做语义替换，避免把"没行情"变成"错行情"）。
- **同轮只读工具并发**：一轮里模型要多个只读取数时用 `asyncio.gather` 并发执行（写工具/MCP/web_search/计划/子代理仍串行），工具消息按原顺序回填，失败仍逐条反思；只读并发不会因先后顺序改变结果。
- **失败自动重规划**：工具调用失败且反思开启时，计划里当前那步立刻加注"（工具 失败：原因）"并推一版计划卡，同时给模型下达"用 todo_write 改写该步或换工具"的指令；代码不替模型编方案，只把卡点摆到台面上。
- **计划完成率**（`GET /api/llm/plan-stats`）：近 N 天跑过几个清单、共几步、勾掉几步；只算写过计划的轮次，没写计划的问答不进分母。设置页「执行计划」下方一行显示（无数据不占位）。
- **追踪面板汇总行**：近 N 次调用一行看清"总次数 / 子代理 / 工具 / 成本 / 裁剪 token"，`kind=subagent` 显示为可读的"子代理"；聚合是纯前端函数（`trace-summary.ts`），不新增接口。

- **计划落库**：`runs.plan_json` 存当轮清单与勾选结果，历史回看/刷新后仍能看到"它当时打算怎么做、做完没"；老库自动补列。
- **只读子代理（深研专属）**：`delegate_read` 把多表取数交给独立上下文的子代理，只回 300 字要点（含数字与口径），工具原始 JSON 不进主对话；子代理工具面只含 `READ_TOOLS`，写工具与再委派物理不可见。仅 `deep_research` 且工具 ≥4 时开放。

### 模型层治理（调用追踪可诊断 + 生命周期 + 用量预警）

- **裁剪事实入库**：`llm_calls` 新增 `trim_clipped` / `trim_dropped`，上下文预算真的截了才记，追踪面板显示"裁剪 N"，回答变短时能直接分辨是历史太长还是工具太肥。
- **追踪表生命周期**：启动时 `prune_llm_calls`（90 天 + 5 万行双闸），旧库自动补列，清理失败不影响启动。
- **80% 用量预警**：设置页预算块到 80% 提前提示"再聊几轮就会降级为内置分析"，不再等 100% 静默降级才让用户察觉。

### 新增

- **模型用量预算闸**（`llm_budget.py`）：按租户统计 `runs` 表真实回传的 token，日/月预算（0=不限）超限后自动降级为内置分析/模板，四个调用路径（流式叙述、短文本、JSON、agent 工具循环）共用一个 `allow()`；检查失败一律放行（fail-open），60s 缓存避免扫表。设置页可配"每日/每月上限"并显示今日/本月已用。
- **备选模型链可配**：`model_fallback`（逗号分隔）优先于内置廉价档；`LLM_FALLBACK_MODELS` 环境变量兜底。
- **自动记忆抽取**：问答落库后后台跑一遍确定性规则（固定收支、资产负债、明确偏好），命中才写，最多两条，去重沿用 `add_memory`；"记住…"已由记忆指令处理的不重复抽，技能开关关闭时不写。零模型调用。
- **跨会话按需检索**：问句出现"上次/之前/以前/last time"等指代时，用 BM25 从历次问答里取最相关的 2 条（各 200 字）注入，标明"可能来自其他会话"；无指代不检索，避免噪声。
- **分段配额**：上下文预算里给长期记忆 10%、会话历史 20%、知识库 15%、项目卡 10%、跨会话背景 6~8% 各设上限，超了只压自己，不再互相挤占；仍超预算时轮流压缩最肥的那条非首 system。
- **长期记忆按相关度注入**：此前把 `user_memory` 里最早的 5 条无差别塞进 system（400 字），而上游 super 节点算好的 BM25 召回结果只打了一条日志、从未进 prompt——检索白算、记忆多了还会把相关的那条挤出去。现在注入走 `mem.recall(question)` 取相关度前 5，上限 1200 字；super 里那段死召回删掉，记忆只在装配处检索一次。
- **跨对话背景（新会话开场）**：本会话还没有摘要、且轮次 ≤2 时，自动带上"最近一次别的会话"的摘要（14 天内、600 字封顶），并明确标注"不是本会话、无关请忽略、数字以本轮工具为准"；通用分支（`only_route`）不注入，财务内容不出通用链路。
- **上下文预算（`ctx_budget.py`）**：每次请求在发出去之前先过窗口守卫——窗口取 `LLM_CONTEXT_LIMIT` 覆盖 > LiteLLM 模型表；配额固定为 system ≤25%、工具消息 ≤50%，超出先截工具（留头尾）、再丢最旧对话、最后截当前问题，system 与最后一条 user 永不动。工具 schema 的 token 也预留，不再被压缩挤掉。压缩本身打 warning，便于回答"为什么这轮变短了"。
- **调用级追踪（llm_calls）**：每次模型调用落一条事实记录（模型/供应商/token/成本/延迟/是否走备选/成败），不记 prompt 正文（财务明细不出本机）。`GET /api/llm/traces` 与设置页"最近模型调用"面板可查；写入 best-effort，库未初始化或跨事件循环时直接跳过，绝不影响问答。
- **JSON 结构化输出**：`json_complete(schema=...)` 支持严格 JSON Schema——qwen/doubao/anthropic/gemini 与官方 OpenAI 端点用 `json_schema`，其余先退 `json_object`，再退无 `response_format`，最后保留正则兜底；问题路由分类已用上枚举约束。
- **评测门禁进入 CI**：`scripts/eval-gate.py` 校验 50 题题库完整性（ID 唯一/6 维度/判据类型）+ 8 条金标判分（全角数字、亏损无负号、互斥词），不调模型、不花钱；hygiene 作业与 `verify-all.sh` 同步执行。

### 变更

- 模型调用参数组装收敛为 `llm_stream._kwargs` + `_models`：超时/温度/重试/端点只有一处定义，修掉"改超时只改两处"的重复隐患；`_config()` 的 DB/env 两段合并为 `_build_cfg()`。
- 用量预算与备选链变更即时生效（设置保存时同时 `llm.invalidate()` 与 `llm_budget.invalidate()`）。

### 变更（平台收口与交付）

- **同步范围收口到三平台**：GitHub（badhope）为唯一主仓，GitCode / Gitee 为只读镜像。`mirror-sync.yml` 删除已 404 的两个 GitHub 镜像账号 job，`release.yml` 的 tag 同步改为 GitCode + Gitee（用 `oauth2` 认证，不再依赖弃用账号的 token）。
- **桌面更新链路止血**：`tauri.conf.json` 的 updater 端点与 `releases/*/latest.json` 的下载地址此前指向已弃用账号（404），现改回 `github.com/badhope/moneyhelper`；GitCode 作为第二来源保留。桌面"检查更新"在废弃账号下必然失败，这是用户可见故障，不是配置洁癖。
- **文档同步**：`BASELINE.md` 的"五远端"改为"三平台同步"的当前口径；其余引用了弃用账号链接的文档统一回主仓。

### 修正

- **跨月假红**：`test_banking_flow` / `test_procurement_flow` / `test_gl_autopilot` / `test_goals_memory` 把账期写死为 2026-11，2026-12-05 全量回归实测 6 项失败（单据号变成 `PAY-202612-`、2026-11 期间未打开、截止月=当月的目标建议额为 `None`）。用例改为按当前月份生成账期与日期，服务端行为未变。

### 修正（预算闸真正生效）

- 预算闸此前**从未真正拦过调用**：`fetch_one` 返回的是 `sqlite3.Row`，代码却按 dict 调 `.get("n")`，一旦设了预算就抛 `AttributeError`，被 fail-open 吞掉并显示为 `check_failed`——面板上的"今日已用"也就永远是 0。改为按行取列。
- 统计口径从 `runs` 切到 `llm_calls`：原来只算成文那一次调用，工具轮/JSON 分类/摘要全漏；现在每次真实调用都计入，预算与"实际花了多少"对齐。

### 修正（预算计费口径收口）

- **升级当天不跳变**：以本租户第一条 `llm_calls` 为界，界前 `runs` 的历史用量照常计入，界后只认 `llm_calls`；既不漏算工具轮，也不把成文那一次算两遍。
- `runs.tokens_in/tokens_out` 明确为"仅展示/上下文估算，不参与计费"（`save_run` 注释与口径绑定），避免以后有人再拿它做闸门。
