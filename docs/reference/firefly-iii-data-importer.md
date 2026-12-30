# firefly-iii/data-importer 对标笔记

> 2026-12-30 · 参考仓：`reference/firefly-iii-data-importer`（firefly-iii/data-importer，commit `9b9473f`，`--depth 1`）
> 许可证：AGPL-3.0 —— **只学列映射与去重做法，不搬代码**
> 技术栈：PHP 8 + Laravel（独立导入服务，通过 Firefly III REST API 写入，不引入我们的技术栈）

## 1. 它是什么

Firefly III 的独立导入工具（Web UI + CLI）：配置连接、上传 CSV/银行对账单文件、把表头列
映射到「角色（role）」、预处理成交易行，再 `POST /api/v1/transactions` 写入 Firefly III。
另支持 Nordigen / GoCardless、EnableBanking、SimpleFIN、Camt.053、CSV 等来源。

## 2. 读过的关键文件

| 文件 | 要点 |
|---|---|
| `config/csv.php` | 分隔符表（`,` `;` `\t`）、`classic_roles`（`date-transaction` / `sepa-*` / `internal-reference` 等列角色）、`transaction_tasks` 转换流水线（Amount → Tags → Currency → Accounts → PositiveAmount → EmptyDescription → EmptyAccounts） |
| `app/Services/CSV/Conversion/Routine/CSVFileProcessor.php` | 逐行 `trim` 清洗；`removeDuplicateLines()`：对整行 JSON 做 `sha256` 去重，重复行记 warning 跳过（`ignore_duplicate_lines` 开关） |
| `app/Services/CSV/Roles/RoleService.php` | 表头识别（`isHeaders=false` 时生成 `Column #N`）；按列取值样例猜角色；伪标识（无 internal reference 时把关键列拼接后 `substr(sha256, 0, 8)` 当行指纹） |
| `app/Services/CSV/Conversion/Routine/LineProcessor.php` | 无内部流水号时用 `sha256(拼接值)` 前 8 位当 `internal_reference`（行级唯一指纹，防重复导入） |
| `app/Services/CSV/Conversion/Routine/ColumnValueConverter.php` | 写交易时带 `error_if_duplicate_hash`：是否忽略重复交易由配置决定 |
| `app/Services/CSV/Conversion/Task/PositiveAmount.php` 等 | 任务流水线：金额转正、外币金额、补空描述/空账户 |
| `app/Http/Controllers/Import/DuplicateCheckController.php` | 账户重名实时查重（AJAX） |
| `app/Services/Shared/Configuration/Configuration.php` | `isIgnoreDuplicateLines()` / `isIgnoreDuplicateTransactions()` 配置真源 |

## 3. 我们可以学、也确实补上的（B-02）

| data-importer 做法 | MoneyHelper 落地 | 比它多的地方 |
|---|---|---|
| 分隔符选择（comma / semicolon / tab） | `csvimport.parse_csv` 自动嗅探 `, ; \t \|`（`csv.Sniffer`），切出来只有 1 列时回落逗号重切；预览返回 `delimiter` | 自动识别，无需用户手选；竖线 `\|` 也支持 |
| 列角色识别（date / amount / description / type / currency …） | `detect_mapping` 扩展到 7 个列位：`date / amount / type / desc / debit / credit / currency`；中文表头优先 + 英文表头兜底（`Posting Date`、`Amount`、`Description`、`Currency`…） | 表头关键词 + 中英文双语；类型列先认，避免「收入/支出」类型列被当成金额列 |
| 借贷分列（借记/贷记两列，或支出/收入两列） | `build_rows`：金额列空/无金额列时回退 `debit`→支出、`credit`→收入 | 中文银行流水「借方发生额 / 贷方发生额」「支出 / 收入」直接认 |
| 币种列（`Currency` role） | `csvimport` 新增 `currency` 列识别 → 行带 `currency`（ISO 或 美元/人民币等中文别名）→ 提交导入按 B-01 多币种汇率折算基准币 | 与多币种（B-01）打通：导入外币账单自动换算，缺汇率整批 400 可读 |
| 文件内重复行（`removeDuplicateLines`，sha256 整行） | `build_rows(drop_duplicate_lines=True)` 默认按 `日期+金额+名称+币种` 去重，skip 原因写明「文件内重复行（同第 N 行）」；可传 `drop_duplicate_lines=false` 关掉 | 同时返回 skip 原因列表；api 可选择保留真实重复消费 |
| 重复导入防护（`ignore_duplicate_transactions` / `error_if_duplicate_hash`） | `/api/import/generic` 预览标 `duplicate: true` 并返回 `duplicates` 计数（对比库内已有 + 同批重复）；`/api/import/commit` 默认 `on_duplicate=skip` 跳过重复并返回 `skipped_duplicates`，`on_duplicate=error` 直接 409 拒绝；非法值 400 | 外币行按换算后的基准币金额参与去重；重复判定带币种 |
| 导入配置持久化 | 新增 `import_presets` 表 + `GET/POST/DELETE /api/import/presets`（同名覆盖）；`/api/import/generic` 接受 `mapping` 覆盖自动识别；设置页之外的记账页导入面板可下拉套用预设、预览后「存为预设」 | 预设直接复用同一套 mapping 结构（date/amount/type/desc/debit/credit/currency + delimiter） |

## 4. 明确不学 / 不做

- 不引入 PHP/Laravel 整套导入服务与 Web 安装向导（我们已有 FastAPI 导入路由）。
- 不做 Akahu / Nordigen / EnableBanking / Nordigen / SimpleFIN / Camt / Spectre 等境外银行直连（合规与国内不可用；国内账单走 CSV/PDF/平台账单解析）。
- 不照搬其「逐列手工配置 20+ SEPA 角色」的复杂 UI：我们用「自动识别 + 可选预设覆盖」两层。

## 5. 证据

- 代码：`app/csvimport.py`、`app/routes/ledger_imports.py`、`app/db/import_presets.py`、`app/db/schema_import_presets.py`、`frontend/src/components/EntryView.tsx`
- 测试：`backend/tests/test_import_presets.py` 7 条（分隔符、借贷分列+币种列+英文表头、文件内重复、重复标记与 skip/error 409、预设 CRUD 与套用）
- 截图：`out/shots/import-preview.png`（疑似重复计数、行内「重复」标记、映射预设下拉、存为预设）
- 路由快照：`docs/openapi-routes.snapshot.json` 469 → 472 条（+3 预设端点）