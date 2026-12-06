#!/usr/bin/env bash
# 全量验收门禁：一条命令跑完所有层，避免"只跑了后端就说完成"。
#
# 层次（任一失败即退出）：
#   1. 静态守卫：重复代码巡检（check-duplicates.py）+ i18n 硬编码棘轮（check-i18n.py）
#      + 前后端契约（check-api-contract.py：前端有请求、后端无端点 = 必 404）
#   2. ruff 静态检查（backend/app+tests、moneyhelper）
#   3. 后端 pytest 全量（并行）
#   4. 前端 vitest 单测
#   5. 前端生产构建
#   6. Playwright E2E（可选，需要浏览器；--with-e2e 开启）
#   7. 真实模型验收（可选，需要 LLM_API_KEY；--with-live）
#
# 用法：
#   bash scripts/verify-all.sh                 # 1-4
#   bash scripts/verify-all.sh --with-e2e      # +5
#   bash scripts/verify-all.sh --with-e2e --with-live
#
# 说明：
# - 端口由各层自己选非默认端口；本脚本不启动常驻服务，E2E 的 webServer
#   由 Playwright 管理并在结束后回收。
# - Chromium 二进制下载受限时，设 PLAYWRIGHT_CHANNEL=msedge 复用本机 Edge。
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WITH_E2E=0
WITH_LIVE=0
for arg in "$@"; do
  case "$arg" in
    --with-e2e) WITH_E2E=1 ;;
    --with-live) WITH_LIVE=1 ;;
    *) echo "未知参数: $arg" >&2; exit 2 ;;
  esac
done

if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/.venv/Scripts/python.exe"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
elif [ -x "$ROOT/backend/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/backend/.venv/Scripts/python.exe"
elif [ -x "$ROOT/backend/.venv/bin/python" ]; then
  PY="$ROOT/backend/.venv/bin/python"
else
  echo "✗ 找不到虚拟环境解释器" >&2
  exit 1
fi

fail() { printf '\033[1;31m✗ %s\033[0m\n' "$*" >&2; exit 1; }
ok()   { printf '\033[1;32m✓ %s\033[0m\n' "$*"; }
step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

step "1/6 静态守卫（去重 / i18n）"
python3 "$ROOT/scripts/check-duplicates.py" || fail "去重巡检"
python3 "$ROOT/scripts/check-i18n.py" || fail "i18n 守卫"
python3 "$ROOT/scripts/check-api-contract.py" || fail "前后端契约"
python3 "$ROOT/scripts/eval-gate.py" || fail "模型评测题库/判分器"
ok "静态守卫"

step "2/6 ruff"
bash "$ROOT/scripts/lint.sh" || fail "ruff"
ok "ruff"

step "3/6 后端 pytest"
cd "$ROOT/backend" || fail "cd backend"
# 并发数按 CPU 核数取 min(4, cores)：这台开发机只有 2 核，`-n 4` 会把
# xdist worker 压到 "node down: Not properly terminated"（每次崩的用例都不同，
# 看起来像偶发，其实是资源超卖）。2 核跑 2 worker 实测 1705 项稳定全绿。
# --timeout=120 覆盖 pytest.ini 的 30s：并发下故障转移链等慢用例会超 30s。
CORES="$(python -c 'import os; print(os.cpu_count() or 2)' 2>/dev/null || echo 2)"
WORKERS=$(( CORES < 4 ? CORES : 4 ))
"$PY" -m pytest -n "$WORKERS" -q --timeout=120 || fail "后端 pytest"
ok "后端 pytest（${WORKERS} workers）"

step "4/6 前端 vitest"
cd "$ROOT/frontend" || fail "cd frontend"
npx vitest run || fail "前端 vitest"
ok "前端 vitest"

step "5/6 前端构建"
npm run build || fail "前端构建"
ok "前端构建"

if [ "$WITH_E2E" = "1" ]; then
  step "6/6 Playwright E2E"
  cd "$ROOT/frontend" || fail "cd frontend"
  # 浏览器二进制自动探测：Playwright 自带的 chromium 下载在本机被网络拦，
  # 但 Windows 一定装了 Edge。没显式指定又缺 chromium 时自动回落 msedge，
  # 否则整条门禁会因「Executable doesn't exist」全红——那是环境问题，不是代码问题。
  if [ -z "${PLAYWRIGHT_CHANNEL:-}" ] && ! ls "$LOCALAPPDATA/ms-playwright"/chromium-* >/dev/null 2>&1; then
    if [ -x "/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" ] \
       || [ -x "/c/Program Files/Microsoft/Edge/Application/msedge.exe" ]; then
      export PLAYWRIGHT_CHANNEL=msedge
      echo "PLAYWRIGHT_CHANNEL=msedge（未找到 Playwright chromium，复用本机 Edge）"
    fi
  fi
  npx playwright test --reporter=line || fail "Playwright E2E"
  ok "Playwright E2E"
fi

if [ "$WITH_LIVE" = "1" ]; then
  step "6/6 真实模型验收"
  if [ -z "${LLM_API_KEY:-}" ]; then
    fail "未设置 LLM_API_KEY，无法跑真实模型验收"
  fi
  cd "$ROOT" || fail "cd root"
  MONEYHELPER_DB_PATH="${MONEYHELPER_DB_PATH:-$ROOT/.tmp/verify-live.db}" \
    PYTHONPATH="$ROOT/backend" PYTHONIOENCODING=utf-8 \
    "$PY" scripts/verify_live.py || fail "真实模型验收"
  ok "真实模型验收"
fi

printf '\n\033[1;32m全部通过\033[0m\n'
