<p align="center">
  <img src="docs/branding/logo.png" width="104" alt="MoneyHelper logo" />
</p>

<h1 align="center">MoneyHelper</h1>

<p align="center">
  <strong>ローカルファーストの AI 財務部門。</strong><br/>
  ひとことを入力すれば、監査できる帳簿が出てくる。
</p>

<p align="center">
  <a href="https://github.com/badhope/moneyhelper/releases"><img src="https://img.shields.io/badge/version-4.28.0-0a7b68" alt="Version 4.28.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22a06b" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/self--hosted-local--first-0a7b68" alt="セルフホスト・ローカルファースト" />
  <img src="https://img.shields.io/badge/MCP-ready-f0a020" alt="MCP ready" />
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh.md">简体中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a> ·
  <a href="README.es.md">Español</a>
</p>

<p align="center">
  <img src="docs/branding/demo.gif" width="860" alt="MoneyHelper デモ：概要、コマンドパレット、XLSX 取り込みプレビュー" />
  <br/>
  <em>実際のアプリ・実際のブラウザ：概要 → コマンドパレット → XLSX 取り込みプレビュー。</em>
</p>

---

## なぜ MoneyHelper なのか

多くの「AI 財務」ツールは、数字づくりをモデルに任せます。しかし財務は、場当たり的な創作がいちばん許されない領域です。

MoneyHelper は役割を逆にします：**すべての数字は決定論的な計算エンジンが生成し、モデルはそれを言葉にするだけ。** データが足りなければ、それらしい数字ではなく `null` と理由を返します。数字ごとに「どのツール・どの引数・どのコード経路」で生成されたかの来歴が残ります。

| | |
|---|---|
| **個人財務をひとことで** | `昼食 45、タクシー 28` は 1 件ではなく 2 件の仕訳に。WeChat Pay / Alipay / 銀行 CSV / Excel（`.xlsx`）/ PDF 明細 / 請求書（OFD 対応）を取り込み、保有資産、TWR / XIRR / 最大ドローダウン、目標、負債、サブスク、予算、バックテストを同じ帳簿で管理。 |
| **本格的な企業向け ERP** | マルチテナント、複式簿記、会計期間、仕訳、試算表。購買 → 検収 → 買掛金 → 三方向照合 → 支払。多通貨・為替差損益付きの売上請求書、銀行照合、予算・資金計画、管理会計ベースの連結、税務ワークシート、月次決算。 |
| **自動化は、証跡とともに** | 定期月次決算、繰り返し取り込み、異常スキャン、朝のダイジェスト。ワークフローは全ステップを記録し、失敗はデッドレターとして再実行可能。監査ハッシュチェーンが変更履歴を残し、書き込み操作は人の確認を必須にします。 |
| **ローカルファースト × Agent 対応** | SQLite は自分のマシンに。アカウント不要、テレメトリなし、クラウド経由なし。スマホ遠隔操作、バックアップ/復元、MCP で Claude / Codex / 任意の MCP クライアントから操作可能。プロンプト・ツール・シェルには管理者ガード。 |

<p align="center">
  <img src="docs/branding/overview.png" width="100%" alt="概要：純資産、集中リスク、優先アクション、資産チューニング" />
</p>
<p align="center">
  <img src="docs/branding/import.png" width="49%" alt="XLSX 取り込みプレビュー" />
  <img src="docs/branding/command-palette.png" width="49%" alt="キーボード操作のコマンドパレット" />
</p>
<p align="center">
  <img src="docs/branding/procurement.png" width="49%" alt="購買・買掛金と三方向照合" />
  <img src="docs/branding/month-end.png" width="49%" alt="月次決算チェックリストと共有進捗" />
</p>

---

## 主な機能

- **個人財務** — 一文仕訳、CSV / Excel（`.xlsx`）/ PDF / OFD 請求書取り込み、ポートフォリオ分析（TWR・XIRR・最大ドローダウン・ベンチマーク比較）、複数ソース相場フォールバック、リバランス・バックテスト、資産チューニング候補、目標・負債・サブスク・封筒型予算。
- **企業向け ERP** — 総勘定元帳、申請者と承認者を分ける経費精算、購買と三方向照合、売上請求書・貸方票・定期請求書、多通貨と為替再評価、銀行照合、予算・資金計画、管理会計連結、税計算（VAT / 法人税 / 個人所得税 / 給与）の YAML パラメータ + DAG 評価、外部連携パケット、テナント共有の月次決算チェックリスト。
- **AI と自動化** — LangGraph スーパーバイザー、来歴付きの決定論的ツールレジストリ、MCP サーバー、スケジュール実行、デッドレターキューと再実行、OpenLineage イベント、LLM 呼び出し・コスト・遅延の可観測性、promptfoo 評価エクスポート。
- **4.28.0 の品質基準** — バックエンド **2328 passed**、フロントエンド **49 ファイル 289 passed**、`tsc` 0 エラー、本番ビルド成功、実ブラウザ E2E（全ページ + XLSX / コマンドパレット / 月次決算）合格、ruff 全通過、`pip-audit` / `npm audit` 既知脆弱性 0、OpenAPI **561** オペレーション。

**意図的に対象外：** 実取引の自動売買、税務申告の代行・送金実行、法定監査意見、予測を事実として提示すること、エラーを黙って握りつぶすことはしません。境界監査は [docs/FUNCTION-AUDIT-4.16.46.md](docs/FUNCTION-AUDIT-4.16.46.md) を参照。

---

## 60 秒で試す

```bash
# Docker — http://localhost:8787
docker compose up -d

# ソースから（Python 3.10+、Node 20.19+）— http://localhost:8788
scripts/dev.sh --prod

# CLI
pip install -e .
moneyhelper add "昼食 45 タクシー 28"
```

デスクトップ版（Linux `.deb` / AppImage、Windows NSIS、macOS `.app`）は **[Releases](https://github.com/badhope/moneyhelper/releases)** にあります。データはローカルの SQLite に保存され、アカウントもテレメトリも不要です。

```bash
# 自分の手で検証
bash scripts/verify-all.sh                 # 静的ガード + バックエンド + フロントエンド + ビルド
bash scripts/verify-all.sh --with-e2e      # + Playwright：全ページ・全設定セクション
```

---

## アーキテクチャ

```mermaid
flowchart LR
  UI[React + Vite] --> API[FastAPI]
  API --> CALC[calculations<br/>純粋関数]
  API --> DB[(SQLite)]
  API --> AGENT[LangGraph スーパーバイザー]
  AGENT --> TOOLS[ツールレジストリ]
  TOOLS --> CALC
  AGENT --> LLM[LiteLLM<br/>OpenAI / Anthropic / DeepSeek / Qwen]
  API --> MCP[MCP server]
  MCP --> CALC
```

```
backend/app/
  calculations/    決定論的な計算エンジン（I/O なし・単体テスト可能）
  routes/          HTTP 層：パラメータ整理と組み立てのみ
  db/              領域別 SQLite アクセス、マイグレーション、取り消しスナップショット
  import_parsers/  WeChat / Alipay / CSV / XLSX / PDF / OFD デコーダー
  agents/          スーパーバイザー + 記帳 + ポートフォリオ + リサーチ
moneyhelper/       安定ファサード（core / server / cli / mcp）
frontend/src/      React UI、セクションごとに遅延ロード
```

詳細：[Architecture](docs/architecture.md) · [Module map](docs/module-map.md) · [MCP guide](docs/mcp-guide.md) · [CLI](docs/cli.md) · [Deploy](docs/DEPLOY.en.md) · [Changelog](CHANGELOG.md)

---

## ドキュメント

| | |
|---|---|
| [docs/index.md](docs/index.md) | ドキュメント一覧 |
| [docs/DEVELOPMENT.en.md](docs/DEVELOPMENT.en.md) | ローカル開発 |
| [docs/DEPLOY.en.md](docs/DEPLOY.en.md) | デプロイと設定 |
| [CHANGELOG.md](CHANGELOG.md) | 4.28.0 リリースノート |
| [CONTRIBUTING.md](CONTRIBUTING.md) | コントリビュート |
| [SECURITY.md](SECURITY.md) | セキュリティ方針 |

**他の言語：** [English](README.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

MIT License · 帳簿の数字がちゃんと合ってほしい人のために。
