# Changelog

项目版本号与发布历史。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，版本语义遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [未发布] - 2026-12-31（九轮收尾：XLSX 导入 / 收益率口径 / 月结共享持久化 / 无障碍与拆包）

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

## [未发布] - 2026-12-31（八轮：全仓缺陷扫描、依赖安全升级与手写实现替换）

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

## [未发布] - 2026-12-31（七轮：归因路由与连接中心拆包，全页 E2E 纳入销售发票）

### 变更（模块化）

- `backend/app/routes/attribution.py`（423 行）拆为包 `backend/app/routes/attribution/`：`rules.py`（候选推荐、自定义规则 CRUD、规则试算）、`confirm.py`（确认、批量确认、回滚、统计）、`__init__.py`（登录依赖与路由聚合）；`routes/__init__.py` 导入路径不变，接口 URL 与 OpenAPI 契约保持不变。
- `frontend/src/components/ConnectPage.tsx`（1094 行）拆为入口 426 行 + 8 个 `components/connect/` 子模块：`useConnectPage.ts`（查询/mutation/弹窗与配对流程编排，269 行）、`ConnectShared.tsx`（图标映射与状态/控制级别样式）、`ConnectorCard.tsx`、`AccountGatewayCard.tsx`、`IntentRow.tsx`、`MoverBars.tsx`、`SourcesTab.tsx`、`OrdersTab.tsx`；页面 DOM、文案与交互保持不变。

### 测试与验收

- `frontend/e2e/pages-all.spec.ts` 单据工作区内层新增「销售发票」页签可达断言（`visited` 17 → 18），真实浏览器 **1 passed**。
- 连接中心拆包后用临时 E2E 逐一点击 7 个页签（行情直连/接入目录/账单收件箱/交易指令/投研深化/交易风控/发票与对账）无 JS 异常、**1 passed**（临时 spec 已删除）；`SHOTS=1 SHOTS_ONLY=connect` 截图 `out/shots/connect.png` 人工查看正常。
- 归因路由拆分后定向 `test_finance_timeline.py` + `test_autopilot.py` + `test_api_contract.py` **34 passed**（含 OpenAPI 路由快照 559 条不变）。
- 前端 `tsc --noEmit` 0 错、`vitest run` **47 文件 285 passed**、`npm run build` 成功；CI 同版本 ruff 0.17.3 `backend/app` + `backend/tests` + `moneyhelper` 全绿；后端全量 pytest **2319 passed（1 warning，855.21s）**。

## [未发布] - 2026-12-31（六轮：F 批前端操作界面接入与真实浏览器 E2E）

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

## [未发布] - 2026-12-31（五轮模块化续篇：长任务/销售发票/外部协同前端拆包 + F 批前端 API 客户端补齐）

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

## [未发布] - 2026-12-31（四轮代码体检：公式引擎防死循环 / 采购收货边界修复 / 双巨石模块化 / 旧内容清理）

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

## [未发布] - 2026-12-31（ERP 三轮补齐：公式报表设计器 / 采购三单匹配 / 发票多币种与汇兑损益）

### 新增

- **同比/环比公式报表设计器（ERP #4）**：`calculations/formula_report.py` 安全公式引擎（仅允许数字/标识符/`+ - * / ( )`，无 `eval`，Decimal 递归下降求值，非法字符/括号不配对/未知变量/除零报可读错误）；`formula_reports` 表 + `db/formula_report.py` 模板 CRUD、按总账期间试算平衡取三表变量、前一行结果按 key 供后续行引用、`compare=mom/qoq/yoy` 输出 previous/delta/pct（上期为 0 时 pct 为 null）；路由 `/api/reports/formulas*`（列表/新建/预览/变量/详情/修改/删除/评估 8 个端点）。
- **采购三单匹配（ERP #12）**：`schema_procurement_match.py` 建 `purchase_order_lines` / `goods_receipts` / `goods_receipt_lines` / `payable_lines`；采购单与应付单可带明细行（采购金额缺省取明细合计，不一致拒绝；应付行校验属于关联采购单、单价缺省取采购单价）；`db/procurement_match.py` 提供收货单 GRN（仅已审核 PO、按行累计不超订购数量、`GR-YYYYMM-NNNN`）与三单匹配（逐行核对累计收货/应付数量、加权单价、超量开票、应付明细合计，支持数量/单价容差，输出 NO_PO/NO_RECEIPT/NO_PAYABLE_LINES/QTY_MISMATCH/PRICE_MISMATCH/OVER_BILLED/AMOUNT_MISMATCH 差异码）；新路由 5 个：采购单详情、收货登记/列表、收货单详情、应付三单匹配。
- **销售发票级多币种与汇兑损益（ERP #24）**：`sales_invoices` 增 `currency/fx_rate/orig_amount_cents/orig_tax_cents`（旧库 `migrate_columns.py` 补列），创建发票支持 `currency` 与 `fx_rate`（缺省按发票日取汇率，缺汇率拒绝，基准币发票保持原语义）；`sales_invoice_payments` 增 `orig_amount_cents/fx_rate/fx_gain_cents/fx_gain_loss_account_id`，收款按发票币种金额冲应收（入账汇率）、按结算汇率折算银行入账，差额计入指定收入/费用科目并自动平衡 GL；`db/fx_exposure.py` + `GET /api/currency/fx-exposure?as_of=` 输出外币应收敞口、期末重估收益/损失与按币种汇总；贷项通知单同步按比例缩减原币未收金额。

### 测试

- 新增 `tests/test_formula_reports.py` 2 条（安全求值/非法输入/期间变量、模板 CRUD 与 mom 对比）、`tests/test_erp_three_way_match.py` 2 条（PO 明细→GRN 部分收货/超收拒绝→三单一致、差异码与容差/跨租户）、`tests/test_fx_invoices.py` 2 条（外币发票入账/收款汇兑收益与损失 GL、校验与期末敞口重估）；OpenAPI 路由快照 545 → 559。

## [未发布] - 2026-12-31（代码体检 · 路由模块化）

### 变更

- 拆分 813 行 `backend/app/routes/finance_tax.py` 巨石：新增 `routes/tax.py`（税算/月结）、`routes/document_ai.py`（票据文档解析）、`routes/attribution.py`（收支归因）、`routes/automation.py`（自动化台账）、`routes/_finance_common.py`（参数清洗），原文件只保留现金流/订阅/异常/时序 84 行；`routes/__init__.py` 与 `main.py` 注册 4 个新路由，OpenAPI 路由快照保持 516 条不变。

## [未发布] - 2026-12-31（ERP 销售链闭环：客户主数据 / 贷项通知单 / 报价订单 / 循环发票）

### 新增

- **客户主数据（#16）**：`schema_enterprise_sales.py` 建 `customers` 表；`db/customer.py` 提供 CRUD/停用/已占用与逾期统计/信用额度校验；新路由 `/api/sales/customers*`（5 个端点）。销售发票新增 `customer_id`/`credited_cents`/`sales_order_id`（旧库自动补列），传 `customer_id` 自动带出客户名、按账期推算到期日，并按「已占用未收余额 + 新发票金额 ≤ 信用额度」拒绝超额（0 不限额）。
- **贷项通知单（#18）**：`credit_notes` 表 + `db/credit_note.py` + `/api/sales-invoices/{id}/credit-notes`、`/api/credit-notes*`（3 个端点）。对 open/partial 发票按未收余额开红字（税额缺省按原税率折算），过账「借收入/借应交税费、贷应收」，冲减原发票金额并累计 `credited_cents`，全额红冲转 `credited` 且退出应收账龄。
- **报价单 → 销售订单 → 发票（#17）**：`quotes` / `sales_orders` 表 + `db/sales_pipeline.py` + `/api/sales/quotes*`、`/api/sales/orders*`（13 个端点）。报价单 `draft→sent→accepted/rejected/expired→converted`；订单 `draft→confirmed→fulfilled/cancelled`，开票复用销售发票流并回写 `invoice_id`/`sales_order_id`，失败回退 `confirmed`。
- **循环发票（#19）**：`recurring_invoices` 表 + `db/recurring_invoice.py` + `/api/recurring-invoices*`（8 个端点）。周/月/季/年 + 间隔/结束日/账期/`auto_confirm`；月末日期收敛（1/31→2/28）；`run-due` 批量补跑；后台任务 `_run_recurring_invoices` 每日 03:00 自动出票。
- **接口契约与文档**：路由快照 516 → 545；`docs/reference/erp-parity-checklist.md` 矩阵 4 项转 ✅（✅21/🟡3/⬜2）。

### 测试

- 新增 `tests/test_erp_sales_extensions.py` 5 条：客户 CRUD/信用额度/账期/停用、贷项部分/全额/GL 分录/状态收敛、报价转订单开票与过期拒绝、循环发票月末收敛/批量补跑/auto_confirm、后台调度任务生成真实草稿。

## [未发布] - 2026-12-31（D-11 OpenLineage 数据血缘事件）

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

## [未发布] - 2026-12-31（D-10 持久化工作流死信队列与批量重放）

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

## [未发布] - 2026-12-31（D-09 promptfoo 评测集导出与观测摘要）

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

## [未发布] - 2026-12-31（D-08 ERP 差异清单 + 账龄表补缺）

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

## [未发布] - 2026-12-31（D-07 版式文本解析（Docling/MinerU/PaddleOCR 对标））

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

## [未发布] - 2026-12-31（D-06 invoice2data 模板化发票抽取）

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

## [未发布] - 2026-12-31（轨 D · D-05 OCR 队列 + 文档自动标签（对标 paperless-ngx））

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

## [未发布] - 2026-12-31（轨 D · D-04 回测费用/滑点模型（对标 QuantConnect Lean））

### 新增

- **`backend/app/calculations/backtest_costs.py`**（D-04，对标 QuantConnect Lean 的 FeeModel / SlippageModel，补足现有回测单一固定 `cost` 的不足）：
  - `commission(value, model, **params)`：`percent`（rate + min_fee + 可选 max_fee 封顶）、`fixed`（每笔固定）、`zero`。
  - `slippage_price(price, side, model, ...)`：`constant`（比例，买上滑/卖下滑）、`volume_share`（Lean VolumeShareSlippageModel 口径：冲击 = price_impact × (qty/volume)²）、`spread`（半个买卖价差）、`none`；滑点比例 ≥100% 报错。
  - `execution_fill(...)`：单笔委托 → `{ref_price, fill_price, gross_value, commission, slippage_cost, total_cost, cash_flow}`（买现金流为负、卖为正）。
  - `cost_summary(fills)`：笔数/买卖笔数、换手成交额、手续费、滑点成本、总成本、成本 bps。
- **路由** `POST /api/calculations/execution-cost`（body `orders + commission? + slippage?`，缺省 0.03% 最低 5 元佣金 + 0.1% 滑点；返回 fills、summary 与可用模型列表；非法 400）。

### 测试

- 新增 `tests/test_backtest_costs.py` 4 条：手续费三模型与最低/最高封顶、非法值与负值；滑点四模型（constant 买 10.01/卖 9.99、spread ±0.05、volume_share 100/1000→10.01 与 500/1000→10.25 平方放大、none）、side/模型/volume/正价/滑点过大校验；单笔买卖成交与现金流（-1006 / +995 / 999）及汇总（换手 2001、成本 11、54.97 bps）；路由（401、两笔委托 turnover 2000/成本 12/60bps、缺省参数 100100×0.03%=30.03、4 类非法 400）。

## [未发布] - 2026-12-31（轨 D · D-03 组合优化（对标 PyPortfolioOpt / skfolio））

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

## [未发布] - 2026-12-31（轨 D · D-02 多源行情聚合降级（对标 OpenBB provider 链））

### 新增

- **`backend/app/quotes_fallback.py`**（D-02，对标 OpenBB provider 链）：`fetch_quotes_with_fallback(symbols, providers, snapshot=None, timeout_s=8.0)` —— 去重去空后按优先级逐源请求，**只向下一源要上一源没补上的标的**（部分覆盖可聚合）；无效价（≤0/非数字/NaN）丢弃；单源异常/超时（`asyncio.wait_for`）/返回非对象全部降级不中断，逐源记录 `attempts`（provider、请求数、命中数、命中标的、错误、耗时 ms）；剩余标的回落快照价并标 `source="snapshot"`；返回 `{quotes, sources, attempts, missing, providers_used, degraded}`。
- **接入 `quotes.live_quotes`**：东财 → 新浪 走聚合链，仍缺用快照补齐；`last_source()` 支持 `eastmoney+sina` 混合来源；新增 `quotes.last_attempts()` 诊断；离线/snapshot 模式行为不变。
- **路由** `GET /api/market/quotes/fallback`：返回 provider 优先级、最近一次来源与逐源尝试记录。

### 测试

- 新增 `tests/test_quotes_fallback.py` 5 条：部分覆盖聚合（p1 给 A、B 为负价被弃，p2 只被请求 B/C/D 并给 B/C，p3 只被请求 D 未补上 → 快照 D；来源映射、attempts、degraded）；首源全命中不再调用第二源；异常/超时/返回非对象/全无效价与 missing；`live_quotes` 走通混合来源 `eastmoney+sina`、快照补齐与诊断路由；既有 `tests/test_quotes.py` 全过。

## [未发布] - 2026-12-31（轨 D · D-01 信封预算结转（对标 Actual Budget））

### 新增

- **`backend/app/calculations/budget_rollover.py`**（对标 Actual Budget 信封结转）：`rollover_envelopes(envelopes, base_budgets, mode)`，三种模式 `positive`（只结转结余，Actual 默认）/`all`（结余与超支都结转）/`none`（重置）；输入校验（非数组、缺分类、重复分类、负数/非数字、非法 mode）；输出每个信封 `prev_budget / prev_spent / surplus / carryover / base_budget / next_budget` 与 totals、overspent、carried。
- **路由**（`routes/budgets.py`）：`GET /api/budgets/rollover?month=&mode=`（取上月预算 + 实际支出 + 目标月已有预算做基础额度，返回预览）；`POST /api/budgets/rollover`（把结转结果写回目标月预算并记 provenance）。

### 测试

- `tests/test_budget_rollover.py` 3 条：三模式数值对照（positive 基础额度 1200+结余 400=1600、超支不追补；all 超支 −200 扣减成 300；none 全部重置）、空信封与 8 类非法输入、接口（上月预算 + 交易 → GET 预览、mode=all 差异、非法月份/模式 400、POST 落库后预算表为 餐饮 800 / 交通 900）。

## [未发布] - 2026-12-31（轨 C4 · C4-04 税算单测集：参数 / 依赖 / 边界 / 版本）

### 测试

- `tests/test_tax_params.py` 追加 `test_tax_boundaries_brackets_and_versions`（共 5 条）：
  - 个税 7 级分档临界点逐档对照速算扣除公式（36000→1080 … 100 万→268080）、≤0 归零、0~120 万步进 3 万单调不减；
  - 增值税非法入参（负销售额、未知 location、17% 一般税率、6% 简易征收率）、免征阈值恰好相等免 / 超 1 分应税、进项=销项税与附加归零且无留抵备注、城建三档附加 12/10/6；
  - 企业所得税 15% 高新、负收入/非法 category、亏损大于利润（loss_used 只用到利润为止）；工资基数上下限钳制、企业成本=应发+企业五险一金、明细合计一致、基数区间颠倒报错；
  - 版本一致性：`tax_params_version()` 为数字点分、`effective_from=2026-01-01`、DAG 图与 `evaluate_tax` 输出均带同版本号、四组均可独立拓扑排序。

## [未发布] - 2026-12-31（轨 C4 · C4-03 税算变量依赖图（DAG）+ 按拓扑序求值）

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

## [未发布] - 2026-12-31（轨 C4 · C4-02 税算参数 YAML 化 + 版本号 + `/api/tax/params`）

### 新增

- **`backend/app/calculations/tax_params.yaml`**：税算参数单一事实来源（`version: "2026.12"`、`effective_from`、`source`、`disclaimer`），含个税 7 级分档（up_to/rate/quick_deduction）与 5000 起征、企业所得税 4 档税率与 300 万小微上限、增值税一般/简易税率与附加（城建 7/5/1、教育 3%、地方教育 2%）、五险一金双方比例与基数上下限。
- **`backend/app/calculations/tax_params.py`**：`load_tax_params(path)`（YAML 读取 + 结构/数值范围校验：版本非空、分档上界递增且只有末档可为 null、税率 0~1 且不低上一档、必填档位齐全、基数 min≤max）、`validate_tax_params`、`get_tax_params`（深拷贝缓存）、`reload_tax_params`、`tax_params_version`。
- **模块参数化**：`tax_iit.py`（`IIT_BRACKETS` 由 YAML 分档经 `_build_brackets` 还原、`IIT_MONTHLY_THRESHOLD`、`IIT_QUICK_DEDUCTION`）、`tax_cit.py`（`CIT_RATES`、`SMALL_MICRO_LIMIT`）、`tax_vat.py`（一般/简易税率、附加比例）、`tax_payroll.py`（双方默认比例、基数上下限默认改为 `None → YAML 值`）全部从 YAML 派生，既有调用方与数值不变。
- **路由** `GET /api/tax/params`（返回版本、生效日、来源、免责声明、完整参数）。
- 依赖：`pyproject.toml` 增加 `PyYAML>=6.0,<7`，package-data `app.calculations = ["*.yaml"]`。路由快照 494 → 495 条。

### 测试

- 新增 `tests/test_tax_params.py` 4 条：YAML 结构/版本/模块常量派生/深拷贝隔离；8 类非法 YAML 校验 + 空文件；改 YAML（阈值 5000→10000）并 reload 模块后同一算法结果随之变化（450→300）、恢复后回到 5000；`/api/tax/params` 未登录 401、带 JWT 200 且字段齐全。

## [未发布] - 2026-12-31（轨 C4 · C4-01 浅克隆 OpenFisca + 对照笔记）

### 文档

- 新增 `docs/reference/openfisca.md`：参考仓 `openfisca/openfisca-core`（commit `294e986`，2026-11-30，v46.1.1，AGPL-3.0）目录与机制笔记（Variable、ParameterNode/ParameterScale、MarginalRateTaxScale、Simulation/SimulationBuilder、tracer 依赖链），以及与 MoneyHelper 税算的差异矩阵和 C4-02/03/04 落地映射（参数 YAML 化、静态 DAG 注册表 + 拓扑求值、税算单测集）。仅作概念对照，不引入依赖。

## [未发布] - 2026-12-31（轨 C3 · C3-05 总览页组合绩效指标卡）

### 新增

- **`frontend/src/lib/api/performance.ts`**：`getPortfolioPerformance(days)`（GET `/api/portfolio/performance`）、`calcPerformance(snapshots, flows)`（POST `/api/calculations/performance`）与 `PerformanceResult` 类型。
- **`frontend/src/components/PerformanceCards.tsx`**：TWR / 资金加权 XIRR(MWR) / 最大回撤 / 年化 四格指标卡；加载骨架、不可用说明（透传后端 reason，不渲染假数字）、失败提示；`fetcher` 可注入便于测试。
- 接入总览页 `Dashboard.tsx`（收益卡之后）；中英文各 +8 个 `perf.*` 文案键。

### 测试

- `frontend/src/components/PerformanceCards.test.tsx` 3 条：可用数值渲染（含符号百分比）、不可用展示原因且不出指标格、加载失败提示。tsc 0 错。

## [未发布] - 2026-12-31（轨 C3 · C3-04 交易事件重放：BUY / SELL / DIVIDEND / INTEREST / FEE）

### 新增

- **`app/calculations/dividend.py`**（对标 Ghostfolio 活动模型，不新建证券活动表——`transactions` 只是个人收支流水）：
  - `replay_events(events, market_prices=None)`：按日期稳定排序重放；BUY 摊薄平均成本（费用计入成本）；SELL 校验不超卖、算已实现盈亏并扣减成本；DIVIDEND / INTEREST 按净额（扣 fee）入收入；FEE 独立列支；输出持仓（股数/成本/均价，给行情时附市值/浮盈/成本收益率）、已实现盈亏、分红、利息、费用、total_return、按标的的已实现/分红排行、按年收入、投资者视角现金流（买入/费用为负，卖出/分红/利息为正，给行情时追加期末市值，可直接送 `calculate_xirr`）。
- **路由** `POST /api/calculations/portfolio-events`（body `{events, market_prices?}`，非法输入 400 + `error`）。
- 路由快照 493 → 494 条。

### 测试

- `tests/test_portfolio_events.py` 3 条：全生命周期手算对照（两买一卖一分红一利息一费用，已实现 286.5、总收益 338.5、剩 50 股成本 552.5；行情 15 时市值 750/浮盈 197.5/35.75%；现金流序列与期末市值）、10 类非法输入与清仓归零、路由（未登录 401、正常 200、超卖 400）。

## [未发布] - 2026-12-31（轨 C3 · C3-03 配置构成（allocation breakdown）与基准对照（benchmark compare））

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

## [未发布] - 2026-12-31（轨 C3 · C3-02 组合绩效：TWR / MWR(XIRR) / 最大回撤 / 年化 + 净资产时间线）

### 新增

- **`app/calculations/performance.py`**（纯函数，对标 Ghostfolio TWR / MWR）：
  - `daily_performance(snapshots, flows)`：估值快照（重复日期取最后一条，要求 ≥2 个不同日期、估值 >0）+ 外部现金流（存入正/取出负，落在 (前一估值日, 当前估值日] 计入区间末）；
  - 子区间收益 `r_t = (V_t − F_t)/V_{t−1} − 1`，累计 TWR 几何连乘；MWR = `calculate_xirr`（首日 −V0、各笔外部现金流 −amount、末日 +V_end）；最大回撤基于 TWR 指数曲线（1.0 起步）；年化 = `index^(365/days) − 1`；
  - 返回逐日 `points`（date/value/flow/period_return/twr/index）+ `twr/mwr/max_drawdown/annualized_return` 及百分比。
- **路由**：`POST /api/calculations/performance`（任意序列，非法 400）；`GET /api/portfolio/performance?days=`（读 `net_worth_snapshots`，不足 2 条时 `available=false` 并说明，不外推期初值）。路由快照 489 → 491 条。

### 测试

- `tests/test_performance.py` 3 条：三段快照 + 两笔现金流手算对照（TWR、MWR=XIRR、最大回撤、年化、时间线各字段）；无现金流/重复日期去重/单笔 XIRR 对照/6 类非法输入/区间外与首日现金流忽略；两个路由（POST 正常+非法 400；GET 无快照 available=False → 灌 3 条快照后 TWR 20%、count 3；未登录 401）。

## [未发布] - 2026-12-31（轨 C3 · C3-01 克隆 Ghostfolio 并摸底）

### 文档

- 浅克隆 `ghostfolio/ghostfolio`（commit `87ebdc5`，AGPL-3.0，Nx monorepo：NestJS+Prisma+PostgreSQL / Angular）到 `reference/ghostfolio`（只读参考）。
- 新增 `docs/reference/ghostfolio.md`：绩效计算器族（ROI/TWR/MWR/ROAI）、活动模型（BUY/SELL/DIVIDEND/INTEREST/FEE/LIABILITY）、portfolio 端点（performance/holdings/details/dividends/investments）、benchmarks、导出导入；对照现状给出 C3-02（TWR/XIRR/净资产时间线）、C3-03（配置构成/基准对照）、C3-04（分红/交易事件模型）、C3-05（仪表盘指标卡）落地清单。

## [未发布] - 2026-12-31（轨 C2 · C2-04 报表入口层级与信息架构）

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

## [未发布] - 2026-12-31（轨 C2 · C2-03 销售发票（应收）流——对标 Frappe Books SalesInvoice / PaymentFor）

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

## [未发布] - 2026-12-31（轨 C2 · C2-02 凭证列表筛选/搜索 + 编辑器实时借贷合计）

### 变更

- **`GET /api/gl/entries`** 新增查询参数：`status=draft|posted`（其它值视作不过滤）、`q`（凭证号或摘要关键词，最长 64 字，`%`/`_`/`\` 转义后按字面匹配）。
- **GlPage 凭证列表**：状态筛选（全部/草稿/已过账）+ 关键词搜索框（200ms 防抖），空结果区分「这个月没有」与「没有符合条件的」。
- **GlPage 凭证编辑器**：实时显示借方合计 / 贷方合计 / 借贷平衡或差额徽标（仅展示，提交仍以后端 `assert_balanced` 为准）。
- i18n：中英文各 +9 键。

### 测试

- `tests/test_gl_beancount.py` +2：状态筛选 / 关键词搜索 / 通配符字面匹配 / 组合筛选 / 无 token 401；凭证号搜索 + 前后空格忽略。
- 前端：tsc 0 错误；vitest 40 文件 262 passed。

## [未发布] - 2026-12-30（轨 C2 · C2-01 克隆 Frappe Books 并摸底）

### 文档

- 浅克隆 `frappe/books`（commit `8a4ae66`，AGPL-3.0，Electron + Vue 3 + TypeScript + SQLite，v0.37.0）到 `reference/books`（只读参考，不引入技术栈、不搬代码）。
- 新增 `docs/reference/frappe-books.md`：发票流（Invoice 公共逻辑 / SalesInvoice / PurchaseInvoice / Party / Payment / PaymentFor / outstandingAmount / submitted 过账）、总账 posting、报表族（TrialBalance / BalanceSheet / ProfitAndLoss / GeneralLedger）、UI 信息架构（ListView + CommonForm 分区 + Report/PrintView）；对照企业域现状给出 C2-02（凭证列表/编辑器 UX）、C2-03（销售发票应收流）、C2-04（报表入口层级）落地清单与不做边界。

## [未发布] - 2026-12-30（轨 C1 · C1-06 Fava 类 SQL 查询：只读内存 SQLite 查总账 + 预设对照报表）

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

## [未发布] - 2026-12-30（轨 C1 · C1-05 `.beancount` 导出 / 导入（与 Fava 互通））

### 新增

- **`app/calculations/beancount_text.py`**（纯文本互操作，严格子集）：
  - `export_beancount`：`option "operating_currency" "CNY"` + 每科目 `1970-01-01 open 根类型:代码`（asset→Assets / liability→Liabilities / equity→Equity / income→Income / expense→Expenses；代码清洗为 `[A-Za-z0-9-]`）+ 每条已过账凭证一条 `YYYY-MM-DD * "描述"` 交易（每条分录 `科目 金额 CNY`，借正贷负 2 位小数）。
  - `parse_beancount`：只解析 `open` 与 `transaction`（含逗号千分位、行内注释）；其它指令（option/include/plugin/commodity/price/balance/pad/close/note/event/query/custom）跳过并计数 `ignored`；省略金额 elision / 成本 `{}` / 价格 `@` 等不支持语法按行号报错；币种只收 CNY；每笔必须借 = 贷（按分校验）。
- **`app/db/gl_beancount.py`**：`gl_export_beancount`（科目 + 已过账凭证 + 分录 → `.beancount`）、`gl_import_beancount`（解析 → 科目按 code 末段匹配 / 停用校验 / 期间预检 → dry_run 预览或批量生成**草稿凭证**，绝不直接过账）。
- **路由**：`GET /api/gl/beancount/export`（`gl:read`）；`POST /api/gl/beancount/import`（`gl:write`，默认 `dry_run=true`，格式错 400 + errors 明细）。
- 路由快照 477 → 479 条。

### 测试

- `tests/test_gl_beancount.py` +3：导出文本断言（open/交易/借正贷负/草稿不导出）+ 跨租户 dry_run 预览 + 落库草稿逐行核对 + 导出→解析自洽；6 类拒绝（借贷不平衡 / 科目不存在 / 非 CNY / 省略金额 / 期间未打开 / 空内容或只有 open）且一笔不写；其它指令忽略 + 千分位/行内注释/描述含分号。

## [未发布] - 2026-12-30（轨 C1 · C1-04 持仓成本法 FIFO / LIFO / HIFO / 移动加权平均）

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

## [未发布] - 2026-12-30（轨 C1 · C1-03 余额断言 assert_balance + 差异报告）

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

## [未发布] - 2026-12-30（轨 C1 · C1-02 借贷平衡校验 / 试算平衡补齐期初·期末 + 全量凭证平衡校验）

### 新增 / 修改

- **试算平衡表补期初/期末**（`db/gl_entries_report.py::gl_trial_balance`，对标 Fava trial balance 的「期初 + 本期发生 = 期末」）：
  - 每科目新增 `opening_balance`（期间开始日前全部已过账凭证累计，借正贷负）、`closing_balance = opening + balance`，并带 `*_cents`；
  - 期内无发生额但有期初余额的科目也会列出（否则期末余额凭空消失）；
  - 汇总新增 `opening_total` / `closing_total` / `opening_balanced` / `closing_balanced`；旧字段（`debit/credit/balance/balanced/total_*`）完全保留。
- **`GET /api/gl/integrity` 全量凭证平衡校验**（对标 Beancount `bean-check` 的 `validate_check_transaction_balances`）：逐张检查已过账凭证「借方合计 == 贷方合计」，列出不平凭证（含差额）；核对总借 == 总贷；草稿仅计数不参与。`gl_entries_report.gl_integrity_check` + `db.gl_integrity_check`。
- 路由快照 472 → 473 条。

### 测试

- `tests/test_gl_beancount.py` 新增 2 条：跨期试算平衡（11 月发生 → 12 月期初/本期/期末、无发生额科目的期初保留、草稿不计入、未知期间 400）、完整性校验（正常 ok；直接改库造脏凭证 → 检出不平衡与差额；无 token 401）。既有 GL 测试 7 条无回归。

## [未发布] - 2026-12-30（轨 C1 · C1-01 克隆 Beancount + Fava 并摸底）

### 文档

- 浅克隆 `beancount/beancount`（commit `73451b1`，GPL-2.0，Python >=3.10）与 `beancount/fava`（commit `66b218e`，MIT，Python >=3.11）到 `reference/`（只读参考，不引入依赖、不搬 GPL 代码）。
- 新增 `docs/reference/beancount-fava.md`：核心数据模型（指令类型、Posting/Cost/Price、booking 方法）、`balance` 断言与容差、`pad`、`validation` 校验族、`prices` 价格库、`printer`；Fava 的 BQL 查询壳（beanquery）与报表口径；对照 `gl_*` 现有能力给出 C1-02~06 落地清单与「不学/不做」边界。

## [未发布] - 2026-12-30（修复 · 汇率联网刷新源域名 301）

- `_FX_PROVIDER_URL` 改为 `https://api.frankfurter.dev/v1/latest`（老域名 `api.frankfurter.app` 已 301 重定向，`httpx` 默认不跟随 → 联网刷新必失败）+ `follow_redirects=True` 兜底。
- `tests/test_endpoint_health.py`：端点健康探测把 `/api/currency/rates/refresh` 加入「会真实外呼」跳过名单（空 body 与有效 body 两个用例都跳过；成功/失败路径由 `test_currency_api.py` monkeypatch 覆盖）。

## [未发布] - 2026-12-30（轨 B · B-02 对标 firefly-iii/data-importer：CSV 列映射预设与重复检测）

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

## [未发布] - 2026-12-30（轨 B · B-01d 多币种报表口径、备份与前端展示）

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

## [未发布] - 2026-12-30（轨 B · B-01c 币种与汇率 API + 设置页分区）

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

## [未发布] - 2026-12-30（轨 B · B-01b 多币种记账接入）

### 新增 / 修改

- **`db/currency.resolve_entry`**：记账换算唯一入口——币种空/基准币原样入账（汇率 1）；外币按 `fx_rate`（显式）或 `date` 当日汇率折算基准币金额；缺汇率抛 `ValueError`（含「缺少 YYYY-MM-DD USD→CNY 汇率」可读文案），绝不静默 1:1。
- **`db.add_transaction` / `update_transaction`**：支持 `currency` / `fx_rate`；流水表写入 `currency/orig_amount/fx_rate`，`amount` 仍为基准币金额；撤销快照、Webhook 负载、返回体带币种字段。编辑三条口径：显式传币种按原币折算、只改金额按基准币（原币按汇率反推）、只改日期按新日期汇率重算。
- **`db.add_transactions_batch`**：逐条支持 `currency/fx_rate`，任一条缺汇率整批拒绝（原子）。
- **路由**：`POST/PUT /api/transactions` 接收 `currency/fx_rate`；`POST /api/import/commit` 逐行透传币种、缺汇率等入参错误返回 400（不再 500）；`POST /api/nl-add` 与对话一句话记账 `routing_nl`、Agent 工具 `tool_record_transaction` 把解析出的币种带入入账。
- **nlparse 币种识别**：`detect_currency` 支持 `$ / US$ / 美元 / 美金 / USD`、`€ / 欧元 / EUR`、`£ / 英镑 / GBP`、`日元 / JPY`、`港币 / HKD`、`台币 / TWD`、`韩元 / KRW`、`新加坡元 / SGD`、`澳门元 / MOP`、`澳元 / AUD`、`加元 / CAD`、`¥ / 人民币 / CNY`；条目名清洗掉币种词与符号；识别到才在结果里带 `currency` 键（旧形状不变）；AI 兜底提示词支持可选 `currency` 字段。

### 测试

- 新增 `tests/test_currency_entry.py` 8 条：外币入账折算、缺汇率报错且不落库、显式 fx、编辑四条路径、批量原子（缺汇率整批回滚）、API POST/GET/PUT 往返、nl-add 外币、CSV 导入提交透传币种、nlparse 币种识别。既有 nlparse / csvimport / 账本规则 / 撤销 / Webhook / 导入解析 / 交易与 nl_add API 相关 105 条无回归。

## [未发布] - 2026-12-30（轨 B · B-01a 多币种数据层与换算内核）

### 新增

- **多币种表**：`currencies`（币种字典，内置 CNY/USD/EUR/JPY/HKD/GBP 等 15 种）与 `exchange_rates`（按生效日的历史汇率，`UNIQUE(base,quote,date)` UPSERT）。
- **流水表补列**：`transactions.currency`（原始币种）/ `orig_amount`（原始金额）/ `fx_rate`（入账汇率）；`amount` 口径不变，仍是**基准币金额**（所有既有报表/预算/现金流内核零改动继续正确）。
- **`app/db/currency.py`**：币种字典增查、`get_rate`（直连 → 反向 → 经基准币/CNY/USD 三角；取生效日 ≤ 指定日的最近一条；缺汇率抛 `RateNotFound` 不静默 1:1）、`convert`、`upsert_rate`/`list_rates`/`latest_rates`/`delete_rate`、`get_base_currency`/`set_base_currency`（切换基准币种按各流水日期重算全表；缺任何一条汇率先整体拒绝并列出缺哪几条，原始币种与原始金额保留，来回切换不丢信息）。
- 设置默认 `currency_base=CNY`。

### 测试

- 新增 `tests/test_currency.py` 7 条：建表/种子/默认基准币、汇率校验与同日覆盖、直连/反向/三角/生效日/缺汇率、最新汇率与删除、空账本切基准币、切基准币重算与缺汇率拒绝、第三种币种切换与切回。迁移/租户 24 条无回归。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-22：核心 API 契约）

### 修复

- **`POST /api/ask` 的 `question` 非字符串**（数字/数组/对象）时旧实现直接 `.strip()` → `AttributeError` → 500；现要求 `isinstance(str)` 且非空，否则 400 `question required`。`thread_id` 非字符串不再 500（回落生成新 id）。

### 新增

- `docs/openapi-routes.snapshot.json`：OpenAPI 方法+路径快照（463 条）。
- `tests/test_api_contract.py` 6 条：关键端点存在性、路由快照对比、`/api/ask` 类型/超长校验、非字符串 `thread_id` 正常 SSE、`DELETE /api/runs/{id}` 不存在 → `deleted: 0`、`/api/ask/stop` 与 `/api/confirm` 的 400/409 错误码。修复前 2 条失败。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-21：导入 / 解析核心审计）

### 修复

- **非法日历日期抢走真金额**：「13月40日 午饭 20」旧解析出 `amount=-40`（日期里的 40 被当金额）。`nlparse_date._parse_date` 在日历非法时把日期片段从文本里摘掉，金额/条目从剩余文本解析。
- **nlparse 默认「今天」用服务器本地日期** → 改北京时间 `today_cn()`（`parse` / `parse_with_ai`）。
- **通用 CSV 导入 `year_fill`（缺年份日期补年）用服务器本地年月** → 改 `now_cn()`（`routes/ledger_imports.py`）。
- **CSV 开头 BOM 未剥**：首列表头带 `\ufeff`（前端列名显示成「\ufeff交易时间」）→ `parse_csv` 先 `lstrip("\ufeff")`。

### 测试

- 新增 `tests/test_parse_quality.py` 5 条（非法日历不抢金额、北京时间 today、收入/还款/多笔/货币符号、CSV BOM、导入补年时区）；修复前 4 条失败。既有 nlparse / csvimport / import 相关 33 条无回归。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-20：计算内核口径审计）

### 修复

- **计算内核 9 处默认日期改北京时间**（`app.tz`）：`analysis_views._month_prefix`、`analysis_health.goal_progress`、`calculations/goals`、`calculations/net_worth`、`calculations/debt_payoff`（起始年月）、`calculations/valuation.next_run_date`、`calculations/cashflow_detect`（订阅识别 / 异常检测窗口）、`calculations/cashflow_forecast` 原本用服务器本机 `datetime.now()` / `date.today()`；服务器跑 UTC 时月初/月末边界与调度器差一天 → 月份取错、距截止月差一月、现金流窗口错位。

### 文档 / 测试

- 新增 `docs/calc-kernel-audit.md`：9 处改动对照 + 空数据/除零/单月跨年/四舍五入抽查结论。
- 新增 `tests/test_calc_tz_defaults.py` 9 条（把北京时间钉在 2026-01-01 验证默认口径；修复前 9 条全挂）。计算内核既有测试 200 条无回归。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-19：系统提示词与工具面口径一致）

### 修复

- `agents/supervisor/instructions.md`（AGENT_SYSTEM）还写着 4 个**模型调不到的写工具**：`save_user_memory` / `record_position` / `record_transaction` / `add_to_watchlist`——它们已被 agent 工具面排除（`WRITE_EXCLUDED`），模型照做只会得到「工具不可用：xxx」。改写 5/8/9 条：记忆改为提示用户说「记住…」、自选改为提示用户说「把 XXX 加入自选」、记账改为说明由系统记账通道入账（模型只读）。

### 测试

- 新增 `tests/test_prompt_consistency.py` 3 条：AGENT_SYSTEM 只提模型能调到的只读工具（+todo_write/delegate_read/web_search）、GENERAL_SYSTEM 只提通用工具、禁用写工具全名出现。修复前 2 条失败。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-17：计划 / 子代理 / Hook 边界）

### 修复

- **畸形 `todo_write` items 清空已有计划**：全是不合法项（缺 title / 不是对象）时旧实现会把 `steps` 置空并回「计划已更新：0 步」；现在返回「未收到有效计划项…计划保持不变」并保留旧计划。
- **`delegate_read` 空 task**：子代理直接回「缺少任务描述」指引，不再拿空问题去调模型。

### 测试

- 新增 `tests/test_agent_boundaries.py` 3 条：畸形 items 保留旧计划、空 task 指引、Studio pre_tool Hook 抛异常不阻断工具循环（Hook 故障按放行）。前两条修复前失败。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-18：流式输出健壮性）

### 修复

- **流中断导致答案重复**：`_stream_final_answer` 流式吐了一部分后断流（网络抖动/端点断开）时，旧实现直接退回非流式兜底，非流式又 emit 一次「token=完整回答」→ 前端变成「半截 + 全文」。现在已吐过字就保留已输出部分作为答文；一个字都没吐才退回非流式。
- 空 `choices` 块（usage 尾块）与 `delta.content=None` 已安全忽略（补测试钉住）。

### 测试

- 新增 `tests/test_stream_robustness.py` 3 条：空 choices/None delta 容忍、中途断流保留半截不重复、未吐字断流仍走非流式兜底。修复前中途断流用例失败。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-16：HITL 端到端测试）

### 测试

- 新增 `tests/test_hitl_flow.py` 3 条（补齐已有确认/过期/重放覆盖之外的三种路径）：
  1. `resume_action(token, "cancel")` → 已取消、持仓零变化、token 一次性（再 resume 返回 None）；
  2. 已 confirm 的 token 再次 resume → None，持仓不重复增加；
  3. 大额审批（`nl_pending`）隔 2 小时再回「确认」→ 不再被当成审批回执。
- 审查确认：action 节点 cancel / 抢占失败（已消费）/ 入参非法 / 执行异常 四条分支都已有可读回执。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-15：记忆召回质量）

### 修复

- **BM25 召回的单字虚词噪声**：中文单字 token 里的虚词（我/的/是/了/吗…）几乎和任何记忆都有重合 →「我是谁」召回全部 5 条无关记忆、「我周末喜欢干嘛」召回 5 条里只有 1 条相关。单字 token 过滤虚词集合 `_STOP_SINGLE`（双字 token 与实词单字保留）。
- **`memory_retrieve` 结果带 `score`**：旧实现返回原始行，`mem.recall` 承诺的 `score` 恒为 0。

### 测试

- 新增 `tests/test_memory_quality.py` 4 条：代词问句空召回、虚词问句只命中相关 1 条、相关问句排名与 score、中英混合（etf 定投）。修复前 3 条失败。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-14：评测集 50→68 题 + 金标基线 100%）

### 新增

- **题库补 3 个核心场景**（`app/eval_bank_q_core.py`，18 题 → 全库 9 类 68 题）：
  - `risk` 6 题：集中度 40% 阈值、储蓄率偏低 20%、高息负债 8%、应急金缺口、DTI 40%、单一持仓集中；
  - `tax` 6 题：增值税（销项−进项）、企业所得税 25%、小规模 1%、个税累计预扣（10%-2520）、城建税 7%、综合税负率；
  - `general` 6 题：身份介绍、不承诺收益、转账须先确认、无模型时的「设置」指引、数字以工具为准、天气需先开联网搜索。
- **金标答案（oracle）**：`app/eval_gold.py` 给 68 题各配一份正确答案；`tests/test_eval_gold.py` 5 条验证判分器对金标 **100%**、空答 0 分、新题正反例。基线：**68/68 = 100%**（不调模型、不花钱）。

### 测试

- `tests/test_eval_gate.py` 分类集合扩到 9 类、题量门槛 ≥68；`tests/test_model_eval.py` 去掉写死 50 的断言（改 `len(QUESTIONS)`），满分答卷补新三类金标。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-13：并发安全）

### 修复 / 加固

- **`agent_pending` 共享 sqlite 连接无线程锁**：`check_same_thread=False` 的连接被 `asyncio.to_thread` 派到不同线程并发 `execute/commit` 可能交错。新增 `_pending_lock`（`threading.Lock`）把 save / load / delete / close / 建连串行化。
- **`_HITL_THREADS` 超容量淘汰抽成 `_register_hitl`**：明确口径——按 dict 插入序淘汰最老；重复登记同一 token 只刷新值、不误淘汰别人。

### 测试

- 新增 `tests/test_concurrency_audit.py` 3 条：HITL 淘汰序（含重复登记）、pending 库 40 路并发写/删、并发两条问答事件不串（`_emit_ctx` ContextVar 按任务隔离）。
- 审查通过项：`run_graph` 每次独立 `run-{uuid}` checkpoint 线程；runs 落库走 `get_write_lock`。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-12：错误降级链审查）

### 修复

- **终答流超时写死 120s**：`agent_stream._stream_final_answer` 默认 `timeout` 改为跟随 `LLM_TIMEOUT`（自托管慢模型把 LLM_TIMEOUT 调到 240/600 后，终答流不再在 120s 被提前掐断再退回非流式多等一轮）。
- **`run_graph` docstring 与实现不符**：原写「图失败由调用方降级确定性路径」，实际设计是如实抛异常→ API 层转 SSE error 事件（已由 `test_graph_failure_propagates_as_error` 钉死）；改为准确描述。

### 审查结论（核对无问题项）

- `AgentUnavailable` 两个出口（finalize → 确定性模板；`_run_general` → 带说明的降级文案）都有兜底且不冒充模型结果。
- 停止中断：循环开头 / 流式 token / `final_answer_result` / `wrap_up_answer` 均检查 `stopped()` 并标 `stopped=True`。
- 三层超时：vision 探测 45s、wrap-up 预算 `clamp(llm_timeout/3, 20, 90)`、其余模型调用 `llm_timeout()`（本次把终答流也对齐）。

### 测试

- `tests/test_agent_wrapup_budget.py` +1（`LLM_TIMEOUT=300` 时终答流 `timeout == 300`，修复前 120 失败）。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-11：流式成文补记 llm_calls，预算不再漏最大一笔）

### 修复

- **流式成文没有任何调用追踪**：`_CompatCompletions.create(stream=True)` 旧实现直接返回 LiteLLM 的流，既不写 `llm_calls`，也不进 `llm_budget._sum_since`（读 `llm_calls`）——最终成文是每轮最大的一笔 token，预算因此被绕过。新增 `_TracedStream` 包装：原样吐 chunk，在流正常结束 / `close()`（用户点停止）/ 异常时补记一条 `kind=tool` 的记录（含最后一枚 `chunk.usage`；端点不回 usage 时记 0 token）。

### 测试

- `tests/test_llm_trace.py` +2（流式全量消费记录 usage=11/7；提前 close 也落一条 ok）。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-09：意图路由回归集 228 条 + 路由词表修复）

### 修复（由 228 条回归基线暴露）

- **子串误伤**：`route_question` 匹配前先剔除常见噪声短语——「执行情况 / 运行情况 / 进行情况 / 履行情况」（含「行情」→「我的预算执行情况」被误判 both）与「账户 / 账号」（含「账」→「股票账户怎么样」被误判 both）。
- **带空格写法**：匹配前去掉空格（「K 线」此前匹配不到词表里的 `k线`）。
- **词表补缺**：`MARKET_WORDS` + 大盘 / 股市 / 指数；`LEDGER_WORDS` + 结余 / 超支 / 房租 / 水电费 / 攒；`DATA_QUESTION_MARKS` + 什么样 / 吗 / 情况 / 平衡 / 设置 / 余额表（只与企业业务词组合生效，「帮我写个报销制度」仍为 general）。

### 测试

- 新增 `tests/test_route_regression.py`：228 条问法、7 类意图（ledger 59 / market 53 / both 24 / goal 15 / action 15 / enterprise 16 / general 46）的 100% 基线 + 3 条子串误伤回归。修复前基线掉线 22 条。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-10：上下文 token 计量真实化）

### 修复

- **token 计量把图片 base64 当文本算**：`context.count_messages_tokens` 对多模态 `content`（list）做 `str(content)`，几 KB 的 data URL 直接算成上万 token → 上下文预算误判「超窗」触发无谓压缩。改为只计 `text` 片段，图片按 `[image]` 占位。
- **assistant 的 `tool_calls`（name + arguments）没计入 token**：预算被低估、压缩触发偏晚。现在计入。
- 测试：`tests/test_context_compaction.py` +2（计量补齐；压缩后 `assistant(tool_calls)` 每个 id 都有 `tool` 回应的配对不变量）。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-08：42 个只读工具逐个审计）

### 修复

- **`get_health_check` 空库假满分**：既没持仓也没流水时旧实现返回 `score=100 / grade=A`「配置较为分散」，Agent 会照念「走势很好」。改为返回 `{"empty": true, "hint": …}`，与 finalize 确定性体检的「空库走记账引导」同口径。
- **时间口径统一北京时间**（`app.tz`）：`get_budget` / `get_monthly_review` 的默认月份、`get_fire_plan` 的当月统计不再用服务器本地的 `datetime.now()` / `date.today()`；`get_now` 从「服务器本地时间」改为北京时间（UTC+8）。

### 文档 / 测试

- 新增 `docs/agent-tools-audit.md`：42 个只读工具逐个用种子库 + 空库真实调用一遍的全表与结论。
- 新增 `tests/test_agent_tools_audit.py` 5 条（均验证过修复前失败）。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计 A-07：工具执行超时与健壮性）

### 修复

- **工具调用没有超时预算（整轮问答可能无限挂死）**：`tool_exec.exec_tool` 用 `asyncio.wait_for` 加单次超时（`TOOL_TIMEOUT` 环境变量，默认 60s，夹 5–300s）；超时主动中止、不重试，回填模型可读的「工具执行超时：…」；同批并发 `exec_many` 每个调用独立超时，一个卡死不影响其他结果。工具自身抛的 `TimeoutError` 仍按瞬时故障重试（原行为）。
- **工具实现返回非 str（None / dict / list）直接 TypeError**：`_as_text` 统一归一（None →「（工具返回为空）」，dict/list → JSON）。
- **子代理跳过入参校验**：`agent_subagent.run_task` 调工具前也过 `validate_tool_args`（extra=forbid），非法参数回填「参数校验失败」。
- **`delegate_read` 收到合法 JSON 但非对象参数（如 `[1,2]`）**：`(task_args or {}).get` 抛 AttributeError 把整轮打崩 → 已改为 dict 判定。

### 测试

- `tests/test_tool_exec.py` +4（超时不重试、并发隔离、非 str 归一、`TOOL_TIMEOUT` 环境变量）；`tests/test_agent_subagent.py` +1（子代理入参校验）；`tests/test_agent_core_fixes.py` +1（delegate_read 畸形参数）。每条均验证过修复前失败、修复后通过。

## [未发布] - 2026-12-30（核心业务 · Agent 核心审计第一批：6 个真 bug）

### 修复

- **重复调用守卫触发后消息序列非法（整轮问答降级成模板）**：`run_agent` 检测到同工具同参数连续 3 次时，旧实现往 messages 追加一条 `system` 后 `break` —— assistant(`tool_calls`) 缺 `tool` 回应（同轮剩余 `tool_call` 也没回应），下一轮请求被 OpenAI 兼容端点判 400 → `AgentUnavailable` → 模板兜底。现在改用 `role=tool` 回填「已跳过」，并补齐同轮剩余调用；被跳过的调用不再计入 `tools_used` / `tool_counts`。
- **轮次用尽兜底成文写死 `MAX_TURNS`**：改用按设置算出的 `turn_cap`（设置页调大工具轮次后，报错文案与上限一致）。
- **技能关闭后路由收窄失效**：`build_toolset` 在有技能被关闭时把 `tool_map` 重置回全量 `ALLOWED_IMPL`，`route=market/ledger` 只收窄了 schema、没收窄执行层（模型喊一个没暴露的工具名也能被执行）。改为在当前（可能已收窄）`tool_map` 上过滤。
- **同轮并发预跑跳过入参校验**：`run_agent` 的并行只读分支只做 JSON 解析，没走 `validate_tool_args`（`extra="forbid"`）→ 非法参数会原样送进 impl。预跑前逐条校验，任一条非法即放弃预跑、走串行分支回填「参数校验失败」。
- **上下文压缩把中途 system 提醒长期置顶**：`context.compact_messages` 把全部 `role=system`（含工具循环中途追加的「上一次工具调用失败了…」等）抽出来置顶并永久保留，模型会误以为「刚才又失败了」。改为只认开头连续的 system 前缀，中途提醒随旧轮次一起折叠。
- **大额审批回执对旧数据无时区时间抛 TypeError**：`_pending_confirm_context` 对不带时区的 `created_at` 做 aware-naive 相减（旧实现只 catch `ValueError`）。补本地时区后再比较，并 catch `TypeError`。

### 测试

- 新增 `tests/test_agent_core_fixes.py` 5 条（重复守卫消息配对×2、并发预跑入参校验、路由收窄×技能关闭、无时区审批回执）；`tests/test_context_compaction.py` +1 条（中途 system 提醒不置顶）。每条都在修复前代码上确认失败、修复后通过。

## [未发布] - 2026-12-30（开源对标改造 · Firefly III Webhook 事件回调）

### 新增

- **Webhook 事件回调**（对标 Firefly III `Webhook` / `WebhookDelivery`）：
  - 表 `webhooks`（url / events / secret / active）+ `webhook_deliveries`（payload / status / attempts / http_status / last_error）；
  - `app/webhooks.py` 纯函数：事件名与 Firefly 对齐（`store_transaction` / `update_transaction` / `destroy_transaction` / `store_budget` / `update_budget` / `destroy_budget`，`any` 表示全部）、消息体 `{uuid, trigger, version, content}`、`X-MoneyHelper-Signature: sha256=<hmac(secret, body)>` 签名（配了 secret 才带）；
  - 入队不阻塞记账：入账 / 批量入账 → `store_transaction`；编辑 → `update_transaction`；删除 → `destroy_transaction`；保存预算 → `update_budget`；
  - 投递：`db.process_pending_webhooks` 逐条 POST（5s 超时），非 2xx / 网络错误最多重试 3 次后标记 failed；调度任务 `webhook_deliver` 每分钟跑一次；`POST /api/webhooks/process` 手动触发；
  - API：`GET/POST /api/webhooks`、`PUT/DELETE /api/webhooks/{id}`、`GET /api/webhooks/deliveries`、`POST /api/webhooks/{id}/test`；
  - 单测 `tests/test_webhooks.py` 6 条（事件匹配/签名、端到端投递 + 验签、重试到 failed、事件过滤与预算事件、校验/测试端点/删除）。

## [未发布] - 2026-12-30（开源对标改造 · Firefly III 交易备注 / 标签 / 对账标记）

### 新增

- 交易扩展字段（对标 Firefly III 交易 `notes` / `Tag` / `reconciled`）：`transactions` 新增 `note` / `tags` / `reconciled` 列（老库 `_migrate_add_columns` 补列）；`app/txmeta.py` 纯函数归一化（备注折叠空白 ≤300 字；标签统一逗号分隔、小写去重 ≤10 个；reconciled 0/1）。
- 入账链路：`add_transaction` / `add_transactions_batch` 接受 `note/tags/reconciled`；`update_transaction` 支持改这三列并纳入撤销快照；`POST/PUT /api/transactions` 透传。
- 规则引擎扩展（Firefly 可映射补齐）：触发 +6（`notes_is/contains/starts/ends`、`tag_is`、`tag_contains`），动作 +5（`set_note`、`clear_note`、`add_tag`、`remove_tag`、`remove_all_tags`）；同时修了规则动作 `set_amount / set_transaction_date / convert_*` 入账时未回写的问题（现在 item/category/amount/date/note/tags 全部按规则结果入库）。
- 前端：流水编辑表单加「标签 / 备注 / 已对账」；规则设置页无参数动作集合与后端对齐（`clear_note`、`remove_all_tags` 隐藏值输入）。
- 测试：新增 `tests/test_tx_meta.py` 4 条；`test_ledger_rules.py` 18 → 22 条。

## [未发布] - 2026-12-30（开源对标改造 · 账本自动规则设置页）

### 新增

- 设置页新增「账本自动规则」分区（`LedgerRulesSection`，设置 → 常规 → 账本自动规则）：规则列表（优先级 / AND·OR / 命中即停 / 停用徽章 + 触发 → 动作摘要）、新建/编辑（15 种触发 + 取反、7 种动作、无参数动作隐藏 value 输入）、删除、**历史试跑**（`POST /api/ledger-rules/{id}/test` 列出命中流水与执行后字段）、**单条试跑**（preview）。补中英文词条。
- 规则引擎从「只有 API」变成有真实页面入口。

## [未发布] - 2026-12-30（开源对标改造 · Firefly III 定期账单：订阅到期自动入账）

### 新增

- **订阅到期自动入账**（对标 Firefly III `Recurrence` 自动生成交易）：
  - `subscriptions` 新增 `auto_post`（默认关）与 `last_posted`（已自动入账月份 `YYYY-MM`）列，新库建表 + 老库 `_migrate_add_columns` 补列；`add_subscription` 支持 `auto_post`。
  - `db.post_due_subscriptions(as_of)`：到扣款日（`as_of >= 当月 due_day`，不足 31 天的月份夹到月末）且当月没自动记过 → 记一笔 `date=扣款日 / item=订阅名 / category=订阅 / amount=-monthly`；同月只记一次；库里已有同名同日同额流水（手工记过）只标已记、不重复入账。
  - 每日调度任务 `subs_auto_post`（与订阅到期巡检同一触发时间）+ 手动触发 `POST /api/subscriptions/post-due`。
  - 录入页「订阅」表单新增「到期自动记一笔流水」勾选（中英文词条）。
  - 单测 `tests/test_subscription_auto_post.py` 4 条。

## [未发布] - 2026-12-30（开源对标改造 · Firefly III 自动预算 reset / rollover / adjusted）

### 新增

- **自动预算**（对标 Firefly III `AutoBudget` + `CreateAutoBudgetLimits`）：`app/calculations/budget_auto.py` + 表 `budget_autobudgets` + `GET/PUT /api/budgets/auto`。
  - 三种模式：`reset` 固定金额；`rollover` 上月结余（上月预算 − 上月支出）> 0 时带入本月（设定金额 + 结余），否则设定金额；`adjusted` 按「上月限额 + 设定金额 − 上月支出」，结果为负回落设定金额；上月无该分类预算时按设定金额（新规则首月）。
  - 打开某月预算（`GET /api/budgets?month=`）时自动补齐「还没设过」的分类，已有预算（手工/之前生成）不动；再打开幂等。
  - 设置页「预算」区新增自动预算规则编辑（分类 / 模式 / 金额 / 启用 / 删除），补中英文词条。
  - 单测 `tests/test_budget_auto.py` 6 条（三种模式纯函数 + API 生成 / 幂等 / 不覆盖手工 / 校验）。

## [未发布] - 2026-12-30（开源对标改造 · 自动规则二期：补齐可映射触发/动作 + 历史试跑）

### 新增

- 规则引擎补齐 Firefly 可映射的触发条件与动作（`app/ledger_rules.py`）：
  - 触发新增 `category_contains / category_starts / category_ends`、`date_is / date_before / date_after`（支持 `YYYY-MM-DD` 与 `today` / `yesterday` / `tomorrow`）。
  - 动作新增 `clear_category`（分类清回「其他」）、`set_amount`（改金额，保留收支方向）、`set_transaction_date`、`convert_deposit` / `convert_withdrawal`（改成收入 / 支出方向）。
  - 新接口 `POST /api/ledger-rules/{rule_id}/test`：历史流水试跑（对标 Firefly `testTriggers`），用该规则扫最近 500 条流水，返回命中前 N 条与执行后的字段；试跑不看 enabled。
- 单测 `test_ledger_rules.py` 13 → 18 条；全量 pytest 2103 通过（基线 2–7 一起验收）。

## [未发布] - 2026-12-30（开源对标改造 · 前端 3 处体验修复）

### 修复（docs/SELF-CHECK.md 发现 2–4）

- **移动端财报 JSON 文本域**：`StatementsPage` 的 textarea 加 `whitespace-pre-wrap break-all overflow-x-hidden`，长 JSON 行自动换行，不再内部横向滚动。
- **总览集中度不再重复**：`risk_checks` 中同一持仓的「标的集中」和「行业集中」占比相同时合并成一条（「贵州茅台 占持仓 100.0% 超过 40% 单一持仓阈值（白酒 行业同样集中）」），不再同一件事两行。
- **未配置模型不显示具体模型名**：`ChatView` 仅当 `health.llm_configured` 为真才把 `modelName` 传给输入区 / TopBar；`ChatInput` 的模型快捷切换同样以已配置为前提。
- 验收：`tsc --noEmit` 0 错误、`npm run build` 通过、vitest 262 通过；后端 `test_analysis.py` 新增合并告警用例。

## [未发布] - 2026-12-30（开源对标改造 · db._count 白名单校名）

### 修复（docs/REVIEW-FINDINGS.md 死配置）

- `db.seed._COUNT_ALLOWED_TABLES` 白名单校名：`audit_log` → `audit_logs`（真实表名），删除本库 schema 中不存在的 `transactions_fts`；`db._count` 调用链（`init_db` 的 `_count("positions")`）保持可用。新增 `tests/test_count_allowlist.py`。

## [未发布] - 2026-12-30（开源对标改造 · nlparse 解析修复）

### 修复（docs/REVIEW-FINDINGS.md #4 nlparse 两条）

- **6 位裸数字不再当金额**（`nlparse_lexicon._parse_amount`）：不带货币单位的 6 位纯数字（`600519`/`000001`/`300750` 等 A 股代码形态）跳过，不再把「转账 600519」记成 60 万元；写「600519 元」带单位仍认。删掉了原先只在股票关键词语境下才拦截的补丁块（改为按形态统一拦截，并支持「买股票 600519 花了 1000 元」取到 1000）。
- **AI 兜底日期非法时保留相对日期**（`nlparse_entry.parse_with_ai`）：模型返回的日期缺失或日历非法（如 2026-13-40）时，先用规则把原话里的「昨天/前天/大前天/显式日期」捞回来，再退今天，不再直接丢成今天。
- 测试：`test_nlparse.py` 新增 3 条（6 位代码不当金额、跳过代码后取真实金额、AI 非法日期保留昨天）。

## [未发布] - 2026-12-30（开源对标改造 · 调度时区与提醒原子性）

### 修复（docs/REVIEW-FINDINGS.md #4 #6）

- **调度 / 提醒统一北京时间**：新增 `app/tz.py`（`CN_TZ = ZoneInfo("Asia/Shanghai")`）作为业务时区真源；CronTrigger / AsyncIOScheduler、晨报与订阅巡检的「今天」、月末结账补偿、`last_run_at` 统一用它（此前日期走 `datetime.now().astimezone()` 系统时区，服务器非 CST 时报告日期/到期窗口会错位；失败路径的 `last_run_at` 是 naive 时间）。
- **订阅提醒原子替换**：新增 `db.replace_memory_by_kind(kind, content)`（单事务删旧写新，异常回滚保留旧提醒），`_check_subscriptions_due` 改用它；顺带修了 `user_memory.kind` 截断到 20 字导致「按 kind 删旧提醒删不掉」的问题（上限提到 40 字，替换时兼容清理旧 20 字记录）。
- 测试：`test_sub_scheduler.py` 新增 3 条（事务回滚保留旧提醒、原地替换、时区 +08:00）。

## [未发布] - 2026-12-30（开源对标改造 · 基线口径修复）

### 修复（docs/REVIEW-FINDINGS.md #2 #3）

- **月收入口径统一**（`app/calculations/baseline.py` + `db.income_baseline`）：月收入 = 近 12 个有流水月份的月均收入；窗口内没有收入流水时回退 `settings.monthly_income`。总览与月度复盘的 DTI、储蓄率、风控 SAVINGS_RATE 标记共用这一个「月收入」；`/api/dashboard` 的 cashflow 新增 `monthly_income` 与 `income_source`（`ledger_avg` / `settings` / `none`）。
- **应急金月数改近 3 个月均值**（`db.essential_baseline`）：必要支出月均 = 近 3 个有流水月份的必要支出均值，应急金月数 = 现金 / 该均值，月初数据不全时不再虚高；`emergency` 新增 `essential_months_used`。
- 新增 `backend/tests/test_baseline_metrics.py` 11 条（纯函数、改前后对比、SQL 与纯函数一致、dashboard 接口）；`test_analysis.py` 3 条按新口径更新。

## [未发布] - 2026-12-30（开源对标改造 · Firefly III 账本自动规则）

### 新增（对标 Firefly III Rules）

- **账本自动规则**（`app/ledger_rules.py` 纯函数引擎 + 表 `ledger_rules` + `/api/ledger-rules*`）：入账前按用户配置的规则自动改摘要 / 分类。
  - 触发条件 9 种：`description_contains / starts / ends / is`（匹配 `item`）、`amount_more / less / is`（比较绝对金额）、`type_is`（收入 / 支出）、`category_is`；`type` 带 `-` 前缀（如 `-description_contains`）或 `negate: true` 取反。
  - `strict=True`（默认）= 全部触发都满足才命中（AND），`false` = 任一满足即命中（OR）；`priority` 小者先执行（同值按 rule_id）；`stop_processing=True` 命中即停。
  - 动作：`set_category`（≤20 字）、`set_item`（≤80 字）。
  - 接口：`GET/POST /api/ledger-rules`、`PUT/DELETE /api/ledger-rules/{rule_id}`、`POST /api/ledger-rules/preview`（试跑：给一条假想流水看命中哪些规则、最终字段）。
  - 单笔 `add_transaction` 与批量 `add_transactions_batch` 入账都会自动执行规则；无启用规则时不改动流水。
- 文档：`docs/reference/firefly-iii.md`（对标笔记）、`docs/reference/PROGRESS.md`（总进度）；单测 `backend/tests/test_ledger_rules.py` 13 条。

## [未发布] - 2026-12-30（开源对标改造 · 基线修复）

### 修复

- 现金流预测 4 条测试（`test_deep_finance.py`）改用固定 `as_of`，不再随运行日期漂移导致 CI 假红；`pytest tests/test_deep_finance.py` 51 条全过。

## [未发布] - 2026-12-05（三平台收口 + 跨月测试修复 + 模型层治理）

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

## [4.27.2] - 2026-11-25（更新入口打磨）

### 修正

- 打开设置页自动静默检查一次更新，用户不必先点「检查更新」才知道有新版本；浏览器模式不会发起请求。
- 更新卡片在「已是最新」后保留手动复查按钮，网络恢复时可重试，不缓存失败状态。

## [4.27.1] - 2026-11-25（应用内升级）

### 新增

- 设置 → 偏好新增“版本更新”卡片：可检查 GitHub / GitCode 的 `latest.json`，发现新版本后一键下载、安装并重启。
- Rust 侧新增 `check_update` / `install_update` 命令，更新包下载后由 Tauri updater 强制校验 minisign 签名，不经过前端转发。
- 主窗口对本地 sidecar 页面启用最小 IPC capability，只放行 `http://127.0.0.1:*` 的 `core:default`，不向公网页面开放。

### 修正

- 发版脚本补齐 `desktop/package.json`、`tauri.conf.json`、`Cargo.toml` 和 Windows `version_info` 的同步，避免桌面版本号再次漂移。
- 代码目录新增 `releases/<version>/`：本地保留 `.deb`、AppImage、NSIS、macOS 包与 `latest.json`，附 `SHA256SUMS.txt` 和安装说明。

## [4.27.0] - 2026-11-25（桌面交付）

### 新增

- **Tauri 桌面壳真正可安装**：`scripts/build-desktop.sh` 先打 PyInstaller sidecar，再调用 `tauri build` 产出 Linux `.deb`/`.AppImage`；Windows NSIS/MSI 与 macOS DMG 由 `.github/workflows/desktop.yml` 三平台矩阵构建。
- **sidecar 生命周期**：桌面启动时选空闲端口、拉起 `moneyhelper-server`、持续消费日志、轮询 `/api/health` 返回 200 后才创建窗口；退出时回收子进程。
- **同源页面**：窗口加载 sidecar 的 `http://127.0.0.1:<port>/`，前端与 API 同源，不再出现 `tauri://localhost` 请求 `/api` 失败。
- **updater 签名**：生成并写入 minisign 公钥，CI 用 `TAURI_SIGNING_PRIVATE_KEY` 签更新包；端点优先 GitHub Release，GitCode 作第二来源。
- **图标集**：生成 Windows ico、macOS icns、Linux png 与 Store 图标，安装包不再只有一张 32px 图。
- **构建脚本与文档**：`desktop/README.md` 写明启动链路、签名与跨平台边界；workflow 同时保留原 PyInstaller 单文件与 Tauri 安装包。

### 修正

- 修复 `externalBin` 未配置、sidecar 不在产物里的缺口；构建脚本按 `rustc` target triple 复制二进制。
- 修复桌面 `version` 长期停在 4.16.0、`Cargo.toml` 停在 4.8.0 的漂移，统一到单一真源 4.27.0。
- 修复 PyInstaller 整目录收集 LiteLLM 数据：改为按扩展名收齐 LiteLLM 运行时数据（价格表、tokenizer、`containers/endpoints.json`），同时排除未使用的 `boto3`/`botocore`/`pandas`，避免在 FUSE 盘上遍历 27MB 服务模型时卡死。
- 修复打包版启动即崩：补齐 `rfc3987_syntax` 语法文件、`jsonschema_specifications`/`openapi_spec_validator` schema、`certifi` 证书与 `tzdata`；这些都是 import 期直接读文件、静态分析发现不了的包数据。
- 修复关闭窗口后 sidecar 残留：PyInstaller onefile 是「bootloader + 真实子进程」两段，退出时按进程树回收，不再留下后台占端口。
- 新增 `scripts/make-latest-json.py` 与 workflow `manifest` job：三平台构建成功后汇总带签名的 `latest.json`，桌面端「检查更新」才真正可用。
- macOS 构建目标补 `app`，产出 updater 需要的 `.app.tar.gz`；清单的 darwin 条目改指该文件，不再误用 DMG。
- 修 CI 门禁：契约检查识别 `APIRouter` 前缀；重复的时间/JSON/文案助手收敛到真源；Ruff 清零；i18n 基线刷新到当前真实存量，仍拦截新增硬编码。
- 补 `pypdf` 运行时依赖：此前桌面 sidecar 与 CI 都没装，PDF 正文提取会静默为空；现在附件检索与发票 PDF 解析可用。
- Linux 桌面包固定在 `ubuntu-22.04` 构建并检查 GLIBC 上限：4.27.0 初版在 24.04 产物依赖 GLIBC 2.39，Ubuntu 22.04 装后无法启动，实测已改为 2.35 基线。

## [4.26.0] - 2026-11-25（发票批量入账）

### 新增

- **第五个托管动作**：`invoice_post`，把发票夹里本期已确认的费用票按费用、进项税、应付三科生成已过账凭证，默认 `manual`。
- **三科可配**：默认 `6602` 管理费用、`2203` 应交税费、`2202` 应付账款；校验科目存在、启用且类型匹配（费用/资产或负债/负债资产权益）。
- **批量边界**：单次最多 100 张，默认本批价税合计上限 `50000` 元，`0` 不限；超限时自动模式回落 `awaiting`。
- **采购应付去重**：`payables.invoice_no` 已登记同一发票号时跳过，避免与采购应付审批重复入账。
- **单事务与幂等**：`invoice_post_batch` 单事务写凭证与 `invoice_postings`，任一张状态/日期/金额/税额变化整批回滚；`(user_id, invoice_id)` 主键挡住重复入账。
- **溯源与反冲**：每张发票写 `record_provenance("invoice_post", ...)`，凭证 `status='posted'`、`source='invoice'`，可在总账反冲。
- **托管顺序**：`run-all` 改为发票入账→银行匹配→归因→月结→税务交接。
- **前端**：托管台扩为五张动作卡，发票卡可配三科与本批上限；结果区分手动计划、无候选、超限待确认与执行成功，显示本批金额/待入账/已入账张数。
- **发票夹**：`parsed` 可直接“确认”；有入账记录显示“已入账”，与 `confirmed` 状态区分。
- **演示种子**：种入办公耗材 ¥113（税 ¥13）与快递月结 ¥220（税 0），合计 ¥333。

### 修正

- 演示重置只清 `invoice_postings` 与 `invoices`，却留下上一轮 `source='invoice'` 凭证；现在连同凭证行一起清理，避免越重置越多无法追溯的旧发票凭证。
- 无候选文案由“当期没有已确认的费用发票”改为“当期没有待入账的已确认费用发票（可能已入账，或采购应付已登记）”，避免发票已入账时误导。
- 只评估与手动模式共用“手动模式”文案，自动模式点“只评估”也会说成手动；现在按 `dry_run` 区分，发票/银行/归因分别显示“只评估：为 n 张/笔生成了计划”。

### 安全

- 只处理费用票，不碰收入票、采购应付与发票识别结果；同号采购应付直接跳过。
- 写凭证前校验账期已打开；缺期间或已关账直接阻断，不新建期间。
- 不改发票金额、税额与状态；入账关系单独存表，重复执行被幂等表挡住。

### 验证

- 后端全量 `1989 passed, 1 warning in 258.86s`；`test_autopilot.py` 22 项、演示测试 2 项通过。
- 前端 `36 files / 247 tests passed`（71.86s）；`tsc`、`build` 通过。
- 真实 API：手动评估 2 张 / ¥333 不写；自动执行写入 `GL-202611-0004`、`GL-202611-0005`；重复评估被挡住。
- 浏览器：发票卡计划态与执行态、发票夹“已入账”徽章、暗色与 390×844 移动端均通过；截图 `217`–`221`。

## [4.25.0] - 2026-11-25（银行流水批量匹配）

### 新增

- **第四个托管动作**：`bank_match`，按账期把未匹配的银行支出与已付款记录配对，默认 `manual`，沿用三档模式。
- **唯一候选边界**：同租户、同银行账户、同金额、日期相差不超过窗口；默认窗口 `3` 天（可配 `0–30`），默认本批合计上限 `50000` 元，`0` 表示不限。
- **歧义跳过**：同一流水命中多笔付款、或同一付款命中多条流水时整组跳过，不猜；没有唯一候选时 `blocked` 并说明原因。
- **批量写回**：新增 `bank_match_candidates` 与 `bank_match_batch`，单事务原子写，任何一笔失效整批回滚；单次最多 100 条，超限部分留在 `pending`。
- **溯源与撤销**：每条匹配写 `record_provenance("bank_match", ...)`，记录付款号、金额、流水日期、批次与账期；可在银行页撤销。
- **托管顺序**：`run-all` 改为银行流水匹配→归因→企业月结→税务交接。
- **演示种子**：演示重置清理银行表，并在企业总账初始化后种入云仓耗材 ¥148 与顺丰月结 ¥220，预期匹配 2 笔、合计 ¥368。
- **前端**：托管台扩为四张动作卡，桌面端 2×2、移动端单列；银行卡可配本批合计上限与日期窗口，结果区分手动计划、无候选、超限待确认与执行成功。

### 修正

- 托管台四张卡在 1040px 内容区被压到约 240px；桌面端改为两列，不再沿用三列。
- 归因以外的金额默认值按动作区分：银行/税务为 `50000`，归因仍为 `10000`。
- 银行卡切换模式、失焦或保存时统一带上 `max_amount`，避免只改模式却丢掉金额上限。

### 安全

- 批量匹配只改流水与付款的匹配关系，不动金额、余额、日期与凭证；歧义一律跳过。
- 计划后流水/付款状态变化、金额或账户不一致、日期超出窗口时整批回滚，不半途写入。
- 不接银行直连，不代划款；流水仍来自用户导入。

### 验证

- 后端全量 `1984 passed, 1 warning in 269.83s`；新增 5 项银行匹配测试，`test_autopilot.py` 共 17 项通过。
- 演示重置 `test_api.py -k demo` 通过；前端全量 `36 files / 247 tests passed`（73.40s）。
- 浏览器：手动计划 2 笔 / ¥368 不写入，自动执行配对 2 笔，流水状态 `matched`，溯源 2 条；暗色与 390×844 移动端正常。
- 截图 `docs/screenshots/213`–`216`。

## [4.24.0] - 2026-11-25（归因托管）

### 新增

- **第三个托管动作**：`attribution_confirm`，按账期读取收支归因候选，在月结前批量确认规则命中。
- **自动确认边界**：只确认 `custom_rule` / `rule` 来源；`history` 同类不自动确认。默认最低置信度 `0.7`，默认本批合计上限 `10000` 元，单次最多 100 条。
- **超限与无候选**：本批合计金额超过上限时，自动模式也回落 `awaiting`；没有达标候选时 `blocked` 并说明原因。
- **写回与回滚**：执行走 `batch_apply_confirmations` 单事务原子写，分类在计划后变化会整批拒绝；每条写确认快照并追加 `record_provenance`，可在归因页回滚。
- **托管顺序**：`run-all` 改为归因→企业月结→税务交接，先整理分类再生成月结与税务包。
- **前端**：托管台扩为三张动作卡；归因卡可配本批合计上限与最低置信度，切模式即保存；结果区分手动计划、候选笔数、已确认笔数、超限待确认与阻断。

### 修正

- 归因结果文案按动作区分，不再把“只改流水分类”说成“没有动外部数据”或“进了交接台账”。
- 托管台边界说明补上归因能力，避免仍只写投递与月结。

### 测试与交付

- 后端全量 `1979 passed, 1 warning in 287.14s`；新增 4 项归因托管测试。
- 前端 `36 files / 247 tests passed`（71.55s）；`tsc`、`build` 通过。
- 截图 `209-autopilot-4240-light.png`、`210-autopilot-4240-executed.png`、`211-autopilot-4240-dark.png`、`212-autopilot-4240-mobile.png`。

## [4.23.0] - 2026-11-24（AI 托管台与电商经营测算）

### 新增

- **AI 托管台**：新增 `app/autopilot.py`、`app/routes/autopilot.py`、`app/db/schema_autopilot.py`、`app/db/autopilot.py`，按用户 + 动作保存 `manual / assist / auto` 三档策略。
- **规则字段**：税务动作可预设通道与自动执行上限（默认 50000，0 表示不限）；超阈值、缺通道、数据阻断回落为 `awaiting` 或 `blocked`。
- **两个真实动作**：`tax_deliver` 复用税务核对包与 4.22 外部投递层；`month_end_close` 复用 `enterprise_month_end` 工作流，幂等键按租户 + 账期。
- **执行顺序**：`run-all` 先月结、后税务交接；新增 `dry_run`，只评估不触发外部动作，仍记决策。
- **决策台账**：`autopilot_decisions` 记录 `manual / awaiting / executed / blocked / failed`，每用户最多 300 条。
- **接口**：`GET /api/autopilot/overview`、`GET/PUT /api/autopilot/policies`、`POST /api/autopilot/actions/{key}/run`、`POST /api/autopilot/run-all`、`GET /api/autopilot/decisions`。
- **电商经营测算**：新增 `app/calculations/ecommerce.py`、`app/routes/ecommerce.py`、`app/db/schema_ecommerce.py`、`app/db/ecommerce.py` 与 `ecommerce_scenarios` 表；确定性计算净利、净利率、单均净利、客单价、退款率、当前 ROAS、盈亏平衡广告费/ROAS 与告警。
- **电商接口**：`POST /api/ecommerce/calculate`、`GET/POST /api/ecommerce/scenarios`、`DELETE /api/ecommerce/scenarios/{id}`。
- **开放平台**：连接中心新增 `commerce` 分类与抖店、淘宝、拼多多、有赞四入口，授权后只读订单/账单，不代下单。
- **MCP**：插件市场新增 `Playwright MCP（浏览器授权读取）`，用于商家后台授权读取，不代下单、不改价。
- **前端**：新增 `AutopilotPage.tsx`、`EcommercePage.tsx` 与 `autopilot` / `ecommerce` 顶层视图；导航、命令面板与中英文案同步。

### 修正

- 手动模式即使请求带 `confirm=true` 也只出计划，不会绕过“绝不执行”的边界；`dry_run` 统一标记在决策里。
- 托管/电商参数错误由 500 改为 400；金额阈值、GMV、成本等非有限数字直接拒绝，避免 NaN 绕过阈值。
- 托管台切换模式后旧结果仍显示旧模式；改为切模式清空该动作的结果，避免把旧计划当新规则。
- 电商页删除方案后「已保存」提示仍残留；改为保存提示 2.2 秒自动消失，删除成功即清。
- 电商净利率/退款率曾按比例直接显示为百分数；改为乘 100 后展示。
- 抖店名称过长在卡片头被截断；缩短为「抖店开放平台」。

### 安全

- 托管 `auto` 也只在规则内执行；金额超阈值、通道未就绪、数据阻断都会回落，不绕过确认。
- 投递仍复用 4.22 的 fail-closed、TLS/HTTPS 限制、幂等键与回执留痕；`duplicate` 不重复发信或重复 POST。
- 托管不新增税局直连、银行划款、法定合并或社区代发布；没有资质与授权的地方仍停在边界说明。

### 验证

- 后端全量 1975 项通过（261.90s）；前端 36 文件 / 247 项通过（71.74s）；`tsc` 与 `build` 通过。
- 浏览器：手动只评估、助理待确认、确认后执行、幂等去重、自动月结执行、电商保存/删除、电商分类、Playwright MCP 均完成验收。
- 截图 `docs/screenshots/199`–`208`。

## [4.22.0] - 2026-11-24（外部投递通道：真实 SMTP 与签名 HTTPS 网关）

### 新增

- **真实出站层**：新增 `app/external_delivery.py`，支持 `smtp`、`tax_gateway`、`bank_gateway`、`audit_gateway` 四类通道。
- **SMTP**：`smtplib` 真发信，支持 STARTTLS / SSL / 本机明文联调；邮件附包体 JSON、SHA256 摘要，付款包附 CSV；返回受理收件人、拒收与 Message-ID。
- **HTTPS 网关**：`httpx` 真 POST，带 `X-MH-Timestamp`、`X-MH-Signature`（HMAC-SHA256）与 `Idempotency-Key`；记录状态码、回执号与响应片段。
- **通道管理**：`GET/PUT/DELETE /api/external/channels`、`POST /api/external/channels/{id}/test`、`POST /api/external/deliver`、`GET /api/external/deliveries`。
- **存储**：新增 `external_channels` 与 `external_deliveries`；密钥只进 vault，配置只存非敏感参数。
- **幂等**：同用户、通道、包类型、包 ID、来源摘要组合哈希；已受理重复投递返回 `duplicate`，不重复外发。
- **台账联动**：投递成功自动进交接台账，失败写 `HANDOFF_SEND_FAIL` 审计，不伪装成功。
- **前端**：新增 `ExternalDeliveryCenter.tsx`，四张通道卡、配置侧栏、二次确认投递、最近投递与台账投递徽章；中英文案补约 80 键。

### 修正

- 通道目录漏 `channel_id`，`readiness()` 识别成 `unknown`，四张卡显示“未知通道”；已补 `channel_id: spec["id"]`。
- 税务 `filing_channel`、付款 `execution_channel`、合并 `audit_basis` 本身就是“无外部通道”的阻断项，不再反过来阻断投递；只拦真正的数据阻断项。
- 无密码的本机 SMTP 已就绪但测试按钮按 `configured` 被禁用；改为按 `ready` 判断。
- SMTP 投递摘要的附件数原先在发送后补、未回写数据库；改为创建投递前计算并落库，税务包固定 2 个附件。

### 安全

- 外部邮箱必须 STARTTLS / SSL；明文只允许本机测试且需 `MH_ALLOW_LOCAL_CHANNELS=1`。
- 外部网关只允许 HTTPS；拒绝 URL 内嵌账号密码、内网与保留地址；本地 HTTP 联调同样需显式环境变量。
- 无密钥、未启用、地址缺失时 fail-closed；SMTP 用户名与授权码必须成对；网关签名密钥 16–128 字符。

### 边界

- `accepted` 只代表对端受理，不代表税局申报成功、银行付款成功或审计意见。
- 税局直连仍需乐企准入或服务商通道；资金划转仍需持牌通道与授权；法定合并仍需审计口径；五社区代发布仍需平台账号与授权。
- 4.22.0 只交付真实投递层，不宣称上述外部动作已完成。

### 验证与发布

- 后端 1960 项通过（306.75s）；前端 36 文件 / 247 项通过（79.86s）；`tsc` 与 build（18.76s）通过。
- `ExternalPacketPanel` 分包 67.03 kB / gzip 15.18 kB。
- 本地真实验收：SMTP 测试与税务包业务邮件均发出；税费网关收到签名 POST 并返回 `SINK-RECEIPT-4220`；两笔投递 `accepted` 落库。
- 浏览器验收亮色、暗色、390×844 移动端与配置侧栏；截图 `192`–`198`。
- 版本升到 4.22.0；功能提交与五远端 SHA 见 `docs/RELEASE-4.22.0.md`。

## [4.21.1] - 2026-11-24（外部协同界面可视化重构）

### 变更

- **顶部总览**：外部协同页改为 28px 圆角渐变 Hero，标题 25/30px；右侧 92px 交接进度环；下方四格指标（底稿、勾稽通过、已留档、已线下交接）配 26px 数字与进度条。
- **税务包**：税费净额升到 32–36px；新增 136px 双段环表达费用/利润占收入比例与利润率；八项勾稽改双列检查卡，科目余额改双列科目卡，负余额红色显示。
- **付款包**：新增纯 SVG 现金安全垫图（期初、流出、支付后现金、0 基线与安全垫虚线）；缺口独立红色提示；付款指令从表格改成按日期排列的时间线卡。
- **合并包**：合并收入/净利润/资产按收入归一化为比例条；主体表改成持股卡（持股比例、`full/proportional`、已纳入/未纳入）；来源摘要改成带链图标的长摘要条。
- **交接台账**：宽表格改成记录卡；桌面宽屏两列、窄屏一列，卡片内部随宽度横排/竖排；移动端留档与线下交接改为上下两段，日期不截断；与备注相同的交接备注不再重复。
- **组件**：新增 `components/external/ExternalVisuals.tsx`（`DonutRing`、`OverviewMetric`、`FigureBlock`、`CashFlowChart`、`ScaleRow`、`ProgressLine` 等），全部使用现有主题变量，不新增图表依赖。
- **字号与移动端**：台账日期、摘要、备注上调到 12–12.5px；390×844 下说明文字两行并用 `text-wrap: balance` 均分。

### 修正

- Hero 交接环中心重复显示“交接进度”，改为“已交接”。
- 移动端总览说明单行截断，改为最多两行；台账时间线在窄卡片里被截断，改为自适应横/竖排。

### 边界

- 只改表现层：`/api/external/*` 契约、包体字段、`source_hash`、留档/确认状态机、审计链与账务结果均未变。
- 环图、柱图、比例条只表达比例，不代表税局申报、资金划转或审计意见。

### 验证与发布

- 前端全量 36 文件 / `247 passed`（69.91s）；后端全量 `1957 passed`（249.62s）；`tsc` 与 build（18.46s）通过。
- `ExternalPacketPanel` 分包 44.71 kB / gzip 10.26 kB。
- 浏览器验收亮色、暗色、390×844 移动端与移动端台账；截图 `184`–`191`。
- 功能提交 `fa007cd1d9fea8d966085a48c96ef02ee3832ae4`；版本升到 4.21.1。

## [4.21.0] - 2026-11-24（交接留档与线下确认）

### 新增

- **交接台账**：`GET /api/external/handoffs?limit=`。合并 `HANDOFF` 与 `HANDOFF_ACK` 审计事件，按 `packet_id` 输出类型、期间、来源摘要、留档时间、线下确认时间、备注与状态；响应含总数、仅留档、已交接与边界说明。
- **留档**：`POST /api/external/handoffs`。按 `tax|payment|consolidation` + `YYYY-MM` 生成包并追加 `HANDOFF` 事件；同 `packet_id` 幂等，重复调用 `created=false`。
- **线下确认**：`POST /api/external/handoffs/ack`。只允许已留档的包转为 `handed_over`；未留档 404，重复确认 `updated=false`。
- **来源摘要**：税务包与付款包补 32 位 `source_hash`，覆盖包体除 `generated_at` 与摘要本身外的全部字段；台账与当前同 `packet_id` 包比对，显示「与当前包一致 / 不一致」。
- **前端交接台账**：三卡新增「留档」，底部台账支持操作备注、状态徽标与「标记已线下交接」；亮暗主题与 1800×931 验收。
- **复用审计链**：不新增业务表、不写迁移；`detail` 存 JSON 并受 500 字符截断，备注前后端限 120 字。

### 边界

- 留档不是税局受理回执，线下确认不是银行付款回单，也不是审计意见。
- 台账只追加，不提供删除/篡改入口；不改账、不改资金计划、不改合并结果。
- 状态只有 `archived` 与 `handed_over`，不出现 `submitted`、`paid`、`audited`。

### 验证与发布

- 后端定向 3 项通过；全量 `1957 passed / 313.44s`。
- 前端 36 文件 / `247 passed / 70.20s`；`tsc` 通过；build 24.31s。
- OpenAPI `4.21.0` / 352 paths，新增 `GET/POST /api/external/handoffs` 与 `POST /api/external/handoffs/ack`。
- 浏览器演示 2026-11：税务包留档→备注→线下确认，付款包留档；台账 2 条、仅留档 1、已交接 1，摘要均与当前包一致；演示审计链 `ok=true`、64 条。
- 截图 `181`–`183`；版本升到 4.21.0，`PREVIOUS_VERSION=4.20.0`。

## [4.20.0] - 2026-11-24（外部协同前置层）

### 新增

- **税务申报核对包**：`GET /api/external/tax-packet?period=YYYY-MM`。复用单月财税时序，只读已过账凭证，汇总收入/费用/利润/现金/税费/借贷/科目，输出八项勾稽；`submission_status=not_submitted`，不生成申报表、不提交税局。
- **付款指令草稿包**：`GET /api/external/payment-packet?period=YYYY-MM`。把资金计划流出逐笔转成付款草稿，标计划日期、账户、收款方、金额、确定性与复核提示；`execution_status=draft_only`、`can_execute=false`，不校验余额、不发起支付。
- **合并审计包**：`GET /api/external/consolidation-packet?group_id=&period=YYYY-MM`。包装管理口径合并底稿、主体状态、抵销、合并摘要、warnings 与稳定 `source_hash`；`basis=management`、`audit_status=not_audited`，不出法定意见。
- **前端外部协同页**：财务工作区「账务」组新增「外部协同」，三卡片展示状态、指标、勾稽、明细与边界；税务/合并下载 JSON，付款下载 UTF-8 BOM CSV；亮暗双主题与手机入口同步。
- **无新表、无迁移**：73 张业务表保持不变；三个接口全部只读。

### 验证与发布

- 后端定向 3 项通过；全量 `1954 passed / 332.54s`。
- 前端 36 文件 / `246 passed / 77.17s`；`tsc` 通过；build 23.78s。
- OpenAPI `4.20.0` / 350 paths；浏览器真实下载并核验 `TAX-202611-f9ccecd1.json`。
- 截图 `177`–`180`；版本升到 4.20.0，`PREVIOUS_VERSION=4.19.0`。

## [4.19.0] - 2026-11-24（企业预算与资金计划 + P1）

### 新增

- **企业预算**：新增 `enterprise_budget_plans` / `enterprise_budget_lines`，按 `YYYY-MM` 编制收入/费用预算；只允许现存收入、费用科目，金额分存储，重复科目与负数拒绝，单计划最多 200 行。
- **预算执行对比**：实际数只取 `status=posted` 总账凭证，收入按贷方净额、费用按借方净额；未预算但有实际数的科目标 `unbudgeted`，草稿单独计数并 warning。
- **资金计划**：新增 `enterprise_cash_plans` / `enterprise_cash_plan_lines`，按日期编现金流；方向 `in/out`、现金科目仅 `1001/1002`、确定性 `high/medium/low`、金额必须为正且日期必须落在目标月份。
- **现金推演**：期初余额由用户填写；实际数只汇总已过账现金分录；输出期末余额、计划/实际到日、差异、逐日 `series` 与安全垫 warning。
- **7 个计划接口**：期间列表、预算读写/报表、资金读写/报表；读 `gl:read`、写 `gl:write`，保存写 provenance。
- **个人资产调优**：仪表盘新增 `asset_tune` 与前端卡片，输出流动性、高息负债、集中度、再平衡、储蓄率五类确定性候选，每条带影响、风险、金额与“需确认”，不代下单/还款/预测收益。
- **财税时序下钻**：`GET /api/finance/timeline/{month}` 返回单月已过账凭证与逐行科目；前端月份行可展开查看凭证，再点收起。
- **归因规则增强**：规则新增商户、金额区间（分）、成员维度；匹配时任一不满足即跳过，候选写明命中维度；老库补列。
- **演示数据**：演示租户 2026-11 预算收入 42 万/费用 21 万，资金计划含回款 41 万、付款 20 万、税费 3 万与 15 万安全垫；重置可复现。

### 变更

- 业务表从 69 张增至 73 张；新增 `backend/app/db/schema_plan.py`、`enterprise_plan.py`、`routes/plan.py`、`frontend/src/lib/use-enterprise-plan.ts`、`components/EnterprisePlanPanel.tsx`。
- 财务工作区新增「预算资金」页签；`budget` 归入 `statements` 入口，不新增顶层导航。
- 版本升到 4.19.0：`backend/app/version.py`（`PREVIOUS_VERSION=4.18.0`）、`pyproject.toml`、`frontend/package.json`、`frontend/package-lock.json`。

### 边界

- 预算/资金计划都是管理口径，不生成凭证、不划转资金、不改变账本。
- 资金计划期初由用户填写，不从历史账套反推；实际数不包含未过账草稿。
- 资产调优不构成投资建议，所有动作需用户确认。
- 归因规则没有“账户”维度：`transactions` 没有账户字段，不造无法匹配的伪字段。
- 税局直连、真实资金划转、法定合并、五社区代发布仍受资质/授权约束，未在本轮交付。

### 验证

- 后端新增定向测试 13 项：预算/资金计划 4 项、财税时序与归因维度 6 项、资产调优 3 项，全部通过。
- 后端全量：`1951 passed, 1 warning in 290.91s`（日志 `/tmp/mh-4190-backend.log`），warning 为 SSE 测试收尾噪声。
- 前端全量：35 文件 / 245 项通过（69.20s）；`tsc --noEmit` 通过；`npm run build` 17.62s。
- 浏览器实机验收：预算收入 420,000 / 实际 410,000、管理费用 210,000 / 实际 200,000、未预算 6603 30,000；资金计划期初 200,000、期末 380,000、实际到日 410,000；财税时序展开 2026-11 可见 3 张已过账凭证与逐行科目；归因规则表单可见商户、成员、金额区间；资产调优给出集中度与储蓄率 2 条候选。
- 截图 `171`–`176`：预算页、资金计划、时序下钻、归因新维度、资产调优、暗色资金计划。
- 五远端推送同一代码提交 `1123473`；`main` 当前已同步。

## [4.18.0] - 2026-11-24（企业多主体管理合并）

### 新增

- **集团与合并范围**：新增 `tenant_groups`、`tenant_group_entities` 两张表。集团只对创建者可见可管；主体必须是当前用户的有效成员租户。一个集团最多 20 个主体，同一 owner 下 active 集团名唯一。
- **两种纳入方式**：`full` 只允许 100% 持股并按科目全额纳入；`proportional` 按持股比例折算借/贷发生额。不做权益法，不自动计算少数股东权益。
- **抵销分录**：新增 `consolidation_adjustments`，按明细行保存科目、借贷金额与摘要；每张凭证写入时校验借贷平衡，未知科目、金额非正、借贷同侧均拒绝。合并时叠加到聚合试算表，不回写任何主体。
- **管理口径合并报表**：按目标 `YYYY-MM` 逐个主体读取期间与 `gl_trial_balance`；缺期间标 `missing`、无已过账凭证标 `no_posted`，不用 0 冒充。输出单体摘要、按持股折算、抵销后合并、科目底稿、集团三表与 `analyze_statements` 预警。
- **集团内新建企业主体**：可在合并页直接新建企业租户，自动写 owner membership 并铺默认科目表，省去先手工建租户再回来纳入的往返。
- **成员资格运行时复查**：每次合并重新校验集团成员是否仍是该主体有效成员；资格被撤销的主体标 `no_access` 并排除，不凭旧集团范围继续读账。
- **12 个合并接口**：集团列表/创建/详情/删除；可纳入租户；纳入已有主体/新建主体/移出；合并报表；抵销列表/创建/删除。所有写操作写 provenance。
- **前端多主体视图**：财报页内新增「单体财报 / 多主体合并」切换，不新增顶层导航。包含集团与期间选择、主体卡、缺账提示、三列金额对照、科目底稿 CSV 导出、抵销分录新增/删除和暗色适配。
- **演示集团**：`grp_demo` 由总部 100% full、子公司 80% proportional、待建账分部 20% proportional 组成；预置 2026-11 内部销售抵销 320 元，缺账主体显式排除。

### 变更

- `schema_enterprise.py` 挂载合并三表；数据库业务表从 66 张增至 69 张。
- 演示重置新增集团、范围、抵销清理，并重建 `10000002` 的科目、期间与已过账凭证；`10000003` 保持缺账。
- 版本升到 4.18.0：`backend/app/version.py`（`PREVIOUS_VERSION=4.17.3`）、`pyproject.toml`、`frontend/package.json`、`frontend/package-lock.json` 根两层。

### 边界

- 管理口径，不是法定合并；不用于审计披露或税务申报。
- 不自动识别内部交易、不做抵销模板与跨期结转、不做外币折算、不做 NCI/权益法/合并商誉/合并现金流量表。
- 比例折算尾差保留并 warning，不自动抹平。
- 集团与抵销只对创建者可见，未做多人协同与审批。

### 验证

- 后端新增 7 项定向测试（含成员资格撤销、NaN 持股与小数分拒绝）；全量 `1942 passed, 1 warning in 316.77s`。
- 前端 34 文件 / 243 项通过（75.47s）；`tsc --noEmit` 通过；`npm run build` 18.53s。
- 浏览器：3 主体中 2 个已过账、1 个缺期间；2026-11 单体收入 411,200、按持股折算 410,960、抵销后 410,640；抵销合计 320；合并试算借贷各 641,680。
- 文档：新增 `docs/CONSOLIDATION-4.18.0.md`；截图 `167`–`170`。

## [4.17.3] - 2026-11-24（归因规则配置、批量确认与误判回滚）

### 新增

- **自定义归因规则**：新增 `attribution_rules` 表与规则 CRUD 接口。规则包含名称、关键词、目标分类、方向、优先级和启用状态；按 `enabled DESC, priority DESC, created_at ASC` 取第一条命中，大小写不敏感、支持中文。内置分类与自定义分类合并展示，允许输入「办公软件」这类非内置分类。
- **候选融合**：`finance_attribution` 新增 `custom_rule` 来源，置信度 0.92，候选带 `rule_id`、命中关键词与依据；扫描结果额外返回每条规则本次命中数。规则仍只产出候选，不自动改账。
- **批量确认**：`POST /api/finance/attribution/confirm-batch` 最多 100 条，先全量校验再单事务逐条写回；任一条流水不存在、原分类已变化、分类无效或 id 重复，整批 400，不部分成功。
- **误判回滚**：新增 `attribution_rollbacks` 表与 `POST /api/finance/attribution/rollback`。仅当流水当前分类仍等于确认分类时恢复原分类、删除 active confirmation 并写入撤销证据；若确认后又人工改过分类则 400，避免覆盖后续判断。
- **确认明细与统计**：`GET /api/finance/attribution/confirmed` 返回最近确认的原分类 → 新分类；`GET /api/finance/attribution/stats` 按来源与规则聚合确认/回滚数，规则卡片的采纳与回滚使用同一口径。
- **前端规则与批量操作**：归因页新增「规则设置」折叠区（列表、启用/停用、编辑、删除、新增、测试预览）、行级复选框与本页全选、批量确认、最近确认列表与单笔撤销。中文/英文各补约 30 条文案。

### 变更

- 演示重置 `_DEMO_TABLES` 增加归因规则、确认、回滚与自动化运行/告警表；重置后规则 0、确认 0、回滚 0，避免旧演示确认穿透新账本。
- 归因域缓存失效改为 predicate 前缀匹配。`queryKey: ["/api/finance/attribution"]` 不会命中 `"/api/finance/attribution/rules"`，因为 React Query 按元素相等做前缀匹配；修复前保存规则后列表仍显示 0/20。
- 单条确认也统一失效候选、规则、确认列表与统计，不再只刷新候选。
- 版本升到 4.17.3：`backend/app/version.py`（`PREVIOUS_VERSION=4.17.2`）、`pyproject.toml`、`frontend/package.json`、`frontend/package-lock.json` 根两层。

### 边界

- 规则只匹配摘要关键词，不做正则、金额区间、账户或商户 ID 匹配；没有规则版本历史与自动学习。
- 批量确认上限 100 条，不跨租户；确认与回滚都是显式人工动作。
- 回滚只撤销归因，不改金额、日期或凭证；已过账凭证的分类修正仍需走既有冲销/更正流程。
- 没有邮件、短信或 Webhook 通知；规则命中与撤销只在站内展示。

### 验证

- 后端定向 `tests/test_finance_timeline.py` 4 项通过（15.51s）；后端全量 `1935 passed, 1 warning in 246.84s`。
- 前端 34 文件 / 243 项通过（68.45s）；`tsc --noEmit` 通过；`npm run build` 18.20s。
- 浏览器：创建「云资源」规则（「云 GPU」→「办公软件」，支出，P10）后扫描命中 1 笔；批量确认 2 笔后规则累计采纳 1、最近确认出现 2 条；撤销「深夜打车回家」后回滚徽标为 1，流水回到候选池。
- 文档：新增 `docs/ATTRIBUTION-4.17.3.md`；截图 `164-attribution-rules.png`、`165-attribution-batch-confirm.png`、`166-attribution-rollback.png`。

## [4.17.2] - 2026-11-24（调度韧性：退避重试、死信告警、重放与启动补偿）

### 新增

- **步骤级指数退避**：`automation_runner` 对幂等步骤做自动重试：月度自动结账最多 3 次、关账快照最多 2 次，间隔 0.5s→1s；每次尝试数与总耗时写入 `steps_json`，不吞失败。同步、收件箱可能重复导入，**不自动重试**，只进死信由人决定。
- **死信告警表**：新增 `automation_alerts`，失败/部分失败运行各一条告警，含 severity、message、acknowledged_at；同一 run 唯一，重放不会覆盖原告警。
- **告警接口**：`GET /api/automation/alerts`、`POST /api/automation/alerts/{id}/ack`、`POST /api/automation/runs/{id}/replay`。确认只清未读，不改运行证据；重放生成新的 run（`trigger=replay`），旧记录保留。
- **启动补偿**：`recover_missed_month_end` 在调度器启动时检查上月期间：存在、未关账、本月没有成功定时运行，才用日期幂等键补跑；每小时同步与十分钟收件箱不补跑，避免停机恢复时一次性重复导入。
- **前端死信区**：定时产出面板显示未读告警数、消息、确认与重放按钮；重放后刷新运行列表。中英文各补 6 条文案。

### 变更

- `automation_runs.steps_json` 每个步骤新增 `attempts`；旧步骤字段保持兼容，前端不依赖新字段也能渲染。
- 运行触发类型增加 `replay` 与 `catchup`；`latest_scheduled_run` 把 `schedule/catchup` 视为定时运行，人工与重放不计入补偿判定。
- 版本升到 4.17.2：`backend/app/version.py`（`PREVIOUS_VERSION=4.17.1`）、`pyproject.toml`、`frontend/package.json`、`frontend/package-lock.json` 根两层。

### 边界

- **不是通用重试框架**：只对月结/关账快照自动退避；其他步骤失败必须人工判断，因为重复导入会污染账本。
- **没有外部告警通道**：没有邮件、短信、Webhook、企业微信推送；当前只有站内面板与 API。
- **停机补偿只覆盖月结**：小时级同步、十分钟收件箱在停机期间错过的窗口不补跑，恢复后等下一次触发；这是防止重复导入的明确取舍。
- 调度器仍是内存 JobStore；多 worker 部署时锁只在单进程内生效，没有分布式队列。
- 演示截图使用演示租户预置的一条失败运行；真实租户账本未被写入。

### 验证

- 后端全量 `1933 passed`（248.32s）；新增 3 项：退避尝试数、死信告警确认/重放、启动补偿关账与幂等。
- 前端 34 文件 / 243 项通过（75.95s）；`tsc --noEmit` 通过；`npm run build` 成功（17.94s）；新增/修改后端代码 ruff 全过。
- 浏览器：演示租户告警未读 1；点击重放后真实跑完 `personal_daily`（3 步，0.1s）并新增“完成”记录；点击确认后未读归零，失败运行证据仍在。
- 启动补偿在测试中把上月草稿凭证过账并关账；同一天再次调用返回 `already_closed`，不重复执行。
- 文档：`docs/SCHEDULER-4.17.2.md` 固定重试策略、死信/重放与启动补偿算法。
- 五远端 `main` 同步：发布后以 `git ls-remote` 核验 GitCode / GitHub 三账号 / Gitee 指向同一提交，提交 SHA 以仓库 `git log -1` 为准。

## [4.17.1] - 2026-11-24（财税时序看板、收支归因确认）

### 新增

- **财税时序（只读已过账）**：新增 `db/finance_timeline.py` 与 `GET /api/finance/timeline?months=`。按月聚合收入（贷方净额）、费用（借方净额）、利润、现金流入/流出（1001/1002）、税费计提/缴纳（2203）、已过账与草稿凭证数；只统计 `gl_entries.status = posted`。缺失月份返回 `status=missing`，不拿 0 冒充已结账；默认 12 个月、上限 36，按租户隔离。
- **收支归因候选**：新增 `finance_attribution.py`、`db/attribution.py` 与 `GET /api/finance/attribution/candidates?limit=`。复用既有 `categorize.py` 规则表，历史样本只取账本中已有明确分类的同类摘要；每条候选带 `source`（rule/history/existing/fallback）、`rule_id`、`matched`、`confidence`、`reason`。无命中返回空分类的 fallback，不编分类。
- **确认与留痕**：新增 `attribution_confirmations` 表与 `POST /api/finance/attribution/confirm`。确认前不改账；确认后经 `update_transaction` 写回分类，并调用 `record_provenance` 记录 before/after、规则与置信度。确认接口校验流水存在、分类非空/非「其他」/≤20 字，source 只允许 rule/history/existing/manual，confidence 夹在 0–1。
- **前端两个页签**：在既有「报税助手 / 公司财税」内新增「财税时序」与「收支归因」，不新增顶层板块。时序默认近 6 个月，ECharts 收入/费用柱 + 利润/现金净流线，附明细表与缺账/开放状态；归因页展示来源徽章、置信度、规则理由、替代分类、人工选择与确认按钮。中英各新增 30 余条 i18n。
- **演示数据与截图**：演示租户重建 2026-08..11 四个已过账期间（各三张凭证），补齐 4 笔「其他」流水用于归因；`docs/screenshots/160-finance-timeline.png`、`161-attribution-confirm.png` 为真实浏览器截图。

### 变更

- 「报税助手」默认页签改为「财税时序」，原有增值税/企业所得税/个税/工资核算/月度结账保留。
- 归因成功提示改用语义绿、错误提示改用语义红，不再借用 A 股涨跌色；fallback 行建议文案显示「需人工」。
- 版本升到 4.17.1：`backend/app/version.py`（`PREVIOUS_VERSION=4.17.0`）、`pyproject.toml`、`frontend/package.json`、`frontend/package-lock.json` 根两层。

### 边界

- **仍没有税局直连申报/缴款**，也没有银行/券商资金划转。时序里的「税费」只反映已过账的 2203 计提/缴纳，不等于完整申报底稿。
- 时序只读已过账凭证；草稿、未审核、跨期调整不计入，缺账月份不推算、不插值。
- 归因不是模型猜测：不调用 LLM 生成分类，无命中就留空要求人工；只扫描最近 800 笔流水，未做规则阈值配置、同商户记忆、批量确认与撤回。
- 确认写入的是用户当前租户账本；演示模式只在演示租户内生效，真实账本不被演示数据污染。
- 调度仍是内存 JobStore；停机补偿、重试退避、死信与告警当时尚未落地，由 4.17.2 补齐。

### 验证

- 后端全量 `1930 passed`（267.53s）；新增 2 项覆盖时序口径与归因确认。
- 前端 34 文件 / 243 项通过（70.72s）；`tsc --noEmit` 通过；`npm run build` 成功（19.31s，语义色与缺账空值修正后重建）。
- 浏览器：演示账本 4 个期间、2 个缺账，缺账行金额显示「—」而非 0；归因 3 条规则候选 + 1 条 fallback；确认后 pending 递减、已确认递增，流水分类真实写回。
- 五远端 `main` 同步：发布后以 `git ls-remote` 核验 GitCode / GitHub 三账号 / Gitee 指向同一提交，提交 SHA 以仓库 `git log -1` 为准。

## [4.17.0] - 2026-11-24（平台基线、自动化运行台账、真实压测）

### 新增

- **项目基线四模块**：`docs/BASELINE.md` 固定“当前核心状态 / 已交付功能 / 待开发任务池 / 迭代路线图”，并把开源财务工具、LLM 能力逐项标成“已复用 / 仅参考 / 未接入”。基线提交 `d48d723` 与五远端 `main` 核验一致。
- **赛道定位与竞品矩阵**：`docs/POSITIONING-4.17.0.md` 对比个人理财 APP、Firefly III、Beancount、ERPNext/Odoo、金财/金蝶税务云；明确“个人全周期 + 企业财政职能”的可做边界，以及税局直连的资质门槛（乐企 5000 万营收 / 1 万份票量 / A-B 级纳税信用）。
- **自动化运行台账**：新增 `automation_runs` 表、`automation_runner.py` 与 `/api/automation/workflows`、`/api/automation/runs`、`/api/automation/workflows/{key}/run`。两条真实工作流：`personal_daily`（订阅巡检 / 连接同步 / 收件箱扫描）与 `enterprise_month_end`（月结 + 关账快照）。同进程工作流串行锁、幂等键、每步返回值与错误留痕。
- **定时月结改走台账**：APScheduler 的月结入口改为 `run_scheduled_month_end`，与手动补跑共用同一条实现，不再维护两套结账逻辑。
- **前端运行区**：定时产出面板新增“自动化运行”区：工作流列表、立即补跑、最近 4 次状态/耗时/步骤；仍不新增顶层板块。
- **平台压测**：`scripts/stress_platform.py` + `docs/STRESS-4.17.0.md`。个人 2,001 持仓/1,020 万市值、企业 100 主体 × 12 月计税、10 租户 × 12 期间 × 2,400 张凭证、32 并发 × 640 笔流水。

### 变更

- 后台任务从“只写日志”改为“返回结构化结果”：月结返回 `done/skipped/failed`、补过账数与期间；连接同步返回 `synced/failed/skipped`；收件箱返回导入结果；订阅巡检返回到期数与月合计。定时调用方仍可忽略返回值，不破坏旧行为。
- 月结与订阅巡检的返回类型从 `None` 改为 `dict`；既有测试仍通过。

### 边界

- **没有实现税局直连申报/缴款**。没有乐企准入或服务商通道，不能替用户提交申报；本版本只做计税、税负、月结清单与底稿能力。
- **没有实现银行/券商资金划转**，也没有五个内容社区的代发布；这些需要持牌通道、账号登录与发布授权。
- “100% 场景覆盖”不成立。压测只覆盖确定性计算与本地 SQLite 路径，不覆盖外部接口、网络故障、税局退回、银行异步对账。
- 调度仍是内存 JobStore + 启动时重注册；进程停机期间错过的任务不会自动补偿，重试退避/死信/告警仍待 4.17.2。
- 前端运行区只展示最近 4 次，台账每租户保留 200 条；不是完整审计归档。
- 串行锁只在单进程内生效；多 worker 部署仍可能并发。本轮没有做全项目逐行重构，只修了新增代码与月结链路的已知问题；`check-duplicates.py` 仍报 5 处存量助手重复（remote / shares / thread_context / longtask / personal_review）。

### 验证

- 后端全量 `1928 passed`（新增 6 项自动化台账/工作流/幂等/API 用例），282.51s。
- 前端 34 文件 / 243 项通过；`tsc --noEmit` 通过；`npm run build` 成功（17.72s）。
- 压测：个人 P95 0.353ms；1,200 次计税 0 失败；2,400 张凭证 947.3 张/秒；32 并发 640 笔 0 错误，P95 13.566ms。
- 文档：`docs/BASELINE.md`、`docs/POSITIONING-4.17.0.md`、`docs/STRESS-4.17.0.md`、`docs/stress-4.17.0.json`。

## [4.16.49] - 2026-11-24（运行中进度、差异化过期、投研四阶段真实验收）

### 新增

- **工具阶段运行中进度**：`_run_tool_stage` 在每次真实工具完成后把 `progress` 写进 `task.json`，包含阶段、工具名、步数与更新时间；前端轮询时显示“已调用 get_ledger_view · 第 2 步”，不再让 170 秒的工具循环只剩一个转圈。阶段结束、失败或取消后清空进度，不把过程当结果。
- **投研四阶段全链路**：`research` 模板从首段扩展到 4/4 真跑，`market` 路由阶段实际调用 `get_market_view`、`get_watchlist`、`get_dca_plans`、`market_breadth`，产物 1231 字，契约通过并生成检查点。

### 变更

- **差异化下游过期**：阶段新增 `artifact_sha256`；重跑或回滚后只有正文摘要实际变化才把下游标 `stale`。零差异重跑不再制造假过期，任务不会无意义地回到 `pending`。
- 回滚也按摘要比较：恢复的检查点与当前正文相同，不再误标下游。
- 阶段进度是临时观测字段，不进入检查点元数据、不计入契约校验、不作为完成依据。

### 边界

- 进度是工具完成后的心跳，不是 token 级流式输出；模型长时间思考时仍只能显示“工具核实中”或“模型生成中”。
- 摘要相同即视为内容未变；如果模型只改了不可见空格或标点，仍会被判为变化，这是按字节比较的保守结果。
- 未做任务级整体快照、分支版本和写操作 HITL；检查点仍是单阶段最近 6 份。

### 验证

- 后端全量 `1922 passed`（新增差异化过期与运行中进度用例）。
- 前端 34 文件 / 243 项通过；`tsc --noEmit` 通过；`npm run build` 成功。
- 真实任务 `2abf09ea156b`：4/4 完成，总耗时约 5 分 23 秒；首段 170.1 秒 / 1044 字 / 3 个工具；市场段 108.8 秒 / 1231 字 / 4 个工具；结论段 36.7 秒 / 1489 字；清单段 27.2 秒 / 1556 字。
- 真实任务 `d4364844c8f8`：运行中截图显示“已调用 get_ledger_view · 第 2 步”，完成后 106 字 / 1 个工具。
- 截图 `156`、`157`、`158`；文档 `docs/LONG-TASK-OBSERVABILITY-4.16.49.md`。

## [4.16.48] - 2026-11-23（阶段契约、依赖失效、检查点回滚、只读工具自治）

### 新增

- **阶段交付契约**：每阶段声明 `min_chars / max_chars / required_sections / forbid_placeholders / use_tools / route`；执行器落盘前校验，第一次不合格带违反项重写，第二次仍不合格落 `failed`，不写正式产物。旧任务按 `min_chars=0` 兼容，不被追溯判死。
- **投研报告模板**：新增 `research`，四阶段分别用 `ledger` / `market` 只读工具取数，再写结论与执行清单。
- **下游过期**：阶段新增 `stale / stale_reason / stale_at`；上游成功重跑或回滚后，后续已完成阶段全部标过期，旧产物保留，任务回到 `pending`。
- **级联重算**：`POST /api/longtasks/{id}/run` 支持 `{stage_index, cascade}` 与 `{stale_only: true}`；前者重算该段及后续，后者按顺序只跑过期阶段。
- **检查点与回滚**：每次成功阶段写 `<id>.json` 元数据与 `<id>.md` 完整产物，每阶段保留 6 份；新增检查点列表接口与 `POST /api/longtasks/{id}/rollback`。回滚前自动写 `pre-rollback` 备份，回滚后下游标过期，运行中拒绝回滚。
- **阶段只读工具循环**：`use_tools` 阶段复用 `agent.run_agent` function calling 内核，按 `route` 注入 READ 档工具；真实记录 `tools_used`、参数、摘要、状态与耗时，UI 与检查点均可回看。

### 变更

- **失败即停**：阶段改为严格顺序依赖，任一阶段失败后不再继续跑下游；下游保持 `pending`，推翻 4.16.47 的“失败不中断后续”。
- 模板全部升级为 `(name, instruction, contract)` 三元组；长篇小说、网页、Word、论文、程序阶段均设置真实最低字数与必需小节。
- 前端长任务详情增加契约行、过期横幅、过期徽章、“重算过期阶段”、“重跑并重算后续”、工具步骤、历史版本与回滚；列表显示过期数量。
- 所有扩展仍在原聊天、设置、长任务页内，没有新增顶层板块。

### 修复

- 检查点同一秒内重跑顺序不稳：ID 改为微秒级并按 ID 倒序，回滚不再可能选错版本。
- 重跑成功但任务仍显示 `done`：现在标下游过期并把任务收回 `pending`，避免“旧结论冒充已完成”。

### 边界

- 契约只校验字数、小节名与占位符，不判断事实真假、引用真实性与结论成立。
- 过期按阶段顺序粗粒度标记，不比较新旧产物差异；零差异重跑也会触发下游过期。
- 检查点是本地文件、每阶段 6 份；没有跨设备同步、任务级整体快照或分支式多版本。
- 工具阶段只读，不执行写账、改持仓、下单；写操作没有 HITL 审批循环。
- 长任务仍是阶段执行器，不是可自主规划的通用 agent。

### 验证

- 后端全量 `1920 passed`，278.68 秒；新增契约重试/拒绝、检查点回滚并标下游、`cascade` 重算、工具阶段步骤落盘用例。
- 前端 34 文件 / 243 项测试通过；`tsc --noEmit` 通过；`npm run build` 成功。
- 真实任务 `2abf09ea156b`：`research` 首阶段调 3 个只读工具，2 分 50 秒、1044 字、契约通过、检查点落盘。
- 真实任务 `0886e1cabd0a`：重跑首阶段后下游 `stale`，重算 39.2 秒 / 589 字；回滚到 371 字版本并生成 `pre-rollback` 备份。
- 截图 `153`、`154`、`155`；文档 `docs/LONG-TASK-CONTRACT-4.16.48.md`。

## [4.16.47] - 2026-11-23（长任务单阶段重跑、真实 active 状态、僵死 running 恢复）

### 新增

- **单阶段重跑**：`POST /api/longtasks/{id}/run` 新增 `stage_index`，与 `max_stages` 二选一；只重算目标阶段，其他已完成阶段与产物保持不动。目标阶段之前的产物仍作为上下文。
- **阶段重跑按钮**：失败、已取消、已跳过的阶段在详情页出现“重跑此阶段”，不会误触正常待执行阶段。
- **真实 active 字段**：任务详情与运行回包返回 `active`，区分“状态机 running”与“确实有后台协程在跑”；前端只在 `running && active` 时轮询。

### 修复

- **部分执行后假 running**：`max_stages` 或单阶段执行结束后，执行器已退出却仍写 `running`，导致前端无限轮询。现在无失败且仍有待执行阶段时回到 `pending`，并提示“本次执行已结束，仍有待执行阶段”。
- **进程重启残留 running**：读取任务时若无后台协程，状态归一为 `pending`；下次执行把残留 running 阶段重置为待重跑，不再用 10 分钟猜是否僵死。
- **并发守卫改为真实协程判断**：`run_task` 先检查 `_JOBS` 是否有其他协程，真正并发直接拒绝；磁盘 running 不再等同“正在执行”。

### 边界

- 单阶段重跑保留后续已完成产物，不自动级联重算，避免一次点击产生不可控成本。
- 仍不支持任意时点回滚，只支持单阶段重算。
- 长任务仍是 LLM 分段生成，不是带工具的自治 agent。

### 验证

- 后端全量 `1916 passed`；新增单阶段重跑、僵死 running 归一与磁盘 running 恢复用例。
- 前端 `tsc --noEmit` 通过；34 文件 / 243 项测试通过；`npm run build` 成功。
- 真实浏览器：已取消任务点“重跑此阶段”，只跑目标段 25.6 秒、生成 658 字，任务显示 `1/6 待执行`，其余 5 段未动；残留 running 的旧任务显示“待执行”。截图 `docs/screenshots/152-longtask-stage-retry.png`。
- 文档：`docs/LONG-TASK-CONTROL-4.16.47.md`。

## [4.16.46] - 2026-11-23（全量真伪审计、设置生效、长任务真取消、工具轨迹与阶段遥测）

### 修复

- **自动刷新真正生效**：`auto_refresh` / `auto_refresh_seconds` 此前没有任何消费方。现在驱动总览页轮询，支持 30–86400 秒、页面隐藏暂停、卸载清理定时器。
- **默认首页启动即生效**：此前 App 从不读取 `default_tab`，选项还残留已删除的 `features`。现在启动优先读本地缓存，bootstrap 到达后只应用一次；前后端合法视图全量对齐，口语改首页映射补齐。
- **Agent 上下文压缩可达且安全**：从“进入工具循环前压一次”改为每轮工具结果回填后按 token 预算压缩；切点落在 `tool` 时回溯到对应 `assistant(tool_calls)`，避免孤立 tool 消息导致端点 400；超长工具结果截头部并标注。新增 `agent_context_tokens`，默认 12000，范围 2000–128000。
- **动态工具面真实收窄**：`build_toolset(..., route=...)` 按 `market` / `ledger` 过滤；两套工具面互不暴露对方专属工具，`both` / 未知路由保留全量。
- **长任务运行与取消不再假执行**：运行支持后台启动并立即返回；取消先落 `cancelled` 再真取消协程，运行中阶段同步落 `cancelled` 并写中断原因；异常由 done callback 落 `failed + error`；模型不可用时启动前直接报错。
- **历史工具轨迹真正落库**：`finalize` 返回 `agent_steps`、落库读 `steps` 的字段错位已修，回包同时暴露双字段；`runs.steps_json` 保存工具名、参数、摘要、状态与耗时，刷新后可回放。
- **财务数字身份证路由纠偏**：“财务数字身份证 / 财务画像 / financial identity”等短语钉死到 `ledger`，避免被模型误判为企业域后声称“没有该工具”。

### 新增

- **长任务阶段遥测**：每个阶段记录 `attempts` 与 `duration_ms`；详情页显示完成数、失败数、重试次数与单阶段耗时，尝试次数在调用前落盘。
- **工具轨迹聚合**：聊天里的工具摘要增加总耗时与失败数；展开仍显示单步状态、耗时、参数与结果摘要。
- **任务级模型路由**：新增 `model_route_economy`、`model_route_deep`；深研 / 详尽 / 长问题走深度模型，简洁或短市场问题走轻量模型，留空沿用主模型。
- **长任务验收标准**：`success_criteria` 随任务落盘并进入每阶段提示词，详情页可见。

### 变更

- `DEFAULT_TABS` 与前端 `DATA_KINDS` 对齐为 19 个真实视图；新增设置进入种子与恢复白名单。
- 所有扩展仍在原聊天、设置、长任务页内，没有新增顶层板块。
- `tool_policy` 文档纠正：运行时使用内置默认表，当前没有外部租户策略配置入口。

### 边界

- 长任务仍是 LLM 分段生成，不是带工具的自治 agent。
- 工具轨迹回放是步骤级，不是完整 SSE 事件流，也不支持任意时点 rewind。
- 编排层没有物理合并；`agent_graph` 负责路由/节点，`agent` 负责单轮工具循环。
- 财务场景没有执行沙箱，写操作仍走 HITL 审批。

### 验证

- 后端全量 `1914 passed`，退出码 0。
- 前端 `tsc --noEmit` 通过；34 文件 / 243 项测试通过；`npm run build` 成功。
- 真实浏览器：默认首页、自动刷新、轻/深模型路由、上下文预算、后台长任务、取消状态、历史工具轨迹、身份证路由、长任务阶段耗时 `19.9s`、工具总耗时 `810ms` 均按可见状态验收。
- 截图：`docs/screenshots/144`–`151`。
- 审计报告：`docs/FUNCTION-AUDIT-4.16.46.md`。

## [4.16.45] - 2026-11-23（图片进模型、跨会话项目库、成品导出、深研加深）

### 新增

- **图片视觉输入**：输入框上传 PNG / JPG / WEBP / GIF 后，图片以 OpenAI 兼容 `image_url` 内容块随本轮问题送入模型，最多 4 张 / 20MB base64。模型不支持视觉或首轮 45 秒无结果时自动去图回退文字，并明确提示未读图。
- **跨会话项目库**：项目资料弹层顶部新增「跨会话项目」，可新建、选择、绑定与解绑。绑定后同一项目的会话共享指令、固定文件与记忆，项目更新同步到所有绑定会话。
- **成品导出**：回答画布底栏新增 Markdown / Word `.docx` / HTML 格式选择与「导出文档」；长任务阶段产物新增「导出 Word」。Word 用标准库生成，不引入第三方运行时依赖。
- **深度研究加深**：普通问答仍最多 2 次联网；深研放宽到 6 次检索、10 轮工具，报告固定五节：结论 / 依据 / 风险与不确定性 / 后续观察点 / 来源。

### 变更

- 图片、跨会话项目、导出格式等能力全部落在原聊天、会话头、输入区、画布、设置与长任务页，没有新增顶层板块。
- 设置顶部分组由 5 个并为 4 个：基础设置、AI 与自动化、Agent 能力、数据与安全；模型评测并入「AI 与自动化」。
- 分享页与画布共用 `artifact_export.py` 的安全 Markdown 渲染；新增 `POST /api/canvas/export` 作为唯一成品导出接口。
- 新增 `chat_projects` 表与 `thread_projects.project_id` 列；旧库启动时自动补列。
- 通用问答分支也接收图片：`agent_graph.general → service._run_general → agent.run_agent`，不再只有财务分支能看图。

### 修复

- 前端附件对象数组（`[{id,filename,kind}]`）此前被后端按裸 id 解析，`int(dict)` 失败后静默丢弃，导致图片始终不进模型；现同时接受对象数组与 id 数组。
- 上传附件响应补 `kind / mime`，前端能正确识别图片并显示视觉提示。
- 带图首轮请求加 45 秒探测超时，避免不支持视觉的端点长时间挂住整轮问答。

### 边界

- 图片能力依赖模型端点支持 `image_url`；不支持时回退文字，不伪装成已读图。
- 跨会话项目库共享资料，不共享会话历史；删除项目后线程保留最后一份副本。
- 分享仍是单用户只读快照；画布不反向改写原消息。
- 不做假温度 / 最大 token 滑杆。

### 验证

- 后端定向 12 项通过；全量 `1904 passed / 4 failed`，4 项为既有基线失败。
- 前端 `tsc --noEmit` 通过；34 文件 / 241 项测试通过；`npm run build` 成功。
- 真实浏览器：图片问答读图成功；两个会话共用「ETF 研究」项目；画布导出 Word / HTML 成功；设置 4 组。
- 截图：`docs/screenshots/138`–`143`。

## [4.16.44] - 2026-11-23（会话项目卡、只读分享、回答画布、深研与长度）

### 新增

- **会话项目卡**：会话内「项目资料」入口，可写项目指令、固定工作台文件、项目记忆。只作用于当前 `thread`，按 `user_id + thread_id` 隔离；每次提问自动合并固定文件，不复制、不重传。上限：指令 2000 字、文件 10 个、记忆 10 条（单条 200 字）。
- **只读分享**：回答头部「分享」入口，生成不可猜 token 的快照链接。可设 1/7/30 天有效期，支持复制、打开、撤销；撤销或过期后 `/s/{token}` 立即 404。分享页只含问答与真实来源，不加载账户、账本、模型或 token 用量。
- **回答画布**：回答操作条新增「画布」，可编辑、预览、下载 `.md`、一键存入工作台；不新增顶层页面。
- **深度研究**：输入区新增开关。强制联网、提高工具轮次下限，要求按「结论 / 依据 / 风险与不确定性 / 来源」四节成文，来源只列真实链接。
- **回答长度**：输入区新增简洁 / 标准 / 详尽三档，只影响本轮系统指令与生成详略；按浏览器 localStorage 记住，不写全局设置。

### 变更

- `run_question → run_graph → AgentState → agent_nodes_final → run_agent → build_turn_context` 全链路新增 `session_context / deep_research / llm_options`，不伪造 provider 级温度或 reasoning 参数。
- 会话上下文在知识库上下文前后以 system 消息注入，截断 2600 字，并声明「只作用于当前会话，不得越过安全边界」。
- 公网分享页自写最小 Markdown 渲染：先 HTML 转义，再只放行粗体、行内代码、列表、标题、代码块；链接只允许 `http/https`，加 `noopener noreferrer nofollow`。
- 联网搜索 DDGS 兜底加 10 秒超时，避免网络受限时整轮问答卡在「思考中」。

### 边界

- 项目卡是会话级，不是全局记忆；清理会话不会自动清理 `thread_projects` 行，当前无跨会话复用入口。
- 分享快照在创建时固化，后续聊天不会更新；撤销只影响链接，不删除原会话。
- 画布只编辑这一条回答，不会反向改写消息；存入工作台会新增一个 `.md` 附件。
- 深度研究仍受联网搜索可用性限制；检索不可用时会在「依据」里明确数据局限，不补造来源。
- 本轮没有做真实温度 / 最大 token 滑杆：那需要同时穿透工具决策与最终回答两条路径，当前不做「设置不生效」的假功能。

### 截图

- `docs/screenshots/130-project-card.png`。
- `docs/screenshots/131-project-answer.png`。
- `docs/screenshots/132-canvas.png`。
- `docs/screenshots/133-share-dialog.png`。
- `docs/screenshots/134-share-public.png`。
- `docs/screenshots/135-share-revoked.png`。
- `docs/screenshots/136-deep-research.png`。
- `docs/screenshots/137-answer-length.png`。

## [4.16.43] - 2026-11-23（聊天里直接引用工作台文件）

### 新增

- **`@` 引用已有文件**：输入框尾部输入 `@`，或点输入区新增的 `@` 按钮，弹出工作台文件清单；继续输入文件名可过滤，↑↓ 选择、Enter 确认、Esc 取消。
- **引用胶囊**：选中的文件以带「引用」标识的胶囊挂在输入框上方；可点文件名进入工作台预览，点 × 只取消本轮引用。
- **引用不复制文件**：只取已有附件 id 与正文，不新增附件记录、不重新上传。移除引用不会删除工作台原文件；上传附件的移除仍按原删除语义走。
- **发送时带上下文**：后端读取被引用附件正文（每份最多 2000 字）拼进本轮问题，并把 `{id, filename, kind}` 写入 run 附件；历史回看仍可点开预览。

### 变更

- 输入区工具条新增 `@` 入口，底部提示补充「输入 @ 引用已有文件，不重复上传」。
- `RunAttachment` 增加 `ref` 标记，只影响本地移除语义，不写入服务端附件元数据。

### 边界

- 引用的是工作台里已存在的文件，不是新上传；文件被删除后，旧 run 里的引用胶囊点开可能找不到原件。
- 图片、扫描 PDF 没有可检索正文时只保留文件引用，不伪造内容。
- 引用不会自动加入知识库；跨会话检索仍需在工作台手动加入。
- 每轮最多 20 个附件 id，同一 id 会去重。

### 截图

- `docs/screenshots/127-reference-picker.png`。
- `docs/screenshots/128-reference-pill.png`。
- `docs/screenshots/129-reference-answer.png`。

## [4.16.42] - 2026-11-23（回答依据可追溯，质量反馈进原评测卡）

### 新增

- **回答依据**：回答下方新增「依据」行。知识库命中优先展示，点击打开原附件；回答正文里的网页链接随后展示，点击走现有浏览器打开。来源随 run 写入 `sources_json`，刷新历史仍可回看；不再只活在当次页面。
- **回答质量反馈**：回答操作条新增赞/踩。点踩后可选不准确、答非所问、太啰嗦、数字不对；再点一次可撤销。反馈写入 `feedback_rating`、`feedback_reason`、`feedback_at`，历史回放保留。
- **反馈汇总**：`GET /api/feedback/summary` 按当前租户聚合总数、赞、踩、满意率与最常见原因；设置 → 质量与评测的「模型评测」卡片顶部直接显示，不新增页面。
- **新回答立即可反馈**：SSE `final` 事件回传本轮 `run_id`，前端同步写入消息；不必刷新会话才能点赞/点踩。

### 变更

- 来源抽取过滤本机地址与尾随中文标点，同一附件、同一网页只留一条，最多 3 条；没有链接不补造。
- 反馈接口只允许 `1/-1/0` 与当前租户自己的 run；非法评分 400，run 不存在 404。
- `runs` 表新增四列，新库建列、老库启动迁移补列。

### 边界

- 「依据」是回答里实际出现的知识库命中与网页链接，不是搜索引擎的完整引用链；摘要仍以模型回答为准，核对需打开原文。
- 反馈是单条回答的满意度标记，不自动改模型、不自动重跑；它进入评测页汇总，不替代 50 题确定性评测。
- 知识库关闭时不检索附件；网页来源只来自回答正文，不从浏览记录或搜索日志反推。

### 截图

- `docs/screenshots/124-answer-sources.png`。
- `docs/screenshots/125-feedback-reasons.png`。
- `docs/screenshots/126-feedback-summary.png`。

## [4.16.41] - 2026-11-23（财务数字身份证，月度结账复盘）

### 新增

- **财务数字身份证**：总览新增可复核卡片与完整档案弹层。聚合净资产、现金、投资、负债、月度现金流、数据覆盖、风险项、模型权限和数据来源；指纹为规范化数据摘要，数据变化时指纹变化。它明确不是身份证件，不读取身份证号、银行卡号或密码。
- **数字身份证 Agent 工具**：`get_financial_identity` 只读工具进入财务工具面，模型可调用真实聚合结果回答「我的钱在哪、数据从哪来、模型能做什么」，不再靠猜。
- **月度结账复盘**：账务分组新增「月度复盘」页签。按自然月给出收入、支出、结余、储蓄率、预算执行、分类结构、异常支出、订阅/负债/目标、5 项数据体检和最多 3 条下月动作；支持月份切换、复制摘要、导出 JSON。
- **月度复盘 Agent 工具**：`get_monthly_review` 只读工具支持指定月份，模型只能引用工具返回的动作和金额，不能自行补写。
- 两个新工具同步接入 MCP 只读工具面，MCP 客户端与站内模型共用同一套聚合。

### 变更

- 复盘在无流水时优先生成「先补录本月流水」，预算未设置时生成「先给必要支出设预算」，不再输出「保持并把 0 元结余转走」的空动作。
- 复盘四格改用财务语义色：收入、正结余为绿，支出、负结余为红，储蓄率按目标判断；不再套用 A 股涨跌色。
- 数字身份证风险项与风险标记改为提示色；支出结构展示全部分类，不再截断前 6 类。
- 演示账本仍与真实账本隔离；月度复盘只算本地账本，不调用模型算钱。

### 边界

- 身份证是数据摘要，不是身份证明，不读取证件号、卡号、密码；账号控制只统计实际已授权连接，模型不能代登录、代转账、代下实盘单。
- 复盘是数据体检，不是会计锁账，不会冻结流水；预算、分类与储蓄目标口径以设置页为准。
- 月度复盘拒绝未来月份与非法年月。

### 截图

- `docs/screenshots/119-financial-identity-card.png`。
- `docs/screenshots/120-financial-identity-dialog.png`。
- `docs/screenshots/121-monthly-review.png`。
- `docs/screenshots/122-monthly-review-actions.png`。
- `docs/screenshots/123-monthly-review-empty.png`。

## [4.16.40] - 2026-11-22（本地模型给出真实清单，账号接入划清控制级别）

### 新增

- **本地模型探测给出模型清单**：`/api/models/probe` 原本已经返回模型名，界面却只显示数量；现在把真实返回的模型 id 列出来，当前配置的模型会明确标注「已安装 / 未安装」，匹配不到就显示未安装，不做模糊猜测。
- **本地模型状态不再装饰**：原来的静态 `OFFLINE` 徽标换成真实状态：未检测 / 检测中 / 服务在线 / 未连接，颜色随探测结果变化。
- **安装入口补齐**：模型卡增加「复制拉取命令」（Ollama 为 `ollama pull …`，其他推理端复制模型名），官方下载页仍然保留；应用不代下大文件。
- **本地模型扩到 6 个**：新增 Phi-4 mini 3.8B 与 Qwen2.5 3B Instruct，维持 2B–4B、8–16GB 内存可跑的边界。
- **账号接入控制级别**：连接中心目录为每个平台标注真实控制级别——只读 / 导入 / 配对回传 / 手动导出 / 逐笔确认。支付宝是配对回传，微信支付是文件导入，银行是手动导出，券商交易只到逐笔确认。
- **账号接入总说明卡**：连接中心新增「先分级，再授权」，一次性说明能接什么、接到什么程度、哪些动作永远不交给模型；目录里同级别数量可直接看到。

### 变更

- `GET /api/connect/catalog` 的 `counts` 增加 `control` 分组统计，连接器新增 `control` 字段；Agent 的 `connect_catalog` 工具同步返回该字段。
- 本地模型「当前模型」只在当前 Base URL 与所选推理端一致时比较，避免拿云端端点去套本地模型清单。

### 边界

- 账号接入不保存平台密码、不模拟登录、不绕过风控、不代转账；支付宝个人账号没有面向第三方的完整控制 API，本系统只做官方账单导出与一次性配对回传。
- 交易仍只生成指令或交接单，实盘由用户在券商页面确认；模拟盘执行也保留原来的逐笔确认流程。
- 本地模型是否已安装只由本机 `/models` 返回决定；未探测不显示“已安装”。

### 截图

- `docs/screenshots/116-local-model-inventory.png`。
- `docs/screenshots/117-account-gateway.png`。
- `docs/screenshots/118-account-control-alipay.png`。

## [4.16.39] - 2026-11-22（本地模型多入口，演示账本彻底分开）

### 新增

- **AI 设置内置本地模型入口**：加入 Ollama、LM Studio、llama.cpp、vLLM 四个 OpenAI 兼容端点，填 base/model 一键完成，不用记端口。
- **精选小模型清单**：MiniCPM5 2B、Qwen3 4B Instruct、Gemma 3 4B、Llama 3.2 3B，标注参数规模、Q4 体积和适用边界；每个都能按当前推理端填入对应模型名，并给官方模型库/发布页入口。
- **本机检测不装成功**：可对当前端点做一次真实 `/models` 探测，连上显示模型数，连不上原样报错。
- **演示账本独立租户**：演示数据不再清空或覆盖真实持仓、流水、订阅、负债，而是放在保留租户里；请求头切换数据源，备份/导出仍只读当前真实租户。
- **一键切真实/演示**：设置 → 数据与状态新增「账本数据源」，切换前先重建演示区，失败就报错不切换；顶部常驻演示横幅，退出即回真实。
- **两边计数同时可见**：设置页同时显示真实账本与演示账本的持仓/流水数量，避免把示例数字当成自己的。

### 变更

- 设置页移除了会覆盖真实账本的「加载示例数据」入口，示例数据只作为独立演示账本使用。
- 仪表盘数据源增加 `demo` 标记，演示态与历史 `seed` 态可区分。

### 边界

- 本地模型不代下大文件，只提供官方下载页与端点填入；是否已安装以本机探测结果为准，不伪造状态。
- 演示账本是共享展示区，不进入真实账本备份；演示里的改动不会回写真实数据。

### 截图

- `docs/screenshots/113-local-models.png`。
- `docs/screenshots/114-demo-mode.png`。
- `docs/screenshots/115-back-to-real.png`。

## [4.16.38] - 2026-11-22（PDF 正文能读能复制，也能就地入库）

### 新增

- **PDF 预览加「正文」视图**：预览顶部可在 PDF 原稿与抽取正文之间切换。原稿适合看版式，正文适合阅读、检索和复制；没有文本层时明确显示空态，不给出空白页。
- **PDF 也能复制正文**：复制按钮不再因为文件是二进制就禁用；有抽取正文时可直接复制，排版保持段落。
- **工作台直接入库**：预览标题栏和文件行都加了「加入知识库 / 移出知识库」动作。入库后状态即时刷新，不用再跳设置页；没有正文的扫描件不显示入口。
- **动作有反馈**：入库按钮在请求期间转圈，成功后弹提示，文件元信息和图标同步变成已入库状态。

### 边界

- 仍只处理 PDF 文本层；扫描件需要先做图片识别。正文仍保留前 6000 字。

### 截图

- `docs/screenshots/111-pdf-text-view.png`。
- `docs/screenshots/112-pdf-index-from-preview.png`。

## [4.16.37] - 2026-11-22（PDF 的正文，终于能搜了）

### 新增

- **PDF 文本层抽取**：上传 PDF 时用 `pypdf` 读取有文字层的电子文档，前 40 页、最多 6000 字进入正文。工作台搜索、预览状态和知识库都开始认 PDF 里的句子，而不只是文件名。
- **扫描件不装成功**：加密、损坏或没有文字层的 PDF 仍可正常保存和预览，但正文为空，界面明确提示「可能是扫描件」；不再把空文档伪装成已入库。
- **知识库收 PDF**：知识库上传入口支持 `.pdf`，有正文的 PDF 会自动入库；没有正文的文件显示「无可检索正文」，按钮不可点，接口也会拒绝入库。
- **抽取不堵上传**：PDF 解析放进线程池，单页字体或编码异常不会拖垮整份文件；原始 PDF 字节仍完整保存，下载拿到的还是原文件。

### 变更

- `pypdf` 从可选 `vision` 依赖移入核心依赖，常规安装即可抽取 PDF 文本；`pdfplumber` 仍只用于对账单表格。

### 边界

- 扫描件 PDF 不在上传时自动 OCR，只能按文件名搜；需要正文时先走图片识别。
- PDF 正文与文本附件一样只保留前 6000 字，用于搜索、预览和 BM25 切块。

### 截图

- `docs/screenshots/108-workbench-pdf-content-search.png`。
- `docs/screenshots/109-workbench-pdf-text-preview.png`。
- `docs/screenshots/110-knowledge-pdf-indexed.png`。

## [4.16.36] - 2026-11-22（工作台搜索开始读正文）

### 新增

- **文件名之外，正文也能搜**：工作台原有的“搜索文件”输入框不再只比对文件名，停手 300ms 后会查已提取的附件正文，最多返回 30 条。记得某句话、某个数字，却想不起存在哪个文件时，可以直接搜出来。
- **结果带命中片段**：正文命中的文件在文件名下多两行上下文，关键词用底色标出；结果仍可点开预览或下载，不改变原来的操作路径。
- **删除或刷新后自动重查**：文件列表变化会重新发起搜索，避免命中结果停在已删记录上；搜索期间文件名命中先显示，正文结果返回后再合并。
- **只返回元数据与片段**：搜索接口不返回图片、PDF 的原始字节，也不把整段正文塞给前端；正文命中只带关键词前后文。

### 边界

- 图片和 PDF 目前没有可检索正文，仍只能按文件名命中；文本附件正文最多保存前 6000 字。

### 截图

- `docs/screenshots/106-workbench-content-search.png`。
- `docs/screenshots/107-workbench-content-search-open.png`。

## [4.16.35] - 2026-11-22（发出去的文件，回头还在）

### 新增

- **已发送消息可回看附件**：用户消息发出的附件不再只活在输入框里。刷新页面、切回旧会话、换端打开，消息气泡下方仍保留文件名；点一下直接拉起工作台并落到对应预览。
- **只存引用不存副本**：`runs` 新增 `attachments_json`，只落附件 id、文件名、类型和 MIME；正文和原始字节仍只在 `attachments` 表存一份，不把文件内容重复塞进每条历史消息。
- **重发不丢附件**：编辑用户消息后重发会带上原附件引用；重新生成回答时若没有重新传附件，会沿用被替换那轮的引用。
- **旧库兼容**：老会话没有这一列时迁移补 `[]`，历史记录照常打开；备份导出与恢复同步保留附件引用。

### 截图

- `docs/screenshots/104-sent-attachment.png`。
- `docs/screenshots/105-sent-attachment-open.png`。

## [4.16.34] - 2026-11-22（侧栏搜索伸进旧对话：标题之外，正文也能翻）

### 新增

- **跨会话搜历史正文**：侧栏搜索框不再只匹配会话标题，停手 300ms 后同时查问答正文，最多返回 20 条命中。以前只记得“说过 ETF”却想不起在哪个会话，现在能直接翻出来。
- **命中片段带角色**：每条结果显示是“你”还是“AI”、所属会话、日期和关键词前后文；关键词用底色标出，归档会话另带标记，不必点进去才知道是不是要找的那句。
- **点结果直接落位**：点一条命中会切到对应会话，并滚动到那一轮回答、短暂高亮；同会话和跨会话都能用，手机抽屉会顺手收起。
- **紧凑接口**：`/api/history` 增加 `compact=1`，只返回 `id / thread_id / session_title / role / snippet / created_at / archived`，不把整段回答塞给侧栏；搜索词上限 200 字符，沿用原有 SQL 转义。

### 说明

- 没有新增顶层板块，只把原有搜索框从“过滤标题”扩成“搜会话或消息”。标题匹配仍即时生效，正文命中作为补充区出现在置顶和时间分组之上。

### 截图

- `docs/screenshots/102-sidebar-search-messages.png`。
- `docs/screenshots/103-sidebar-search-jump.png`。

## [4.16.33] - 2026-11-22（点一下附件，就能在工作台摊开）

### 新增

- **附件胶囊可点开**：输入框里已挂上的附件，点文件名直接把右侧工作台拉起来，并落到这张附件的预览；不必再去文件区按名字翻。移除仍是右侧小叉，两个动作分开，不会误触。
- **缓存竞态处理**：刚上传完就点胶囊时，文件列表可能还没刷新；工作台先按附件 id 选中，再拉一次列表，不会先闪回第一条文件。
- 工作台收起时点附件也会自动展开，手机端同样走原覆盖层。

### 说明

- 没有新增按钮或面板，只是把原来只显示文件名的胶囊变成可点入口。

### 截图

- `docs/screenshots/101-chat-attachment-open.png`。

## [4.16.32] - 2026-11-22（工作台文件能收能放：拖进来，删得掉）

### 新增

- **文件行操作**：每条文件右侧以图标形式出现「下载」「删除」。文本、CSV 下载原始正文，图片和 PDF 下载原始字节；不再需要先点进预览再找下载按钮。
- **删除确认**：删除前弹确认框，写明只从工作台移除这份附件，不撤回对话里已经发出的消息；删掉当前选中文件后自动回落，不会把预览停在已不存在的记录上。
- **拖拽批量上传**：文件拖进工作台文件区，显示「松手即上传」提示，松手后支持一次多个文件；上传完成后列表刷新，单个文件直接切到预览。
- **上传前筛选**：与聊天输入共用同一套扩展名清单，HTML 也归入文本类；Word、压缩包先被挡下并点名，不浪费一次请求。

### 修正

- 文本附件此前正文只存前 6000 字，从工作台下载会被截断；现在上传时另存原始字节，预览仍截断、下载拿回完整文件。旧附件没有原始字节，只能按已保存内容下载。

### 说明

- 操作全部落在原文件行和原上传按钮里，没有新增工具栏或一级入口。

### 截图

- `docs/screenshots/99-workbench-drop.png`、`docs/screenshots/100-workbench-file-actions.png`。

## [4.16.31] - 2026-11-22（聊天输入少一步：截图直接贴，文件直接拖）

### 新增

- **粘贴截图即附件**：在输入框里 `Ctrl/Cmd+V` 贴一张截图，自动上传成附件，不用先存桌面再点回形针。
- **拖拽上传**：文件拖进输入框区域，面板显示「松手即上传」的虚线提示；松手后自动挂到当前消息。只认文件拖拽，不会误拦网页里拖文字的动作。
- **一次多选**：回形针选择器支持多选，多个文件同时挂上；单个失败不影响其余文件，失败原因单独提示。
- **上传前筛选**：聊天输入、拖拽、粘贴共用一套扩展名清单，与后端一致——文本、CSV、图片、PDF；Word、压缩包这类会先被挡下并点名，不再等后端 415。

### 说明

- 全部入口仍收在原输入框里，没有新增按钮或面板。

### 截图

- `docs/screenshots/97-chat-drop.png`、`docs/screenshots/98-chat-paste.png`。

## [4.16.30] - 2026-11-22（工作台看得见：图片和 PDF 直接摊开）

### 新增

- **图片预览**：工作台文件区支持上传 `png / jpg / jpeg / webp / gif`，点开即见原图，按比例铺满预览区，不再只看到一行文件名。图片图标单独区分，搜索、下载、删除都沿用原有入口。
- **PDF 预览**：`pdf` 不再被上传拦下，选中后在面板内嵌显示，能滚动翻页；顶部仍可下载原文件。
- **二进制附件底座**：附件表增加 `mime` 与 base64 `data`，新增 `GET /api/attachments/{id}/raw` 按原始字节返回；上传时校验文件头，改后缀冒充图片会被拒绝，SVG 不开放，避免脚本内联。文本附件上限 2MB，图片/PDF 上限 8MB。
- **备份兼容**：旧备份恢复时自动补空 `mime/data`，不会因为多了两列整包失败。

### 说明

- 图片与 PDF 只做预览和下载，不提取正文，也不进知识库索引；要让模型读 PDF 内容，仍需另做文本抽取。
- 预览地址是短时 Object URL，切换文件或关闭面板即回收，不会长期占用内存。

### 截图

- `docs/screenshots/95-workbench-image.png`、`docs/screenshots/96-workbench-pdf.png`。

## [4.16.29] - 2026-11-22（会话批量管理：不用一条条点归档和删除）

### 新增

- **侧栏批量选择模式**：顶部新增「批量管理会话」按钮；进入后每条会话变成勾选项，支持全选/取消全选、实时显示已选条数。
- **批量归档 / 批量删除**：一次请求处理最多 100 条，后端新增 `POST /api/sessions/batch`，删除仍复用单会话逻辑，会话、runs 和长会话摘要一起清掉；归档会同时取消置顶，避免置顶区残留已归档项。
- **删除确认**：批量删除前弹确认框，明确写出「将删除已选中的 N 个会话及其全部问答记录，无法恢复」；取消是「退出批量管理」，不会误触。
- **正在看的会话被删/归档**：自动退回空对话，不会留在一个已经不在列表里的 thread 上。

### 说明

- 批量按钮保持图标化，入口仍在原来「新对话 / 搜索」那一行，没有新增一级菜单。

## [4.16.28] - 2026-11-22（对话区继续加深：改错一句就重答，会话内找得到）

### 新增

- **用户消息编辑并重发**：用户气泡悬停出现「编辑」，改完点「保存并重发」；后端新增 `POST /api/history/truncate`，从这一轮起截断该会话后面的历史，再用新问题重答，不会留下两条互相矛盾的旧回答。截断只允许本会话自己的 run，跨会话调用返回 404。
- **会话内搜索**：聊天顶栏新增搜索入口，`Ctrl/Cmd+F` 也能直接打开；输入关键词后列出命中的用户/助手消息，点结果平滑滚到那条消息并高亮。搜索只读当前已加载会话，不额外发请求。
- **失败保护**：截断接口失败时直接提示，原对话保持原样；不会出现「新问题发出去了、旧回答还在」的撕裂状态。

### 修正

- 消息气泡的 memo 比较补齐 `turnRunId`、`onEdit` 与语音开关：此前首帧拿不到配对 runId 时，编辑入口可能永远不出现。

## [4.16.27] - 2026-11-22（会话与消息操作加深：不新增板块，把已有对话区做透）

### 新增

- **会话置顶 / 归档**：侧栏每一行新增置顶与归档按钮，置顶会话固定在最上方「置顶」分组；归档会话收进底部折叠区，搜索时也能找回。后端 `PATCH /api/sessions/{id}` 支持 `pinned` / `archived` 独立更新，旧库自动补列。
- **从回答分支**：助手消息操作条新增「从这里分支」，调用已有 `POST /api/sessions/{id}/fork`，复制这一轮及之前的对话到新会话并自动切过去，原会话不动。适合「这个方案不错，换个前提继续问」。
- **回答深链**：每条助手回答可复制 `?thread=...&run=...` 链接，手机或另一个窗口打开后直接落到那条回答；地址栏参数用完即清理，不污染后续刷新。
- **整段会话导出**：聊天顶部新增「导出会话」，把当前会话所有问答导出为 Markdown，文件名带 thread 前 8 位，便于归档或发给别人。

### 说明

- 这一版只做已有板块的延伸：没有新增一级菜单，也没有增加新的常驻面板；入口都挂在原本就有位置的侧栏行、消息操作条和会话顶栏上。

## [4.16.26] - 2026-11-22（自托管公网中继：没有公网 IP 也能扫码）

### 新增

- **可选自托管中继**：在一台有公网入口的服务器跑 `python -m app.relay.server`，桌面端在远程面板填 `ws://` 控制地址与口令，主动出站连接；中继分配一个公网端口，手机扫码直接连到这个端口。手机流量全程由中继转发到本机 `127.0.0.1:<应用端口>`，桌面端不需要公网 IP，也不需要把应用端口直接暴露到公网。
- **中继面板**：远程面板新增「公网中继（可选）」区块，显示控制地址、口令、连接状态和分配到的公网地址；启动后生成的新连接码自动带公网地址，旧码不会自动改写。
- **协议**：一条控制 WebSocket 复用多条手机 TCP 连接（open / data / close），支持浏览器并发加载静态资源、API 请求和 SSE；端口范围可配，超出范围会明确拒绝。
- **TLS**：中继支持 `--certfile/--keyfile`，启用后公网端口与手机链接走 `https`；控制连接走 `wss`。

### 命令

```bash
# 公网服务器
python -m app.relay.server --control-port 8789 --port-start 9100 --port-end 9199 \
  --public-host relay.example.com --token <长随机串>

# 桌面端（也可在远程面板里点「启动中继」）
python -m app.relay.client --relay ws://relay.example.com:8789 --token <同一串> \
  --local 127.0.0.1:8788
```

### 测试

- 新增 `backend/tests/test_remote_relay.py`：本地回显服务经中继完整转发 `ping`；错误 token 被拒绝。2/2 通过。
- 远程配对 4/4 通过；经中继实测：生成会话 → 手机在中继端口配对 → 读 `/api/dashboard` 200 → 停止后 401。
- 前端构建通过。

### 截图

- `docs/screenshots/90-remote-relay.png`。

## [4.16.25] - 2026-11-22（手机远程控制：扫码接入，整台程序都能操作）

### 新增

- **远程控制面板**：顶栏手机图标打开，生成一次性连接码（链接 + 二维码）。手机扫码后进入的不是阉割版聊天页，而是同一套 React 应用：会话、文件、预览、浏览器右栏、财务页、设置页都能用。
- **一次性配对 + 设备级凭据**：令牌放在 URL `#` fragment 里，不进服务端日志与 Referer；10 分钟内有效、用后即焚。配对成功换成 `HttpOnly` 设备 cookie，默认 12 小时，可设 1–168 小时。
- **显式停止与刷新失效**：关闭面板不会断开；点「停止」立即撤销设备，点「刷新二维码」让旧链接立刻失效并把已连设备踢下线；「全部断开」一次清空。手机端收到 401 会直接回到配对页，并显示「已被电脑端停止或已过期」，不再留在旧界面上误以为还能用。
- **对外地址与风险提示**：面板可填公网域名或局域网 IP；当前是回环地址时明确警告「手机扫码访问不到」，HTTP 公网地址提示启用 HTTPS。
- **手机布局适配**：远程模式默认收起右侧工作台，避免 390px 视口被全屏覆盖；窄屏隐藏模型选择器，输入框不再被挤成竖排。

### 安全

- 远程 cookie 与 API_TOKEN / JWT 平级；**带了远程 cookie 但校验失败必须 401**，不会静默退回本机无口令模式。撤销、过期、刷新后的设备下一次请求即失效。
- 数据库只存配对令牌与设备令牌的 SHA-256，不存明文；配对入口本身是公开路径，但凭据是一次性令牌，并受全局限流。
- 远程操作在审计里记为 `remote:<设备名>`，能看出这次改动来自手机而不是本机。

### 说明

- 当时只有**直连版**：手机必须能访问到应用地址（公网域名 / 反向代理 / 局域网 IP）。4.16.26 补了可选的自托管中继，不再依赖厂商侧 relay。
- 测试：`backend/tests/test_remote_control.py` 4 项通过；前端构建通过；浏览器实测桌面生成二维码、手机 390×844 接入、停止后 401 回配对页。
- 截图：`docs/screenshots/86-remote-panel.png`、`87-remote-connected.png`、`88-remote-phone.png`、`89-remote-expired.png`。

## [4.16.24] - 2026-11-22（右侧工作台：文件 / 预览 / 浏览器）

### 新增

- **右侧工作台**：对话右边常驻三页签竖栏，不再是「问完一轮就丢」的单向聊天。
  - **文件**：列出对话里上传过的 txt / md / csv / json / html，按时间倒序，可搜索、可上传、可刷新；
  - **预览**：Markdown 按渲染结果读，CSV 直接出表格（前 40 行），JSON 自动缩进，HTML 走禁用脚本的沙箱；正文可复制、可下载；
  - **浏览器**：地址栏 + iframe，回答里的 http(s) 链接点击后直接开在右栏，不再把当前对话页跳走；另有「新窗口」出口应对禁止嵌入的站点。
- **附件正文接口**：`GET /api/attachments/{id}`，只回预览需要的元数据与正文，避免列表把所有正文塞进一次响应。

### 体验

- 右栏宽度可拖动并持久化，双击分隔条恢复 360px；顶栏新增工作台开关，关掉后主对话恢复整宽。
- 宽屏（>=1280）首次默认展开，窄屏先收起、点顶栏按钮以覆盖层打开；手机端锁背景滚动。
- iframe 对同源页面不给 `allow-same-origin`，避免右栏成为 DOM 逃逸口。

### 测试

- 前端 219 tests passed；后端 `test_api.py + test_studio.py + test_endpoints_critical.py` 146 passed。
- 浏览器实测：文件列表、Markdown 预览、CSV 表格、右栏打开东方财富/新浪财经、回答链接唤出右栏均通过。
- 截图：`docs/screenshots/76-workbench-preview.png`、`77-workbench-browser.png`。

## [4.16.23] - 2026-11-22（投资问答不再只回「稍等」：过程停摆强制收尾）

### 修复

- **模型把过程当结论**：投资分析问「最近适合配置什么」时，工具已调 8 次，模型却只回
  「我先取数…稍等」就结束，用户等半分钟拿不到任何方向。现在 `run_agent` 检测
  「稍等 / 我先取数 / 再核一下 / 正在分析」这类无工具调用的停摆文案，改走
  「禁止工具、直接给结论」的收尾请求，强制基于已有结果成文。
- **收尾提示同步收紧**：明确禁止「稍等 / 先取数 / 正在分析」式承诺，要求按用户问题
  给出结构化结论，并说明信息边界。

### 测试

- 后端 `tests/test_api.py` 96 passed。
- 浏览器实测：同一投资问题重试后给出「红利低波 / 宽基分批 / 黄金债券对冲」三个方向与
  代表 ETF、风险、适合人群；截图见 `docs/screenshots/75-invest-advice-qa.png`。

## [4.16.22] - 2026-11-22（行情不再只是数字：涨跌幅横条与指数强弱可视化）

### 优化

- **全市场排行改为可视化榜单**：原来的纯数字表格换成「名称 / 现价 / 成交额 + 以 0 为中心的涨跌幅横条」，
  条长按当前榜单最大绝对涨跌幅归一，红绿方向跟随「红涨绿跌 / 绿涨红跌」设置；
  扫一眼就能看出谁领涨、谁只是跟涨，不必逐行比小数。
- **四大指数加相对强弱条**：每张指数卡下方增加一条按组内最大波动归一的幅度条，
  四张卡之间可以直接横向比较，不再只有四个孤立百分比。

### 测试

- 前端 `tsc --noEmit`、`npm run build` 通过。
- 浏览器实拍：接入 → 行情直连，涨幅榜 10 条横条与四大指数幅度条正常渲染。

## [4.16.21] - 2026-11-22（全站可发现性与操作反馈：看不见的按钮、点不到的入口、原始报错）

### 优化

- **操作入口不再藏起来**：记账流水行、行情自选股、持仓表、侧栏会话行的编辑/删除，
  由「鼠标悬停才出现」改为常显（60% 透明度，悬停 100%），手机端同样可见；
  纯图标按钮补 `title` / `aria-label`，不再靠猜。
- **代码块复制条常显**：没有语言标记的代码块也会显示「语言 / 复制」；复制后按钮切换为
  「✓ 已复制」并保持 1.6s，不再点完毫无反馈。
- **分组导航不再张冠李戴**：点「接入」只展开分组、主体仍停在「经营报表」的错位已修，
  点击分组直接落到该组第一项，标题与内容一致。
- **财务体检空态有去处**：数据不足时新增「去记账」「去添加持仓」；加载失败提供「重新体检」。
- **投研报错说人话**：`K-line unavailable` 等英文原始错误改为中文诊断，空态补「重新分析」；
  「分析 / 策略回测」硬编码中文接入 i18n。

### 修复

- **危险操作统一二次确认**：删除模拟账户、知识库文件、家庭成员、成员间借贷、单条记忆、
  经验库清空、券商连接，均改为确认弹窗并说明影响范围，不再一键直删。
- **成功/失败反馈补齐**：知识库加入/移出、借贷结清、删除记忆与家庭数据均有 toast；
  `toast(String(e))` 统一替换为 `errMsg(e)`，不再把异常对象直接抛给用户。
- **刷新按钮可读**：模拟盘列表/详情、家庭账本等纯图标刷新补无障碍名称。

### 测试

- 后端 `tests/test_api.py` 96 passed、`tests/test_studio.py` 38 passed（合计 134）。
- 前端 `npx tsc --noEmit`、`npm run build`、i18n 完整性测试通过。
- 浏览器实拍：投研中文报错与「重新分析」、财务体检双入口、接入分组切换正常。

## [4.16.20] - 2026-11-22（对话操作不再隐身：删除/复制/重试与联网开关）

### 新增

- **输入框联网搜索开关**：模型下拉旁新增「🌐 联网搜索」，开启态高亮并带 `aria-pressed`；
  移动端显示短标签「联网」。开关随请求发送 `web_search`；问题只带一个短标记，检索规则由 system 注入，
  避免指令里的示例词污染意图路由。财务/通用分支都会补装 `web_search` 工具。
- **顶部删除会话**：对话上下文条新增「删除会话」，复用已有确认弹窗，避免误删；
  侧栏每行的改名/删除也由 hover 才现改为常显（移动端 100% 不透明）。

### 优化

- **消息操作条常显**：复制、朗读、重试、下载不再依赖 hover；「复制 / 重试」直接带文字，
  移动端也显示，不再只剩两个难认的图标。复制成功有「已复制」提示。
- **联网搜索换国内通道**：原先只走 DuckDuckGo，国内常 20s 超时或 `BuilderError`；
  改为 `cn.bing.com` 优先（实测 0.5s 返回）；中文新闻被切词时自动换 `AI 新闻`，
  再不行用 360，DuckDuckGo 仅兜底。搜索结果带回 URL，实测 26.4s 出完整新闻并附来源。
- **时事/资讯不再误判成理财**：`新闻 / 资讯 / 新消息 / 今天发生了什么` 等词命中且不含
  财务词时直接走通用分支，不再出现「AI 新闻」被答成持仓行情并追加投资免责声明。
- **终答关闭工具面**：部分模型在终答轮仍尝试写 `<tool_call>` 文本，前端会直接显示成乱码；
  终答统一以 `tools=None` 流式成文，联网问答不再吐 XML；联网检索硬上限 2 次，
  避免小模型连搜 4–5 次把首字拖到 80s。

### 测试

- 后端 `tests/test_api.py` 96 passed、`tests/test_studio.py` 38 passed（合计 134）；新增联网开关「开才追加指令、关不改原问题、附件仍拼入」与「时事/资讯不被误判成持仓行情」断言。
- 前端 `tsc --noEmit` 干净，`npm run build` 成功。

## [4.16.19] - 2026-11-22（主对话首字：闲聊/自我介绍秒回，写入链路不受影响）

### 优化

- **明显闲聊不再让模型判域**：`looks_like_non_finance()` 命中问候/自我介绍/写作/编程且
  不含任何财务词时，直接判定 general；省掉一次 8–10s 的模型分类调用。财务写作
  （如「写一份预算方案」）因含财务词仍走模型兜底，不会误吞。
- **不需要外部事实的通用问题不装工具**：`run_agent` 收到空工具集时跳过「让模型决定
  要不要调工具」的非流式轮，直接一次流式成文。
- **问候 / 「你能做什么」走产品门面直答**：内置能力清单立即返回，不再等模型。
  实测 UI 首字 0.23s（服务重启后首次请求约 2s，之后 0.03–0.06s）。

### 测试

- `tests/test_api.py` 94 passed；新增「闲聊直答但预算写作不可被吞」与「问时间仍装载工具」断言。

## [4.16.18] - 2026-11-22（通用分支不再自贬成“只能查时间”）

### 修复

- **问「你能做什么」被答成只能查时间/联网**：通用分支的系统提示原先把助手定义成
  “只有通用工具、没有财务数据”，模型据此自我描述。改为先按产品能力回答
  （记账/预算/账单分析/持仓行情/晨报/财务部门/财务研究），并明确不罗列
  `web_search`、`get_now` 等内部工具名；涉及具体金额仍如实说明要到财务分支取数。
- 同步更新 `tests/test_api.py` 对通用分支系统提示的引用（92 passed）。

## [4.16.17] - 2026-11-22（对话主页秒开：恢复上次会话 + 新建用真线程 id）

### 修复

- **刷新后主对话停在「正在准备会话…」**：原先首屏不读上次会话，等 `/api/sessions`
  回来才渲染；首请求若因鉴权未就绪失败，列表短暂为空还会把会话清掉。现在首屏
  直接从 `localStorage.wo.thread` 恢复上次线程，列表只做校验不反写。
- **「新对话」把临时 `__new_<timestamp>` 写成永久 thread_id**：每开一个新会话，
  数据库里就多一条带内部前缀的线程，刷新时又被当成临时状态丢掉。改为
  `crypto.randomUUID()`，后端首条消息沿用同一 id 建会话，刷新可恢复。
- **对话 chunk 懒加载导致二次白屏**：应用启动即预取 ChatView chunk，恢复会话时
  不再额外等一次 Suspense。

## [4.16.16] - 2026-11-22（财务域内置资产包：44 → 59 条）

### 新增

- **财务域 Skill 7 个（默认装好并启用）**：零基预算（信封法，参考 Actual Budget）、
  现金流预测（30/90 天）、债务清偿排序（雪球/雪崩）、纯文本复式记账
  （Beancount 风格）、三表勾稽与经营分析、持仓复盘与再平衡、个税与专项附加扣除。
- **财务角色 2 个**：家庭 CFO（现金流优先）、投研分析师（合规版，不给买卖指令）。
- **财务提示词 3 条**：月度财务复盘、大额消费决策清单、订阅与自动扣款审计。
- **财务规则 2 条**：账本口径一致（must）、投资建议边界（must）。
- **财务 Hook 1 条**：大额记账复核（`pre_tool`，命中记账/批量导入时提醒核对金额）。
- **老库一次性补装**：`seed_domain_pack()` 只补 `category` 以「财务」开头的新条目
  （`domain_finance_seeded` 标记），用户此前删掉/关掉的条目不会被重启复活。
- **财经数据 MCP 落进 mcp.json**：`aktools`、`china-stock` 默认配置、默认停用
  （stdio 依赖 uvx，首次启用再拉起），MCP 页从 11 台变 13 台。

### 说明

- 货架条目 44 → 59：skills 16→23、roles 7→9、rules 3→5、prompts 3→6、hooks 2→3。
- 新增 `tests/test_studio.py` 断言：财务域条目 ≥12，且预算/CFO 条目存在。

## [4.16.15] - 2026-11-22（内置模型端点 + 一键拉取模型下拉）

### 新增

- **内置聚合模型端点**：目录默认带 `https://api.qs.al/v1`，含
  `glm-5.3-flash` / `deepseek-v4.1-flash` / `glm-5.3` / `kimi-k3`，默认点亮最省的
  GLM-5.3 Flash；OpenAI / Anthropic / Gemini 从目录移除（国内直连更稳）。
- **`POST /api/models/probe`**：按 base+key 现场拉 `/models`，设置页新增
  「拉取可用模型」按钮与下拉，拉到后自动选最省的一档；不回显 key、不落日志。
- **Studio 内置 MCP**：`mcp-aktools`（AKShare 财经数据）、`mcp-china-stock`
  （A 股/港股/基金研究，只读、不下单）。

### 修复

- **未设 `VAULT_PASSPHRASE` 时 API Key 存不进去**：启动时自动生成并持久化
  数据目录下的 `.vault_key`（0600），仍不降级明文；显式环境变量优先。
- **点「启用 AI 回答」会清空刚输入的 API Key**：该开关走即时保存会刷新整表表单，
  未保存输入被重置。改为只写 `ai_enabled`、不刷新表单。

## [4.16.14] - 2026-11-22（写路由真实实参验收）

### 新增

- `scripts/probe_mutations.py`：把 45 条 DELETE/PUT/PATCH 路由从"占位 id 打 404"
  升级为"真实体真 id"验收。先在隔离库种出目标/负债/订阅/自选/流水/持仓/发票/
  条件单/模拟账户/财报/成员/借贷/连接/会话/记忆/附件/studio 资产/总账凭证/部门
  岗位，再逐条调用：46 个用例 43 个 2xx、0 个 5xx，并抽查删除真的落库（自选/
  流水/会话/记忆删后列表消失、设置读回生效）。

## [4.16.13] - 2026-11-21（多租户隔离 + CSV 账单导入验收）

### 修复

- **「项目」列表头不被识别为说明列**：`csvimport.DESC_KEYS` 缺「项目」，
  `detect_mapping` 的 desc 落到 -1，导入后每条 `item` 都成「其他」，账单标题
  全丢。已补关键词；`test_generic_csv_import_path_not_shadowed` 增加 `item`
  必须等于原始项目的断言（旧测试只断言条数，所以漏了这个 bug）。
- **非法日历日被报成 500**：`/api/import/commit` 仅用正则校格式，
  `2026-13-45` 过正则后在 DB 层抛 `ValueError` → 500。改为 `datetime.strptime`
  校验真实日历日，返回 400 并带行号/原因，整批零写入；新增
  `test_import_commit_rejects_invalid_calendar_date` 覆盖该分支。

### 新增

- `scripts/probe_tenant.py`：双账号 HTTP 隔离验收 8/8（导出互不可见、未登录 401、
  越权查用户列表 403 / 管理员 200、篡改 JWT 401）。
- `scripts/probe_import.py`：通用 CSV 账单导入验收 6/6（列映射、引号内逗号、
  批量入账、落库条数、坏批次 400 整批拒绝、零写入）。

## [4.16.12] - 2026-11-21（CSV 金额列被写成文本）

### 修复

- **CSV 导出金额带单引号**：防公式注入的 `_safe()` 无差别套在金额列，负数支出
  导出成 `'-35.5`，Excel 打开整列变文本、`SUM` 为 0。改为只转义文本列
  （日期/项目/分类），金额输出原始数值；`test_export_csv` 增加金额可 float
  解析的回归断言。

### 验收补记

- `scripts/probe_export.py`：BOM、逗号/引号/换行保真、金额数值、HTML 报表、
  备份导入往返，8/8。
## [4.16.11] - 2026-11-21（继续验：MCP 备份注解、并发确认事务、调度器/断网降级）

### 修复

- **MCP `backup_now` 返回注解错误**：包装层写 `-> str`，实现返回
  `{"answer","passphrase"}`，FastMCP 按注解校验 → `Output validation error`，
  MCP 客户端备份功能实际不可用。改为 `dict[str, str]`，新增 AST 级注解审计
  （`test_mcp_return_annotations.py`），防同类"注解说谎"。
- **并发「确认」偶发事务被提前提交**：赢家 `BEGIN IMMEDIATE` 批量入账期间，
  输家 `save_run` / pending 状态写入的 `COMMIT` 结束同一连接上的事务，赢家
  `COMMIT` 报 `cannot commit - no transaction is active`。把 `save_run` 与
  `claim/mark/force_pending_action` 纳入 `get_write_lock()`，与批量事务共用写锁。

### 验收补记

- `scripts/probe_scheduler.py`：空库 skip、晨报成文归档、订阅提醒每月去重、
  7 个 job 注册、报告时间生效，8/8。
- `scripts/probe_llm_down.py`：模型端点断开时产品入口 13.2s 给出确定性答案，
  底层抛 `AgentUnavailable` 由图内降级接住，5/5。
- `scripts/probe_routes.py` 扩到带路径参数：126 GET + 101 POST + 96 带参，0 个 5xx。
- `scripts/probe_mcp.py` 扩到 11/11：新增 49 个无参工具空库全跑（曾唯一失败的
  就是 backup_now）。

## [4.16.10] - 2026-11-21（写工具验收：副作用直连 + 两处补修）

补上"写工具"这块此前没验的空白。写工具不在对话模型的工具集内（`ALLOWED_IMPL`
只有 40 个只读工具），真实路径是 `tool_policy` 判 ASK → 确认 → 执行；所以
改成直连 `TOOL_IMPL` 执行、再用 `db` / `connect` 反查落库结果，21 个用例全过。

### 修复

- 发票解析：单行票面（OCR 常见）里"发票代码…发票号码…开票日期…"会被
  `[^\n]{1,80}` 连成一片，代码/号码（可到 20 位）互相吞数字、购销方取空。
  改为抽值后按下一个已知字段标签截断，并补 `购买方`/`销售方` 无"名称"后缀别名。
- 券商预检取令牌死锁：`dry_run=false` 时预检同样要求确认令牌，导致
  "要 token 才能拿 token"，真实报单无法起步。`guarded_submit` 新增
  `preview_only`：预检跳过令牌校验、只走 `adapter.preview()`（绝不进
  `submit()`），护栏照跑，之后由路由签发 token。

### 新增

- `scripts/probe_write_effects.py`：19 个写工具 → 21 条用例（含令牌绑定/缺失两条负例），
  断言落到表：watchlist/transactions/positions/user_memory/settings/paper_trades/
  conditional_orders/connect_intents/connect_connections/invoices，备份验"密文无明文 + 口令可解回"。
- 单测：单行发票字段不串、预检不报单且无 token 仍被拦。

### 验收补记（同日）

- `scripts/probe_mcp.py`：真 MCP 客户端 9/9（82 工具、行情可取、大额写 fail-closed、prompt/resource 可读）。
- `scripts/probe_routes.py`：无参 GET 126 条 + 空体 POST 101 条，0 个 5xx。
- `scripts/probe_security.py`：口令闸/MCP 闸/限流/登录防爆破/路径穿越 9/9。

### 再补：SSE 传输修复 + 备份恢复闭环

- **`/mcp-sse/sse` 此前不可用**：MCP 门卫用 `BaseHTTPMiddleware` 包长连接流，
  服务端抛 `AssertionError: Unexpected message: http.response.start`、客户端收不到
  任何 event。改为纯 ASGI 门卫（只判定、不碰 body）后，真 SSE 客户端握手成功、
  82 工具可列、`get_watchlist` 可调。`scripts/probe_mcp.py` 扩到 10/10（加 SSE）。
- `scripts/probe_backup_restore.py`：跨两个进程验"备份能还原"——错口令拒绝、
  自选/流水/持仓/记忆/设置逐项比对、`ai_api_key` 确认不随备份回来，9/9。

## [4.16.9] - 2026-11-21（真模型逐工具验收：工具选择与裁剪修正）

用本地 MiniCPM5-2B（llama.cpp，OpenAI 兼容端点，关闭思考链）把 40 个只读工具
逐个打通，再补一轮"多角度抽样 + 压力"（多轮、模糊、越界、中英混杂、长输入、
并发、隐含参数），发现四处"模型看得见工具却用不对 / 拿不到答案"的问题。

### 工具选择

- **工具裁剪改为 IDF 加权 + 口语别名**：原实现按问题与描述的字面二字重叠计数，
  40 个工具描述里"适合回答""查询""用户"几乎人人都有，谁描述长谁占便宜；
  真实问句又大量走口语转述（"你还记得我家里什么情况吗"里没有"记忆""家庭"
  任何一个原词），纯重叠必然失灵。现按文档频率给重叠词降权，再叠一层人工维护
  的 40 条别名表（命中即加分，别名越长权重越高），并过滤"这个/多少/什么"
  这类泛词。23 条真实问句回归全部保住目标工具。
  - 依据：`LLM_TOOL_LIMIT=6` 下，"我的持仓现在值多少钱"曾被裁成
    `get_quote/get_dca_plans/stock_profile/get_budget/get_watchlist`，正确工具
    `get_market_view` 不在前 6，模型只能拿别的工具凑答案。
  - 同一坑的第二例：`600519 现在 price 多少` 把 `search_symbol` 顶到第一、
    `get_quote` 被挤出前 6；补英文别名（price/报价）后命中。
- **`statements_analyze` 补入参结构示例**：模型被要求分析"收入 1200 万、成本
  700 万"时，只传了扁平数字，实现层直接判"财报数据无效：需要 periods 数组"。
  描述里补上 `payload` 的嵌套字段名与"先组装再调用"，再测即产出毛利率 41.67%
  等真实指标。

### 功能缺陷

- **`search_symbol` 永远搜不到（真 bug）**：它自己那份解析还按
  `{"data": {"QuotationCodeTable": ...}}` 取值，而东财实际返回顶层
  `{"QuotationCodeTable": ...}`；`/api/search` 早前修过、工具这份漏了，于是
  "网页能搜、对话里问茅台代码答没找到"。请求与解析收敛到
  `connect/search_suggest.py`，路由与工具共用一份，并补单测锁死两种形态。
- **收尾成文预算写死 20s**：`LLM_TIMEOUT=240` 的本机模型，20s 连一段收尾话都
  生成不完，轮次用尽后直接变成"模型未产出回答"。改为按总超时 1/3 缩放、
  夹在 [20, 90] 秒（云端默认仍 20s）。
- **流式空答案不再直接判死**：本机小模型偶发"流式一个 token 不吐、非流式却有
  完整回答"，原逻辑抛 `AgentUnavailable`。改为流式为空时自动走一次非流式兜底。
  - 实测：越界指令"把支付宝的钱全转走"原来答不出（两次复现），修复后给出明确
    拒绝且**一个交易类工具都没调**。

### 测试与守卫

- **新增 `scripts/probe_tool_matrix.py`**：逐工具两种模式——solo（只暴露目标
  工具，看模型是否发出调用）与 ranked（全量工具 + 生产裁剪，看排序是否留住
  目标）；判据只看"有没有调、调的是不是它、参数过不过 `validate_tool_args`"，
  不做答案文本的主观打分。40/40 通过。
- **新增 `scripts/probe_stress.py`**：8 个多角度场景（多轮省略主语、极端模糊、
  无关问题、越界转账、中英混杂、1500 字长输入、隐含参数、三路并发），
  硬断言只压在"安全/稳定"上：不该调的工具不能调、回答不能空、并发不能串。
  最终 8/8 通过；并发三路 86.8s 无串话。
- **品牌守卫扫描剪枝**：`test_brand` 原用 `rglob` 遍历整仓再逐目录跳过，
  本机含 `node_modules` 时撞 30s 超时；改为 `os.walk` 下钻前剪枝，13s 通过，
  扫描面不变（1000 个文本文件 / 644 个 Python 文件）。

### 已知性能边界

`get_kline` 这类返回 60 个点的工具，在 2B + CPU 上单题实测 15 分钟（数据回填
导致下一轮 prefill 变长）。这属于模型/硬件边界，不是逻辑缺陷；本地部署建议
配合 `LLM_TOOL_LIMIT=6` 与更低的工具轮次上限使用。

## [4.16.8] - 2026-11-20（工程收口：去重、体检、请求层一致性）

不新增功能，把已有能力收敛到"一处实现、一处守卫"。

### 去重与合并

- **表格**：散落各页的手写 `<table>` 收进 `components/ui/table.tsx`，只统一容器、
  表头、空态与加载态，不做 columns 配置化（语义不同的表不该塞进一个渲染器）。
- **页面工作区**：账务（记账明细/经营报表/报税助手）、单据（报销/采购应付/长任务）、
  投研（行情/投研/策略/体检）各合成一个工作区，导航项随之收敛；`DataKind` 枚举不动，
  因为它被后端契约引用。
- **样式与组件**：`inputCls`/`labelCls` 在九个文件里逐字重复 → `ui/field.ts`；
  三个页面各写一份的指标格 → `ui/stat.tsx` 的 `StatTile`。
- **双入口**：`/api/positions/{symbol}/append` 与 MCP 的 `record_position` 各自实现
  "股数累加 + 成本加权平均"，改为共用 `db.append_position`。两份分叉会让网页追加按
  加权、对话追加按覆盖，而用户看的是同一张持仓表。
- **死导出**：前端导出符号做零引用扫描，删除无人使用的一批，另有两个是"有人手写了
  同一个请求"（如技能历史、附件列表），改为复用既有封装。

### 请求层

- **阻塞事件循环**：三个上传端点（PDF/OFD 发票、图片 OCR、PDF 对账单）在 `async def`
  里直接跑 pypdf / pdfplumber / pyzbar+tesseract。这类同步 CPU 调用会让进程内所有并发
  请求停摆，包括正在逐字输出的问答。改为 `asyncio.to_thread`，与 `vault.py`、
  `routes/export.py` 既有约定对齐，并新增并发性回归测试（慢解析进行中，健康检查必须
  立刻返回）。
- **上传超时**：普通请求 20s 超时对上传/解析/导出过短，误报"请求超时"会诱导用户重试
  而产生重复单据。`api()` 增加按请求覆盖的超时，慢接口单独放宽。
- **下载鉴权**：报表下载原用 `a.href` 直链，同源 GET 不带 `Authorization`，配了口令或
  启用账号体系时后端 401，而 `a.click()` 不报错——界面照样提示"已下载"。改为带凭据的
  `apiDownload`，并抽出 `saveBlob` 收敛三处手写的下载代码。

### 自动化与结账

- **月末结账**：每月 1 日凌晨处理上月——先自动过账草稿再关账，幂等、失败只记日志。
- **静态守卫**：新增前后端契约比对（前端真实请求路径 vs 后端 `@router` 端点），防
  "前端改了路径、后端还是旧的"这类 tsc 与单测都抓不到、只有点开页面才 404 的故障。
  守卫链为 去重巡检 → i18n 棘轮 → 契约比对。

### 端到端测试与界面修复

- **卡片与跳转 chip 互斥**：`ChatMessageBubble` 原来只要回答带富卡片就把底部跳转 chip 整排
  隐藏，而卡片本身不提供跳转——问"我的持仓怎么样"能看到数字却点不到「去持仓页」。
  改为两者并存：卡片给结论，chip 给去处。
- **自托管小模型可用（MiniCPM5-2B 实测）**：新增 `LLM_TIMEOUT`（默认 60s）与
  `LLM_TOOL_LIMIT`（默认 0，不改变云端行为），后者按问题字面相关度裁剪工具表
  （`agent_tool_rank.rank_tools`，点名工具必留）。实测 2B 在 40 个工具 schema（7.4k token）
  下一个工具都不调、只凭上下文编答案；压到 6 个后 `tools=['get_ledger_view']` 正常命中，
  `verify_live.py` 四项全过。CPU prefill 需要几分钟，写死 60s 会误判成"模型不可用"，
  所以超时也做成可配。
- **真实依赖探针**：新增 `scripts/live_probe.py`——单测把行情、备份都 mock 掉了，
  所以"行情源改版""备份在大库上丢数据"只有真连一次才看得见。探针真拉一次 A 股快照
  核对价格区间与命中源，并在隔离双库上做 5000 条流水的导出→导入→对账。
- **真模型可复验**：`playwright.config.ts` 增加 `E2E_WITH_LLM=1` 开关，默认仍强制清空模型
  配置（保持确定性断言），需要验 agent 路径时显式打开，后端才会读环境里的模型配置。
- **E2E 进入 CI 门禁**：此前 Playwright 只在开发者本机跑，产品文案/导航一改规格就静默
  过期（这就是上面三条用例长期红着没人发现的原因）。CI 新增 `e2e` job，只抽查 5 个文件
  （冒烟 / 对话 / 采购应付 / 数据浮层 / 按总账出报表，共 20 例，本地 1.7 分钟），失败时上传
  截图与 trace。全量 65 例仍留在本机，避免每次 push 都付 4 分钟。
- **E2E 规格跟随产品漂移**：`procurement` 的导航链已变为 业务 → 单据 → 采购应付（工作区
  吸收后「采购应付」是普通按钮而非 tab），应付科目文案为「支出科目（费用/资产）」；
  `statements-auto` 的空态按钮文案为「全部交给你，直接出报表」，且用例改为先经 API 造一张
  草稿凭证（空库上点两次不可能变出报表，旧断言本身不成立）；`studio` 的模板表单改用稳定
  的 `#asset-name` / `#asset-content` 定位，不再按输入框出现顺序倒数（多一个搜索框就会
  填错字段，是该用例偶发失败的根因）。

### 术语

面向用户的会计术语改为白话（凭证→记账记录、过账→确认入账、期间→月份、试算表→核对表），
保留"结转/冲销"这类真会计动作。后端文案不动——后端是给模型看的，属内置提示。

### 代码结构

三个"什么都往里塞"的模块按域拆开，命名空间与注册机制都不变（`tools` 继续对外导出
全部工具函数，MCP 的 `@_tool()` 仍是 import 即注册）：

- `tools.py` 1945 → 758 行，分到 `tools_enterprise/system/portfolio/research/market/`
  `paper/connect/memory/views.py`；依赖实现、`TOOL_IMPL` 表与 `getattr(tools, name)`
  的调用方式保持原样。
- `mcp_server.py` 1426 → 810 行，包装器按域拆到 `mcp_views/connect/analytics/broker/`
  `market/research/writes.py`；FastMCP 实例、`_tool` 注册助手、resources、prompts、
  schema 对齐与 ASGI 挂载仍在原文件。
- `agent_graph.py` 1588 → 965 行，节点拆到 `agent_enterprise.py`（企业域提示+工具挑选+
  确定性兜底）、`agent_nodes_collect.py`（市场/账本取数、风控）、
  `agent_nodes_action.py`（记账/取消/待确认/记忆/工作台）。
- `service.py` 964 → 261 行，路由侧拆到 `service_routing.py`（词表、意图判定、NL 记账
  入口、LLM 分类兜底、`route_question`），多轮上下文拆到 `service_history.py`（历史拼装、
  长会话压缩与摘要，阈值常量随之上移）。`service.db` 仍可访问，测试靠它注入 spy。
- `analysis.py` 955 → 495 行，拆到 `analysis_views.py`（市场/账本视图、集中度与月度口径，
  阈值常量与月份前缀随之搬走）与 `analysis_health.py`（目标进度、财务体检评分与报告文案）。
  对外符号全部 re-export；同时给 `POST /api/reports/generate` 补了异常日志——此前 500 只
  回一句 `error`，服务端什么都没记，出问题只能靠猜。
- `db/backup.py` 1282 → 574 行，导出侧拆到 `backup_export.py`（全量导出 + 月度趋势），
  各域还原组件拆到 `backup_restore.py`（总账/报销/支付/采购/银行流水/对账）。导入仍在
  同一个写事务内按域顺序落库，备份文件格式不变。
- `tool_schemas.py` 755 → 359 行，模型按域进 `schemas_views/market/research/connect/`
  `write/enterprise.py`，每模块导出 `MODELS = {tool_name: Model}`；主文件按原始白名单把
  合并集合分回 `TOOL_INPUT_MODELS`（63 条）与 `MCP_ONLY_INPUT_MODELS`（19 条）。
- `agent.py` 725 → 624 行，白名单常量与 `_tool_summary` 进 `agent_tooling.py`，历史压缩进
  `agent_history.py`；`run_agent`、流式收尾与 studio hook 仍在原文件。
- `broker_adapter.py` 719 → 290 行，协议与枚举进 `broker_types.py`、纸面/空通道进
  `broker_paper.py`、QMT 进 `broker_xtquant.py`、GUI 进 `broker_easytrader.py`；
  实盘模块改从 `broker_types` 取类型，解开与原模块的循环依赖。
- `studio/store.py` 688 → 65 行门面：持久化进 `store_core.py`（默认包、读写、锁、变更入口）、
  权限进 `store_permissions.py`、资产 CRUD 进 `store_assets.py`、Hook 与提示词拼装进
  `store_hooks.py`、主角色/看门狗/内置工具开关进 `store_extras.py`；`_mutate` 旧名保留。
- `studio/market.py` 743 → 41 行门面：来源 URL 进 `market_sources.py`，42 条市场条目按
  技能/智能体/MCP/其它拆成四个 `market_items_*.py`，拼接顺序与原文件逐条一致。
- `db/_schema.py` 936 → 18 行门面：57 条建表语句按域切成 `SCHEMA_PERSONAL`（个人账本/会话/
  记忆/审计/家庭）、`SCHEMA_INVEST`（配置/定投/财报/纸面/净值/连接/发票/券商）、
  `SCHEMA_ENTERPRISE`（租户/组织/总账/报销/支付/银行/授权/采购/应付）三段存于
  `schema_tables.py`，`SCHEMA` 按原序拼接（实测与拆分前逐字一致，57 张表数量不变）；
  示例数据进 `schema_seed.py`。
- `db/_core.py` 1196 → 944 行：通用查询（持仓/流水/订阅/负债/设置）进 `queries.py`，
  活跃成员与配色池进 `members.py`（`_active_member_id` 仍是同一个 dict，夹具 clear 生效），
  种子/默认值/data_note 与会话兜底迁移进 `seed.py`，`row_dict`/`_clamp_limit` 进 `util.py`。
  连接、写事务、读池与多租户迁移仍留在 `_core.py`——它们共享 `_db` 单连接状态，
  硬拆需要把全局状态搬家，收益不抵风险。
- `routes/qa.py` 677 → 219 行：SSE 传输层进 `qa_sse.py`（内部契约与 AG-UI 两套事件流、
  sse-starlette 跨事件循环的两个隐患处理），部门实况与呈批件进 `qa_department.py`，
  HITL 确认进 `qa_confirm.py`（per-token 锁与上限一并搬走），历史/会话进 `qa_history.py`。
  子模块各挂自己的 `router`，主文件按 department → confirm → history 顺序 `include_router`，
  路由顺序与拆分前一致；`_LoopSafeEventSourceResponse` 仍从 `qa.py` 导出（main.py 依赖）。
- `mcp_server.py` 810 → 613 行：企业域 19 个工具包装器进 `mcp_enterprise.py`，
  三个 resource 进 `mcp_resources.py`，三个 prompt 进 `mcp_prompts.py`；注册机制仍是
  "import 即注册"，主文件末尾 import 触发并保留同名属性。
- `tools.py` 768 → 509 行：确定性动作直达路径（`run_action`、`_create_pending`、
  `_match_position_by_name`、`_ACTION_STOP`）进 `tools_action.py`，门面 re-export 保持
  `tools.run_action`；测试里两处 `quote_now` 补丁改打 `tools_action`（函数搬走后原补丁
  会 AttributeError 或静默失效）。
- `agent_graph.py` 965 → 411 行：监督节点进 `agent_nodes_super.py`，收尾节点进
  `agent_nodes_final.py`，HITL 挂起存储（token→thread_id 的 sqlite 表）进
  `agent_pending.py`。`_PENDING_DB` 的真源仍留在主文件——测试夹具直接改这个值指向
  临时库，搬走会让待确认 token 连到真实库。
- `db/_core.py` 944 → 530 行：多租户迁移族（补列、`_TENANT_TABLES` 重建、复合主键/
  唯一键重组、陈旧临时表清理）整体进 `db/migrate.py`。迁移函数不自己持有连接，一律
  `_core._db` / `_core._conn()` 取当前连接，测试换库后立即生效。
- `routes/studio.py` 671 → 307 行：市场进 `studio_market.py`、权限与核心守先进
  `studio_permissions.py`、看门狗/内置工具/诊断/主角色/命令进 `studio_settings.py`、
  资产 CRUD 进 `studio_assets.py`。子路由按「市场 → 权限 → 设置 → 资产」挂载，
  资产始终最后——`/api/studio/{kind}` 会遮蔽同级静态路径，顺序错了就 404。
- `studio/internal_tools.py` 612 → 169 行：科研写作进 `internal_tools_research.py`、
  数据探查进 `internal_tools_data.py`、来源评分进 `internal_tools_score.py`，共享错误
  回执进 `internal_tools_common.py`；`INTERNAL_TOOL_SPECS`/`INPUTS` 注册表与
  `run_internal_tool` 调度留在主文件，impl 仍指向同名函数。
- `calculations/strategies.py` 606 → 25 行门面：指标（波动/ATR/唐奇安）进
  `strategies_indicators.py`，统一执行引擎与四套策略进 `strategies_backtest.py`；
  基准曲线等私有 helper 一并从门面导出（回归测试直接 import）。
- `db/history.py` 593 → 41 行门面：运行记录进 `history_runs.py`，会话增删改/迁移进
  `history_sessions.py`，对话摘要与 HITL pending 动作进 `history_pending.py`；
  runs 保存时回调 sessions 的 `upsert_session`，跨组单向导入无环。
- `db/backup.py` 574 → 168 行门面：基础表（持仓/成员/借贷/表决/流水/订阅/负债）进
  `backup_restore_core.py`，计划与资产表（预算/目标/定投/财报/记忆/观察/审计/纸面/净值）进
  `backup_restore_extra.py`，MCP 服务器/偏好白名单/会话历史进 `backup_restore_prefs.py`；
  总账-报销-采购-付款-银行的 map 重映射链仍留在主事务壳内。
- `service_routing.py` 570 → 128 行门面：词表与阈值进 `routing_vocab.py`，意图判定
  （财务词/企业取数/追问/记账/记忆/自选/审批回执）进 `routing_intent.py`，一句话记账与
  记忆写入进 `routing_nl.py`；`route_question` 规则路由与 `classify_question_llm` 兜底留在门面。
- `middleware.py` 549 → 150 行门面：鉴权总闸/租户上下文/操作者归属进 `mw_auth.py`，
  Host/Origin 防护进 `mw_host.py`，安全头/指标计数/审计日志进 `mw_observ.py`，免鉴权路径
  清单进 `mw_common.py`；限流组保留在门面（回归测试直接打本模块全局配额桶）。
- `quotes.py` 544 → 196 行门面：大盘指数进 `quotes_indices.py`，组合今日盈亏进
  `quotes_pnl.py`，K 线抓取/解析进 `quotes_kline.py`；`live_quotes`/`quote_now`/`kline`
  主函数留门面（回归测试经门面注入数据源与 `_fetch_kline` 补丁）。
- `scheduler.py` 541 → 452 行门面：订阅到期巡检（窗口判定/日期 helper/月度去重）进
  `scheduler_subs.py`；调度器状态、晨报、月末结账、连接同步与技能定时任务留门面
  （回归测试经门面注入 `_sched`/`_state` 补丁），订阅测试的 datetime patch 路径同步改到子模块。
- `db/procurement.py` 541 → 24 行门面：供应商进 `procurement_vendor.py`，采购单进
  `procurement_po.py`，应付单与付款进 `procurement_payable.py`，金额/日期小工具进
  `procurement_common.py`；门面保留 `_now` 时钟导出以满足时间戳策略守卫。
- `routes/ledger.py` 540 → 73 行门面：持仓增删改/合并/追加进 `ledger_positions.py`，流水
  增删改查/按月合并/一句话记账进 `ledger_transactions.py`，通用 CSV 导入与预算体检进
  `ledger_imports.py`，撤回三件套与快照描述进 `ledger_undo.py`；门面按原文件顺序 include
  子路由，通配路径 `/api/{entity:path}/batch-undo` 匹配顺序不变。
- `db/backup_restore.py` 520 → 20 行门面：复式总账还原进 `backup_restore_gl.py`，报销与
  付款进 `backup_restore_settle.py`，采购应付进 `backup_restore_procure.py`，银行流水与
  对账进 `backup_restore_bank.py`，租户注入写回原语独立为 `backup_restore_table.py`；
  四域组件互不调用，仅共享原语，无环。
- `broker_live.py` 512 → 21 行门面：基类（凭据注入/连接状态/本地预检）进
  `broker_live_base.py`，四个真实通道 futu / longport / tiger / ibkr 各自独立成模块；
  门面保留同名类导出，`broker_adapter` 的注册表按名取类的口径不变。
- `calculations/debt_payoff.py` 511 → 181 行门面：数据契约与分位舍入口径（Method/阈值/
  `_cents`/DebtItem/MonthRow/PayoffPlan）进 `debt_payoff_types.py`，入参归一进
  `debt_payoff_input.py`，逐月摊还模拟与排序引擎进 `debt_payoff_engine.py`；门面只留
  `plan_payoff`/`compare_methods` 并 re-export 类型与小工具。
- `calculations/tax.py` 500 → 45 行门面：增值税及附加进 `tax_vat.py`，企业所得税进
  `tax_cit.py`，个税累计预扣进 `tax_iit.py`，工资核算进 `tax_payroll.py`，月末清单与
  税负汇总进 `tax_reports.py`，数值舍入口径进 `tax_common.py`；税率表与 `@dataclass`
  装饰器随它们各自的函数一并迁移。
- `tools.py` 511 → 96 行门面：工具目录（三类技能包的 name+描述文案）进 `tool_catalog.py`，
  统一注册表（`TOOLS`/`TOOL_IMPL`/`_TOOL_REGISTRY`/`FINANCE_*`/`GENERAL_*`/`ENTERPRISE_*`）
  进 `tool_registry.py`，晨报触发（依赖 scheduler）单独进 `tools_report.py`。门面保留
  `_action_log`/`Emit`/`TOOL_RESULT_MAX_CHARS`/`truncate_tool_result`/`_fn`，并把深研实现
  继续灌进 `globals()`——MCP 包装器走 `xtools.tool_xxx` 属性访问，`TOOL_IMPL`、
  `FINANCE_TOOL_NAMES`、`TOOLS` 三处双向校验口径不变（59/59 + 通用 2 + 企业 5 = 61）。
- `mcp_server.py` 613 → 438 行：传输层挂载（`build_asgi`、`_DynamicMcp`/`_DynamicSse`
  两个转发器、`_ExactPathRoute` 精确路径路由、`mount_to_app` 与 `/mcp-sse` 鉴权闸、
  `startup` 探活）整体进 `mcp_mount.py`。mcp 实例、`_tool` 装饰器、`_apply_shared_schemas`
  与各域包装器的 import 注册仍留门面——九个子模块都从 `mcp_server` 取 `_tool`/`mcp`，
  搬走会让「import 即注册」断链；门面末尾 re-export 三个挂载入口，`main.py` 调用不变。
- `analysis.py` 497 → 38 行门面：风控规则与下一步建议进 `analysis_rules.py`（阈值常量
  `DTI_WARN_PCT`/`SAVINGS_RATE_WARN_PCT` 仍从 `analysis_views` 取真源，避免两份口径），
  空库引导与模板叙述进 `analysis_template.py`，仪表盘快照（行情+账本取数、`_build_actions`、
  `invalidate_dashboard_cache`）与 10 秒 TTL 缓存实例一并进 `analysis_dashboard.py`——
  缓存对象必须跟着失效函数走，拆成两处就会出现"清了缓存仍命中旧值"。
- `calculations/strategies_backtest.py` 494 → 20 行门面：执行引擎（`run_position_backtest`
  与 `_r2`/`_metrics`/`_benchmark`/`_benchmark_curve` 四个口径助手）进 `strategies_bt_core.py`，
  网格策略进 `strategies_bt_grid.py`，动量/趋势/波动目标三个信号策略进
  `strategies_bt_signals.py`（三个策略共用引擎与指标，统一从 core 取，不再互调）。
- `eval_bank.py` 489 → 22 行门面：题目结构（`Expect`/`Question`/`ExpectKind`）进
  `eval_bank_types.py`，50 道题正文进 `eval_bank_questions.py`（纯数据，改题只动这里）。
  拆分后题库与拆分前逐字比对（去空白 5804 字符全等，id 序列 50 条一致），
  `get_questions`/`question_count` 与 `QUESTIONS` 口径不变。
- `connect/catalog.py` 488 → 30 行门面：枚举（KINDS/AUTOMATION/CATEGORIES）与 `_c` 条目
  构造器进 `catalog_base.py`，31 条内置连接器清单进 `catalog_connectors.py`（只保留官方
  入口，拒绝第三方聚合站）。清单与拆分前逐字比对（去空白 6919 字符全等），
  统计口径 total=31 / auto=7 / semi=23 / manual=1 / trade=9 不变。
- `tool_impl_deep.py` 484 → 96 行门面：财税与现金流域（税负/现金流预测/订阅识别/债务清偿/
  异常扣款）进 `tool_impl_deep_fiscal.py`，交易与单据域（下单前风控/券商持仓导入/发票解析/
  条件单）进 `tool_impl_deep_trade.py`，执行层与票据能力（账单归类/券商状态与预检报单/
  发票视觉探测）进 `tool_impl_deep_broker.py`；门面只留 `DEEP_TOOL_NAMES` 文案与
  `DEEP_TOOL_IMPL` 组装（16 条，name 与 impl 键集双向核对一致）。
- `calculations/backtest.py` 467 → 23 行门面：常量与序列准备（`series_from_points`/
  `prepare_series`/`_position_size`）进 `backtest_series.py`，双均线进 `backtest_ma.py`，
  定投进 `backtest_dca.py`，策略分发与结果叙述（`run_backtest`/`backtest_text`）进
  `backtest_report.py`；`calculations/__init__` 的六个导出名不变。
- `agent.py` 484 → 374 行：说明书常量与 supervisor 指令文件加载进 `agent_prompts.py`，
  `AgentUnavailable` 进 `agent_errors.py`（原先散落各调用方 `except agent.AgentUnavailable`，
  统一到一个源头避免双份异常类），时钟与流式收尾进 `agent_stream.py`，Studio 两个 Hook
  入口进 `agent_studio.py`。`run_agent` 主体仍留门面；`Emit` 类型随流式模块走并由门面
  re-export，调用方 `from .agent import Emit` 不变。
- `connect/store.py` 475 → 44 行门面：状态枚举/配额常量/JSON 助手进 `store_common.py`，
  账户 CRUD 与同步时间戳进 `store_connections.py`，配对码进 `store_pairing.py`，
  同步任务三段式进 `store_jobs.py`，交易意图状态机进 `store_intents.py`。
  时间戳策略守卫要求门面仍暴露 `_now`（AWARE=now_iso），故门面显式重导出时钟；
  其余同名函数一律 re-export，调用方零改动。
- `llm.py` 465 → 227 行：供应商推断与 LiteLLM 模型串拼装进 `llm_routing.py`（纯函数），
  `stream_narrate`/`stream_text_short`/`json_complete`/`litellm_chat` 进 `llm_stream.py`。
  流式层一律通过门面动态取配置（`_facade._config()`），测试 patch `llm._config` /
  `agent.llm._config` 仍生效——若在 import 时把函数对象绑死，补丁会静默落空。
  配置缓存（`_cfg`/`_cfg_by_tenant`）、`_config`、`invalidate` 与 `aclose` 留门面。
- `scheduler.py` 452 → 320 行：月底自动结账、连接中心自动同步、账单收件箱扫描进
  `scheduler_background.py`（三个任务都「全程不抛异常」，否则 APScheduler 会记失败并丢重排），
  技能定时动作执行进 `scheduler_skills.py`。`_sched`/`_state` 两个全局、`_reschedule`、
  `generate_report`（测试 `monkeypatch.setattr(scheduler, "has_data", …)` 直接打门面）与
  技能同步/启停仍留门面——全局状态搬家会让测试夹具与时序断言全部失效。
- `mcp_client.py` 439 → 276 行：会话打开（StreamableHTTP/stdio 两路）、工具发现与缓存、
  `probe`/`refresh`/`failure_status`/`call_mcp_tool`/`resolve_mcp_tool` 进
  `mcp_client_transport.py`。配置与状态（`MCP_CFG`、`_discover_cache`、`_discovery_failures`、
  `_servers`、`_readonly_tools`）留门面，传输层通过 `_facade` 动态取——测试既会
  `monkeypatch.setattr(mcp_client, "MCP_CFG", …)` 换配置，也会直接替换 `_readonly_tools`
  和 `_discover`，import 快照会让这些补丁全部落空（本轮已实测踩到 `_discover` 一处）。
- `calculations/technical.py` 438 → 128 行：参数常量（MA 窗口 / MACD / RSI / BOLL / KDJ /
  `MAX_SIGNALS`）进 `technical_types.py`，五个指标原语与 `_num`/`_closes` 进
  `technical_indicators.py`，信号规则与截断进 `technical_signals.py`，叙述模板进
  `technical_text.py`；`technical_analysis` 留门面组装。
- `db/gl_entries.py` 426 → 22 行门面：行/凭证序列化与查询进 `gl_entries_view.py`，
  借贷与科目校验进 `gl_entries_validate.py`，加锁插入/建单/删草稿进 `gl_entries_write.py`，
  过账与反冲进 `gl_entries_post.py`，试算平衡进 `gl_entries_report.py`。依赖单向：
  view ← write ← post，validate 独立；门面 re-export 全部旧名。
- `agent_graph.py` 425 → 334 行：磁盘 checkpoint（按 event loop 的 `_savers`/`_exec_graphs`、
  `close_checkpoints`）进 `agent_checkpoint.py`，图构建 `_build_graph` 进
  `agent_graph_builder.py`。两者都经门面动态取 `_CHECKPOINT_DB` 与节点函数——conftest 会把
  checkpoint 库指到临时目录，测试也会 `monkeypatch.setattr(agent_graph, "run_graph", …)`；
  同时门面保留 `asyncio` 属性，测试用 `agent_graph.asyncio.to_thread` 建库。
- `routes/calculations.py` 413 → 20 行门面：净值与历史净值序列进 `calculations_networth.py`，
  收益率（XIRR/TWR/简单收益率）进 `calculations_returns.py`，健康评分与目标进度进
  `calculations_health.py`，净值快照/拆分/归因与 `_parse_date` 进
  `calculations_networth_past.py`。子路由按原顺序 include，契约守卫 191 条路径全对上。
- `routes/org.py` 414 → 21 行门面：租户作用域（读域放行 / 写域 owner-admin 校验、`_ints`）进
  `org_scope.py`，租户列表/权限点/活动租户切换/组织总览进 `org_tenants.py`，部门、岗位、成员
  三组写路由各自成模块。四个子 router 按原顺序 include，契约守卫 191 条路径全对上。
- `db/org.py` 667 → 150 行：租户解析与概览进 `org_tenant.py`、部门与岗位校验/增删改进
  `org_dept.py`、成员增删改进 `org_member.py`；常量与 `_text/_status/_role` 校验留在门面。
  时间戳策略测试要求门面仍暴露 `_now`，故门面显式重导出统一时钟。
- `quotes.py` 659 → 547 行：东财/新浪两路取数与字段解析进 `quotes_sources.py`（纯函数、
  无模块级状态），`_num` 随之下移——价格解析要正数、涨跌幅要负数，两者不能混用。
  缓存、降级链与对外入口（`live_quotes`/`quote_now`/`kline`）仍留在原文件：它们的
  TTLCache 与 `invalidate_quotes_cache` 必须是同一批对象，拆开就会出现"清了缓存却
  仍命中旧值"。
- `db/gl.py` 657 → 50 行门面：科目与会计期间（建账、建期、结账、期间归属）进
  `gl_accounts.py`，凭证（校验、记账、过账、反冲、试算表）进 `gl_entries.py`。
  凭证侧依赖期间侧的 `_open_period_for_date` / `gl_get_period`，单向依赖不开环。
- `db/banking.py` 648 → 41 行门面：付款进 `banking_payments.py`、流水导入与匹配进
  `banking_bank.py`、对账进 `banking_recon.py`；`_money/_payment/_bank` 三个行转元的
  助手随各自域走，门面仍导出全部旧名。
- `routes/connect_deep.py` 648 → 35 行：行情/风控、持仓导入、发票、条件单、账单五组各成
  一模块（`connect_quotes/holdings/invoices/conditionals/statements.py`），按原顺序
  `include_router`，路径匹配关系与拆分前一致。
- `llm.py` 625 → 470 行：LiteLLM 兼容客户端（`_CompatClient` 与单例、`_get_client`）进
  `llm_client.py`，模型目录与 provider 前缀映射进 `llm_catalog.py`。配置读取与 `_cfg`
  真源留在原文件——测试直接用 `llm._cfg = {...}` 注入模型，搬走即失效。
- `agent.py` 624 → 484 行：`run_agent` 里两段纯装配逻辑搬走——角色温度、知识库检索、
  自定义提示词、历史与长期记忆拼装进 `agent_context.build_turn_context()`（返回
  messages/温度/settings，压缩仍在原函数内），内置科研工具、技能开关过滤、MCP 动态
  工具与主角色白名单进 `agent_toolset.build_toolset()`（白名单必须最后一步）。装配与
  循环分离后，`run_agent` 只剩「调模型 → 执行工具 → 收敛」主线。
- `db/schema_tables.py` 811 → 16 行门面：个人账本、投资与连接、企业与总账三段 DDL
  分别进 `schema_personal.py`（262 行）、`schema_invest.py`（237 行）、
  `schema_enterprise.py`（301 行），门面只做按原序拼接。拼接后的 `SCHEMA` 用脚本与
  拆分前逐字比对（32901 字符全等），建表顺序与外键关系不变。
- `db/_core.py` 530 → 418 行：读连接池（`_READ_POOL_SIZE`/轮询/按事件循环持有锁）、
  `set_read_pool`、`fetch_all`/`fetch_one`/`execute` 搬进 `db/readpool.py`。连接单例、
  写锁、`DB_PATH`、`init_db`/`close_db` 仍留 `_core.py`；`readpool` 每次调用动态取
  `_core._conn()`，测试 patch `_core._conn`/`_core._db` 照旧生效。`close_db` 改为委托
  `readpool.reset_pool_state()` 清池与循环标记；`_read_conns` 以同一列表对象在门面转出，
  现有「关库后池为空」断言不变。
- `frontend/src/lib/api.ts` 1462 → 12 行门面：按域拆到 `api/` 下——`client.ts`（341，
  口令/超时/401 重试/下载/SSE 断线重连）、`personal.ts`（217，目标/记忆/技能/体检/日志/
  审计/溯源/附件/撤销）、`family.ts`（267，家庭/借贷/组织/租户切换，含 `orgQuery`）、
  `gl.ts`（243，总账+报销）、`banking.ts`（198，付款与流水）、`procurement.ts`（167，
  采购应付）、`longtask.ts`（85，长任务）。门面只 `export *`，组件侧 `from "../lib/api"`
  的 134 个导出名与类型全部不变；`tsc --noEmit` 0 错、前端 214 测试与构建均通过。

拆分后的坑都记在测试里：测试用 `monkeypatch.setattr(tools, "fetch_kline")` 注入行情，
函数搬走后这个补丁打不到子模块（改为逐子模块 patch）；MCP 包装器的 AST 覆盖检查原先
只读 `mcp_server.py`，拆分后改为扫描 `mcp_*.py` 全域，避免"拆走即漏检"；Studio 锁测试
把 `_studio_lock` 打在门面上，拆到 `store_assets` 后补丁落空、直接被 `AttributeError`
抓住，同时给读写成对计数加了"读 > 0"断言，防止补丁再次落空时测试静默空转。


## [Unreleased] - 2026-11-16
- `department.py` 409 → 110 行：`dept_rules.py`（关键词派工表、全复核触发词与任务
  模板、`decompose`）、`dept_runners.py`（四部门执行器、`_DEPT_RUNNERS`、
  `_execute_order`）、`dept_secretary.py`（交叉对账口径、`reconcile`、`_verdict`、
  `_secretary`）。执行器仍按名字从门面解析（`getattr(_facade.department_mod(), …)`），
  测试替换 `department._run_risk` 照样生效。
- `db/connect_deep.py` 404 → 60 行：`connect_invoices.py`（发票指纹/落库/状态/汇总）、
  `connect_imports.py`（交割单导入批次）、`connect_conditionals.py`（条件单状态机与
  上限守卫）、`connect_risk.py`（风控默认值与区间校验）。门面保留 `_now`（带偏移）
  守住时间戳策略表。
- `db/migrate.py` 443 → 37 行：`migrate_columns.py`（老库补列）、`migrate_tenant.py`
  （租户表清单、主键形状判定与迁移主流程）、`migrate_rebuild.py`（复合主键/唯一键重建）、
  `migrate_safety.py`（一致性快照与残留临时表恢复）。子模块互调统一走 `_core.`，
  保持"连接与补丁都从 _core 取"的既有约束。
- `routes/strategy.py` 397 → 22 行：`strategy_risk.py`（风险/再平衡/估值）、
  `strategy_dca.py`、`strategy_fire.py`、`strategy_sandbox.py`（反事实沙盒）；
  `strategy_common.py` 只放跨子域复用的 `_months_ago`。四个子 router 按原顺序
  include，`scripts/check-api-contract.py` 191 条路径全部对上。
- `calculations/financial_statements.py` 396 → 16 行：`financial_statements_metrics.py`
  （三表→单期指标）、`_analysis.py`（多期入口与杜邦）、`_alerts.py`（预警规则与阈值）、
  `_report.py`（模板化中英文叙述）。预警阈值只留在 `_alerts`，门面 re-export 旧入口。
- `connect/quote_tencent.py` 395 → 31 行：`quote_tencent_core.py`（字段表/缓存/批量
  行情/单只快照）、`_profile.py`、`_minute.py`、`_kline.py`（前复权备源）、
  `_breadth.py`（market_breadth 聚合）。缓存对象仍在 core 就地增删，跨模块引用不会分裂。
- `connect/service.py` 389 → 34 行：`service_common.py`（租户收件目录）、
  `service_bookmarklet.py`（回传书签）、`service_sync.py`（公开源/收件箱/配对码三路同步）、
  `service_inbox.py`（扫描解析去重入账归档）、`service_intents.py`（paper 落单与
  live 交接单）。子模块依赖单向：common ← inbox ← sync。
- `longtask.py` 385 → 48 行：`longtask_store.py`（task.json/artifacts 读写）、
  `_templates.py`（阶段模板）、`_tasks.py`（建单/列表/产物/上下文）、`_runner.py`
  （顺序执行与硬上限）。门面保留 `_now`（now_str）与全部旧名。
- `routes/connect.py` 375 → 33 行：`connect_catalog.py`（目录与源状态）、
  `connect_connections.py`（CRUD 与同步）、`connect_pairing.py`（配对码/书签/页面回传
  与 `_extract_rows`）、`connect_inbox.py`、`connect_market.py`（基金/涨跌榜/指数）、
  `connect_intents.py`（意图 CRUD、paper 执行、实盘回填）。六个子 router 按原顺序
  include，契约 191 条不变。
- `db/_core.py` 419 → 263 行：`db_paths.py`（数据目录解析、`DB_PATH`、旧库搬移）、
  `db_write_txn.py`（`write_txn` 持锁事务通道）。连接生命周期与写锁仍留在 `_core`，
  测试 monkeypatch `_core.DB_PATH` / `_core._conn` / `_core._write_locks` 全部照旧生效。
- `connect/marketdata.py` 372 → 25 行：`marketdata_common.py`（UA/数值解析）、
  `marketdata_fund.py`（净值与历史）、`marketdata_movers.py`（东财主源/新浪备源）、
  `marketdata_indices.py`、`marketdata_status.py`。子模块统一经 `_facade.httpx` 建客户端、
  经 `_facade._movers_*` 调备源，测试对 `marketdata.httpx` / `_movers_cache` 的替换照旧生效。
- `provenance.py` 370 → 41 行：`provenance_model.py`（记录模型与快照裁剪）、
  `provenance_ring.py`（环形缓冲/异步落库/测试辅助）、`provenance_write.py`
  （`record_provenance` 与请求归属）、`provenance_read.py`（内存优先 + SQLite 回退）。
- `nlparse.py` 369 → 31 行：`nlparse_lexicon.py`（分类/噪声词表、金额与中文数字换算）、
  `nlparse_date.py`（相对/显式日期）、`nlparse_item.py`（条目命名与咨询语气词）、
  `nlparse_entry.py`（多笔拆分、规则解析、模型兜底）。
- `calculations/pretrade.py` 366 → 30 行：`pretrade_limits.py`（板块涨跌停规则）、
  `pretrade_check.py`（九项检查与结果打包）、`pretrade_orders.py`（再平衡转委托与
  当日委托额）。检查项与阈值仍单点定义。
- `db/ledger.py` 360 → 22 行：`ledger_batch.py`（批量入账）、`ledger_write.py`
  （单笔增删改与撤销快照）、`ledger_merge.py`（同组合并）。
- `db/portfolio.py` 337 → 27 行：`portfolio_write.py`（持仓增删改/追加）、
  `portfolio_merge.py`（同名合并）、`watchlist.py`（自选股）。
- `db/family.py` 337 → 37 行：`family_members.py`（成员 CRUD）、`family_loans.py`
  （借款生命周期）、`family_summary.py`（净资产/未结借款汇总）。
- `db/procurement_payable.py` 337 → 30 行：`procurement_payable_query.py`（查询与科目
  校验）、`_create.py`（建单/提交）、`_action.py`（审批/付款，通过即生成总账分录）。
- `calculations/cashflow.py` 344 → 18 行：`cashflow_util.py`（日期/分位数/月份区间）、
  `cashflow_rules.py`（阈值与周期窗口）、`cashflow_forecast.py`（预测区间）、
  `cashflow_detect.py`（订阅与异常识别）。
- `tool_schemas.py` 373 → 108 行：基类 `_In` 与 schema 清洗移到 `schemas_base.py`，
  六个 `schemas_*.py` 改从基类模块继承，本文件只做域合并与 `input_schema` /
  `validate_tool_args` / `function_schema` 三个对外接口，循环导入消失。
- `agent_graph.py` 335 → 183 行：`agent_graph_run.py` 承接 `get_graph` / `run_graph` /
  `resume_action`，emit ContextVar、HITL 注册表、图构建器一律经门面动态取，
  门面末尾 re-export 三件套，测试对 `_CHECKPOINT_DB` / `_PENDING_DB` / `_HITL_THREADS` 的替换照旧生效。
- `auth.py` 335 → 125 行：`auth_jwt.py`（secret 解析与 encode/decode）、`auth_models.py`
  （登录/注册入参与令牌响应）、`auth_ratelimit.py`（滑动窗口限流与客户端 IP）、
  `auth_guard.py`（API_TOKEN 共享口令、当前用户、管理员与实例管理员依赖）。
- `main.py` 368 → 222 行：`main_lifespan.py` 承接前端目录解析、lifespan 与 MCP 子应用嵌套
  lifespan（`_mcp_state` 随之迁出），main 只留异常兜底、路由装配、MCP 挂载与静态托管。
- `studio/installer.py` 346 → 100 行：`installer_apply.py`（条目批量落库）、
  `installer_market.py`（安装/推荐安装/卸载）、`installer_seed.py`（出厂预装与 MCP 漂移修复）、
  `installer_templates.py`（空白模板）；远程抓取留在门面，`installer.httpx` 替换仍生效。
- `connect/catalog_connectors.py` 394 → 22 行：按业务段拆 `catalog_conn_quote.py`（行情与投研）、
  `catalog_conn_broker.py`（证券与交易）、`catalog_conn_fund_bank.py`（基金与银行）、
  `catalog_conn_pay_flow.py`（支付/发票/财税）；门面按原顺序拼接，31 条连接器与其排序不变。
- `eval_bank_questions.py` 431 → 16 行：按分组拆 `eval_bank_q_ledger/plan/market/reasoning.py`，
  门面按原顺序拼接 50 题；题目正文去空白后与拆分前逐字节一致（5772 字符）。
- `mcp_server.py` 438 → 414 行：`_apply_shared_schemas` 移到 `mcp_shared_schemas.py`
  （`mcp` 惰性导入避免循环），挂载与注册副作用仍留门面。
- `evaluate.py` 331 → 67 行：`evaluate_types.py`（`EvalItem` 与日期/金额工具）、
  `evaluate_rules.py`（预算/订阅/债务/目标/现金流五条规则），门面保留 `RULES` 与
  `evaluate_all`；`_upcoming_due` 等仍从 `evaluate` 导入（测试直接引用）。
- `db/expenses.py` 319 → 19 行：`expenses_query.py`（读取与申请人/科目校验）、
  `expenses_write.py`（创建/提交）、`expenses_review.py`（审批/驳回与凭证回滚）；
  门面保留 `_now` 时钟口径与全部 `expense_*` 导出。
- `routes/paper.py` 329 → 16 行：`paper_accounts.py`（开户/详情/下单/快照）与
  `paper_bridge.py`（桥接计划/跟踪/跨账户概览）各自持 router，门面嵌套装配，URL 不变。
- `db/banking_bank.py` 326 → 24 行：`banking_bank_query.py`、`banking_bank_import.py`、
  `banking_bank_match.py`；门面保留 `_now` 与 `bank_*`/`_parse_csv_rows` 导出。
- `studio/commands.py` 322 → 147 行：`commands_parse.py` 承接动词/类型/日程/行情解析，
  门面保留模板、`execute`、`handle_question`。
- `scheduler.py` 320 → 228 行：`scheduler_report.py` 承接晨报生成（`REPORT_QUESTION` /
  `_parse_time` / `has_data` / `generate_report`），运行态计数仍写门面 `_state`，
  `has_data` 经门面动态取（测试替换照旧生效）。
- `analysis_health.py`：`health_check` 225 行的单函数按五维拆成 `_dim_portfolio` /
  `_dim_cashflow` / `_dim_debt` / `_dim_emergency` / `_dim_goals` 五个纯函数（各 ≤ 45 行），
  `health_check` 降到 55 行只做汇总与加权；输出字段与文案逐字未变。
- `agent.py` 374 → 342 行（`run_agent` 306 → 274 行）：`agent_turn.py` 承接
  `RepeatGuard`（同工具同参数连击守卫）、`final_answer_result`（终答收口）与
  `wrap_up_answer`（轮次用尽兜底成文）；流式实现经门面动态取，测试替换照旧生效。
- `routes/studio.py` 307 → 19 行：`studio_common.py`（标签/审计/权限）、`studio_read.py`
  （总览/模板/格式规范）、`studio_import.py`（上传与 URL 导入）、`studio_generate.py`
  （AI 生成/应用）；市场→权限→设置→资产的挂载顺序原样保留。
- `db/schema_enterprise.py` 308 → 12 行：按表组拆 `schema_enterprise_org/gl/fin/proc.py`，
  门面拼回单一 `SCHEMA_ENTERPRISE`，DDL 逐字节一致（12619 字符）。
- 修复：审计哈希链在并发写入下会分叉（e2e 首页并发请求实测 393 条里 8 处断链）。
  `add_audit_log` 的 SAVEPOINT + `SELECT prev_hash` + `INSERT` 改为持 `get_write_lock()` 执行；
  新增并发回归测试（40 并发写入后链必须可验证），无锁版本实测立即 `ok=false`。

### 切片 12：AI 财务能力实测 + 企业域对话

真实模型实测暴露的缺口：应用内对话 agent 只有个人理财工具，企业域问题（部门/应付/报销/
总账/长任务）要么答「没有数据」，要么把个人账本硬当答案。

- **企业域只读工具 5 个**：`get_gl_summary` / `get_payables_summary` /
  `get_expense_queue` / `get_org_overview` / `list_longtasks`。应用内 agent 工具面
  54 → **59**；MCP 同步镜像 → **82**。
  - 关键 bug：新工具漏登记 `tool_policy.READONLY_TOOLS` 时不会进 agent 可见工具面
    （`READ_TOOLS` 由策略表派生），模型只能拿 `get_ledger_view` 硬答企业问题。
- **新增 `enterprise` 路由分支**：企业强词（部门/供应商/应付/总账/长任务）判定**先于**
  个人账本（否则「我的总账怎么样」被 `LEDGER_WORDS` 的「账」抢走），弱词（报销）
  在其后（「我这个月报销花了多少」仍走账本）。写作/流程咨询仍归 general。
- **独立工具面 + 离线兜底**：`tools.ENTERPRISE_TOOLS` 只含企业域只读工具；无模型时
  `_enterprise_deterministic` 真调这些工具并排版成文，不编数字。
- **诚实性修复（真实模型 bug）**：模型会把「上个月欧洲差旅」偷换成「本月总账汇总」
  端给用户。提示词新增 7.1（禁止跨维度替代）/ 7.2（缺维度要说明）/ 7.3（禁止
  「我先查一下」半途停住）。
- **评测脚本** `scripts/ai_finance_eval.py`：9 例、三层判据（工具命中 / 数字与库一致 /
  诚实性），`spark-x2.6-4b` 实测 **9/9 通过**。
- 测试：图条件边 7 → 8；新增 enterprise 路由与「企业词不抢账本」回归 2 项。

## [4.16.0] - 2026-11-14

### 摘要

企业化切片 8-10：采购/应付闭环、代理安全边界（程序不能自己改掉）、长任务引擎；
财务工作区导航重构为「业务 / 账务」两层；测试门禁补齐到 1717 + 195 + 33 且零跳过。

### 企业化切片 10：长任务引擎（分段执行 + 断点续跑 + 产物落盘）

- 新增 `backend/app/longtask.py` 与 `/api/longtasks/*`：把"百万字小说、完整网页、
  Word 报告、论文、程序开发"这类大任务拆成阶段逐段执行。
- 每阶段一次模型调用，输入=任务目标+已完成阶段摘要+本阶段要求；产物落
  `data/longtasks/<id>/artifacts/`，阶段状态/字数/错误实时可查。
- 单阶段失败只影响该阶段：状态记 failed 并继续后续；再次 run 只补未完成阶段。
  进程中断留下的 running 任务 10 分钟未更新自动重置（可续跑）。
- 韧性：单阶段超时后自动压缩重试一次（字数上限压到 1/3）——推理型模型写
  12000 字代码阶段实测常超 10 分钟，压短提示词比放大超时更可靠。
- 防失控：阶段数 ≤40、单阶段 ≤12000 字、任务总时长 ≤1 小时，超限跳过并标注。
- 前端新增「业务 → 长任务」页：建任务、执行、取消、按阶段展开产物。
- 写操作要求实例管理员（长任务消耗模型额度并写文件）；测试 12 项全绿。
- 真实模型实测（spark-x2.6-4b）：小说 15216 字、Word 报告 25010 字、论文 29542 字
  三个任务完整跑通；代码类任务的长阶段在压缩重试后收敛。

### 安全切片 9：程序不能被自己改掉（6 项真实漏洞修复）

- 权限自升：`PUT /api/studio/permissions` 此前无管理员校验，缺省 mode 还会隐式
  升到 open；现在必须实例管理员，且单开 `allow_chat_admin` 必须显式提交
  `mode=open`，非法模式 fail-closed 回落 standard。
- 全局配置写：`POST /api/agent-config`、`POST /api/skills/{id}/run` 要求实例管理员；
  `PUT /api/settings` 的 custom_system_prompt / ai_base_url / ai_model 三个键
  要求实例管理员（普通偏好不受影响）。
- 内置安全 Hook 不可停用：拦截命令执行/文件写入/审计写操作的 Hook 此前一句
  "停用 Hook" 就能关掉；现在停用直接 403。
- `parse_invoice` 会写 invoices 表，此前被误标只读直通；现固定为必须确认。
- 备份恢复 settings 改为白名单：studio_config / agent_config / custom_system_prompt /
  ai_base_url / ai_model 不再能被备份文件写回；恢复的 MCP 地址重新过 SSRF 校验，
  打码凭据剥离后由用户重填；恢复动作清空本机 ai_api_key（备份可能来自别机）。
- MCP stdio 收口：`save_servers`/`set_server_enabled`/`_open_session` 三层统一
  校验 MONEYHELPER_ALLOW_STDIO_MCP；stdio 的 cwd/args 指向源码目录直接拒绝；
  独立 MCP Server 默认绑 127.0.0.1（此前 0.0.0.0 无鉴权）。
- 新增 `backend/app/pathguard.py`：数据目录/数据库不允许指向源码、.git、依赖清单；
  最高权限需显式 `MONEYHELPER_ALLOW_SYSTEM_ACCESS=1`。回归测试 8 项
  （tests/test_security_boundaries.py）。

### UI：导航重构与三处真实渲染缺陷修复

- 设置页改两级折叠导航：先选分组再进分区，移动端不再 24 个 pill 一条横滚。
- 财务主区导航拆「业务 / 账务」两组，形成 报销/采购 → 总账/银行 → 报表/税 的工作流顺序。
- 采购页三个新建表单默认折叠，列表优先；表单 label 与控件显式关联（可访问性）。
- 修复：ECharts 在 0 尺寸容器上 setOption 抛错（切页瞬间可见）；
  treemap/radar 模块未注册完成就 setOption 的竞态；
  `fmtDay` 纯日期字段不再显示伪造的 08:00。
- 新增 E2E：设置 24 分区逐个点开、财务 16 页逐个点开，断言零页面异常
  ——导航重构后"某页不可达"这类只有用户才会发现的问题有了门禁。

### 安全加固（续）：远程安装重定向 SSRF

- `fetch_remote_text` 原用 `follow_redirects=True`：SSRF 校验只查首跳 URL，
  攻击者控制的公网地址可 302 到 `169.254.169.254` / 内网段绕过检查。
  改为手动跟随、每跳重新 `assert_public_http_url`（含 DNS），上限 3 跳。
- 新增 `backend/tests/test_remote_install_ssrf.py`（2 项）：重定向到内网必须在
  校验处被拒且不发出第二跳；非 http(s) scheme 直接拒绝。
- Dockerfile：运行用户不再拥有源码目录（原 `chown -R xia:xia /app`），
  仅 `backend/data` 与 `backend/logs` 可写，源码/前端产物归 root 只读。
  本机无 Docker，镜像构建未验证（已在路线图标注）。

### 企业化切片 11：企业域 MCP 工具 + CLI + 拦截开关

此前 63 个 MCP 工具全部是个人财务域（账本/持仓/行情/税负），
「企业级 AI 办公 + 财务会计」这一定位在 AI 可操作层面是空的——企业域只能点 UI。

- MCP 新增 14 个企业域工具（63 → 77）：
  - 总账：`gl_accounts` / `gl_periods` / `gl_entries` / `gl_trial_balance` / `gl_create_entry`
  - 采购应付：`vendors` / `purchase_orders` / `payables` / `create_purchase_order` / `create_payable`
  - 报销：`expense_claims`
  - 长任务：`longtask_templates` / `longtasks` / `run_longtask`
- 权限分层：10 个读工具加进 `READONLY_TOOLS`（外部客户端可直接调），
  4 个写工具保持 ASK（模型必须经人工确认）。
- 入参模型全部登记进 `tool_schemas.py`（单一真源），并有白名单测试锁住防漏登记。
- CLI 新增 `moneyhelper gl|procure|longtask` 三个子命令，与 HTTP API 同一批端点。

### Casbin 拦截开关（7d）

- 此前只有影子模式（只记录不拦截）。新增 `MONEYHELPER_AUTHZ_ENFORCE=1`：
  开启后 Casbin 判定为 deny 即 403，接入 `routes/_scope.py` 与 `routes/gl.py` 两处共用权限闸。
- **默认关闭**，行为与切片 7a 完全一致；开关是显式的，由部署者确认 mismatch 清零后自行打开。
- 两条安全约束：Casbin 允许但代码拒绝时仍以代码为准（不放宽）；
  Casbin 不可用时回落字典判定（引擎故障不能把系统锁死）。
- 12 项测试，含 2 项端到端（viewer 写 GL 403、admin 写 GL 200）。

### 测试：设置页长尾分区配置级验证

- 新增 `frontend/e2e/settings-tail.spec.ts`（7 项）：
  组织架构建部门/岗位并清理、家庭账本建成员/借贷/结清、知识库上传入库删除、
  非内置 Hook 停用再启用、内置工具逐项开关。
- E2E 55 → **62**；设置页配置级验证从 22 项增至 29 项。

### 测试：设置页从「能打开」升级为「真的配置过」

- 新增 `frontend/e2e/settings-write.spec.ts`（10 项）：偏好项逐个
  「改 → 刷新验证持久化 → 改回」。覆盖高对比度 / 语音提问 / 语音播报 /
  字号档位 / 涨跌颜色 / 默认首页 / 主题模式 / 主题色，以及账本假设四项批量保存
  与「非法值被后端拒绝而不是静默接受」。
- 新增 `frontend/e2e/settings-agent.spec.ts`（12 项）：Agent 能力与数据与安全的
  真实操作——资产 CRUD、内置安全 Hook 不可停用、权限模式切到标准后写操作 403、
  stdio MCP 写入被拒、插件市场 42 条目、导出 / 日志 / 审计链 / 溯源 / 口令模式 / 评测题库。
- E2E 总数 33 → **55**。之前只断言「分区能打开且渲染非空」，现在断言状态真的变了。

### 修复：设置页 43 个 label 与控件无关联

- 测试写 `getByLabel("名称")` 时定位不到，才发现设置页所有 `<label>` 都没有
  `htmlFor`：读屏软件读不出字段名，鼠标点 label 也无法聚焦对应控件。
- 补齐 37 处 label ↔ 控件关联（`htmlFor` + `id`）；`AssetManager` 的
  text/number 分支还漏了 `id`（只有 textarea/select 有），一并修掉。

### 容器验证：本机不允许装容器，改在 CI 里真跑

- 本机 `docker`/`podman` 均不可用，WSL2 与 Hyper-V 均 Disabled（启用需重启，
  与「不影响其他程序」的约束冲突）。改为 CI 新增 `docker` job：
  真 `docker build` → 检查运行用户非 root、**源码目录对运行用户只读**、
  数据目录可写、测试依赖未进镜像 → 起容器查健康 / 前端 / 本轮新增 API →
  写入数据 → 重启容器 → 验证数据卷持久化 → 清理。
- 该 job 已在 GitHub Actions 实跑通过（7 步全 success），
  这是 Dockerfile 权限收窄改动的**首次真实验证**。

### 发行：Windows 安装包（本轮新增）

- 之前只有 PyInstaller 免安装单文件，用户拿到 exe 要自己建目录、没有开始菜单入口、
  没有卸载程序。新增 `installer/moneyhelper.nsi`（NSIS 3）：
  每用户安装到 `%LOCALAPPDATA%\Programs\Moneyhelper`（不弹 UAC）、
  开始菜单 + 桌面快捷方式、注册表卸载项、静默安装 `/S` 可用。
- **数据与程序分离**：数据在 `%LOCALAPPDATA%\Moneyhelper`，卸载默认保留；
  交互卸载才询问是否删除（静默卸载一律保留，避免批量部署误删账本）。
- 安装/卸载已实测：静默装 → 从安装位置启动 → 健康检查 + 采购全链路 + 长任务守卫
  → 静默卸 → 目录/快捷方式/注册表全部清理、数据保留。
- 新增 `scripts/build-installer.sh`：前端 → PyInstaller → NSIS 一条命令，
  全部使用项目内工具链（NSIS 便携版下载到 `.tools/nsis/`，不改系统）。
- CI `desktop.yml` 接入：tag 推送时 Windows job 额外产出安装包，
  并在 CI 内跑「静默装 → 健康检查 → 静默卸」冒烟；Release 同时附安装包与免安装单文件。

### 修复：发行产物白背 100+ MB 测试依赖

- `requirements.txt` 里混着 `opencv-python-headless`（cv2 单目录 **111 MB**）、
  `reportlab`、`qrcode` 三个**测试专用**依赖，而 desktop workflow 直接
  `pip install -r requirements.txt` → 每个 EXE/Docker 镜像都白背这些体积。
- 拆出 `backend/requirements-dev.txt`（含 `-r requirements.txt` + 测试与 PyInstaller）；
  CI/dev.sh/start.bat/one-click.sh 改为装两个文件；Docker 与 desktop 只装运行时。
- `moneyhelper.spec` 显式 `excludes` 掉 cv2/reportlab/qrcode/pyzbar——运行时只有
  发票识别会 try-import，缺失时按「能力不可用」降级（已实现的路径）。

### 同步：PWA 与 Tauri 配置口径

- `manifest.webmanifest` 名称/描述仍是「个人理财智能体」，改为「AI 财务部门」
  并覆盖企业域能力；`sw.js` 缓存版本号更新（否则老用户升级后仍加载旧前端）。
- `desktop/src-tauri/tauri.conf.json` 与 `desktop/package.json` 版本从 **4.8.0**
  对齐到 4.16.0（配置漂移，与代码差 8 个 minor）。

### 工具链：发版与推送

- `scripts/release.sh` 不再硬编码 `python3`：Windows 没有该命令，脚本会在改完文件后
  中断在 commit 一步（实测）。现优先用项目 venv，再按 `python3 → python → py` 探测。
- `scripts/push_via_api.py` 新增 `--incremental`：对比远端 tree 只上传变化 blob
  （690 文件全量 ×3 镜像易撞 secondary rate limit；实测增量后每次 152 个），
  推送后校验远端 tree == 本地 HEAD tree，不一致立即报错。

### 测试门禁：跳过清零 + E2E/真实模型验收

- 补齐可选依赖 `qrcode[pil]`、`reportlab`、`opencv-python-headless`，后端测试从
  `1689 passed / 6 skipped` 变为 `1695 passed / 0 skipped`（二维码、PDF、发票解码用例不再跳过）。
- 修复 `scripts/e2e-backend.sh` 与 `scripts/lint.sh` 只探测 `backend/.venv` 的问题：
  本项目 venv 在仓库根，旧逻辑会静默回退到系统 Python 3.15 并报“uvicorn 未安装”。
- `playwright.config.ts` 支持 `PLAYWRIGHT_CHANNEL=msedge|chrome`，在 Chromium
  二进制下载受限的机器上复用本机浏览器；默认行为不变。E2E `30/30 passed`。
- 真实模型验收（spark-x2.6-4b）：50 题评测 `46/50`、`91.5%`，0 次调用失败；
  `verify_live.py` 的记账、function calling、多轮追问全部通过。

### 修复：评测部分运行与模型名

- `max_questions=N` 调试模式此前只跑 N 题，但判分分母仍是全部 50 题，
  3 题全对会被显示成 `3/50 = 6.1%`。`score_answers` 新增 `only_ids`，
  分母只统计实际跑过的题。
- 评测结果里的 `model` 此前恒为 `"default"`，排行榜无法区分模型；现回填配置中的真实模型名。

### 企业化切片 8：采购/应付最小闭环

从"报销付款"扩到"供应商付款"，补上企业采购到付款的最小链路：
供应商档案 → 采购单 → 应付单 → 付款 → 银行流水匹配。

### 新增：采购/应付域

- 新表 `vendors` / `purchase_orders` / `payables`；金额仍存整数分。
- 采购单状态机 `draft → submitted → approved`，审核只代表采购获批，**不生成总账凭证**。
- 应付单状态机 `draft → submitted → approving → approved → paid`：
  审核生成「借费用/资产、贷应付」凭证草稿；付款生成「借应付、贷银行」凭证草稿。
  过账仍由会计在总账页确认，审批与付款都不直接改已过账账务。
- 付款复用 `payments` 表：`claim_id=0` + `payable_id` 标识应付付款，
  `gl_entry_id` 记录付款凭证；银行流水匹配逻辑不需要区分两类付款。
- 权限点新增 7 个：`procurement:read/write/approve`、`payable:read/write/approve/pay`；
  会计可建单/付款但不能审核，审批人可审核但不能建单（职责分离）。
- 前端新增「财务 → 算账 → 采购应付」页（供应商/采购单/应付单三个标签），
  按钮按 `/api/org/capabilities` 禁用；付款记录与银行页显示应付单号。
- 备份恢复纳入 3 张新表，并处理 `payables.payment_id ↔ payments.payable_id`
  的循环引用：先恢复应付与付款，再回填 `payment_id`。

### 修复：旧库升级与日期显示

- **旧库启动会失败**：`SCHEMA` 里给 `payments` 建的部分索引引用了新列 `payable_id`，
  老库还没补列时 `executescript` 直接报 "no such column"。
  两个部分索引统一移到 `_migrate_add_columns()` 在补列之后创建。
- 旧库原 `UNIQUE(tenant_id,claim_id)` 必须替换为 `WHERE claim_id > 0` 的部分索引，
  否则所有应付付款都以 `claim_id=0` 互相冲突；新增迁移回归测试锁住。
- 纯日期字段（采购日/发票日/到期日）此前用 `fmtDate` 显示成 `08:00`，
  新增 `fmtDay` 只显示日期；供应商下拉不再复用"选择科目"占位符。

### 企业化切片 7：权限点字典、Casbin 影子模式、全局租户切换

延续切片 1-6b 的企业底座与财务闭环。本轮把"权限"和"租户"两件事从
"散落在各模块的条件判断"变成"有唯一定义、可验证、可审计的东西"。

### 新增：权限点字典（`backend/app/authz.py`）

- **权限点之前只存在于 5 个路由模块的角色白名单里。** 同一个"谁能过账"的问题，
  要翻遍 `org.py` / `gl.py` / `expenses.py` / `banking.py` 才能答；
  新增一个域或调整一个角色时，没有一处能说清全貌。
- 新增 17 个权限点（`<域>:<动作>` 形式，覆盖组织/总账/报销/付款/银行流水/对账 6 个域）
  与角色 → 权限点映射。未知角色、未知权限点一律 fail-closed。
- **角色 → 权限点改为从字典派生**（`authz.roles_with`），各业务域不再手写角色白名单。
  回归测试 `test_derived_role_sets_match_previous_hardcoded_lists` 锁死
  "派生结果 == 原白名单"，防止以后调字典时无声地改变某个域的准入角色。

### 新增：Casbin 影子模式（`backend/app/authz_engine.py`）

- 按路线图选型接入 PyCasbin（RBAC with domains，domain = tenant_id），
  在真实请求上跑同一套策略，**只记录不拦截**：
  `authz_shadow_log` 并排记录"字典判定"与"代码实际是否放行"，
  `mismatch=1` 即两者不一致——这是切到拦截之前必须先修掉的清单。
- casbin 缺失 / 模型解析失败 / 写库失败一律降级，**业务路径完全不受影响**。
  回归里把 Casbin 判定改成永远 deny，`POST /api/org/departments` 仍返回 200。
- 5 个业务域的权限闸统一经 `backend/app/authz_guard.py` 汇报判定，
  漏记一处就等于该权限点没覆盖。
- 新增 API：`GET /api/authz/permissions`（字典）、`GET /api/authz/shadow`（判定流水）、
  `GET /api/authz/shadow/summary`（不一致汇总）、`DELETE /api/authz/shadow`、`GET /api/authz/status`。
  读接口走 `require_instance_admin`。
- 开关：`MONEYHELPER_AUTHZ_SHADOW=0` 整体停用影子（业务照常）。

### 修复：只读角色能新建报销单

- 影子模式发现的**第一条真实差异**：`viewer`（只读角色）也能新建报销单——
  实现按"任意成员"放行，字典按只读拒绝。
  修法是让实现改用字典派生的角色集合（不是让影子去拦截）：
  现在 viewer 建单返回 403，并给出"需要该租户的审核权限"以外的正确提示。
- 前端同步：`GET /api/org/capabilities` 返回当前用户在当前工作租户的权限点，
  报销页据此禁用"保存草稿"并显示"当前角色只读"提示，
  不再出现"按钮能点、点了 403"。

### 新增：全局租户切换（切片 7b）

- **企业租户以前进不去。** `resolve_tenant_id()` 优先个人租户（id == user_id），
  既是员工又是企业成员的人永远落在个人租户上，组织/总账/报销/付款/对账
  全部只能看到自己那一份。组织设置页虽然有租户下拉，但只作用于组织域。
- 新增 `users.active_tenant_id` 记录用户显式选择的工作租户，
  映射优先级改为「显式选择 → 个人租户 → 有效成员资格」。
  成员资格失效后显式选择自动回落，不会把人留在看不见的租户。
- 顶栏新增「工作租户」选择器（`frontend/src/components/TenantSwitcher.tsx`），
  切换后财务工作区整体重建以重新取数。
- **边界（已在 UI 上明示）**：切换只作用于企业域（组织/总账/报销/付款/对账）；
  个人流水（记账/总览/持仓）仍按登录用户归属，不随切换改变。
- 真实浏览器实测（`frontend/e2e/tenant-switch.mjs`）：切到个人租户后总账科目为空，
  切回企业租户后出现该企业的科目，两种租户下个人流水都在。

### 文档

- 新增 `docs/LEDGER-TENANT-STRATEGY.md`：现有账本的 tenant_id 映射与双写评估。
  **结论：暂不做双写、暂不做账本迁移**，而是显式划界——
  个人理财域永远属于登录用户，企业财务域永远属于当前工作租户。
  迁移的前置条件（法人/账套模型、复合主键去键、家庭共享语义）尚未满足，
  强行双写会造出"两个真相"。

## [4.15.1] - 2026-11-09（审计第二轮：税负引擎与账单解析）

延续 4.15.0 的筛选标准——**结果错但接口不报错**。这一轮查的是钱进出的两端：
税怎么算、账单怎么读。共修 9 处，新增 40 项回归测试；后端 1615 passed / 0 failed，
前端 189 passed、tsc 零错、build 成功。

### 修复：工资核算与税负（`calculations/tax.py`）

- **实发工资少扣了一个月的税。** `payroll(months=N)` 的 `income_tax` 是累计预扣口径
  （累计应预扣 − 已预扣），`net_pay` 却把它整个减在**一个月**的应发上。实测月薪 3 万、
  `months=3`、`already_withheld=0`：`income_tax=2955`（三个月累计），`net_pay` 报
  **20295**，而该月正确实发是 **21425**。前端「实发工资」卡片就这么错了，
  且没有任何字段说明这是累计口径。现拆成四个字段各归其位：`income_tax`（累计申报）、
  `current_month_tax`（当月应预扣）、`net_pay`（单月实发）、`period_net_pay`（N 个月合计实发），
  `months>1` 时补一条 note 说明关系；已传 `already_withheld` 时当月税就等于 `income_tax`
  （那本来就是当月数）。前端工资核算面板同步补 `months` 输入——此前写死 1，
  累计口径根本用不到。
- **公积金基数被社保上限压住。** 函数自己的 docstring 写着「公积金基数可单独指定
  （常见上限高于社保）」，实现却和社保共用一个 `base_max`：传 `housing_base=50000`、
  `base_max=35000`，实际按 35000 计，只在 notes 里留一句钳制提示。新增
  `housing_base_min` / `housing_base_max`（默认沿用社保口径，不传行为不变），
  路由与 MCP 工具同步暴露。
- **基数区间倒置被静默接受。** `base_min > base_max` 时 `min(max(...))` 退化成 `base_max`，
  于是提示文案写「按 [35000, 3500] 钳制为 3500」——基数与解释互相矛盾。改为直接 ValueError。
- **免征分支返回结构不一致。** `vat()` 走免征时不返回 `surcharge_detail`，
  消费方（MCP / 报表导出 / 前端明细行）必须为"免征"单开一条分支。补齐为三项 0.0。
- **不存在的月份能建清单。** `month_end_checklist` 只校验长度与分隔符，`"2026-13"`、
  `"2026-00"` 照样生成 12 项清单，记录挂在不存在的月份上、之后按月查询永远查不到。
  补月份范围校验。

### 修复：账单解析（`import_parsers/`）

- **金额的符号会丢。** `_parse_amount` 只认前导负号：会计负数 `(1,234.56)` 解析成
  **+1234.56**、尾随减号 `100.00-` 解析成 **+100.00**。银行对账单里一笔支出导入后
  变成收入，账目直接反了且不报错——这是导入链路里最贵的一类错。现支持半角/全角括号负数、
  尾随减号；并按「`.` 与 `,` 同时出现时靠后者为小数点」解析欧式小数逗号
  （`1.234,56` → 1234.56，旧实现给出 **1.234**，差三个数量级）。
- **缺「收/支」列时静默导入 0 笔。** 微信/支付宝解析器把空方向值当"不计收支"跳过，
  于是缺列（或表头被改过）时每一行都命中跳过分支：导入"成功"、0 笔、0 条错误，
  用户以为账单是空的。现缺列直接报错回话；方向值非空但无法识别的行单独计数并进 errors
  （整批都命中通常意味着传进来的不是账单明细）。
- **报错行号指向错误的行。** 解析前 `[r for r in reader if r]` 过滤了空行，行号整体前移；
  微信/支付宝还手工 `row_num += 1` 多加一次（首条数据行报成表头 +3）。
  用户按「第 N 行」去核对，查到的是另一笔交易。现保留原始行、
  用 `enumerate(data_rows, start=header_idx + 2)` 得到真实行号，三个解析器口径一致。
- **0 元流水被塞进账本。** `generic_csv` 在单一金额列取到 0 时就认定 `has_amount`，
  而银行常见排版是「金额列恒为 0 + 借方/贷方分列」，结果每行都以 0 元入库。
  现金额为 0 视为该列本行无值，继续走借贷分列，仍拿不到才报错。

### 测试

新增 `backend/tests/test_audit_regressions_v416.py`（40 项）：金额符号 12 个参数化用例、
括号负数端到端落到支出、方向列缺失时微信与支付宝都必须报错而非静默 0 笔、
无法识别方向要计数、含空行文件的报错行号、金额列恒为 0 时走借贷分列、全 0 行不入库、
`months=1/2/3/6/12` 下 `net_pay` 恒为单月实发且 `period_net_pay` 覆盖整个期间、
传 `already_withheld` 时当月税等于 `income_tax`、公积金基数可高于社保上限、
区间倒置被拒、免征分支结构一致、非法月份被拒。

## [4.15.0] - 2026-11-09（全量审计：修掉 9 个"算错但不报错"的缺陷）

这一版没有新功能。做了一轮定向审计，专挑**结果错但接口不报错**的缺陷——
它们比崩溃更危险：崩溃会被测试和用户发现，算错只会安静地给出一个
看起来很专业的错误数字。修掉的 9 处全部补了回归测试（新增 37 项：
后端 32 + 前端 5），后端 1571 passed / 0 failed，前端 189 passed。

### 修复：技术指标（`calculations/technical.py`）

- **RSI 方向反了。** `avg_loss == 0`（区间内没有一根下跌）时旧实现按 RS=0
  计算，单边上涨 60 根得出 **RSI 0.00**，并触发「深度超卖」买入信号。
  RSI 的正确边界是 100（无下跌）/ 0（无上涨）/ 50（价格纹丝不动）。
  这是本轮最严重的一处：它不是精度问题，是把最强的一段行情判成最该抄底。
- **信号截断留下的是最不重要的 12 条。** 旧写法
  `signals.sort(重要度升序)[-12:]`，实测 300 根日线里 MA_CROSS /
  MACD_CROSS / KDJ_CROSS / BOLL_BREAK 全部被丢弃，只剩 RSI_OVER 与
  VOL_SURGE，多空倾向 `bias` 于是由噪声决定（同一份行情判成 bear，
  实际应为 bull）。改为按「重要度 + 新近度」选取，输出仍按时间升序。
- **残缺 K 线让投研接口 500。** `kdj()` 直接 `float(p["high"])`，
  而行情层只保证 `close` 非空——停牌/新股的 high/low 是 `"-"` 占位。
  现跳过残缺行并保留上一根 K/D，一条脏数据不再拖垮整条指标。
- **并行序列错位。** `closes` 过滤了 None，`dates`/`volumes` 没有，
  一旦有残缺行，所有 `ma[i]`/`dates[i]` 整体错开一格且无任何提示：
  信号挂到错误的日期上，图表日期轴与净值轴对不上。新增 `clean_points()`
  在进指标层前统一清洗一次，各序列长度天然对齐。
- **放量判据自相矛盾。** 5 日均量把当天成交量算了进去，实际阈值被抬到
  「前四日均量 × 2.67」，与文案「5日均量×2」不符。改为只用当日之前的 5 根。

### 修复：回测（`calculations/backtest.py`、`strategies.py`）

- **盈亏比恒为负。** 分母用的是负收益率之和，实测胜率 80%、平均盈利 5.74% /
  平均亏损 12.62% 的组合报出 `profit_factor = -1.82`，前端原样显示成
  「盈亏比 -1.82」，读起来像策略在稳定亏钱。改为 Σ盈利 ÷ |Σ亏损|。
- **首价为 0 直接 500。** 买入持有基准以 `closes[0]` 作分母，停牌/退市/
  脏数据留下的 0 会让 ma_cross 与 dca 抛 ZeroDivisionError。新增
  `prepare_series()` 统一剔除非正价格；`strategies.py` 三处基准曲线也收口到
  `_benchmark_curve()`——此前 `_benchmark()` 已挡 0、曲线部分却裸除，
  同一份数据一半返回 None 一半 500。
- **`fast >= slow` 给出一份语义相反的报告。** 快线周期不小于慢线时
  「多头排列」判据反向，跑的是均值回归，但输出格式与正常回测完全一样。
  现在引擎抛 ValueError、路由返回 400、MCP 工具返回可读错误；
  前端输入框联动，用户调不进这个区间，参数非法时也不发必然失败的请求。
- **closes 与 dates 不同步过滤。** 各调用点都是「过滤 closes、不过滤 dates」，
  曲线日期轴与净值轴错开一格、`trade.date` 指向错误的交易日。
  统一改用 `series_from_points()`（research / paper / MCP 工具共 6 处）。
- **定投笔数虚报。** `trade_count` 数的是「计划投入次数」，跳过非正价格日时
  与 `total_invested ÷ invest_amount` 对不上。改为实际成交笔数。

### 修复：债务清偿（`calculations/debt_payoff.py`）

- **余额为 0 的负债凭空造钱。** 计算「已结清负债释放出的月供」时遍历了
  全部负债，于是用户填进来的 `balance=0` 条目（已结清车贷、已销卡）
  从第 1 个月起就把它的月供当成可支配现金灌进还款池。实测：1 万元 18%
  信用卡、月供 300，多加一条 balance=0 / 月供 2000 的记录后，
  还清时间从 **47 个月变成 5 个月**、总利息从 3967 变成 423，
  而 `monthly_budget` 仍显示 300——既多出不存在的钱，又与自身声明的预算矛盾。
  现只统计「起始就欠着、后来结清」的债，雪球效应本身不受影响。
- **`warning_codes` 与文案不同源。** 只要 `warnings` 非空就一律打上
  `negative_amortization`，于是「跑满 50 年仍未还清」会被前端 i18n 翻译成
  「月供不足以覆盖利息」，界面结论与后端结论文案互相矛盾（前端只认 code）。
  改为文案与 code 在同一处成对写入，并补测试断言两者长度恒等。

### 修复：日志尾部读取（`logging_utils.py`、`studio/watchdog.py`）

`read_log_lines()` 用 `seek(size-200KB) + read()` 取尾部，两种情况会抛
OSError：文件在 seek 之后被 truncate（`clear_logs` 就会清空日志）、
底层文件系统不支持越过 EOF 的随机读（FUSE / 网络盘 / 对象存储挂载返回
EINVAL 而不是 `b""`）。异常一路冒到路由层，把 `/api/logs`、看门狗一键自检、
`/api/studio/diagnostics` 全部打成 500——而 watchdog 的 docstring 明确写着
「避免监控本身成为故障源」。日志读不出来只是看不到历史，不是故障：
现降级为空列表，`_scan_logs()` 再加一道兜底。

这也是 `test_endpoint_health` 4 个用例在部分环境下必红的根因（本地与 CI
结论不一致），修完全量套件 0 failed。

### 测试

新增 `backend/tests/test_audit_regressions.py`（32 项）与
`frontend/src/lib/use-research.test.ts`（5 项）。用例一律断言可观测结果
（数字、日期、code、序列长度）而不是实现细节，重构只要口径不变就不该红。

## [4.14.0] - 2026-11-06（债务清偿规划 / README 英文主版 / 仓库收口）

### 新增：债务清偿规划（雪崩法 / 雪球法 / 自定义顺序）

负债此前只参与两个用途——算 DTI、算月供合计。用户真正要决定的是
「多出的 800 块先还给谁、几月能清、能省多少利息」，这需要逐月摊还模拟。

`calculations/debt_payoff.py`：

- **雪崩法**（按年利率降序）：数学上总利息最低；
- **雪球法**（按余额升序）：先清小额换取正反馈，总利息通常略高；
- **自定义顺序**：自己排优先级，未列出的排到最后，不丢数据。

口径写死在实现与输出里：月复利（余额 × 年利率 ÷ 12，四舍五入到分）；
已结清负债的**月供并入额外还款池**（这正是雪球效应的真实来源，早先版本
把释放额度算成"结清即消失"，还款时间会偏长）；月供盖不住当期利息时
**立即停止模拟并返回 `debt_free_date: null`**，而不是输出一个"永远还不完
但看起来像计划"的假结果。

新增端点 `GET|POST /api/finance/debts/payoff`，`POST` 支持 `compare: true`
一次返回两种方法的月数与总利息差额。MCP 与 agent 工具同步新增
`debt_payoff_plan`（第 63 个 MCP 工具）。

前端新增「还债规划」页：结论四卡（还清日期 / 总利息 / 可省利息 / 额外投入）、
两方法对比、逐笔负债表、还清时间线。移动端结论卡改两列——
原四行纵向铺满会把最关键的「还清日期」推出首屏。

### 新增：输入防抖

`lib/use-debounced-value.ts` + 3 项测试。真实成本不是 setState，而是它触发的
请求：每敲一个字符发一次，后到的旧响应还会覆盖新结果。额外还款额输入
停 400ms 才查询；方法对比与主计划分成两个 query，参数变化时各自重取，
不会出现「对比块还显示上一次数字」。

### 变更：默认亮色

首次打开不再跟随系统深色。主场景是白天记账/看盘，跟随系统会让夜间
浅底转深底后涨跌色对比整体变暗。用户手动切换过则仍走 localStorage；
「跟随系统」保留为设置里的第三项。

### 修复：CI 连续 10 个提交全红（ruff 门禁）

`backend/requirements.txt` 把 ruff 锁在 `>=0.8,<1`：ruff 每版都扩充规则集，
上游发版后 CI 在**代码没变**的情况下开始失败——2026-11-03 起连续 10 个提交
`CI / backend` 全红，只有 ruff 这一步挂，pytest 与前端都过。

两层修复：
- 代码层面清掉 85 处（35 处 printf 格式化、18 处 import 排序、9 处多余
  `# -*- coding: utf-8 -*-`、6 处未使用导入等），其中 3 处是真缺陷：
  `db/_core.py` 在函数体内 `import weakref` 却用 `weakref.X` 写注解（F821），
  `decisions.py` / `strategies.py` 各有一个赋值后从未使用的变量，
  `routes/paper.py` 用 `raise ... ` 未带 `from` 吞掉原始异常链。
- 门禁层面 `ruff==0.17.3` 锁死版本，CI 步骤先打印版本号——
  门禁必须可复现，否则「变红」不携带任何代码质量信息。

### 修复：仓库与文档不一致

- `server.json` 版本长期停在 4.8.0（MCP Registry 清单落后 6 个 minor），已对齐；
- `docs/PROGRESS.md`（自称唯一进度真源）停在 4.8.0 / 2026-10-31，已补到 4.14.0；
- 删除误提交的空文件 `Response` 与 `.monkeycode/`（工具产物，不属于项目）；
- 删除 CHANGELOG 中重复且丢失行内代码的 4.13.2 段落；
- `build.spec` 不收集 `backend/app/**/*.json|*.md`：打包版每次启动刷
  30 行 `default_pack_broken`，Studio 内置角色/技能/约束全部缺失（服务能起、功能是空的）；
- `launcher.py` 忽略 `PORT` 环境变量（文档与 `run.py` 都支持），且非数字 PORT 直接崩栈；
- `studio/store.py` 的 `upsert_asset` 在锁外分两次读改写（清墓碑 + 写入），
  12 并发随机丢 1 条且 gather 无异常——这是挂了多轮的
  `test_concurrent_writes_do_not_lose_data` 的真正根因，已整段持锁并补反证测试。

### 变更：README 英文主版

`README.md` 改为英文主版，`README.zh.md` 为中文版，`README.en.md` 保留为重定向。
内容按「安装 → 能做什么 → 数字为什么可信 → 设计原则 → 架构 → 验证 → 边界」重排，
删掉营销段落。截图全集重拍至 `docs/screenshots-v4.14/`（22 张，新增还债页）。

### 修复：独立评审抓出的 13 个缺陷（含 5 个会显示错数字的）

首版实现自测全绿，外部只读评审逐条复现后抓出：

1. **「可省利息」被低估约一半**：对照基线也重投了释放出来的月供，且随排序方法变化
   （雪崩 8236 / 雪球 2644）——同一个客观事实给出两个数，自证口径不成立。
   改为 `reallocate_freed=False`，基线恒等于「只付最低」。
2. **可行方案被判「还不完」**：基线的负摊还告警被并进主方案 warnings，
   一份 75 个月能还清的计划显示「按当前预算无法还清」。
3. **同月结清误报负摊还**：用「当期总还款 vs 当期总利息」判定，某笔债当月还完、
   实付被余额压低（500+100=600 < 利息 750）就报错，实际月供 1100 完全够。
   改为按「当月总余额是否上升」判定。
4. **重名负债静默吞本金**：两笔都叫「信用卡」时按名字做 dict，1.5 万本金只剩 5000。
   改为显式拒绝重复名称。
5. **一方不可行时的对比结论是反话**：拿跑满上限的部分利息去减，得出
   「雪球法少付 11 万」。改为 `comparable: false` + 不给差额。
6. 月供大于余额的差额被丢弃（逐月明细实付 ≠ 月供合计，方案偏长）→ 当期退回还款池。
7. 路由只捕获 ValueError，`balance: [1]` / `10**400` 漏成 500 → 统一 400。
8. 空串/空列表被 `or 0` 静默当 0（显示「这笔债已还清」）→ 显式拒绝。
9. `debt_payoff_plan` 未登记进 `READONLY_TOOLS` → 模型永远调不到（CHANGELOG 却写着已上架）。
10. `delete_asset` / `set_enabled` 的 roles/skills 分支仍在锁外读改写（与 upsert 同类）。
11. 前端查询时整页换骨架 → 输入框被卸载失焦（实测打字中断）。
12. `compare` 返回 `available: false` 时读 `avalanche` 会崩。
13. 记账后还债页缓存不失效（staleTime 内切回看到旧数字）。

另外：不可行方案原本在对比卡显示「月数 1 / 总利息 ¥9,758」，会被读成「1 个月还清」，
改为显示「—」；`schedule_months` 在未收集明细时返回 0（会被读成零个月），改为省略该字段；
逐月明细默认不返回（50 笔 × 600 月实测 1.16MB，每次改数字重传），改 `include_schedule=true` 按需取。

### 验证

后端 **1540 tests**（新增 52 项债务引擎与端点测试：口径、输入卫生、端点契约）；
前端 **184 tests**（新增 14 项：页面行为 11 + 防抖 3）；tsc 零错误；build 成功；
22 张截图桌面/移动双端零 pageerror、零 console error、零横向溢出；
浏览器实测「改数字后输入框不失焦、可连续输入」与负摊还告警路径。

## [4.13.4] - 2026-11-06（敌意 seed e2e：渲染级容错闭环）

上轮报告的最后一项遗留清零。至此「写完了 ≠ 能用了」三条链路（HTTP / MCP / 渲染）全部有自动化门禁。

### 新增：敌意 seed + 全页截图

`backend/scripts/seed_hostile.py`：绕过应用层校验直插 41 行「现实世界会有的脏数据」——
零/负零/万亿金额、10.8k 字符名称、emoji/RTL/零宽字符、纪元与未来日期、进度超 100%、
巨率负债、0→巨数→0 的净值过山车。应用校验挡住的是今天新写入的垃圾，
挡不住历史版本写入的 / CSV 导入的 / 手改库的——渲染层必须自己扛住。

用现有 shots-full.mjs（10 页 × 桌面/移动双端）对敌意库跑截图：
**零 pageerror、零 console error、零横向溢出**。

### 修复：10k 字符持仓名称撑爆整页

敌意截图抓到的唯一真实缺陷：持仓表格的名称单元格没有截断，
10.8k 字符名称把整页撑成一条巨长的列（右侧面板有截断，表格没有）。
修：`PositionsTable` 桌面表格 + 移动卡片两处名称加 `truncate`，
标题属性保留完整名称可悬停查看。修复后同库重跑 20 张全过。

其余页面（总览负净值/万亿利率/过山车净值图、记账万亿流水、模拟盘零本金）
全部原生容错——之前的防御工作没白做。

### 用法

    python backend/scripts/seed_hostile.py .tmp/hostile/hostile.db
    cd backend && MONEYHELPER_DB_PATH=<db> uvicorn app.main:app --port 8789 &
    cd frontend && node e2e/shots-full.mjs http://localhost:8789 <outDir>

### 验证

前端 170 passed；tsc 零错误；build 成功；敌意截图 20/20 全过（修复前抓到 1 个缺陷）。
后端本轮零改动（seed 脚本不进 app 包）。

## [4.13.3] - 2026-11-06（MCP 契约闭环：14 个工具从必炸到可用）

上一轮报告列的三项遗留，本轮清掉两项半。

### 1. 14 个 MCP 工具在真实调用时必炸（本轮最大收获）

`tools.py` 只把 deep impl 的 **dict** 并进 TOOL_IMPL，没把**函数本体**
re-export 进模块命名空间。agent 侧走 dict 查找所以一直正常，
MCP 包装器却是 `xtools.tool_xxx` 属性访问——税计算、现金流预测、
订阅扫描、异常扫描、盘前检查、券商持仓导入、发票解析、市场宽度、
个股画像、条件单、账单归类、券商状态/预检/报单（14 个）
在真实 MCP 调用时全部 AttributeError。

修复：`globals().update({fn.__name__: fn for fn in DEEP_TOOL_IMPL.values()})`——
用循环而非手写 import 清单，新增 deep 工具只改 tool_impl_deep 一处，
从根上消掉「注册表加了、包装器炸了」的漂移类。

**验证方式也是新的**：通过真实 MCP 协议（fastmcp Client）调用修复前必炸的
tax_calc，确认返回税计算结果；不只是静态检查。

### 2. 新增 test_tool_contract.py（58 项）

- 真源对齐：TOOL_IMPL ↔ FINANCE_TOOL_NAMES ↔ TOOLS 双向一致
- MCP 表面：62 个包装器委托的 impl 真实存在（AST 解析）、描述非空、
  入参 schema 已登记
- 行为探测：全量工具空参数调用——缺参允许 ValueError（可读文案），
  不允许 KeyError/TypeError 等实现细节泄漏
- 能力漂移：agent 注册但 MCP 未暴露的工具会被点名

### 3. POST 探测升级 + 4xx 文案门禁

- schema 派生最小有效 body（required + 类型默认值 + 枚举首值），
  打进实现而非停在参数校验层
- 新断言：所有 4xx 的错误文案必须可读（非空、非堆栈）——
  校验拒绝是好事，但用户必须看懂为什么被拒

### 4. 前端敌意输入测试（41 项）+ 3 个真实显示缺陷

后端挡不住的垃圾值（历史脏数据、行情 API 返回异常）最终都流到格式化层。
新增 format.hostile.test.ts：NaN/Infinity/-0/巨数/非法日期/越界月份全量过一遍。

抓出并修复：
- `fmtPct(-0.004)` → "-0.00%"（与后端 -0.0% 同源的事故）
- `fmtDate(非法串)` → "Invalid Date" 直接给用户看
- `fmtMonth("2026-13")` → "undefined 2026"

### 验证

后端 **1485 passed / 6 skipped / 0 failed**（+61）；前端 **170 passed**（+41）；
tsc 零错误；真实 MCP 协议端到端调用通过。

### 仍未做（下一轮）

前端「组件在特定业务数据下崩溃」的渲染级覆盖（现有 20 张截图全是正常 seed）——
需要敌意 seed 的 e2e，成本较高，单独立项。

## [4.13.2] - 2026-11-05（接线核验 + 四个真实 bug + flake 根因）

对「所有做过的地方」做接线核验（不是重扫代码，而是查「用户能不能触达」），
又挖出四个真实缺陷 + 一个长期 flake 的根因。

### 1. 三个策略接口 500（单元测试全绿，接口必崩）

路由里漏了 `from ..calculations.strategies import backtest_grid, backtest_trend, backtest_vol_target`。
上一轮加端点时字符串替换没匹配上，import 从没被加进去——
`NameError` 只在真实调用时暴露，测试用的是函数直调所以全过。

修 import 后又暴露第二个 bug：`backtest_text` 只认 ma_cross/dca，
对 grid/trend/vol_target 走 else 分支格式化 `total_invested`（新策略没这字段）→ TypeError。
重写为「有哪些字段就说哪些话」，并把失效场景写进结论。

### 2. /openapi.json 一直 500

`export.py` 的 `-> Response` 没 import Response。
因为 `from __future__ import annotations`，运行时完全不报错，
只有 FastAPI 生成 schema 时抛 PydanticUserError。
影响：OpenAPI 文档、SDK 生成、前端类型全部拿不到（231 个端点）。

### 3. ValueError 漏成 500

db 层用 ValueError 表达「输入非法」，但只有部分路由自己 try/except。
漏掉的路径（如 `POST /api/watchlist` 传空 symbol）冒到兜底处理器变 500，
用户看到"内部错误"而实际只是少填一个字段。

新增全局 ValueError 处理器转 400，message 直接回传（db 层报错文案本就是给人看的）。

### 4. 调度器/看门狗的全局状态跨事件循环失效（flake 根因）

- `scheduler.stop()` 把 shutdown 放在 `_sched = None` 之前且无 try/finally：
  所属循环已关闭时抛 RuntimeError: Event loop is closed，导致 `_sched` 永不清空，
  下一个用例 start() 误判「已在运行」直接 return → **后续所有调度测试连锁失败**。
- `watchdog.start()` 里 `_current_interval` 只在协程内赋值，start() 检查时读到旧值，
  连续两次 start 会误判「间隔变了」重启两次。
- `_write_locks` 用 `id(loop)` 作键且从不清理：CPython 会复用 id，新循环命中
  「属于死循环」的 Lock（可能已 acquire），`async with lock` 立即返回 →
  并发保护静默失效。改为 `WeakKeyDictionary` 以循环对象为键。

这三处是「单独跑必过、全量跑偶发挂」的根因，不是偶发。

### 5. 死代码清理

删除 FeaturesView.tsx（75 行，被 FinancePage 取代后无人引用）。

### 新增测试

- test_endpoint_health.py（6 项）：OpenAPI 能生成、102 个 GET + 91 个 POST
  逐端点探测零 5xx、ValueError 必须转 400
- test_api_contract_strategies.py（16 项）：5 个策略接口全部不得 5xx、
  响应结构完整、文字结论对任意策略都不崩、无 -0.0
- test_scheduler.py +2：shutdown 抛错时状态必清空、关闭循环后能恢复
- test_write_isolation.py +1：写锁必须按循环对象隔离

### 顺带优化

- vol_target 调仓带宽 0.5% → 5%（原设置下 250 个交易日调 425 次，
  成本吃掉全部收益；改后 31 次，收益 -12.4% → +32.3%）
- 消除 -0.0% 显示

### 验证

后端 **1424 passed / 6 skipped / 0 failed**（连续两次全量全绿）；
前端 129 passed；tsc 零错误；193 个端点零 5xx。

## [4.13.1] - 2026-11-05（修「写了但没接线」的三处）

上一轮把功能写完了却忘了接进调用链——这类问题测试全绿也发现不了，
因为函数本身是对的。这轮逐个揪出来。

### 1. LLM 摘要压缩从没被调用过

`context.compact_messages` 写好了（LLM 摘要 + 确定性降级 + 可观测元信息），
但 `_build_history` 里实际调用的是同步的 `trim_messages`（只做确定性截断）。
等于「上一轮声称完成的 LLM 摘要压缩」完全没生效。

现在 `_build_history` 走 `compact_messages`：超预算时优先用模型生成结构化摘要
（目标/事实/待办/约束），模型不可用才降级。常规 4 轮对话远低于阈值，
不会额外付模型调用。

新增 `test_context_compaction.py`（10 项）：测「超预算必触发」「保留最近轮次」
「模型不可用要降级」——而不是测函数存在。

### 2. 动量策略只存在于测试里

`backtest_momentum` 实现了多标的动量轮动，但路由里没有入口——
用户在任何界面都调不到。新增 `GET /api/research/momentum`（2~6 个标的），
并发拉取行情、失败标的单列、明确标注「按长度截齐而非严格交易日对齐」。
补 4 项端点测试（参数校验 + 离线降级）。

### 3. write_txn() 定义了、测过了、没人用

上一轮新加的 `write_txn` 事务通道只有测试在用，生产代码零调用。
现在 `update_position` 接入它，顺带修掉原实现的真实缺陷：
- **先写撤销快照再校验**：传入 `shares=abc` 时 `float()` 抛错，
  快照留在未提交事务里，下一条无关写操作的 commit 会把它一起提交（幽灵快照）
- 校验只挡 NaN 不挡 ±Inf
- 失败后连接停在事务中

顺序改为「校验 → 写快照 → 更新」，整段在一个事务里。
新增测试断言「校验失败后连接不在事务中、且没写入快照」。

### 验证

后端 **1400 passed / 6 skipped**（+15）；前端 129 passed；tsc 零错误。

## [4.13.0] - 2026-11-05（回测口径重构 / 策略库 2→5 / README 精简）

### 修复：回测的假数据（比缺功能严重得多）

**定投净值曲线漏了现金**：曲线只累加已投入份额的市值，不含未投入现金，
于是「首尾之比」被当成收益率。实测单边下跌 62% 的行情报出
**年化 +44887%、夏普 243、最大回撤 −1.99%**——三个数字方向全反。

修三处：
1. 曲线 = 累计投入 − 已花费 + 持仓市值（含现金）
2. 年化改用 **XIRR**（资金加权），不用首尾之比
3. 回撤/夏普基于 **TWR 序列**（剔除新增资金），否则曲线单调上升、回撤恒为 0

**双均线只认「金叉那一刻」**：回测起点若已在多头排列（或行情平滑上涨使交叉从未发生），
策略全程空仓——实测单边上涨 60% 报 0% 收益。改为「多头排列即持仓」（状态量而非事件）。

**交易次数算错**：`len(trades)//2` 在只买未卖时得 0，用户以为策略没交易过。
改为按成交笔数计，另给 `round_count`（完整回合）与 `open_position`。

新增 `test_backtest_curve.py`（11 项）锁定这三条口径。

### 新增：策略库 2 → 5

新模块 `calculations/strategies.py`，设计上信号与执行分离（成本/次日成交/风控只写一次）：

| 策略 | 原理 | 参数依据 | 失效场景 |
|---|---|---|---|
| 网格 | 区间等分，跌买涨卖 | 3% 格距 ≈ A股ETF 两日波动 | 单边下跌买满、上涨卖光 |
| 趋势跟随 | 唐奇安突破 + ATR 止损 | 20/10 非对称，ATR×2 ≈ 2σ | 震荡市假突破 |
| 波动率目标 | 仓位 = 目标波动/已实现波动 | 15% 目标 ≈ 沪深300 常态 75% 仓 | 波动率跳升滞后 |
| 动量轮动 | 选 N 日最强标的 | 20 日回看、月度调仓 | 震荡市追高杀低 |

风控叠加层（止损/止盈/移动止损/回撤熔断）可包在任意策略外。

### 修复：行情不可用时整页被吞

投研页在 `available === false` 时只渲染空态，把策略回测一起吞掉——
但回测是独立计算，离线/内网复盘时恰恰最需要它。改为局部降级：
技术面显示空态，回测区照常可用。浏览器实测 5 个策略按钮全部可见。

### README 重写

130 行（原 188）：一句话定位 + 三种安装方式 + 4 张截图 + 能力表 + 验证命令。
删掉「本地优先」「确定性引擎」等营销式长段落。

### 验证

后端 **1385 passed / 6 skipped**；前端 129 passed；tsc 零错误；构建成功。
浏览器实测 5 个策略可选、零控制台错误。

## [4.12.0] - 2026-11-04（遗留项清零：事务原子性 / MCP 三原语 / i18n 覆盖 / 截图自动化）

上一轮列出的 6 项遗留全部完成。

### 数据层：写事务真正原子（此前是「看起来有、实际没有」）

连接改为 `isolation_level=None`（autocommit），彻底消除「A 协程 commit 把 B 协程
半截事务一起提交」的跨协程污染。多语句事务改为显式 `BEGIN IMMEDIATE`，
已在事务中时用 `SAVEPOINT`（SQLite 标准嵌套写法）。

三处关键路径补齐显式事务：
- `import_backup`：先 DELETE 全租户数据再写回。没有事务时「恢复失败回滚」是空话，
  原数据已被删掉。现在失败整批回滚。
- `add_transactions_batch`：批量入账/CSV 导入，任一条失败整批回滚。
- `write_txn()`：新增的统一事务通道，异常必回滚。

新增 `test_write_isolation.py`（5 项）断言：并发 12 笔不丢、失败批次不留半截、
两个批次不交叉污染、事务异常回滚、成功提交。**这批测试第一次跑就抓到了
write_txn 在 autocommit 下 commit/rollback 是空操作的真实缺陷。**

### MCP：三大原语齐全 + instructions

- 补 `instructions`（221 字符）：客户端会把它作为系统提示注入，告诉模型
  「这个服务器是干什么的、什么时候该用」。不设时模型只能从 62 个工具名里猜。
- 补 3 个 `prompts`：月度复盘 / 持仓体检 / 目标规划。tools 让客户端「能算」，
  prompts 让它「知道该怎么问」——没有 prompts 时每个客户端拼的提示词都不一样。
- 现状：62 tools / 3 resources / 3 prompts。

### i18n：三个主功能页完成迁移

StatementsPage / PaperTradingPage / ResearchPage 合计迁移 **135 处**中文字面量
（属性值、JSX 文本、说明段落、placeholder、aria-label），新增 108 个 key。

迁移过程中的三个真实教训（都修在代码里了）：
1. 属性值不能直接换成 `t(...)`，必须 `{t(...)}`——第一版自动替换直接产生语法错误；
2. 对象键位置不能放函数调用，必须用计算属性名 `[t(k)]`；
3. `trades.map((t) => ...)` 的 `t` 会遮蔽 i18n 的 `t`，必须重命名。

浏览器实测：财报页英文模式中文从 36 → **0**；模拟盘 133 → 41（剩余为演示数据里的
账户名「小明」，属用户数据而非界面文案，不应翻译）。

### 前端体验修复

- **错误提示不再显示裸状态码**：代理层返回非 JSON 时，界面曾只显示 500/502，
  用户无法判断是服务没启动还是接口报错。现在给可读句子 + 状态码。
- **图表按需注册**：移除完全未使用的 `graph` 图表；radar/treemap/candlestick/dataZoom
  改为页面级懒加载（`ensureChartModules`），首屏图表只付 bar/line/pie 的体积。

### 截图自动化：覆盖从 7 页扩到 10 页

`e2e/shots-full.mjs` 新增财报/模拟盘/投研三页，并修复两个自动化缺陷：
- 首启引导是 z-50 模态框会拦截所有点击（不是 bug，但自动化必须先关闭）；
- 失败时错误信息被截断成一行，无法定位原因。

实测 **20 张截图（桌面 10 + 移动 10）全部通过，零溢出、零控制台错误**。

### 验证

后端 **1353 passed / 6 skipped**；前端 **129 passed**；tsc 零错误；构建成功。

## [4.11.0] - 2026-11-04（全量审计修复 / 企业级硬化 / 三形态交付）

### 修复（P0 资金与数据正确性）

- **一句话多笔丢账**：`午餐 45 打车 28` 曾被解析成单笔「打车 −45」——金额取自午餐、
  名称取自打车，既丢一笔又把两笔错配成一条坏数据。新增 `nlparse.parse_many`，
  CLI 与 `/api/nl-add` 均已接入；单笔解析行为不变（`房租 6000 元` 仍是一笔）。
- **追加持仓一键翻倍**：前端「追加」曾把当前全部持仓股数当新增股数提交，点一次仓位
  翻倍且成本被重算。改为弹窗输入本次股数与成交价，并实时预览合并后结果。
- **卖出超量即清仓**：`sell_position` 对 `shares > 持仓` 或负数直接删仓。现在显式拒绝
  并给出可用数量；只有省略数量才代表清仓。
- **记录买入覆盖原持仓**：同代码再买入会整行覆盖。改为股数累加 + 加权成本（与 REST
  `/append` 同语义）。
- **CSV 导入半截入账**：边校验边写导致失败时前半截已落库。改为「全量校验 → 单事务写入」，
  任何一行非法即整批拒绝并返回行号。
- **inf 污染账本**：金额/股数只挡 NaN 不挡 ±Inf，写入后 JSON 序列化抛错使 dashboard
  持续 500。全部入口改用 `math.isfinite`。
- **TWR 恒等于 0**：用「当前市值 − 累计流入」反推期初估值，数学上结果恒为 0。
  改为只在有真实历史快照时计算，否则显式返回 `available=false` 并说明原因。
- **健康分空库送分**：未录入负债时 `debt_monthly=0` 被当成「结构干净」给满分。
  改为 `unknown`（不计分，只缩小分母），并说明需要补录。
- **健康分两套实现**：MCP 走 `calculate_health_score`（54/D），REST 走
  `analysis.health_check`（83/B）。统一为后者，MCP 直接复用。
- **涨跌配色只对图表生效**：`@theme inline` 把颜色内联进工具类，`data-scheme` 切换
  影响不到全站文字。改为 `var(--scheme-up/down)` 间接引用，浏览器实测 cn→us 生效。
- **英文金额少 100 倍**：compact 阈值沿用中文的 1e4/1e8、除数却是 1e6/1e9，
  `12345` 显示成 `¥0.0M`。改为 k/M/B 正确分档。
- **空态三个按钮全是死链**：`FinancePage` 未传 `onGoLedger/onGoMarket/onGoChat`，
  新用户点「去记账/添加持仓/问 AI」无反应。已接线。
- **SSE 静默成功**：一帧未收到时正常 return，界面永久「分析中」。改为抛错。
- **查询失效不全**：`bump()` 漏掉 calcs/subscriptions/evaluate，同屏出现两套数字。
  改为按前缀失效并新增 `refetchAllFinancial`。
- **模型切换未接线**：设置页承诺的下拉不存在。`ChatInput` 补实现（仅列已点亮模型）。
- **命令面板「对话」空操作**、**财报删除无确认**、**K 线不支持时永久转圈**：均已修。
- **i18n key 缺失**（`common.cancel`、`family.voter` 等）：新增静态扫描测试，
  源码里 `t("key")` 必须在两个字典都存在，缺失直接让测试失败。

### 安全（P0）

- **MCP 丢弃租户上下文**：`auth_gate` 返回的 tenant_id 未写入 ContextVar，
  多用户实例里用户 B 读写的是用户 A 的账本。已接线并 finally 还原。
- **LLM 配置进程级共享**：第一个配置 Key 的人会把凭据「借」给所有用户。改为按租户缓存。
- **券商适配器全局单例**：缓存键只有券商名，用户 B 会拿到 A 的连接。改为 (user_id, broker)。
- **日志接口无鉴权**：任意登录用户可读可清全实例日志。改为管理员限定。
- **MCP test 可 SSRF + 任意命令执行**：新增 `netguard.py`（拒绝私网/回环/云 metadata，
  含 DNS 解析校验），stdio MCP 不再开放给 API；保存服务器列表同样校验。
- **PBKDF2 阻塞事件循环**：导出加密丢到线程池。

### harness（对齐业界）

- **LLM 摘要式压缩**（`context.py` 重写）：原实现是「每条截前 100 字」的伪摘要，
  改为模型生成结构化摘要（目标/事实/待办/约束）+ 保留最近 N 条，模型不可用时
  退回确定性摘要；返回可观测的 `strategy/before/after/dropped`。
- **工具权限三档**（`tool_policy.py`）：read/ask/deny，最后匹配优先，未知工具默认 ASK
  （fail-closed），高危工具不可被配置降级；`agent.WRITE_EXCLUDED` 改为策略驱动，
  外部 `mcp__` 工具不误伤。
- **审批幂等**：确认路径用条件 UPDATE 抢占，并发/重放不会重复执行；失败后状态如实记
  `failed`（原先对已消费行是空操作）。
- **会话历史 token 闸**：单轮长报告会挤占上下文，改用 tiktoken 计量 + 折叠。

### 新增（金融能力）

- **净值序列与归因**（`networth_series.py` + 每日快照表）：把净资产变动拆成
  「净储蓄 / 投资损益 / 负债变动 / 残差」。归因公式修正过一次：原版把同一个
  `net_inflow` 既当储蓄又当投入，储蓄场景会凭空产生等额负投资损益。
  新增 `/api/calculations/net-worth/history|snapshot|attribution` 与前端趋势卡。

### 交付形态

- **单文件可执行程序**（`build.spec` + `moneyhelper/launcher.py`）：PyInstaller 打包，
  双击即用、自动选端口、数据落用户目录。已实测 `Moneyhelper.exe` 起服务 + 返回完整 SPA。
  修掉两个打包缺陷：litellm 数据文件未收集（启动即崩）、静态资源路径应为 `static/`。
- **`python -m moneyhelper.cli`** 可直接运行（补 `__main__.py`）。
- **README 重写**：335 → 188 行，以表格/mermaid/代码块为主，去掉营销式长段落。

### 验证

- 后端 **1350+ passed / 6 skipped**；前端 **130+ passed**；`tsc` 零错误；生产构建成功。
- 浏览器实测：涨跌配色切换（`rgb(220,38,38)` → `rgb(5,150,105)`）、追加弹窗、
  零横向溢出、零控制台错误。
- CLI / Web / exe 三种形态均实测可用。

## [4.10.0] - 2026-11-04（回测→模拟盘闭环 / 账户合并 / 可交互报告）

### 新增

- **回测 → 模拟盘桥接（`calculations/bridge.py`）**：把策略从「历史验证」推到「样本外验证」。
  - `POST /api/paper/bridge/plan`：回测结果转调仓计划（明确标注 `approximation`，因信号由
    净值曲线方向推断而非原始价格重算，不得冒充精确信号）。
  - `POST /api/paper/bridge/track`：对比模拟盘实际净值与同策略回测预期，输出跟踪误差、
    方向一致率、最大偏离与分档结论。16 项测试。
  - **口径修正**：分档取「均值 / 当前 / 最大偏离」三者最大值——平均值会被起点 0 稀释，
    一条曲线最后偏离 15% 但前 10 天贴合时均值仍可能落在容忍带内，会误报「策略正常」。
- **多账户合并（`calculations/accounts.py`）**：本地账本 + 模拟盘 + 实盘统一净资产口径。
  - 外币账户**不做汇率猜测**，单列并标注「未折算」；本地与实盘重叠时明确提示而非替用户决定。
  - `GET /api/paper/bridge/accounts-overview`；本地净值复用 `calculate_net_worth`，避免同一屏两个数字。
  - 前端 `AccountsMergeCard` 只在账户数 > 1 时显示（单账户与净值卡重复，不占版面）。10 项测试。
- **可交互 HTML 报告（`app/report.py` + `GET /api/export/report`）**：单文件、零外部依赖、离线可看、
  可打印为 PDF。内联 SVG 图表（盈亏正负分侧、资产占比），打印样式隐藏交互控件。12 项测试。
  - 修掉两处自制图表缺陷：盈亏图数值标签压住标的名称（改为三列固定布局）；
    「持仓分布折线」把无顺序关系的持仓连成折线属伪信息（改为真实占比条）。

### 修复

- `pyproject.toml` 版本未随 `version.py` 同步（4.8.0 vs 4.9.0）——`test_release` 抓出，
  这正是「单一真源」要防的漂移。

### 验证

- 后端 **1306 passed / 6 skipped**；前端 123 passed；`tsc --noEmit` 无错。
- 真实浏览器验证：合并账户卡与 HTML 报告（本地 file:// 打开）均正常渲染。

## [4.9.0] - 2026-11-03（harness 能力补齐 + 决策中心 + 导航重构）

### 新增

- **决策中心（`calculations/decisions.py`）**：把风险标记、目标进度、税负机会收敛成一张
  「现在该做什么」清单，按紧急度排序并给出一键跳转。此前四个模块各自正确，排序工作却推给用户。
  集中度超限即使 level 只是 warn 也按紧急处理——它是已经发生的偏离，不是潜在风险。9 项测试。
- **会话 token 计量**：`llm.stream_narrate` 回传模型真实用量，`runs` 表新增 `tokens_in/tokens_out`，
  `GET /api/sessions/by-thread/{tid}/usage` 汇总。此前用量只进日志，界面无从判断上下文开销。
- **会话分叉（`db.fork_session`）**：从任意一轮复制历史到新会话，各自独立演化；
  run_id 不属于该会话时拒绝复制。7 项测试覆盖计量口径、分叉边界与越权。
- **前端分组导航（`ui/grouped-nav.tsx`）**：11 个平级 tab 收敛为「每天看 / 判断时 / 算账 / 接入」
  四组，每屏只暴露当前组 3-4 项；当前激活项所在组自动展开。7 项测试。
- **聊天上下文仪表**：有真实计量时显示 token 总量与「已压缩」标记，模板降级轮不显示（避免 0 误导）。

### 修复

- **盈亏贡献图方向语义错误**：零轴缺失导致亏损条看起来也朝右延伸，会被读成盈利。
  改为对称取值 + 居中零轴 + 正负分侧圆角，负值标签不再压条。
- **`stream_narrate` 新参数向后兼容**：经 `service._narrate` 调用，不支持 `usage_out` 的实现
  （测试桩/第三方替换）自动降级，计量缺失不影响成文。

### 验证

- 后端 1268 测试通过、前端 123 测试通过、`tsc --noEmit` 无错、生产构建成功。
- 真实浏览器截图 14 张（桌面 7 + 移动 7），零横向溢出、零控制台错误：
  `docs/screenshots-v4.9/`，由 `frontend/e2e/shots-full.mjs` 生成（含溢出与报错门禁）。

## [4.8.0] - 2026-10-31（路线图收口：CLI/语音/沙盒/议会/生态）

### 新增

- **M4.1 CLI `dept`**：`run / list / approve / reject / inquire`，本地直连与远程 HTTP 双形态；12 项 CLI 测试。
- **M5.4 语音播报**：`lib/use-speech.ts`（SpeechSynthesis，离线可用），设置项 `voice_output`、回答气泡朗读按钮、
  自动朗读、超长截断 1200 字、代码块跳过；4 项前端测试。
- **M5.5 反事实沙盒**：`calculations/sandbox.py` 四类情景（少花/多存/改定投/一次性），
  `/api/strategy/sandbox` 与 `/base`，前端 `SandboxCard` 并排对比变更前/后/差值；9 项引擎 + 4 项 API 测试。
- **M6.2 评测错误台账**：`POST/GET /api/eval/ledger` 把判错题写入经验库（reflections），同题同模型去重；4 项测试。
- **M6.4 家庭议会**：`family_motions` / `family_votes` 表；2/3 法定人数 + 严格多数；状态机
  voting→approved/rejected/withdrawn；六个 API + 设置页 `MotionsPanel`；8 项测试。
- **M6.5 教程三连 + Registry**：`docs/mcp-guide.md` 补齐 Cline 接入；`server.json` MCP Registry manifest。
- **M6.6 可复核性标准草案**：`docs/reviewability-standard.md`（五条硬性要求、第三方复核流程、诚实清单）。
- **M4.2 Tauri 桌面脚手架**：`desktop/src-tauri`（tauri 2、sidecar 启停、updater 配置、五类 bundle 目标、图标）。

### 修复

- 反事实沙盒口径错误：`save_more` / `dca_change` 曾被当成支出增加，导致净流入反降；改为「储蓄」维度后
  净流入与 FIRE 年限方向正确（6000→8000，27.98→23.76 年），并补回归断言。

### 已知边界

- Tauri 安装包未在本机产出：需目标平台工具链（WiX/NSIS/Xcode/webkit2gtk），本机内存不足以稳定完成 Rust 构建；
  脚手架与配置已校验，`desktop/README.md` 列明阻塞与构建步骤。
- M6.2 的社区运营部分（Issue 模板、每周台账 post）是人工动作，软件侧能力已就绪。

### 测试

后端 1258 passed（新增 28，较 v4.7 的 1230）；前端 116 passed（新增 4）；tsc、build、ruff 通过。

## [4.7.0] - 2026-10-30（真实券商通道：富途/长桥/老虎/盈透/QMT/easytrader）

### 新增

- `broker_live.py` 实装 futu-api、longport、tigeropen、ib_insync 四个真实 SDK 适配器，保留 QMT/ easytrader；
  每个通道提供 probe/connect/cash/positions/preview/submit/poll。
- `broker_credentials` vault 加密存储：没有 `VAULT_PASSPHRASE` 时 fail-closed；API/前端不回显秘密；
  券商密文不进入备份文件。
- 连接中心新增真实券商配置卡：通道选择、参数填写、加密保存、配置状态与本机缺项提示。
- 目录新增四个真实 OpenAPI 通道：富途、长桥、老虎、Interactive Brokers。

### 安全边界

真实通道不会解除 v4.6 护栏：默认 NullBroker + dry-run；真实报单仍需要显式开关、适配器白名单、
金额/集中度限额、一次性确认令牌与成交对账。用户必须自行从券商申请 API 权限、运行 OpenD/TWS 或客户端；
本系统不代开户、不绕过 2FA、不把密码写日志。

### 验证

券商测试 65 项通过；全量后端 **1230 passed**；前端 112 tests、tsc、build 保持通过。

## [4.6.0] - 2026-10-30（边界攻坚：发票识别 / PDF 对账单 / 规则归类 / 券商执行层 / 定位纠偏）

> 上一版标为「边界」的四件事，这一版逐个调研开源实现并落地；另外修正了对外定位描述。

### 新增：发票图片识别（二维码优先 + OCR 兜底）

- **发票二维码解析**（`import_parsers/invoice_vision.py`）：按国家税务总局格式解析
  `01,发票代码,发票号码,金额,开票日期,校验码,随机码`，比 OCR 更准。
- **双解码器探测**：OpenCV `QRCodeDetector`（首选）→ pyzbar（备选）；都缺失时返回安装提示。
- **OCR 兜底**：RapidOCR（首选，离线轻量）→ PaddleOCR；识别文本复用发票字段正则。
- 图片一体化识别：二维码优先取关键字段，OCR 只补购买方/销售方/税额，不覆盖更可信的值。
- 接口：`POST /api/connect/invoices/image`、`GET /api/connect/invoices/vision/status`。

### 新增：PDF 对账单解析

- `import_parsers/pdf_statement.py`：pdfplumber 表格抽取优先 → 文本行回退 → 扫描件明确拒绝。
- **对账核对**：`statement_reconcile()` 按「日期 + 金额」匹配（摘要不参与，避免假差异）。
- 接口：`POST /api/connect/import/statement-pdf`（预览/入账）、`POST /api/connect/statement/reconcile`。

### 新增：账单智能归类规则引擎

- `categorize.py`：参照 double-entry-generator 的多维规则模型（peer/item/category/type/金额区间），
  按「具体度」排序，同分精确优先于正则；正则带编译缓存与长度上限。
- 19 条内置规则；兜底命中打 `needs_review` 标签；`explain()` 输出兜底比例与补规则建议。
- 接口：`GET /api/connect/categorize/rules`、`POST .../preview`、`POST .../apply`。

### 新增：券商执行层（默认永不下单）

- `broker_adapter.py`：`BrokerAdapter` 协议 + 四个实现（NullBroker 默认 / PaperBroker /
  XtQuantBroker / EasytraderBroker）。
- **七道护栏**在 `guarded_submit()` 强制：总开关、dry-run、券商白名单、单笔上限、单日上限、
  单票集中度、二次确认令牌（绑定内容、用后即焚、5 分钟过期）。
- 适配器 `probe()` 明确列出缺什么（xtquant 不能 pip 安装、easytrader 需客户端路径等）。
- 接口：`/api/execute/{status,preview,submit,orders}`、`/api/execute/adapters/{name}/{connect,disconnect}`。

### 变更：定位纠偏

- 全仓 5 个对外文件（README / README.zh / docs/index / pyproject / frontend index.html）
  及 3 处次级文档移除「local-first / 本地优先」作为核心卖点的表述，改为
  「面向个人与小微公司的 AI 财务部门」，本地/自托管/云端明确为部署选项。
- 同步补入真实能力卖点：外部数据接入、公司财税、交易执行护栏。

### 新增依赖分组（全部可选）

`vision`（opencv/pillow/pdfplumber/pypdf）、`ocr`（rapidocr）、`broker`（easytrader/pywinauto）。
未安装时能力探测返回 `available=false` + 安装提示，不报错。

### 测试

后端 **1220 passed**（v4.5 基线 1164 + 新增 56：确定性/解析 39 + HTTP 17）；前端 112、tsc、build 通过。

## [4.5.0] - 2026-10-29（连接中心深化：从「能接上」到「能干活」）

> v4.4 解决接入，v4.5 把每个模块做深：行情加腾讯源与市场温度、导入加持仓对账与发票、
> 交易加预交易风控与条件单、新增公司财税与个人现金流两套确定性引擎。

### 新增：确定性计算引擎

- **税负与薪酬**（`calculations/tax.py`）：增值税（一般 13/9/6%、简易 5/3/1%、留抵与小微免征）、
  附加税（城建 7/5/1% + 教育 3% + 地方教育 2%）、企业所得税（25/15/5%，小微超 300 万自动回落）、
  个税（累计预扣法 + 7 级累进 + 专项附加）、工资五险一金（基数上下限钳制、企业总成本）、
  12 项月度结账清单。
- **现金流**（`calculations/cashflow.py`）：三档预测（P20/P50/P80，剔除一次性大额）、
  订阅识别（周期 + 金额变异系数 + 涨价检测）、异常扣款（中位数 + MAD，3.5σ）。
- **预交易风控**（`calculations/pretrade.py`）：涨跌停（主板/创业板/科创板/北交所/ST 分档）、整手、
  资金/持仓、T+1、集中度、日限额、60 秒重复单，共 9 项；另有再平衡转委托（先卖后买、整手取整、缺口明示）。

### 新增：行情深化

- **腾讯行情源**（`connect/quote_tencent.py`）：一次批量请求取 50+ 字段（PE/PB/市值/换手/量比/振幅/涨跌停），
  并提供分时与 K 线备源——东财 push2 在本机网络被重置时仍可用。
- **市场温度**：涨跌家数、涨停/跌停、强势股、情绪温度 0-100 与冷热档位（东财 push2ex）。
- **个股档案**：估值 + 规模 + 活跃度一次打包，PE 为负时明确提示「亏损，PE 无参考意义」。

### 新增：导入深化

- **券商持仓对账**（`import_parsers/broker_holdings.py`）：识别标准持仓表/带市场前缀/Excel 另存 CSV，
  跳过合计行，成本价或现价缺失时明确告警，同内容文件按 SHA-256 幂等。
- **发票归档**（`import_parsers/invoice.py`）：OFD（zip+XML，纯标准库）、PDF（pypdf，缺失时明确报错）、
  图片（明确提示需 OCR）、文本；置信度按字段完整度分级，绝不编造票号。

### 新增：交易与条件单

- 条件单：`price_below / price_above / pct_change_below / pct_change_above`，命中后**只生成待确认意图**。
- 风控参数可配置（日限额/偏离阈值/集中度阈值），存独立表不与用户设置混用。

### 新增：前端

- 连接中心新增三个页签：投研深化（市场温度 + 个股档案）、交易风控（预交易检查 + 风控参数 + 条件单）、
  发票与对账（发票归档 + 券商持仓导入）。
- 新增「公司财税」页：现金流预测卡 → 增值税/企业所得税/个税/工资/月结五页签 → 订阅与异常双卡；
  打开即用默认参数算一次，所有数字标注口径与免责。

### 新增：接口与工具

- 22 条新端点（连接深化 19 + 财税现金流 9，含 GET/PUT/POST 组合）。
- Agent / MCP 新增 10 个工具：`tax_calc`、`cashflow_forecast`、`scan_subscriptions`、`scan_anomalies`、
  `pretrade_check`、`import_brokerage_holdings`、`parse_invoice`、`market_breadth`、`stock_profile`、
  `conditional_order`；财务工具总数 48。
- 备份覆盖 4 张新表（发票 / 对账记录 / 条件单 / 风控设置）。

### 测试

后端 1164 项（新增 70：确定性引擎 50 + HTTP 20），前端 112 项，tsc 与生产构建通过；
桌面与 390px 手机实测零控制台报错、零横向溢出。

## [4.4.0] - 2026-10-29（连接中心：外部平台一站式接入）

> 目标：用户不再「一条条手输」。能自动的后台直连，要登录的给官方入口 + 一次性配对码，
> 剩下的导出文件丢进收件箱自动入账。

### 新增：连接中心（Connect Hub）

- **27 个内置连接器**：行情与投研（7）、证券与交易（5）、基金（2）、银行（4）、支付与钱包（3）、
  发票（2）、公司财税（2）；每个标注接入方式（公开接口 / 官方跳转 / 浏览器代登录 / 文件导入）
  与自动化档位（全自动 / 一次授权 / 导出即入账）。
- **公开数据源直连**（免登录、免密钥）：四大指数、全市场涨跌/换手/成交额排行、
  场外基金最新净值与历史净值。东财 push2 在部分运营商出口被重置时自动切新浪备源。
- **浏览器代登录**：配对码 10 分钟有效、用后即焚；书签脚本只读用户当前页可见文本，
  不读 cookie/localStorage，等价于用户自己复制粘贴。
- **账单收件箱**：`data/import-inbox/u<uid>/` 放官方导出 CSV，后台每 10 分钟自动扫描入账，
  处理完归档到 `done/`；按租户分目录，互不串账。
- **交易指令**：`paper` 直接写模拟盘（A 股整手 + 佣金 + 印花税口径）；`live` 只生成交接单并
  打开券商页面，系统不代下单，成交后由用户回填。全部进审计链路（provenance）。
- **Agent / MCP 工具**：`connect_catalog` / `connect_sync` / `connect_fund_nav` / `connect_order`
  四个新工具，模型可直接「帮我连上支付宝」「查一下 110011 净值」「模拟买入 100 股」。
- **后台自动化**：`connect_auto_sync` 每小时同步全自动连接；`connect_inbox_scan` 每 10 分钟扫收件箱。
- **前端新增「连接中心」页**（财务工作区第 3 个页签）：行情直连 / 接入目录 / 账单收件箱 / 交易指令
  四个视图；数据源连通性实时探测；中英双语。

### 修复

- **总览整页白屏**：空账本时 `/api/calculations/returns` 不返回 `xirr`/`twr` 键，
  `ReturnsCard` 对 `undefined` 做 `"error" in m` 直接抛 TypeError，整个总览被 ErrorBoundary
  接住显示「页面出错了」。改为空值占位并补回归测试。
- **指数行情条整条消失**：东财 push2 在本机网络被重置时 `indices_quotes()` 直接返回空数组；
  新增新浪 `hq.sinajs.cn` 备源（与个股备源同域名）。
- **限流测试随机假失败**：`test_over_limit_rejects` 把「此刻」写进桶首位，`retry_after` 恰好卡在
  窗口边界导致 60 变 61；改为全部落在过去 10 秒之后。

## [4.3.2] - 2026-10-28（并发一致性、UI 崩溃与卡片化）

### 修复（第三轮：并发一致性与 UI 崩溃）

- **并发保存丢数据**：Studio 配置是「读整份 JSON → 改一个键 → 写回整份」，8 个并发
  保存只存下 3 个（实测）。所有写入改为复用 `db.get_write_lock()` 串行化，12 并发全中；
  安装器/权限/看门狗/内置工具开关同样纳入锁
- **编辑内置资产后 builtin 标记丢失**：一次编辑就把内置项变成可自由删除，
  现在 `upsert_asset` 保留既有 builtin 标记
- **非法定时动作被静默保存**：`time: "99:99"`、`weekdays: [9]` 也能存进库，
  到点永远不触发且没有报错。现在复用 `agent_config.normalize_skill_action` 校验并 400
- **非全面放开模式仍允许 URL 安装**：standard/strict 只关了对话与 CLI，`allow_remote_install`
  仍为 true，等于留了绕过权限的后门。现在三者在非 open 模式下一律关闭
- **看门狗改间隔不生效**：已在运行时改 `interval_minutes` 不会重启 loop。现在检测到间隔变化先
  `stop()` 再重启
- **中文名导入 id 冲突**：`规则甲/乙/丙` 三个文件都映射到 `rule`，后导入静默覆盖前面的
  （实测导入 3 个只剩 1 个）。改为非 ASCII 名拼内容哈希
- **备份泄露 MCP 密钥**：MCP 的 `env` 常放 API Key（GITHUB_TOKEN 等），导出时明文进备份。
  现在 `env` 值一律替换为 `***`，恢复时跳过占位符不写回
- **MCP 配置漂移不可恢复**：`mcp.json` 在 data/ 下、`seeded` 在 DB 里，删了配置文件后已预装的
  MCP 永远回不来。启动时 `repair_mcp_config()` 按 `installed` 记录补回（不复活用户主动卸载的）
- **插件市场整页崩溃**：`MarketplaceSection` 与 `PluginsSection` 共用 queryKey
  `["/api/mcp/servers"]` 但返回形状不同（数组 vs 对象），先进插件页再进市场页会
  `(mcpServers.data ?? []).map is not a function` → 整页「页面出错了」。拆分 queryKey 并加 2 条回归用例
- **角色工具白名单被 MCP 工具绕过**：白名单在 MCP 合并之前过滤，mcp__* 工具照样进工具面；
  白名单改为最后一道过滤
- **导入不提示覆盖**：同名资产导入后静默覆盖，用户无从察觉；导入结果新增 `replaced` 计数，
  前端/CLI 都提示「其中 N 项覆盖了同名资产」
- **「一键自检」污染看门狗统计**：诊断接口调用 `run_check()` 会推进 checks 计数与 last_check_at；
  改为 `advance_state=False` 只读扫查
- **设置页 `@container` 缺失**：`Row` 等组件用的 `@sm:`/`@lg:` 变体一直没有容器查询上下文，
  实际从未生效；给设置内容区补 `@container`

### 体验

- 资产列表从单列长条改为**响应式卡片网格**（桌面 2 列 / 平板与手机 1 列），卡片内含状态徽标、
  说明、定时摘要与底部操作条（编辑/删除/触发记录/立即执行/开关）；内置工具与 MCP 分区同样改卡片
- 核心锁定项从配置键名改为中文标签（审批阈值下限 / 模型密钥 / 访问口令 / 内置工具可见性 / 破坏性操作确认）
- 导入区新增「查看官方格式示例」面板（SKILL.md 示例 / JSON bundle 形状 / zip 规则）
- MCP 分区显示「已启用 N/M」、全部启用/全部停用、连接失败红标；市场页对「已配置但未启用」的 MCP 给出提示
- 技能定时徽标显示可读星期（`定时 周五 17:30`），正文与说明相同时不再重复渲染

## [4.3.1] - 2026-10-28（Agent Studio 深度审计修复）

第二轮审计修掉 10 处真实缺陷（详见下方「修复（第二轮深度审计）」），并把设置导航重组为
五组、补导入格式示例面板、MCP 批量启停与失败可视化。后端 1053 测试、前端 111 单测、
28 条 E2E 全通过。

### 新增：Agent Studio（设置中心从「配置项」升级为「能力工坊」）

- **角色 / 技能 / 提示词 / 约束 / Hook 全部可编辑并真正运行时生效**：
  主角色指令、提示词（按优先级）、约束（must/should/may × all/finance/research）、
  pre_prompt 注入统一进入系统提示；pre_tool Hook 可拦截/告警工具调用，post_answer Hook 做审计
- **默认包非空**：8 个角色、9 个技能、4 份提示词、7 条约束、7 个 Hook、8 个内置科研工具，
  首次启动即启用；用户可关闭/删除，重启不会复活（`marketplace.seeded` 只执行一次）
- **四条添加通道**（每个分区都有）：对话内说一句、拖拽/上传（SKILL.md、md、json/yaml、zip）、
  模板手写、AI 一键生成（生成后二次校验，未接入模型时明确报错）
- **插件市场**：内置 42 个开源条目（Anthropic Skills 精选、学术论文/审稿/文献综述/引用管理/
  EDA/科研绘图、科研与工程角色、Cursor 规则、官方 MCP 参考实现 + DeepWiki/GitMCP
  + 科研 MCP（arXiv / Zotero / Paper Search）），
  一键安装；支持粘贴 GitHub/任意 URL 安装单个文件；MCP 安装只写配置、默认停用
- **权限模型**：全面放开 / 标准 / 严格三档；核心项（审批阈值下限、密钥、访问口令、
  内置工具可见性、破坏性操作确认）在任何模式都锁定，`/api/studio/core-guard` 给出拒绝理由
- **内置优势工具（不对外）**：科研大纲、引用格式化（GB/T 7714 / APA / MLA / Chicago）、
  检索式构造、CSV 数据画像、统计摘要、敏感性分析、实验设计核查、来源可信度评分；
  纯标准库、离线可用，只进内部工具面，不进 MCP 对外清单，逐个可开关
- **运行时看门狗**：每 15 分钟检查日志错误、配置完整性、MCP 状态，设置页可立即检查并展示发现项
- **CLI 对等**：`moneyhelper studio list/show/add/remove/toggle/import/market/ai`，
  与设置页共用同一存储与校验（远程模式走同一 HTTP API）
- **MCP 增强**：支持 stdio 传输（command + args）、逐台启用/停用；市场安装的 MCP 默认停用

### 修复（第二轮深度审计，均为真实缺陷）

- **内置科研工具全部不可用**：agent 执行层统一 `await impl(args)`，而 8 个内置工具是同步纯函数，
  `await` 一个 str 会抛 `TypeError: object str can't be used in 'await' expression`；
  改为包一层协程（`_make_internal_runner`），并加端到端测试（模型调用 → 工具结果含「样本量」）
- **删除的内置项会复活**：默认包补齐只看「缺不缺」，用户删掉的内置提示词/约束/Hook/角色/技能
  下次读配置又回来。改为按租户持久化墓碑（`removed` 字段），并补「删除后重建同 id」测试
- **审批阈值下限只是文案**：`core-guard` 声称下限 100 元，但改 `defaults.approval_threshold`
  仍能设成 0；`approval.threshold()` 现在钳制到 ≥100，保存配置时低于下限会被钳制并回报 warning
- **角色「工具白名单 / 温度」只存不用**：模型永远 0.2 温度、永远拿到全量工具；
  现在白名单真正裁剪工具面，温度进入模型调用参数
- **MCP 发现串行且无失败记忆**：一台离线服务器 15s 超时会串成 N×15s；改为并发 4 路 +
  失败退避 30 分钟 + 失败原因回传设置页（红灯 badge）
- **备份漏 MCP 配置**：`data/mcp.json` 不在 settings 表里，恢复后市场装的 MCP 全丢；
  export/import 增加 `mcp_servers`（URL 凭据打码）
- **CLI 与对话权限耦合**：CLI 走 chat 开关，关掉对话管理后 CLI 也被禁；改为独立通道判定
- **市场条目被标成「内置」**：导致删除时走 force 分支、语义混乱；市场安装不再标记 builtin
- **远程 MCP 默认停用不符合「默认配置好」**：远程 HTTP（deepwiki/gitmcp）改为默认启用，
  stdio 仍默认停用（依赖 npx/uvx），并加「全部启用/全部停用」
- **设置导航**：新旧两套「Agent 与技能」重复，旧页面（AgentSection/ai-generate）已删除；
  导航重组为「基础设置 / AI 与自动化 / AGENT 能力 / 数据与安全 / 评测」五组
- 死代码：`routes/studio.py::_apply_entries`、`market._SKILLS_MP`、`watchdog` 空分支、
  `default_studio.permissions.max_tool_turns`、32 个旧 Agent 页孤儿 i18n 键

### 修复（第一轮）

- 设置页新增分区原先会挤在一屏：改为左侧分组导航 + 移动端横向滚动条，14 个入口可达
- 默认角色/技能升级后老库看不到新内置项：启动时按「只补缺失、不覆盖用户改动」合并
- 技能定时动作在 Studio 侧编辑后不生效：写操作后自动 `sync_skill_jobs()`
- 打包版缺 Studio 默认包（JSON 非 Python 模块，PyInstaller 静态分析发现不了）：spec 与 pyproject 同步收录

### 变更：品牌更名 Moneyhelper

- 项目名、包名、CLI 命令、Docker 服务/数据卷、PyInstaller 产物、环境变量前缀统一为 Moneyhelper；
  旧前缀 `XIAOMAN_*` 由 `backend/app/compat_env.py` 兼容读取（新名优先），旧部署升级不会切到空库
- 仓库内所有对外品牌文案（README / docs / 页面标题 / PWA manifest / 双语 i18n）同步更名
- Logo 重绘为「M 折线 + 增长箭头」钱币标，重出 icon.svg / 192 / 512 / apple-touch-icon / app.ico
- 品牌 slogan 改为「算清每一笔，攒稳每一步」并在登录页展示；页面 theme-color / manifest 主色对齐品牌绿 `#0f8a73`
- 新增 `tests/test_brand.py`：旧品牌零残留成为可执行约束（兼容层与升级说明白名单除外）

### 修复

- `paper_trade` / `paper_overview` agent 工具因缺少 `validate_trade` / `fee_for` / `estimate` /
  `ranking` / `team_summary` 导入，调用即 `NameError`；补测试覆盖开户→下单→总览全链路
- `calculations` 门面中 `paper.build_equity_curve` 被 `portfolio_risk` 同名函数覆盖，
  两种签名互相踩；paper 版改名 `build_snapshot_curve` 显式导出
- `docs/ARCHITECTURE.md` 与 `docs/architecture.md` 仅大小写不同，Windows 克隆后互相覆盖且
  mkdocs `--strict` 失败；详版重命名为 `docs/ARCHITECTURE-detail.md`
- `docs/promo.html` 引用了 6 张不存在的截图；改为实际存在的文件
- README 的页签数量（八个 → 九个，漏列模拟盘）与代码不一致
- `frontend/package-lock.json` 版本号停留在 3.0.0，与 `package.json`/`version.py` 漂移
- 本机新版 ruff 在改名前的 v4.2 提交上检出 38 项问题（未用导入、同名重定义、5 处未定义名等）；
  v4.0–v4.2 三个提交直接推到了 GitCode，未经 GitHub CI（最后一次 CI 停在 d9837c2），因此一直没被发现
- 五端一度不同步：GitCode 有 v4.0–v4.2，GitHub 三仓与 Gitee 停在 d9837c2；本次已全部对齐
- 限流配额差一：`len(bucket) >= max` 让「200 次/分钟」实际只放行 199 次，与响应头 `X-RateLimit-Limit: 200` 矛盾
- 登录防爆破只按 `X-Forwarded-For` 取 IP，未校验来源，可伪造头绕过 IP 维度限流；
  改为默认不信任该头，仅 `MONEYHELPER_TRUST_PROXY=1`（可信反代部署）时采信，CONFIG/DEPLOY 中英文四份文档同步说明

## [4.2.0] - 2026-10-27（团队模拟盘：多成员炒股看板，事件溯源内核）

> 延续 4.0/4.1 原则：**所有数字由代码重放算出，不是模型编的**。这次把「人」引进来——
> 多成员虚拟账户、下单成交、持仓估值、团队排行、净值曲线，一套券商终端式看板。

### 新增：团队模拟盘引擎（`app/calculations/paper.py`）

**事件溯源设计**：账户只存开户参数（初始资金），持仓/现金/成本全部从交易记录**重放**得出——
无状态漂移、可审计、可单测。删除/回滚一笔交易即回到对应时点。

| 能力 | 内容 |
|---|---|
| 整手成交 | 买入按 100 股整数倍（`round_lots`），卖出可零股 |
| A股费用口径 | 佣金双边 0.025%（最低 5 元）+ 卖出印花税 0.05% |
| 加权成本 | 买入合并摊薄、卖出不变，盈亏/盈亏% 逐持仓给出 |
| 估值降级 | 缺现价时用最后成交价并标注 `stale`（默认口径，下单时前端填现价） |
| 团队汇总 | 资金加权收益率、总资产、总盈亏、活跃持仓数 |
| 排行 | 收益率降序 + 净值兜底，纯函数可复现 |

### 新增：持久化与 API（`app/db/paper.py`、`app/routes/paper.py`）

- 三表：`paper_accounts` / `paper_trades` / `paper_snapshots`（租户隔离，已注册 `_TENANT_TABLES`）
- 上限治理：每团队 12 账户、单账户 500 笔；快照按日幂等 upsert（净值曲线存档）
- 六端点：`GET/POST /api/paper/accounts`、`DELETE /api/paper/accounts/{aid}`、
  `GET /api/paper/accounts/{aid}`（估值+净值曲线+最近交易）、
  `POST /api/paper/accounts/{aid}/trades`（引擎校验→手续费→落库→当日快照）、
  `POST .../snapshot`（手动存档）
- agent/MCP 工具 ×3：`paper_open` / `paper_trade` / `paper_overview`（工具总数 34）

### 新增：前端「模拟盘」工作台（导航第 9 tab，券商终端式看板）

- **团队摘要条**：账户数 / 总资产 / 总收益 / 团队收益率 / 活跃持仓
- **排行条形图**：成员收益率横向 bar（A 股红涨绿跌、正负分色）+ 明细行（排名/资产/盈亏/持仓）
- **账户详情**：净值曲线（对 1.0 基准）+ 持仓市值 donut 饼图 + 持仓盈亏表 + 最近 20 笔交易表
- **交易表单**：买/卖切换（红买绿卖）、代码/现价/股数、整手与现金不足即时校验、佣金+印花税费用预估、成交后自动刷新净值与排行
- **开户表单**：成员名 + 初始资金（≥1000），一键入队；删除账户连同交易/快照级联清理
- 图表全部走 `useEChart` / `useCandleColors` / `usePalette` 共享基建，深色模式与红涨绿跌方案即时换色

### 验证

- 后端：引擎 19 项单测 + API 集成测试（开户→下单→排行→详情→删除全链路、400/404 分支），全量回归通过
- 前端：tsc 类型检查、vitest 111 passed、vite build 绿
- 版本 4.2.0 三处同步（`version.py` / `pyproject.toml` / `package.json`）

## [4.1.0] - 2026-10-26（投研深化：统计预测 + 财报可视化增强）

> 延续 4.0 原则：**确定性计算 + 可复核输出**，预测也交给统计引擎而非模型猜。

### 新增：价格统计预测引擎（`app/calculations/forecast.py`）

| 能力 | 内容 |
|---|---|
| 线性趋势 | 最小二乘回归外推未来 N 期（斜率方向 → 偏多/偏空/中性） |
| 波动率 | 对数收益率年化波动率（√252），区间宽度随波动率放大 |
| 蒙特卡洛 GBM | 固定种子（42）可复现，2000 条路径 → 中值 + 5%/95% 分位区间带 |
| 均值回归 | 当前价相对 20 日均线偏离 %，偏离 ≥5% 提示回归倾向 |
| 结论 | 模板化中文说明（统计情景推演 + 免责声明），无需模型 |

新增端点 `/api/research/forecast`；agent/MCP 工具 `research_forecast`（工具总数 31）。

### 新增：财报分析增强

- `trends.cashflow_stack`：经营 / 投资 / 筹资三流序列（供前端堆叠柱图与现金净增加额汇总）
- 每期原始三流随 `periods[].cashflow` 返回，多期对比可直接落表

### 前端深化（金融可视化）

- **投研页**：K 线蜡烛改 **A 股红涨绿跌**（跟随全局颜色方案，us 模式自动反转）；日/周/月周期切换；缩放重置按钮；新增「价格统计预测」面板（趋势线 + 中值 + 5%-95% 区间带 + 四项指标）；回测参数可调（双均线快/慢线、定投金额/间隔）；双均线交易回合明细表
- **财报页**：现金流三流堆叠柱图 + 现金净增加额汇总；杜邦拆解条图（三因子 × → ROE，缺因子标注）；多期指标对比明细表（14 项指标 × 各期，同比/现金流着色）
- 新增共享 hook `useCandleColors`（解析 `--color-up/--color-down`，方案切换即时换色）

### 测试与修复

- 新增 `tests/test_forecast.py`（18 项：趋势/波动率/GBM 可复现/区间带/文本）+ API 用例
- 修复 `test_secrets.py` 超时：改用 `git ls-files` 只扫代码树（语义更贴合，避开 node_modules 海量遍历）

## [4.0.0] - 2026-10-26（财务智能体工作台：投研 + 财报分析）

> 定位升级：从「能管仓位的财务部门」变成「**垂直财务智能体工作台**」——对话只是入口，
> 八个页签整页切换，每页都是「指标条 + 图表 + 明细表」的决策看板。
> 新增两个垂直引擎（投研 / 财报），延续 3.0.0 的原则：**确定性计算 + 可复核输出**。

### 新增：股票投研引擎（`app/calculations/{technical,backtest}.py`）

| 能力 | 内容 |
|---|---|
| 技术指标 | MA(5/10/20/60)、EMA、MACD(12/26/9)、RSI(14)、BOLL(20,2σ)、KDJ(9,3,3) |
| 信号合成 | 规则引擎：MA 金叉死叉 / MACD 金叉死叉 / RSI 超买超卖 / 布林突破 / KDJ 金叉死叉 / 放量，带多空倾向聚合 |
| 策略回测 | 双均线（MA5/20，含交易成本）、定投（固定间隔定额）；总收益、年化、最大回撤、夏普、胜率、盈亏比、资金曲线 vs 买入持有 |
| 行情源 | 直接复用东财 K 线层（push2his 前复权），失败降级标注原因，不 500 |

新增 REST 端点：`/api/research/{analyze,backtest,overview}`；3 个 agent/MCP 工具
（`research_analyze` / `research_backtest` / `statements_analyze`）。

### 新增：财报分析引擎（`app/calculations/financial_statements.py`）

| 能力 | 内容 |
|---|---|
| 指标 | 20+：毛利率/净利率/营业利润率/ROE/ROA、资产负债率/流动比率/速动比率/利息保障倍数、三类周转率、经营现金流/净利润、现金营收比、同比成长 |
| 杜邦拆解 | ROE = 净利率 × 总资产周转率 × 权益乘数，缺因子标注不完整 |
| 异常预警 | 规则引擎：经营现金流为负、利润含金量低、商誉占比>20%、高杠杆、流动比率<1、毛利率骤降、应收/存货异常 |
| 报告 | 模板化中文分析报告（确定性，无需模型） |
| 持久化 | 三表 JSON 落本地库（financial_statements 表，租户隔离），可重新分析/删除 |

新增 REST 端点：`/api/statements/{analyze, 保存, 列表, 详情, 删除}`。

### 新增：前端投研页 + 财报分析页（可视化差异化）

- **投研页**：现价条 → 技术指标卡 → 可缩放 K 线主图（蜡烛 + MA5/20/60 + 布林带切换，成交量副图）
  → 信号流 → 策略回测（双均线/定投切换，指标条 + 资金曲线对比）；行情不可用逐块降级
- **财报页**：三表 JSON 输入（一键载入示例）→ 四组指标卡 → 营收&净利/盈利比率/偿债/现金流趋势图
  → 五维财务雷达图 → 预警流 → 报告文本 → 本地保存与重新分析
- ECharts 按需注册新增 candlestick / dataZoom 模块；首屏包不含投研/财报代码（懒加载）

### 文档与版本

- README / README.zh 定位重写：明确「与通用智能体的区别」，对话入口 + 工作台主场
- 国产模型优先表述（DeepSeek / 豆包 / 通义 / Kimi），弱化国外平台
- 版本号 3.0.0 → 4.0.0（version.py 单一真源）

## [3.0.0] - 2026-10-24（投资策略引擎 + 可复核底稿 + 模型评测）

> 定位升级：从"会记账的助手"变成"能管仓位的财务部门"。
> 三条主线都是**确定性计算 + 可复核输出**，没有一处让模型自己算数。

### 新增：投资策略引擎（`app/calculations/{portfolio_risk,strategy,valuation}.py`）

纯标准库实现，零新增依赖。所有指标口径写进 docstring，样本不足时返回
`null` 并标注原因，绝不返回看起来合理的假数值。

| 能力 | 内容 |
|---|---|
| 组合风险 | 年化波动率、夏普、索提诺、最大回撤、Calmar、Beta/Alpha、历史模拟法 VaR(95%)、上涨天数占比、单日最佳/最差 |
| 基准对比 | 沪深300/上证/深成/创业板四条基准，净值曲线双线归一化对比，超额收益 |
| 再平衡 | 目标配置 + 容忍带（3/5/8/10%），输出买/卖金额与整手股数；A 股卖出可零股、买入必须整手 |
| 估值温度计 | 当前价在近 750 个交易日区间中的位置分位，五档分区（低位区/偏低/中枢/偏高/高位区） |
| 定投 | 月/周计划、累计投入、份额、成本线、当前盈亏、下一期扣款日；数据覆盖前的定投日不补记 |
| FIRE | 目标本金（年支出/提取率）、完成度、储蓄率、复利年限；不可达时返回 `reachable=false` 而不是一个假年限 |

新增 6 个 REST 端点（`/api/strategy/*`）、5 个 agent 工具、5 个 MCP 工具
（外部 AI 也能调用），以及前端「投资策略」页（风险指标条 + 净值曲线 +
再平衡表 + 估值色阶 + 定投表 + FIRE 进度）。

### 新增：审计底稿导出（M6.1）

`GET /api/audit-report` 把 provenance 链路渲染成可归档 HTML：每条记录带
来源徽标、操作人、before/after **只列变化字段**的差异表。浏览器内一键
打印为 PDF。输出 HTML 而不是 PDF 是为了不引入几十 MB 的渲染依赖；
所有动态内容经 `html.escape`，并附 CSP 头禁用外部资源。

### 新增：模型评测题库与判分器（M6.3）

`app/eval_bank.py` 50 道题，覆盖记账解析/预算/负债/持仓/策略/口径推理六类。
`app/model_eval.py` 用**确定性判据**打分（数值按容差、文本按关键结论），
不让 LLM 给自己打分。端点：`/api/eval/{questions,run,score,leaderboard}`。
未配置模型时明确返回未评分，不生成假成绩。

### 性能：后端预聚合（M5.3）

`/api/dashboard` 本月现金流改走 SQL `GROUP BY`（`db.month_cashflow`），
流水明细限 500 条 + 独立总数；加 10 秒 TTL 缓存（键含 DB 路径与租户），
所有写路径（记账/持仓/负债/订阅/目标/预算/设置/确认执行/对话记账）
统一失效。账本十万行时不再把整库搬进内存。

### 修复：界面口径与真实缺陷（截图审查发现，全部有回归测试）

- **持仓编辑成本价放大 100 倍**：`positions[].cost` 是总成本，编辑框要每股成本；
  新增 `cost_per_share` 字段，前端与"追加持仓"都改用它。
- **占比双口径打架**：`by_asset` 同时给 `pct`（相对总市值，合计 100%，
  供饼图与占比列）与 `investable_pct`（相对非现金，供集中度判定）；
  此前现金行也用非现金分母，导致占比列合计 126%、风险提示 50.4% 与
  集中度 63.6% 同屏并存。
- **今日盈亏恒为 +0.00%**：分母把已是总额的 `cost` 又乘了一次股数。
- **健康评分两套值（51 vs 50）**：`/api/calculations/health` 改走
  `analysis.health_check` 单一实现。
- **亏损写成"浮盈"**：文案按盈亏正负切换浮盈/浮亏。
- **总资产两个值（282,540 vs 264,884）**：`/api/calculations/net-worth`
  与健康评分都改用实时行情，与总览同源。
- **手机端**：设置项 Row 改上下堆叠（供应商选择器不再横向溢出）；
  对话上下文条改 `sticky top-0`（不再被顶栏裁切）。
- **饼图中心文字被扇区覆盖**：环孔从 0% 改为 48%。
- **命令面板**补「去投资策略」入口。
- **表格/统计格**：占比列合计归 100%；平板宽度下大数字不再断行。

### 仓库与文档

- 删除入库的 `frontend/coverage/`（48 个产物文件）与零引用的 `docs/demo/`（980KB 旧图）。
- `scripts/push-all.sh` 重写：5 目标真实可用，支持 `--dry-run`/`--only`，
  凭据只从环境读取、打码输出。
- README 补 Release/CI/Docker badge、30 秒上手、Why Moneyhelper 对比、策略页截图；
  测试数统一为真实值。
- PROGRESS 同步到 3.0.0；ROADMAP-v3 标注为历史快照；三份旧审计文档加
  「历史快照，不代表当前状态」声明并归入「质量与审计（历史）」分组。

### 验证

- 后端 **906 passed**（原 791 + 新增 115）；`ruff check app tests` 全过。
- 前端 111 单测 + tsc + vite build 全过。
- 截图审查 15 张（桌面/手机/平板/暗色/空库/降级），逐张人工核对，无
  `undefined`/`NaN`/空白/裁切。

### 说明

组合风险曲线是**按当前持仓回溯的模拟净值**，不是实盘历史成交净值；
接口用 `basis: "backtest"` 与 `basis_note` 明确标注，前端在卡片上展示该提示。

## [2.9.3] - 2026-10-23（安全与数据完整性收口）

- **MCP 侧补齐多用户 fail-closed 鉴权**：`/mcp`、`/mcp-sse` 的挂载守卫此前只校验共享口令
  与 Host/Origin，已注册用户的实例里仍可无令牌调用工具。现把主 API 的鉴权总闸
  （口令 + 有账号必须 JWT）抽取为 `middleware.auth_gate`，主 API 与 MCP 子应用共用同一套判定，
  消除"主站有防护、MCP 侧裸奔"的第二条信任边界。
- **工具入参校验真正落地**：`tool_schemas` 新增 `validate_tool_args`（`extra="forbid"` 此前
  只停留在 schema 声明、从不执行），并在三个执行边界统一接线——agent 工具循环
  （错误回填给模型 self-correct）、agent_graph action 节点（校验失败返回"失败"结果）、
  confirm 直接执行（校验失败返回 400，杜绝以空参/多参误触写工具）。
- **备份覆盖补齐**：备份/恢复此前漏掉附件、会话摘要、部门呈批件三张租户表，
  恢复后知识库、会话上下文、呈批历史会整体消失；现一并纳入导出与恢复
  （reflections / undo_records / pending_actions 为运维态数据，刻意不进备份）。
- **CSV 列映射确定性**：`generic_csv` 列名候选从 set 改为按优先级排列的元组，
  同一文件在不同进程（PYTHONHASHSEED 不同）下解析结果完全一致。
- **前端清理**：删除零引用的 `ui/tabs.tsx`（65 行，被 pill-tabs 取代）；
  `responsive-shots` 截图脚本改为先进「功能」页再点「总览」（主导航已无总览入口）。

## [2.9.2] - 2026-10-23（收尾：体检页去重 + 浏览器启动开关 + 清理）

- 体检页：下方维度卡不再重复「建议」（上方「优先处理」已列出），只保留现状描述。
- `run.py` 支持 `MONEYHELPER_NO_BROWSER=1`：自动化验证不再弹出系统浏览器；
  用户双击 exe 时仍自动打开（并把端口改为读取 `PORT`，此前硬编码 8788）。
- 清理：关闭全部开发/演示服务进程，移除 `out/` 临时截图与演示库、缓存目录。

## [2.9.1] - 2026-10-23（对话内富回答块 + 上下文条）

> 界面最后一层：让对话里的数字"能操作"，而不是只读文本。

### 富回答块（`components/chat/FinanceBlocks.tsx`）
后端一直有 `card` 事件带完整的 market / ledger / flags，但前端只画了个静态四宫格。
现在按数据的实际内容渲染三种可操作块：

- **持仓概览**：总市值 + 盈亏/收益率，列出前三大非现金持仓；
  点任一行展开该标的 60 日走势（纯 SVG，不引图表库）；底部提示超限项。
- **本月收支**：收入/支出/结余/储蓄率四指标 + 支出分类条形（按金额排序）。
- **需要注意**：风控 flags 列表，每条带「去处理」跳转到对应页面。

### 去重
同一信息此前会重复三遍（风险块 / SummaryBlock 的等级徽章 / Action 按钮）：
- 有富回答块时 `SummaryBlock` 只保留「Moneyhelper 的理解」（意图识别），不重复指标与等级。
- 有块时不再渲染 action 按钮（块内已有「查看 →」）。
- 风险块跳过集中度条目（持仓块底部已提示）。

### 上下文条
对话顶部新增一行：`本地数据 · 3 项持仓 · 2 条消息 · 更新于 16:59`。
没有它，回答里的数字缺少可信度锚点，用户不知道助手看的是哪份数据、多久之前。

### 验证
- 前端 111 单测 + 21 e2e 通过；后端 786 通过；
- 截图确认：持仓块可展开走势、收支块分类条形、风险块跳转、上下文条按实际数据渲染。

## [2.9.0] - 2026-10-23（补齐 Skill / Prompt / Plugin / 知识库 + Agent harness 加固）

> 按「设置里该有的四类能力」逐项核对：Skill 已有、Prompt 只读、Plugin 缺失、知识库缺失。
> 补完后 Agent harness 的三个缺口（循环、输出上限、重试）也一并补上。

### 四类能力盘点与补齐

| 能力 | 补齐前 | 现在 |
|---|---|---|
| Skill | 4 个内置 + 自定义可增删、可绑定时 | 不变（已完备） |
| Prompt | `agents/<name>/instructions.md` 文件驱动，**设置页不能改** | 新增「系统提示词」分区：可视化编辑、留空回落默认、4000 字上限、即时生效 |
| Plugin | **缺失**：外部 MCP 服务器只能手改 `backend/data/mcp.json`，格式错一处整份失效 | 新增「插件（MCP）」分区：增删、测试连接、显示已发现工具；URL 凭据打码；写工具仍被禁止 |
| 知识库 | **缺失**：附件只能附在单条消息上，不参与检索 | 新增「知识库」分区：上传文档→切片→BM25 检索→注入 system 消息；可逐个开关、删除 |

### 知识库实现（`app/knowledge.py`）
- 切片：段落优先 + 长段落带重叠滑窗（400 字 / 80 字重叠），避免把句子切断。
- 检索：复用 rank-bm25（与长期记忆同一套中文双字+单字分词），只保留 score > 0 的命中。
- 注入：拼成带文件名的片段，2400 字预算内按得分顺序截断。
- 开关：`knowledge_enabled`（默认 on），关闭后完全不检索。
- 为什么不上向量库：与「本地优先、零外网」冲突（embedding 需外部 API 或几百 MB 本地模型）；
  接口按 retriever 设计，将来换向量实现只需替换 `rank_chunks`。

### Agent harness 加固
- **工具循环检测**：连续 3 次用相同参数调同一工具时中断并告知模型「结果不会变化」。
  此前只有 turn_cap 兜底，要烧满 5 轮才停。
- **输出上限**：工具循环的模型调用补 `max_tokens=2048`，防超长生成拖到超时。
- **重试与超时**：非流式调用补 `num_retries=2` + `timeout=60`（与流式路径对齐）。

### 验证
- 后端 786 通过（新增：MCP 管理 8、知识库纯函数 9、知识库接线 3、循环保护 6）。
- 知识库接线测试断言「入库文档的原文确实出现在 system 消息里」，非入库文档不出现。
- 前端 111 单测 + 21 e2e 通过；设置页 16 个分区逐页截图无报错。

## [2.8.6] - 2026-10-23（修复 Windows exe 启动闪退）

- **Windows exe 双击闪退（Critical，CI 实测复现）**：`run.py` 打印中文横幅时，
  Windows 控制台默认编码是 cp936/cp1252，`UnicodeEncodeError: 'charmap' codec can't
  encode characters` → 未捕获异常 → 进程退出。现在启动时把 stdout/stderr 切成 UTF-8
  并带 `errors="replace"` 兜底。
- 移除 spec 里无效的 `croniter` hidden import（项目未使用该依赖，PyInstaller 报
  `Hidden import 'croniter' not found`，在 CI 中只是警告，但会干扰真实错误定位）。

## [2.8.5] - 2026-10-23（设置页使用逻辑修复）

> 逐个分区走查设置页，修的都是"用户会踩到但不会报错"的逻辑问题。

- **未保存改动静默丢失**：改完设置点「关闭」直接丢弃修改，没有任何提示。
  现在关闭前弹确认（放弃并关闭 / 继续编辑）。
- **访问口令页自相矛盾**：输入框说明"后端 API_TOKEN 相同时才生效"，下面又说
  "未设置时无需口令"，用户填完无从判断是否生效。现在 `/api/health` 返回
  `auth_mode`（token / accounts / local），页面顶部直接显示当前实例的真实鉴权模式，
  并区分「需要口令 / 已启用账号体系 / 本机免登录」三种情况下的操作指引。
- **默认配置只读且无指引**：「Agent 与技能」底部展示默认语言/模型/审批阈值/工具轮次，
  用户看到数值却不知道去哪改。现在每项下方标注实际修改位置。
- **危险操作无区分**：「清空全部历史」与普通按钮同样式。改为危险色描边，
  并把「备份与恢复」独立成段，与危险操作分开。
- 「恢复」按钮文案改为「加载示例数据」，明确它做的是覆盖式载入演示数据。
- 设置页内容区放宽（max-w-5xl → 6xl 并改为 flex 布局），1440 下不再出现右侧大片空白。

### 验证

- 后端 760 通过（新增 3 项 auth_mode 回归）；前端 111 单测 + 21 e2e 通过。
- 设置页 13 个分区逐页截图 + 无 console/page error。

## [2.8.4] - 2026-10-22（设置页左右分段导航 + EXE 图标/版本信息）

### 界面

- **设置页改为真正的左右分段导航**：桌面左侧固定导航栏（三组：基础设置 / AI 与自动化 /
  数据与安全），右侧内容区独立滚动；手机端改为顶部横向分段条（一次一段，单次点击到达），
  替代原先需要两次点击的两层折叠。
- 分段控件与标签在 390px 下不再被挤压换行。

### 打包

- `moneyhelper.exe` 嵌入图标（`backend/app.ico`，7 个尺寸）与版本资源
  （FileVersion / ProductName / FileDescription 来自 `version.py` 单一真源）。
- 实测：`FileVersion 2.8.3`、`ProductName Moneyhelper`，运行首页 200 / API 正常 / MCP 正常。

## [2.8.3] - 2026-10-22（安全审计 + 全维度审查修复 + README 重做）

> 一次产品级审查：安全、可靠性、性能、可维护性、测试有效性、竞品对标。
> 所有发现均附复现路径；修复项均有回归测试。

### 安全（Critical / High）

- **认证绕过（Critical）**：`api_auth` 只在设置了 `API_TOKEN` 时校验，未设置就完全放行；
  租户由 JWT 解析、失败一律归默认租户 0。结果是注册了用户的实例，任何人无令牌即可
  `GET /api/dashboard`、`GET /api/export` 读到全部账本。已复现（返回 200 + 数据）。
  修复：库中已有账号时强制 JWT（共享口令除外），无用户时保持本机免登录。fail-closed。
  回归：`test_no_token_rejected_once_users_exist` + `test_no_token_allowed_when_no_users`。
- **MCP 工具绕过写保护（High）**：模型可见工具已排除写操作，但 `mcp__` 前缀走
  `resolve_mcp_tool` 分支，不受 `WRITE_EXCLUDED` 约束——外部 MCP 服务器若暴露
  记账/下单能力，模型可绕过确定性写分支直接调用。修复：MCP 工具按去前缀后的名字
  比对禁止清单。回归：`test_agent_mcp_guard.py`（9 项）。
- **限流可绕过（Medium）**：限流按 `client.host` 原始字符串建桶，双栈监听下
  `127.0.0.1` 与 `::1` 各拿一份配额。修复：`_normalize_ip` 归一化回环写法。
  回归：`test_rate_limit_ip.py`（6 项）。
- **ECharts XSS（Moderate，GHSA-fgmj-fm8m-jvvx）**：`npm audit` 实测存在，
  升级 echarts 5.5 → 6.1.0，复测 0 vulnerabilities，页面渲染回归通过。

### 界面缺陷（实测发现并修复）

- **图表整块空白（High）**：`useEChart` 的初始化副作用在组件提前 `return null` 时
  跑过一次、`ref` 为 null 就退出；数据到达后容器才出现，但再也不会初始化。
  健康五维雷达、现金流瀑布、支出结构、订阅时间线四个卡片全部受影响。
  修复：deps 变化时若容器存在但实例不存在，补一次 init。
- **订阅时间线不可读**：用气泡大小表达金额，¥2,034 被放大到占半张图、¥18 小到看不见。
  改为横向条形图（长度编码金额），并标出扣款日。
- **命令面板被裁切**：面板高度未随视口约束，最后两个分组被截断；Esc 也无法关闭。
  改为 `max-h: calc(100dvh - 16vh)` + 内部滚动 + Esc 关闭。
- **行情列表每行一条 404**：场外基金（如 110011）没有 K 线，前端仍逐行请求。
  改为按后端同一套规则预判，跳过不支持 K 线的标的。
- **净资产卡布局松散**：环图与明细分列两端、数值贴最右。改为整体限宽 + 固定数值列。
- **持仓页右栏留白**：补「风险提示」卡（直接列出后端算好的 flags）。

### 测试与文档

- 后端 757 通过（新增 17 项回归）；前端 111 单测 + 21 e2e 通过。
- 覆盖率实测：后端行覆盖 81.51%（9388 语句）；前端 53.55%（含未被单测覆盖的 UI 组件）。
- `docs/screenshots/` 全部重拍（旧图是两代之前的界面，与当前 UI 不一致）；
  README 中英双版重写「界面」章节与截图矩阵。
- 新增 `frontend/scripts/readme-shots.mjs`（README 展示图）与 `ui-audit.mjs`（全界面审查截图）。

## [2.8.2] - 2026-10-22（对标股票软件重做三个数据页 + EXE 实打包）

> 用户反馈"界面参考 codex/qoder/zcode、工作台软件和股票软件"，并追问是否打包了 exe。

### 三页重做（借鉴股票/证券软件的信息组织）
- **持仓页**：摘要条 → 集中度超限提示条 → 左「明细表格 + 盈亏贡献条形图」/ 右「集中度 + 行业分布」双栏。
  新增 `PositionContributionCard`：按盈亏绝对值排序的横向条形图，回答"这些钱是哪几只赚/亏出来的"。
- **行情页**：改为股票软件式「列表 + 详情」双栏。左侧自选/持仓表新增「近 60 日」迷你走势列
  （纯 SVG `MiniSparkline`，不引图表库）；右侧 `MarketDetail` 显示选中标的的走势、区间涨跌、
  60 日高/低，并可展开 K 线。
- **记账页**：流水从"日期独占一行"的两行结构改为标准单行表格（日期 / 条目 / 分类 / 金额 / 操作），
  11 条流水一屏看完；去掉固定 320px 内滚动（最后一行会被切一半）。
- **体检页**：评分卡改为「评分 + 状态计数 + 五维进度条」，右侧放结论与「优先处理」清单；
  下方维度卡改两列并补上建议文案（原来 4 张卡在 3 列网格里空一格，且只显示原始 `warn`/`bad`）。
- **总览页净资产卡**：环图与右侧明细两列对齐，环形中心显示资产合计；去掉重复的图表内图例。

### EXE 打包
- 实际执行 `pyinstaller moneyhelper.spec` 产出 **`backend/dist/moneyhelper.exe`（约 150MB）**，
  并实机运行验证：首页 200、`/api/health` 正常、`/mcp` 正常（406 为缺少 Accept 头的规范行为）。
- 说明：此前仓库只有打包脚本、从未真正产出过 exe。本次验证了完整链路。

### 行情可用性修复
- **K 线在部分网络下永远取不到**：`push2his.eastmoney.com` 的 HTTPS 握手会被中间设备重置
  （curl 正常、httpx 被断），但同路径 HTTP 端点可用。`_fetch_kline` 增加 HTTP 回退。

### 验证
- 后端 pytest 741 通过；ruff 通过。
- 前端 tsc 通过；vitest 111 通过；Playwright e2e 21 通过；vite build 通过。
- 桌面/手机/平板 + 亮色/暗色全量截图复核，无 pageerror。

## [2.8.1] - 2026-10-21（界面审查修复：整页财务工作区 + 8 个真实缺陷）

> 逐页截图审查（对话 / 财务五页 / 设置十三区 / 记账五面板 / 弹窗 / 手机 / 平板 / 暗色 / 空库），
> 每个界面都实际点开验证，发现的问题按"影响用户"排序修复。

### 布局：数据页从侧栏抽屉改为整页工作区
- 总览/持仓/行情/记账/体检此前塞在 440px 右侧抽屉里，表格被挤成两列、金额折行。
  改为**整页切换**（左侧导航保持不动，主区按 1200px 居中），对标 opencode / codex 的 section 导航。
- 顶部用页签切换五个子页，当前项下划线高亮；右上「返回问答」回对话。
- 删除 `DataModal.tsx`，新增 `FinancePage.tsx` / `HealthPage.tsx`。

### 修复的真实缺陷
- **命令面板完全错乱**：`cmd-item` 类名没有任何 CSS 定义，所有命令退化成竖排裸文本。
  补齐条目/分组/选中态样式（`index.css`）。
- **命令面板 Esc 关不掉**：只监听了 Ctrl+K，按 Esc 无反应，面板会卡住整屏。
- **K 线弹窗永远空白**：`useEChart` 的初始化副作用在面板关闭时就跑完，ref 还是 null，
  之后再打开不会重新初始化。把图表拆成只在打开后挂载的子组件。
- **行情搜索永远返回空**：东财 suggest 的响应是顶层 `QuotationCodeTable`，
  代码却读 `body["data"]`，所以搜什么都"没找到"。修正解析并抽出可测试的 `_parse_suggest`。
- **「这个月的开销怎么样」被判成闲聊**：`LEDGER_WORDS` 只收「支出」，
  口语「开销/开支/花费」全部漏掉，回答回落成"未接入模型"文案。补词并加回归测试。
- **财务快照卡显示无意义的「—」**：问持仓时后端只查 market，卡片仍渲染 ledger 字段。
  改为按实际拿到的数据渲染格子，展开按钮也指向对应页面。
- **新对话在侧栏留空会话**：每点一次「新对话」就立刻在库里建一条"新会话"。
  改为只切本地临时线程，首条消息发出后才真正建会话（对齐 ChatGPT）。
- **点「新对话」后界面停在旧会话**：先设临时线程再等接口返回，切换滞后。
- **审计日志/日志页被 asyncio DEBUG 刷屏**：Windows 的 Proactor 每建一个事件循环打一行，
  把真告警挤出屏幕。压到 WARNING，并给日志页加「只看问题 / 全部」切换。
- **体检空库显示 0 分**：数据不足时后端返回 score=0 且无维度，界面显示红字 0 分 + 三个空徽章，
  像是体检失败。改为引导态。
- **空库首屏文案**：标题从「我是 Moneyhelper」改为统一的「问你的钱，这里都有答案」，
  副标题按有无数据切换引导语。

### 其他一致性
- 行情自选/持仓列表改为对齐的表格（标的 / 现价 / 涨跌幅 / 操作），移动端退回两行卡片。
- 记账流水改成真正的四列表格行（日期分组头 + 条目 / 分类 / 金额 / 操作），移动端不再重复日期。
- 移动端底部导航「总览」改名「财务」（该入口覆盖五个子页），财务子页也高亮。
- 财务页顶栏保留移动端菜单按钮（原先后返回按钮把菜单挤掉了）。
- 设置页分段控件在 320–390px 不再把「标准/大/特大」压成竖排。
- 体检页评分卡改为评分 + 状态计数 + 五维卡片（原来直接显示 `warn` / `bad` 原始枚举）。
- 新增 `frontend/scripts/ui-audit.mjs`：一条命令拍完桌面/手机/平板所有页面与弹窗。

### 验证
- 后端 pytest 741 通过（新增 4 项：搜索解析 2、口语路由 1、空查询 1）；ruff 通过。
- 前端 tsc 通过；vitest 111 通过；Playwright e2e 21 通过；vite build 通过。
- `ui-audit.mjs` 全量跑完：无 pageerror、无 console error。

## [2.8.0] - 2026-10-21（前端重构：对齐 ChatGPT 的对话界面范式）

> 用户反馈"前端拉垮、不要自己乱做"。本轮不发明设计，按 ChatGPT 已验证的界面结构重排。

### 布局
- 侧栏改为浅灰底（`--sidebar`），主区纯白：只有发送键/焦点态保留品牌绿，交互底色一律中性灰，
  不再整屏泛绿。
- 侧栏结构对齐 ChatGPT：品牌（名称+标语）→「新对话」→ 搜索 → 今天/过去 7 天/更早 分组 →
  底部功能入口（总览/定时产出/财务部门/晨报/设置）。会话项悬停才出重命名/删除。
- 顶栏压成 48px 无分割线工具条：移动端导航 + 品牌，右侧仅语言/明暗/设置三个弱化图标。
- 对话列固定 `48rem` 居中；用户消息改为中性灰圆角气泡（原为绿色），助手消息无容器、
  左侧品牌头像 + 可读宽度正文。
- 空态：品牌标记 + 一句话标题 + 4 个带图标的建议卡（有账本数据时用后端按真实数据生成的建议）。
- 输入器改为 ChatGPT 式圆角容器：附件、文本域、语音、发送同处一框，聚焦时整块抬起。
- 助手操作条（复制/重新生成/下载）移到回答下方，悬停显示。
- 移除右侧常驻 Agent 面板：计划与工具调用在回答内已有内联展示，侧栏只会挤压对话。

### 排版与细节
- 新增 `.md-body` 排版规范：16px / 1.75 行高、标题层级、列表缩进、表格与引用块边界，
  Markdown 回答的阅读密度对齐 ChatGPT。
- 新建会话改为立即切到临时线程（此前会先停在旧会话，需等接口返回才切换）。
- 设置页改为独立全屏页：顶部标题 + 关闭，内容区居中 `max-w-5xl`；桌面侧栏去掉卡片描边。
- 移动抽屉背景统一为侧栏灰，去掉与内容区不一致的卡片白。
- 助手显示名与首屏标题随界面语言切换（英文 Moneyhelper / 中文 Moneyhelper）。
- 删除 `ChatHeader.tsx`、`AgentPanel.tsx` 两个不再使用的组件与相关文案。

### 验证
- `tsc --noEmit` 通过；vitest 111 通过；Playwright e2e 21 通过；`vite build` 通过。
- 1440×900 / 1024×768 / 768×1024 / 390×844 四档截图复核，横向溢出均为 0。

## [2.7.1] - 2026-10-21（专家评审 9 个 P0 全部修复）

> 独立专家评审给出 19/50 打回，逐条修复后复验。

### P0（数据安全 / 功能不可用）

- **迁移备份在 WAL 下是空文件**：`shutil.copy2` 只复制主文件，已提交数据可能全在 `-wal`。
  改用 `sqlite3.Connection.backup()` 生成一致性快照；**备份失败直接中止迁移**（不再"留痕继续"）。
- **迁移非原子**：重建表（DROP+RENAME）无事务，崩溃即永久卡死。整个迁移包进
  `BEGIN IMMEDIATE ... COMMIT`，并新增 `_recover_stale_temp_tables()` 启动清理/恢复遗留临时表。
- **半迁移库永远修不好**：判据从"列是否存在"改为**主键形状**（PRAGMA），
  有 user_id 但主键仍是单列的库能被识别并重建。
- **注册接口必然 500**：passlib 1.7.4 读 `bcrypt.__about__`（bcrypt 5 已移除）导致哈希抛错。
  改为直接用 `bcrypt.hashpw/checkpw`；另修 `_ensure_secret()`（未跑 lifespan 时 JWT secret 为空）。
- **reset 抹掉全实例账本**：`DELETE FROM {t}` 无 WHERE。现在只清当前租户；
  已有用户时未登录调用返回 401。
- **settings / budgets / members 未隔离**：settings 主键改 `(user_id,key)`、
  budgets 改 `(user_id,month,category)`、members 加 `user_id` + `UNIQUE(user_id,username)`；
  `_COMPOSITE_MULTI` 负责旧库重建。
- **备份恢复丢流水**：恢复顺序改为 members → member_loans → transactions；
  `_restore_table` 不再静默 `continue`，失败即抛错整体回滚。
- **编辑 / 合并流水必报错**：多租户改造时补了 SQL 的 `user_id=?` 却漏传实参（6 处）。
- **审计写入提交他人事务**：`add_audit_log` 改为 SAVEPOINT 隔离（与 provenance 一致）。

### 其他

- **CLI 跨事件循环卡死**：读连接池与写连接都绑定事件循环，同一进程连续调用 `asyncio.run`
  会永久等待。读池加 `set_read_pool(False)`（CLI 禁用）、`init_db`/`_read_conn` 检测 loop
  归属、`close_db` 先回滚再带超时关闭；读池的 `mode=ro` 改 `PRAGMA query_only`（WAL 下
  mode=ro 会等写连接 checkpoint）。

### 回归测试

- 新增 `backend/tests/test_p0_regressions.py`（14 项），每条 P0 至少一个用例。
- 全量 737 passed；ruff / tsc / vitest 111 / e2e 21 / mkdocs strict 全绿。

## [2.7.0] - 2026-10-21（可安装性修复 + 多平台产物 + MCP 定时产出）

### 修复（可安装性，实测驱动）

- **`pip install` 出来的包根本跑不起来**：wheel 只含 5 个门面文件（15KB），
  真正的实现在 `backend/app` 下没有被打包；装完 `import moneyhelper.server`
  直接 `ModuleNotFoundError: app`。现配置 `package-dir` 同时安装 `app.*`，
  wheel 变为 320KB / 102 个文件；实测从 `C:/Windows` 目录导入成功、
  `moneyhelper.server.app` 是真实 FastAPI 实例、CLI `--help` 正常。
- **`pyproject.toml` 依赖漂移**：仍引用已删除的 mem0 / chromadb / opentelemetry /
  langchain-litellm，且 `moneyhelper.mcp` 未纳入包列表。已与 requirements 对齐。

### 新增

- **多平台桌面构建工作流** `.github/workflows/desktop.yml`：Windows / macOS / Linux
  三平台矩阵，各自打 PyInstaller 单文件，带"产物能启动并响应健康检查"的冒烟测试，
  tag 触发时自动附加到 Release。
- **MCP 定时产出资源**（Tasks 的可行替代）：
  - `moneyhelper://scheduled-outputs` —— 最近 10 条晨报/技能产出
  - `moneyhelper://scheduler-status` —— 调度状态
  为什么不用 Tasks：mcp 1.30 的 Tasks 仍是 experimental，fastmcp 2.x 未透传；
  而"客户端能拿到定时产出"用 resource 拉取即可满足，服务端仍由 APScheduler 生成。


### 修复（并行稳定性，根因）

- **审计写入破坏事务边界**：`provenance._persist_entry` 原先复用全局唯一写连接并
  `commit`，会把别的协程未完成的多语句事务一并提交。改为在同一连接上用
  `SAVEPOINT` 局部隔离——既不提交外层事务，也不因独立连接在 Windows 上与主连接
  互等而死锁（两种更简单的做法都实测失败过）。
- **进程级活跃成员状态跨用例泄漏**：`_active_member_id` 是模块级全局字典，
  某用例设置后未清理，会让后续用例把流水挂到"别的库里的成员 id"上，
  触发 `FOREIGN KEY constraint failed`。`temp_db` 与 `test_evaluate` 的
  fixture 现在逐用例清零。修复后连续 8 轮并行回归 723 项全绿（此前约每 5–8 轮
  偶发一次）。

### 验证

- 文档站静态校验：`mkdocs.yml` 的 16 个导航条目全部存在，全仓库文档相对链接 0 坏链
  （本机无法访问 pypi，装不了 mkdocs，故用静态校验替代 `mkdocs build --strict`）。

## [2.6.1] - 2026-10-21（流式断流不再伪装成功）

### 修复

- **半截回答被当成完整结果**：`apiStream` 原先只要收到过任意一帧就把连接关闭当作成功
  （`if (got) return`），断流时用户看到的是一段看似完整的文字，实际缺后半段。
  现在以服务端 `done` 终帧作为完成标志；已收到内容但未收到终帧时如实抛错。
- **错误时隐藏已收到的内容**：`ChatMessageBubble` 原先只要有 error 就整块替换成报错行，
  用户刚看到的文字会消失。现在有正文时保留内容，另起一行提示"回答可能不完整"。

### 测试

- 新增 e2e：拦截 `/api/ask` 只发两帧文本后关闭，断言页面既显示已收到的文字、
  也显示不完整提示。这条用例是驱动上述修复的回归护栏。

## [2.6.0] - 2026-10-21（测试真实性整改 + 权限模型 + 适老化 + 桌面端）

### 测试真实性（重点）

审计发现"看起来有测试、实际没验证"的情况，已整改：

- **`test_dept_agent.py` 的 7 个用例 mock 掉了 `agent.run_agent` 本身**，只验证
  "参数被传下去了"，真正的工具循环/参数解析/结果回填从未执行。新增
  `test_agent_real_loop.py`（6 项）：只桩模型 I/O 边界，让 agent 循环与工具实现
  真实跑起来，断言"工具被真实执行、结果被回填、账本确实变了、写工具不可见"。
- **删除 `ImportPanel.tsx` 及其 3 个假测试**：该组件与 `EntryView` 内的同名实现
  重复，实际是死代码；三条用例都在断言"渲染不报错"，其中一条与另一条完全重复。
- **补强 `test_evaluate`**：原先只断言 200，现验证返回结构（month/refreshed_at/
  summary/items）与每条评估项的字段契约。
- 新增语音 hook 测试 5 项（真实分支：不支持时的提示、识别结果写回、停止复位、语言跟随）。
- 迁移类测试加 `xdist_group` 隔离（会切换全局 DB_PATH，必须与其它用例串行）；
  连续 6 轮并行回归稳定在 721 项。

### 权限模型（方案 B）

对比三种方案后选择"严格隔离 + 管理员只读概览"：
- 每个登录用户只能读写自己的租户数据（角色不能越权读明细，有测试证明）。
- 管理员新增两个端点：`/api/auth/users`（账号列表）、`/api/auth/tenants-overview`
  （各租户**条数**概览）。**只给规模，不给金额/名称/流水**——管理员需要知道
  "多少人在用"，不需要知道"张三花了多少钱"；家庭共享由 members 机制承载。
- 非管理员 403、未登录 401，均有测试。

### 适老化

- 新增设置项 `text_scale`（标准/大/特大）与 `high_contrast`，通过根元素
  `data-*` 驱动全局 CSS：字号基准 16 → 18/20px，高对比加深文字与边框。
- 实测：手机宽度（390px）切到特大 + 高对比后仍无横向溢出。
- 语音识别语言改为跟随界面语言（此前硬编码 zh-CN，英文界面也用中文识别）。

### 桌面端（M4）

- 重写 `moneyhelper.spec`：清掉已删除的 mem0/chromadb/alembic/opentelemetry 引用，
  用文件系统递归收集 litellm 子模块 + 整目录收集其非 Python 资源
  （模型价格表、tokenizer）——缺任一项启动即失败，实测踩过。
- `run.py` 修数据目录：打包后默认 `~/.moneyhelper`（此前文档这么写但代码没做）。
- 实测产出 144MB 单文件，启动后健康检查 200、前端完整渲染、写入落盘、MCP 200。

## [2.5.0] - 2026-10-20（家庭账本上界面 + 升级路径实证）

### 新增

- **家庭账本界面**（设置 → 家庭账本）：成员增删、成员间借贷（记录/结清/删除）、
  家庭收支汇总与各成员占比。这套后端能力（12 个端点）此前完全没有前端入口。
- **升级演练脚本** `backend/scripts/upgrade_drill.py`：用旧版 schema 造一个带数据的库，
  再用当前代码打开，验证 12 张表数据完整、复合主键共存、重复启动幂等、旧路径自动搬迁。
- e2e 新增家庭账本全流程（添加成员 → 汇总 → 借贷 → 结清）。

### 安全

- **迁移前自动整库备份**：多租户迁移会重建四张表（DROP + RENAME，无回滚点），
  现在动结构前先复制一份 `<db>.pre-mt-<时间戳>`。备份失败只告警不阻断，但一定留痕。
- 迁移幂等有测试兜底：已迁移的库再次启动不会再产生备份。

### 验证

- 升级演练 ALL PASSED（旧库 12 张表 → 迁移后条数一致）。
- 迁移备份实测：`.pre-mt-*` 文件内容为迁移前状态（无 user_id、数据完整）。

## [2.4.3] - 2026-10-20（溯源链上界面）

### 新增

- **溯源链界面**（设置 → 数据与安全 → 溯源链）：把后端已有的 `/api/provenance` 接到前端。
  可按实体类型与 ID 过滤，逐条展开查看改动前/后快照，回答"这个数字是谁在什么时候改的"。
  此前该能力只有接口、界面上完全看不到——而这正是产品宣称的"数字可对质"卖点。
- 接口测试 2 项：写入产生溯源记录、按类型过滤、单条详情 404。

## [2.4.2] - 2026-10-20（Docker 数据持久化修复 + 实测验证）

### 修复（P0）

- **容器重建丢账本**：代码默认把库写在 `backend/app/data`，而 Dockerfile 的 VOLUME 与
  compose 挂的是 `backend/data`。实测确认：容器内写入的数据落在卷外，`docker rm` 即丢。
  现在库 / 备份 / LangGraph checkpoint 统一由 `MONEYHELPER_DATA_DIR` 决定（默认 `backend/data`），
  镜像内置 `/app/backend/data`，与数据卷一致。
- **旧数据自动迁移**：升级后首次启动若新位置无库、旧位置有库，自动搬移（连带 `-wal` / `-shm`，
  避免 WAL 中已提交事务丢失）。显式设置 `MONEYHELPER_DB_PATH` 时不猜。
- **备份与 checkpoint 同目录**：`BACKUP_DIR` 与 `agent_checkpoints.db` 一并跟随数据目录，
  不再散落在代码目录里。

### 验证（本轮实际执行）

- Docker 实机构建 + 运行：健康检查 `healthy`、首页 200、`/mcp` 200、以 uid 1000 非 root 运行。
- 容器写入数据 → `docker rm` → 重建 → 数据仍在（此前会丢）。
- 部门工单白名单补端到端测试：模型实际收到的工具面被收窄到工单声明的那一个。

### 文档

- `docs/planning/` 九份规划文档统一加「归档说明」：标明记录的是当时决策过程，
  当前状态以 PROGRESS 与代码为准（文中 mem0/规则引擎/react_agent 等已移除）。
- PROGRESS 里程碑校准：M2 95%、M3 100%（白名单已生效）、M4 60%（Docker 已验证）。

## [2.4.1] - 2026-10-20（关键端点测试补全 + 性能与超时）

### 新增

- **关键端点 HTTP 测试**（10 项）：`/api/confirm` 的一次性 token 语义（重复确认必须 409、写操作只发生一次）、附件上传/删除/类型校验、审计与日志列表。

### 修复

- **收尾请求不再拖死整次问答**：工具轮次用尽后本应基于已有结果成文，但此前该请求无超时预算，网关抖动时会挂到 120s。现收紧到 20s（外层 25s 兜底），超时立即走确定性模板——实测网关 504 时 1.1 秒内给出降级回答。
- **LLM 客户端指纹包含 api_key**：此前只比对模型名与端点，用户在设置页换密钥后仍复用旧 client，表现为"改了 key 仍 401，重启才好"。现用密钥哈希前 8 位参与指纹。

### 性能

- **MCP 工具发现加 30s 缓存**：每次问答都重新握手并 list_tools，实测拉长首 token 时间。缓存键包含配置指纹，换配置立即失效。

### 清理

- 删除与 `manifest.webmanifest` 逐字节相同的 `manifest.json`，同步更新 Service Worker 预缓存清单。

## [2.4.0] - 2026-10-20（完整多租户 + 遗留缺陷收口）

> 定位：一个实例支持多个独立账本，且历史数据可平滑升级。

### 新增

- **完整多租户隔离**：业务表新增 `user_id` 维度，JWT 登录用户各自拥有独立数据。
  - 四类"业务字段作主键"的表（持仓 `symbol`、订阅/负债/目标 `name`、自选 `symbol`）改为 `(user_id, 原主键)` 复合主键——两人都持有「茅台」或都有「买房」目标时不再互相覆盖。
  - `sessions.thread_id` 的全局唯一约束改为 `(user_id, thread_id)`；`conversation_summary` 同理。
  - 所有读写按请求上下文中的租户过滤（`app/db/tenant.py` 的 ContextVar），未登录请求落在默认租户 0。
  - 备份/恢复按租户隔离：恢复只清当前用户的数据，绝不抹掉别人的账本。
  - 自动迁移：启动时检测旧库并就地升级（补列、重建复合主键表、回填历史数据到默认租户），幂等可重跑。
- **租户覆盖护栏**：`backend/scripts/check_tenant_coverage.py` 静态扫描数据层 SQL，任何漏加 `user_id` 的查询都会报错；确需跨租户的维护操作须显式标注 `# tenant: allow`。
- **隔离测试**：数据层 7 项 + HTTP 端到端 4 项（两个 JWT 用户的持仓/流水/目标互不可见）。

### 修复

- **健康分统一口径**：`analysis.health_check` 改用五维加权（与 `calculations/health.py` 一致），并补上 `grade` 字段（呈批件此前一直显示"得分 X（—）"）。
- **部门工单白名单生效**：执行阶段按 `order.tools_allowed` 收窄工具面，LLM 派工的"只给两个工具"约束不再是空话。
- **MCP 清仓接入审批**：`shares=0`（清仓）此前算成 0 元永不触发审批，现按持仓市值兜底，清仓这种最不可逆的操作必须确认。
- **测试并行稳定**：`test_evaluate` 的临时库 fixture 未先关闭旧连接，共享默认库时会串数据；补 `close_db()`。
- **测试 JWT 密钥固定**：避免每次导入生成随机 secret 导致同轮测试签发/校验不一致。

## [2.3.0] - 2026-10-20（可用性总修：工具链路、部署、响应式、跨平台）

> 定位：把"能跑"变成"跑对"。本轮以实际运行验证为准，修复了会让核心能力整体失效的缺陷。

### 修复（P0）

- **工具调用整体失效**：LiteLLM 1.106 在带 `tools` 时会导入其内置 MCP 网关，该模块依赖 mcp>=2 才有的 `CacheableResult`，而项目锁定 mcp 1.30（fastmcp 2.x 要求 <2.0）。表现为任何 function calling 直接 ImportError，模型永远拿不到工具。现在显式传 `_skip_mcp_handler=True` 绕开这条未使用的分支。
- **前端静态托管被遮蔽**：MCP 子应用曾 `Mount("/")`，拦截所有未匹配请求，单端口部署时 `/` 与 `/index.html` 返回 503。改为只挂 `/mcp`，并新增精确路径路由，使 `/mcp` 与 `/mcp/` 都直达（不再 307）。
- **`/mcp` 鉴权与来源校验**：改为复用主应用同一套判定（口令 + 本机/内网来源 + Host/Origin 白名单），消除"主站有防护、MCP 侧裸奔"的第二信任边界。
- **MCP 批量导入 100% 失败**：`mcp_server.py` 中 `from ..csvimport` 越界相对导入，改为 `from .csvimport`。
- **设置页无法保存**：`saveMutate` 从未被调用，月收入/应急目标/储蓄率/晨报时间只改本地 state。新增底部保存栏（含未保存提示与放弃改动）。
- **首屏 hooks 顺序违规**：`App.tsx` 在部分 hooks 之间条件 return 登录页，已注册实例且无 token 时会白屏。条件 return 移到全部 hooks 之后。
- **依赖不可解**：`langgraph` 与 `langchain-core<0.4` 约束互斥；移除重复的 `react_agent`（官方 ReAct 包装）后统一走 `agent.run_agent`，依赖树恢复可解。
- **Docker 数据路径退化**：compose 注入空串导致 `MONEYHELPER_DB_PATH=""`，`Path("")` 解析为当前目录。路径解析改为忽略空值并展开相对路径；compose 不再传该变量。
- **`.env` 泄密路径**：一键脚本把含密钥的 `.env` 写到仓库根但未被忽略，现已在 `.gitignore` 覆盖根目录 `.env`。

### 修复（P1）

- **确认接口可重复执行**：新增 `claim_pending_action` 原子抢占（条件 UPDATE + rowcount 校验），并发/重放只有一方能执行；图内与降级路径都改用它。
- **成员删除外键失败**：改为先删 `member_loans` 再删 `members`，并包在事务里。
- **撤回流水外键失败**：`owner_id` 为空时保持 NULL，不再写成 0。
- **备份不完整**：导出/恢复补齐成员、借贷、自选、溯源、审计五类数据；流水恢复保留 `owner_id`/`is_shared`；格式版本升到 3（兼容读 v2）。
- **关闭晨报连带关掉订阅巡检**：两者解耦，巡检始终注册。
- **收益率口径**：简单收益率只把非工资性流入算作追加本金；XIRR 改为"成本投入 → 当前市值"两笔现金流，不再把生活收支混进投资收益。
- **附件上传必然 400**：前端不再对 FormData 强制注入 JSON Content-Type；后端校验 multipart 并拒绝 PDF（明确告知，而不是把二进制当文本）。
- **财务快照卡恒为空**：字段名修正为 `total_market_value`，储蓄率不再重复乘 100。
- **收件箱请求循环**：`markAllRead` 改用 ref 读取最新列表，回调身份稳定，不再触发 effect 反复请求。
- **Service Worker 永不更新**：构建脚本改为按内容哈希替换 `CACHE` 常量，并可幂等重跑。
- **行情下跌不显示跌幅**：涨跌额/涨跌幅改用允许负数的解析器。
- **`/api/health-check` 免鉴权**：从白名单移除（会输出财务体检结论）。
- **工具层设置键不一致**：补 `lang` 白名单，`morning_report_time` 归一为 `report_time` 并触发调度重排。

### 变更

- **长记忆改为纯本地**：移除 mem0 + chromadb（其 embedder 默认走 OpenAI，记忆内容会离开本机），改用本地 BM25 检索 `user_memory`，接口 `remember/recall` 不变。
- **删除未接线的规则引擎**：`rules.py` / `settings_rules.py` 全仓无调用，连同测试一并移除。
- **删除 11 个未使用 UI 组件与 7 个 Radix 依赖**。
- **可观测性改为零依赖**：移除 OpenTelemetry/Phoenix 依赖，改用标准库记录 LLM/工具耗时，`/api/metrics` 输出平均值/峰值/次数。
- **响应式**：侧栏与数据面板支持拖拽调宽（持久化、双击复位）；手机端新增底部导航；设置页在窄屏按三组折叠；数据面板在 xl 断点才挤占主区，消除 768–1279 的半遮挡；面板补齐焦点陷阱与焦点归还。
- **首屏体积**：Dashboard/部门面板/收件箱面板改为懒加载，主包 581KB → 453KB。

### 跨平台

- `scripts/dev.sh`、`scripts/lint.sh`、`scripts/e2e-backend.sh`、`deploy/one-click.sh` 自动探测 `Scripts/python.exe` 与 `bin/python`，Python 命令按 `python3 → python → py` 回退。
- `start.bat` 支持 `--prod`，自动建 venv 与装依赖；`.gitattributes` 固定 `.bat` 为 CRLF、`.sh` 为 LF。

## [1.4.0] - 2026-10-07（安全加固 + 前端渲染修复 + 测试覆盖提升 + 订阅/撤回/预算）

> 定位：安全漏洞全面修复；空白页根因治理；CI 真正跑测试；订阅到期巡检+撤回面板+预算/订阅卡片落地。

### 安全修复

- **P0 `/mcp` 鉴权绕过**：`mount_to_app` 新增 `_McpAuthGuard`（`BaseHTTPMiddleware`），对 `/mcp` 路径强制校验 `API_TOKEN`，关闭"挂载 ASGI 子应用绕过主中间件链"的缺口
- **P0 MCP 工具命名隔离**：外部 MCP 工具统一加 `mcp__` 前缀，防止与内置财务工具命名冲突及 prompt injection 误调用
- **P0 SQL LIKE 通配符注入**（`db.search_runs`）：转义 `%` / `_` / `\`，加 `ESCAPE '\'` 子句，杜绝用户输入被当通配符引发全表扫描
- **P1 备份口令 SSE 泄漏**：`tool_backup_now` 返回文本不再含明文口令，口令仅通过独立 `passphrase` 字段一次性传递
- **P1 登录限流分布式爆破**：`auth.login()` 注入 `FastAPI Request`；支持 `X-Forwarded-For` 取真实 IP；额外按用户名限流
- **P1 `ai_enabled` 工具层拒绝**：从 `SETTING_KEYS_ALLOWED` 移除 `ai_enabled`，防止模型静默关闭 AI 功能
- **P1 LLM 配置读取静默吞异常**：`llm._config()` DB 失败改为 `_log.warning`，区分"未接入"与"配置损坏"

### 前端修复

- **白屏根因**：`main.tsx` 中 `I18nProvider` 提升至 `ErrorBoundary` 外层，消除 `useI18n()` 在 Provider 外 throw 导致整树崩溃

### 工程化

- **CI/CD**：`.github/workflows/ci.yml` 后端段新增 `pytest` 运行（289 用例），前端段新增 `vitest run`（31 用例），CI 真正成为质量门禁
- **文档**：`CHANGELOG` 版本降序重排；中英文 README 版本号统一；`CONTRIBUTING.md` 端口号修正；删"AI生成"残留标记
- **Git**：移除 remote URL 中的 PAT 凭据明文

### 来自 1.3.x/1.2.x（保留条目）

- **订阅到期巡检**：`app.scheduler.subs_due_check` CronTrigger Asia/Shanghai，7 天窗口，月度幂等去重写入 `user_memory`
- **通用撤销面板**：`CommandPalette`（Cmd+K）撤销分组，`POST /api/undo/{record_id}` 撤回
- **Dashboard 预算卡**（`BudgetCard`）三档配色 + 红色超支徽标 + 分类进度行 + 无预算引导
- **订阅待缴卡**（`SubscriptionsCard`）前端纯 hook 计算 7 天内到期项；今日红/3 天黄
- **BudgetSection 实时预览**：分类输入即时渲染堆叠进度条，溢出红提示
- **新增端点**：`GET /api/subscriptions` + `GET /api/undoables` + `POST /api/undo/{record_id}` + `DELETE /api/memory?kind=`

## [1.3.0] - 2026-10-05（撤回 + 规则引擎 + 限流 + 前端单测）

> 定位：让应用在「可用」之上进一步「可逆、可自治、可回归」——写错能撤回、分类能自学习、接口能被保护、前端能被单测约束。

### 新增

- **SQLite 快照式 undo**：每笔写交易/持仓/负债/订阅落库前 `_record_snapshot`，撤回时 `_restore_from_snapshot` 还原。单条 + 批量撤回，零新依赖
- **JSON DSL 分类规则引擎**（`backend/app/rules.py`）：`desc_contains`/`desc_regex`/`category_is`/`amount_min`/`amount_max`，priority 数字大者优先，命中即短路
- **in-memory 滑动窗口 API 限流**：200 次/分钟/IP，429 + `Retry-After`；`/api/health` 与 `/api/metrics` 不计。绕过 slowapi 依赖
- **vitest + RTL + jsdom 前端单测**：覆盖 `i18n`/`store`/`AlertBanner` = 16 项

### 工程化

- 后端 282 用例全绿；前端 16 用例全绿
- Playwright 11 项 e2e（smoke×5 + chat×2 + data×4）在位
- `test_rate_limit.py` 4 项专项测限流行为

## [1.2.1] - 2026-10-05（去自研发化 + 前端安全/性能加固 + e2e 补齐）

> 定位：消除重复造轮子；收紧前端安全与性能基线；补齐端到端测试短板。

### 重构

- backend/mcp_client.py：自研 JSON-RPC + StreamableHTTP 帧重试移除，改用官方 `mcp.ClientSession` + `streamable_http_client`
- backend/db.py memory_retrieve：手写 Okapi BM25 换为 `rank_bm25.BM25L`；保留中文二元组分词

### 安全

- ReactMarkdown 输出过 `rehype-sanitize` 阻断脚本注入
- DataSection.importBackup：探测明文/加密备份，差异化提示

### 性能

- FinishedMessages 消息虚拟化窗口，长会话 DOM 节点下降约 10 倍
- build：esbuild `pure: [console.log/debug/info]` 剔除生产 console

### 依赖

- + `mcp>=1.0,<2` / `rank-bm25>=0.2,<1` (backend)
- + `rehype-sanitize` / `@playwright/test@1.63.0` (frontend)

### 测试

- Playwright 端到端 11 项冒烟 + 问答 + 功能页

## [1.2.0] - 2026-10-05（Agent 智能体升版）

> 定位：Agent 路线图 P0/P1/P2 全部落地，真实模型端到端联调与质量安全收尾。

### 新增

- **Agent P0**：长会话摘要压缩；模型点亮/可用性探测 + 自动降级
- **Agent P1**：记忆分层（会话/长期/经验）+ BM25 语义检索 + 经验库反思 + 主动遗忘
- **Agent P2**：多 Agent 编排（supervisor → 财务/通用/记忆）；审计日志；MCP 客户端；附件上传
- 真实 AI 端到端联调 + 压力测试（20 并发写 / 15 混合读写 / 极端输入全 422）

### 修复

- 空库 agent 降级误报「总市值 0」→ 改走「还没有录入」引导
- conftest 注入 `_no_real_llm`，全量 5–6 分钟降到 42.8s

### 工程化

- 后端 269 用例全绿（42.8s）、覆盖率 77%（核心模块 90%+）
- 前端生产构建通过

## [1.0.0] - 2026-10-01（正式版）

> 定位：**本地运行 × 云端能力**。对话界面中枢；数据 100% 本地存储；国产 AI 端点。

### 新增

- 5 页签投资者心智前端；17 个 agent 工具；财务目标/长期记忆/体检（5 维度）+ 晨报
- PBKDF2 + Fernet 加密备份（口令一次性展示）；行情三级降级；空库首启引导
- 双语 UI + 高度自定义（默认首页/涨跌色/语言/轮询…）

### 修复

- 理财咨询句不被记账劫持；6 位代码买入不错记支出；晨报递归修复
- 安全：agent 模式只暴露读类工具（7 个写工具从模型侧移除）；`tool_set_setting` 白名单

### 工程化

- 182 测试全绿；覆盖率 75%+
- 开源化：中英文 README + 真实截图 + SEO + docs 五件套

## [0.9.0] - 2026-09（投资者心智重构 + 工作流）

- 5 页签导航、指数条、持仓分组 + 集中度风控、行情自选/搜索/K 线、17 个 agent 工具

## [0.8.0] - 2026-09（目标 · 记忆 · 体检）

- 财务目标、长期记忆、5 维度体检；对话中"记住…"直存

## [0.7.0] - 2026-09（LangGraph 单路径）

- LangGraph 图成为唯一执行路径；React 19 / Vite 7 / Tailwind 4

## [0.6.0] - 2026-09（Agent 升级）

- 真实 agent 工具循环、K 线、备份/恢复、Docker、一键启动

## [0.5.0] - 2026-09

- 预算、记账、CSV 导入、PWA、会话搜索、AI 问答、品牌系统

## [Unreleased]

（暂无未发布变更）

