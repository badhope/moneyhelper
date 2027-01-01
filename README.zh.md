<p align="center">
  <img src="docs/branding/logo.png" width="104" alt="MoneyHelper logo" />
</p>

<h1 align="center">MoneyHelper</h1>

<p align="center">
  <strong>记一笔，问一句。本地优先的 AI 财务部门。</strong><br/>
  一句话进来，一本能审计的账出去。
</p>

<p align="center">
  <a href="https://github.com/badhope/moneyhelper/releases"><img src="https://img.shields.io/badge/version-4.28.0-0a7b68" alt="Version 4.28.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22a06b" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/self--hosted-local--first-0a7b68" alt="自托管 · 本地优先" />
  <img src="https://img.shields.io/badge/MCP-ready-f0a020" alt="MCP ready" />
  <a href="https://github.com/badhope/moneyhelper/actions/workflows/ci.yml"><img src="https://github.com/badhope/moneyhelper/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh.md">简体中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a> ·
  <a href="README.es.md">Español</a>
</p>

<p align="center">
  <img src="docs/branding/demo.gif" width="860" alt="MoneyHelper 演示：总览、命令面板、XLSX 导入预览" />
  <br/>
  <em>真实应用、真实浏览器：总览 → 命令面板 → XLSX 导入预览。</em>
</p>

---

## 为什么是 MoneyHelper

绝大多数“AI 财务”产品让模型来编数字，而财务恰恰最不能靠发挥。

MoneyHelper 把分工反过来：**确定性计算引擎算出每一个数字，模型只负责把结果讲清楚。** 数据不够时接口返回 `null` 并说明原因，而不是给一个“看起来合理”的数。每个数字都带来源记录——调了哪个工具、传了什么参数、走了哪段代码。

| | |
|---|---|
| **个人财务，一句话记多笔** | `午餐 45 打车 28` 是两笔账，不是一笔。原生导入微信、支付宝、银行 CSV、Excel（`.xlsx`）、PDF 对账单与发票（含 OFD），持仓、TWR / XIRR / 最大回撤、目标、负债、订阅、预算与回测都落在同一本账里。 |
| **真正的企业 ERP** | 多租户、复式总账、期间、凭证、试算平衡；采购单 → 收货 → 应付 → 三单匹配 → 付款；销售发票、贷项通知单、循环发票，多币种与汇兑损益；银行对账、预算与资金计划、管理口径多主体合并、税务核对包与月结清单。 |
| **自动化，但每一步都留痕** | 定时月结、周期导入、异常扫描、每日晨报。工作流记录每一步；失败进入死信告警并可重放；审计哈希链记录谁改了什么；写操作必须人工确认。 |
| **本地优先，天生为 Agent 准备** | SQLite 存在自己机器上：不要账号、不上报遥测、不走云端往返。支持手机遥控、备份恢复、MCP 接入 Claude / Codex / 任意 MCP 客户端，提示词、工具与系统访问都有管理员硬护栏。 |

<p align="center">
  <img src="docs/branding/overview.png" width="100%" alt="总览：净资产、集中度风险、优先动作与资产调优" />
</p>
<p align="center">
  <img src="docs/branding/import.png" width="49%" alt="XLSX 导入预览与解析出的流水" />
  <img src="docs/branding/command-palette.png" width="49%" alt="键盘可达的命令面板" />
</p>
<p align="center">
  <img src="docs/branding/procurement.png" width="49%" alt="采购应付与三单匹配" />
  <img src="docs/branding/month-end.png" width="49%" alt="月度结账清单与服务端共享进度" />
</p>

---

## 里面有什么

- **个人财务**：一句话记账；CSV / Excel（`.xlsx`）/ PDF / OFD 发票导入；组合分析（TWR、XIRR、最大回撤、基准对比）；多源行情降级；再平衡与回测；资产调优候选；目标、负债、订阅、信封预算。
- **企业 ERP**：复式总账；报销申请人与审批人分离；采购与三单匹配；销售发票 / 贷项通知单 / 循环发票；多币种与汇兑重估；银行对账；预算与资金计划；管理口径合并报表；税费计算（增值税 / 企业所得税 / 个税 / 工资核算）与版本化 YAML 参数 + DAG 求值；外部协同交接包；按租户共享的月结清单。
- **AI 与自动化**：LangGraph 调度器；带溯源的确定性工具注册表；MCP 服务；定时工作流；死信队列与重放；OpenLineage 血缘事件；LLM 调用 / 成本 / 延迟观测；promptfoo 评测集导出。
- **4.28.0 质量基线**：后端 **2328 passed**；前端 **49 文件 289 passed**；`tsc` 0 错；生产构建成功；真实浏览器 E2E（全页面可达 + XLSX / 命令面板 / 月结流程）通过；ruff 全绿；`pip-audit` / `npm audit` 0 已知漏洞；OpenAPI **561** 个操作。

**明确不做：** 不接实盘交易，不代税局申报或划款，不出法定审计意见，不把预测包装成事实，不静默失败。边界审计见 [docs/FUNCTION-AUDIT-4.16.46.md](docs/FUNCTION-AUDIT-4.16.46.md)。

---

## 60 秒上手

```bash
# Docker — http://localhost:8787
docker compose up -d

# 或从源码启动（Python 3.10+、Node 20.19+）— http://localhost:8788
scripts/dev.sh --prod

# 命令行
pip install -e .
moneyhelper add "午餐 45 打车 28"
```

桌面安装包（Linux `.deb` / AppImage、Windows NSIS、macOS `.app`）见 **[Releases](https://github.com/badhope/moneyhelper/releases)**。数据全部落在本地 SQLite：不要账号，不上报遥测。

```bash
# 自己验一遍
bash scripts/verify-all.sh                 # 静态守卫 + 后端 + 前端 + 构建
bash scripts/verify-all.sh --with-e2e      # + Playwright：每个页面、每个设置分区
```

---

## 架构

```mermaid
flowchart LR
  UI[React + Vite] --> API[FastAPI]
  API --> CALC[calculations<br/>纯函数]
  API --> DB[(SQLite)]
  API --> AGENT[LangGraph 调度器]
  AGENT --> TOOLS[工具注册表]
  TOOLS --> CALC
  AGENT --> LLM[LiteLLM<br/>OpenAI / Anthropic / DeepSeek / Qwen]
  API --> MCP[MCP server]
  MCP --> CALC
```

```
backend/app/
  calculations/    确定性计算引擎——无 I/O，可独立测试
  routes/          HTTP 层：只做参数清洗与组装
  db/              按领域拆分的 SQLite 访问、迁移、撤销快照
  import_parsers/  微信 / 支付宝 / CSV / XLSX / PDF / OFD 解析
  agents/          调度器 + 记账 + 组合 + 研究
moneyhelper/       稳定门面包（core / server / cli / mcp）
frontend/src/      React UI，按需懒加载
```

更多：[架构](docs/architecture.md) · [模块地图](docs/module-map.md) · [MCP 指南](docs/mcp-guide.md) · [命令行](docs/cli.md) · [部署](docs/DEPLOY.md) · [更新日志](CHANGELOG.md)

---

## 文档与社区

| | |
|---|---|
| [docs/index.md](docs/index.md) | 文档地图 |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | 本地开发与约定 |
| [docs/DEPLOY.md](docs/DEPLOY.md) | 部署与配置 |
| [CHANGELOG.md](CHANGELOG.md) | 4.28.0 发布说明 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 参与贡献 |
| [SECURITY.md](SECURITY.md) | 安全策略 |

**其他语言：** [English](README.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

MIT License · 写给想让账真正对得上的人。
