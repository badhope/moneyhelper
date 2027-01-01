<p align="center">
  <img src="docs/branding/logo.png" width="104" alt="MoneyHelper logo" />
</p>

<h1 align="center">MoneyHelper</h1>

<p align="center">
  <strong>Local-first AI finance department.</strong><br/>
  One sentence in, audited books out.
</p>

<p align="center">
  <a href="https://github.com/badhope/moneyhelper/releases"><img src="https://img.shields.io/badge/version-4.28.0-0a7b68" alt="Version 4.28.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22a06b" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/self--hosted-local--first-0a7b68" alt="Self-hosted, local-first" />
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
  <img src="docs/branding/demo.gif" width="860" alt="MoneyHelper demo: overview, command palette, XLSX import preview" />
  <br/>
  <em>Real app, real browser: overview → command palette → XLSX import preview.</em>
</p>

---

## Why MoneyHelper

Most “AI finance” tools ask the model to make up the numbers. Finance is the one place where that is unacceptable.

MoneyHelper flips the split: **a deterministic calculation engine produces every number, and the model only phrases the answer.** Where the data is too thin, the API returns `null` with a reason instead of a plausible-looking figure. Every figure carries provenance — which tool, which arguments, which code path.

| | |
|---|---|
| **Personal finance, one sentence at a time** | `lunch 45, taxi 28` becomes two entries. Import WeChat Pay / Alipay / bank CSV / XLSX / PDF statements / invoices (OFD included), track positions, TWR / XIRR / drawdown, goals, debts, subscriptions, budgets and backtests in the same ledger. |
| **A real enterprise ERP** | Multi-tenant, double-entry GL, periods, vouchers, trial balance, procurement → receipt → payable → three-way match → payment, sales invoices with multi-currency & FX gain/loss, bank reconciliation, budgets & cash plans, multi-entity consolidation, tax worksheet & month-end close. |
| **Automation that leaves receipts** | Scheduled month-end close, recurring imports, anomaly scans and morning digests. Workflows record every step; failures become dead-letter alerts with replay; the audit hash chain records who changed what; write actions require human confirmation. |
| **Private by default, agent-ready by design** | SQLite lives on your machine — no account, no telemetry, no cloud round-trip. Phone remote control, backup/restore, MCP for Claude/Codex/any MCP client, and hard admin guards around prompts, tools and shell access. |

<p align="center">
  <img src="docs/branding/overview.png" width="100%" alt="Overview: net worth, concentration risk, prioritized actions and asset tune-up" />
</p>
<p align="center">
  <img src="docs/branding/import.png" width="49%" alt="XLSX import preview with parsed transactions" />
  <img src="docs/branding/command-palette.png" width="49%" alt="Command palette with keyboard navigation" />
</p>
<p align="center">
  <img src="docs/branding/procurement.png" width="49%" alt="Procurement and payables with three-way match" />
  <img src="docs/branding/month-end.png" width="49%" alt="Month-end close checklist with shared server-side progress" />
</p>

---

## What is inside

- **Personal finance** — one-sentence bookkeeping, CSV / Excel (`.xlsx`) / PDF / OFD invoice import, portfolio analytics (TWR, XIRR, max drawdown, benchmark compare), multi-source quote fallback, rebalancing & backtests, asset tune-up candidates, goals, debts, subscriptions, envelope budgets.
- **Enterprise ERP** — general ledger, expense claims with applicant ≠ approver, procurement and three-way matching, sales invoices / credit notes / recurring invoices, multi-currency & FX revaluation, bank reconciliation, budget & cash plan, management-basis consolidation, tax calculations (VAT / CIT / IIT / payroll) with versioned YAML parameters & DAG evaluation, external handoff packets, shared month-end checklist.
- **AI & automation** — LangGraph supervisor, deterministic tool registry with provenance, MCP server, scheduled workflows, dead-letter queue with replay, OpenLineage events, LLM call/cost/latency observability, promptfoo evaluation export.
- **Quality baseline for 4.28.0** — backend **2328 passed**, frontend **289 passed** across 49 files, `tsc` clean, production build clean, real-browser E2E (every page + XLSX / command palette / month-end flow), ruff clean, `pip-audit` / `npm audit` 0 known vulnerabilities, **561** OpenAPI operations.

**Deliberately out of scope:** no live trading, no tax e-filing or payment execution, no statutory audit opinion, no forecasts sold as facts, no silent failures. See [docs/FUNCTION-AUDIT-4.16.46.md](docs/FUNCTION-AUDIT-4.16.46.md) for the product boundary audit.

---

## Try it in 60 seconds

```bash
# Docker — http://localhost:8787
docker compose up -d

# Or from source (Python 3.10+, Node 20.19+) — http://localhost:8788
scripts/dev.sh --prod

# CLI
pip install -e .
moneyhelper add "lunch 45, taxi 28"
```

Prebuilt desktop packages (Linux `.deb` / AppImage, Windows NSIS, macOS `.app`) are on **[Releases](https://github.com/badhope/moneyhelper/releases)**. Data stays in a local SQLite file: no account, no telemetry.

```bash
# Prove it yourself
bash scripts/verify-all.sh                 # static guards + backend + frontend + build
bash scripts/verify-all.sh --with-e2e      # + Playwright: every page, every settings section
```

---

## Architecture

```mermaid
flowchart LR
  UI[React + Vite] --> API[FastAPI]
  API --> CALC[calculations<br/>pure functions]
  API --> DB[(SQLite)]
  API --> AGENT[LangGraph supervisor]
  AGENT --> TOOLS[tool registry]
  TOOLS --> CALC
  AGENT --> LLM[LiteLLM<br/>OpenAI / Anthropic / DeepSeek / Qwen]
  API --> MCP[MCP server]
  MCP --> CALC
```

```
backend/app/
  calculations/    deterministic engine — no I/O, testable in isolation
  routes/          HTTP layer: parameter cleaning and assembly only
  db/              domain-split SQLite access, migrations, undo snapshots
  import_parsers/  WeChat / Alipay / CSV / XLSX / PDF / OFD decoders
  agents/          supervisor + bookkeeping + portfolio + research
moneyhelper/       stable facade packages (core / server / cli / mcp)
frontend/src/      React UI, lazy-loaded per section
```

More: [Architecture](docs/architecture.md) · [Module map](docs/module-map.md) · [MCP guide](docs/mcp-guide.md) · [CLI](docs/cli.md) · [Deploy](docs/DEPLOY.en.md) · [Changelog](CHANGELOG.md)

---

## Documentation & community

| | |
|---|---|
| [docs/index.md](docs/index.md) | Documentation map |
| [docs/DEVELOPMENT.en.md](docs/DEVELOPMENT.en.md) | Local setup and conventions |
| [docs/DEPLOY.en.md](docs/DEPLOY.en.md) | Deployment and configuration |
| [CHANGELOG.md](CHANGELOG.md) | Release notes (4.28.0) |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contributing |
| [SECURITY.md](SECURITY.md) | Security policy |

**Read in your language:** [English](README.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

MIT License · built for people who want their books to add up.
