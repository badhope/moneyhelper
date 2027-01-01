<p align="center">
  <img src="docs/branding/logo.png" width="104" alt="MoneyHelper logo" />
</p>

<h1 align="center">MoneyHelper</h1>

<p align="center">
  <strong>로컬 퍼스트 AI 재무 부서.</strong><br/>
  한 문장을 입력하면, 감사 가능한 장부가 나옵니다.
</p>

<p align="center">
  <a href="https://github.com/badhope/moneyhelper/releases"><img src="https://img.shields.io/badge/version-4.28.0-0a7b68" alt="Version 4.28.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22a06b" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/self--hosted-local--first-0a7b68" alt="셀프 호스팅 · 로컬 퍼스트" />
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
  <img src="docs/branding/demo.gif" width="860" alt="MoneyHelper 데모: 개요, 명령 팔레트, XLSX 가져오기 미리보기" />
  <br/>
  <em>실제 앱, 실제 브라우저: 개요 → 명령 팔레트 → XLSX 가져오기 미리보기.</em>
</p>

---

## 왜 MoneyHelper인가

대부분의 “AI 재무” 도구는 숫자를 모델에게 맡깁니다. 하지만 재무는 즉흥적인 창작이 가장 허용되지 않는 영역입니다.

MoneyHelper는 역할을 뒤집습니다: **결정론적 계산 엔진이 모든 숫자를 만들고, 모델은 그 결과를 설명만 합니다.** 데이터가 부족하면 그럴듯한 숫자 대신 `null`과 이유를 돌려줍니다. 모든 숫자에는 어떤 도구·어떤 인자·어떤 코드 경로를 거쳤는지 출처가 남습니다.

| | |
|---|---|
| **한 문장으로 끝나는 개인 재무** | `점심 45, 택시 28`은 한 건이 아니라 두 건의 거래로 기록됩니다. 위챗페이 / 알리페이 / 은행 CSV / Excel(`.xlsx`) / PDF 명세서 / 영수증(OFD 포함)을 가져오고, 보유 자산, TWR / XIRR / 최대 낙폭, 목표, 부채, 구독, 예산, 백테스트를 같은 장부에서 관리합니다. |
| **진짜 기업 ERP** | 멀티 테넌트, 복식 부기, 회계 기간, 전표, 시산표. 구매 → 입고 → 매입채무 → 3자 대조 → 지급. 다중 통화·환차손익을 반영한 매출 세금계산서, 은행 대사, 예산·자금 계획, 관리회계 기준 연결, 세무 워크시트, 월말 결산. |
| **자동화에도 증거가 남습니다** | 정기 월말 결산, 반복 가져오기, 이상 징후 스캔, 아침 요약. 워크플로는 모든 단계를 기록하고, 실패는 다시 실행 가능한 데드레터로 남습니다. 감사 해시 체인이 변경 이력을 보관하며, 쓰기 작업은 사람의 확인을 거칩니다. |
| **로컬 퍼스트이자 Agent-ready** | SQLite는 내 컴퓨터에 있습니다. 계정도, 텔레메트리도, 클라우드 왕복도 없습니다. 휴대폰 원격 제어, 백업/복원, Claude / Codex / 모든 MCP 클라이언트를 위한 MCP 서버, 그리고 프롬프트·도구·셸에 대한 관리자 보호 장치. |

<p align="center">
  <img src="docs/branding/overview.png" width="100%" alt="개요: 순자산, 집중 리스크, 우선 실행 항목, 자산 튜닝" />
</p>
<p align="center">
  <img src="docs/branding/import.png" width="49%" alt="XLSX 가져오기 미리보기" />
  <img src="docs/branding/command-palette.png" width="49%" alt="키보드로 조작하는 명령 팔레트" />
</p>
<p align="center">
  <img src="docs/branding/procurement.png" width="49%" alt="구매·매입채무와 3자 대조" />
  <img src="docs/branding/month-end.png" width="49%" alt="월말 결산 체크리스트와 서버 공유 진행률" />
</p>

---

## 주요 기능

- **개인 재무** — 한 문장 기록, CSV / Excel(`.xlsx`) / PDF / OFD 영수증 가져오기, 포트폴리오 분석(TWR, XIRR, 최대 낙폭, 벤치마크 비교), 다중 시세 소스 폴백, 리밸런싱·백테스트, 자산 튜닝 후보, 목표, 부채, 구독, 봉투 예산.
- **기업 ERP** — 총계정원장, 신청자 ≠ 승인자 경비 정산, 구매 및 3자 대조, 매출 세금계산서·대변 메모·정기 청구, 다중 통화 및 환율 재평가, 은행 대사, 예산·자금 계획, 관리회계 연결, 세금 계산(VAT / 법인세 / 개인소득세 / 급여)의 YAML 파라미터·DAG 평가, 외부 인계 패킷, 테넌트 공유 월말 결산 체크리스트.
- **AI와 자동화** — LangGraph 슈퍼바이저, 출처가 남는 결정론적 도구 레지스트리, MCP 서버, 예약 워크플로, 데드레터 큐와 재실행, OpenLineage 이벤트, LLM 호출·비용·지연 관측, promptfoo 평가 내보내기.
- **4.28.0 품질 기준** — 백엔드 **2328 passed**, 프런트엔드 **49개 파일 289 passed**, `tsc` 오류 0, 프로덕션 빌드 성공, 실제 브라우저 E2E(전체 페이지 + XLSX / 명령 팔레트 / 월말 결산) 통과, ruff 통과, `pip-audit` / `npm audit` 알려진 취약점 0, OpenAPI **561**개 오퍼레이션.

**의도적으로 하지 않는 일:** 실거래 자동 주문, 세무 신고 대행·송금 실행, 법정 감사 의견, 예측을 사실처럼 제시, 조용한 실패는 하지 않습니다. 범위 감사는 [docs/FUNCTION-AUDIT-4.16.46.md](docs/FUNCTION-AUDIT-4.16.46.md)를 참고하세요.

---

## 60초 만에 시작

```bash
# Docker — http://localhost:8787
docker compose up -d

# 소스에서 실행 (Python 3.10+, Node 20.19+) — http://localhost:8788
scripts/dev.sh --prod

# CLI
pip install -e .
moneyhelper add "점심 45 택시 28"
```

데스크톱 패키지(Linux `.deb` / AppImage, Windows NSIS, macOS `.app`)는 **[Releases](https://github.com/badhope/moneyhelper/releases)**에 있습니다. 데이터는 로컬 SQLite에 저장되며 계정과 텔레메트리가 필요 없습니다.

```bash
# 직접 검증하기
bash scripts/verify-all.sh                 # 정적 가드 + 백엔드 + 프런트엔드 + 빌드
bash scripts/verify-all.sh --with-e2e      # + Playwright: 모든 페이지·설정 섹션
```

---

## 아키텍처

```mermaid
flowchart LR
  UI[React + Vite] --> API[FastAPI]
  API --> CALC[calculations<br/>순수 함수]
  API --> DB[(SQLite)]
  API --> AGENT[LangGraph 슈퍼바이저]
  AGENT --> TOOLS[도구 레지스트리]
  TOOLS --> CALC
  AGENT --> LLM[LiteLLM<br/>OpenAI / Anthropic / DeepSeek / Qwen]
  API --> MCP[MCP server]
  MCP --> CALC
```

```
backend/app/
  calculations/    결정론적 계산 엔진 — I/O 없음, 단독 테스트 가능
  routes/          HTTP 계층: 파라미터 정리와 조립만
  db/              도메인별 SQLite 접근, 마이그레이션, 취소 스냅샷
  import_parsers/  WeChat / Alipay / CSV / XLSX / PDF / OFD 디코더
  agents/          슈퍼바이저 + 부기 + 포트폴리오 + 리서치
moneyhelper/       안정 파사드 패키지(core / server / cli / mcp)
frontend/src/      React UI, 섹션별 지연 로딩
```

더 보기: [Architecture](docs/architecture.md) · [Module map](docs/module-map.md) · [MCP guide](docs/mcp-guide.md) · [CLI](docs/cli.md) · [Deploy](docs/DEPLOY.en.md) · [Changelog](CHANGELOG.md)

---

## 문서

| | |
|---|---|
| [docs/index.md](docs/index.md) | 문서 지도 |
| [docs/DEVELOPMENT.en.md](docs/DEVELOPMENT.en.md) | 로컬 개발 |
| [docs/DEPLOY.en.md](docs/DEPLOY.en.md) | 배포와 설정 |
| [CHANGELOG.md](CHANGELOG.md) | 4.28.0 릴리스 노트 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 기여하기 |
| [SECURITY.md](SECURITY.md) | 보안 정책 |

**다른 언어:** [English](README.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

MIT License · 장부의 숫자가 정말 맞았으면 하는 사람을 위해.
