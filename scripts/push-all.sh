#!/usr/bin/env bash
# 三端一键推送：main + tags 推送到 GitCode / Gitee / GitHub。
#
# 拓扑：
#   - origin          -> GitCode (badhope/moneyhelper)
#   - gitee           -> Gitee   (badhope/moneyhelper)
#   - github-badhope  -> GitHub  (badhope/moneyhelper)
#
# 凭据：由本机 git credential helper 或 GIT_ASKPASS 提供，脚本不保存、不打印任何凭据。
#
# 用法：
#   scripts/push-all.sh                 # 推送三端 main 与当前提交的 tags
#   scripts/push-all.sh --only gitee    # 只推一个（gitcode/gitee/github）
#   scripts/push-all.sh --dry-run       # 只打印将要执行的命令
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export GIT_TERMINAL_PROMPT=0
export GCM_INTERACTIVE=never

DRY_RUN=0
ONLY=""
VALID_NAMES="gitcode gitee github"

normalize_name() {
  case "$1" in
    origin|gitcode) echo gitcode ;;
    gitee) echo gitee ;;
    github-badhope|github) echo github ;;
    *) echo "$1" ;;
  esac
}

usage() {
  cat <<'USAGE'
用法：
  scripts/push-all.sh                 # 推送三端 main 与 tags
  scripts/push-all.sh --only gitee    # 只推一个（gitcode/gitee/github）
  scripts/push-all.sh --dry-run       # 只打印将要执行的命令
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --only)
      shift
      ONLY="$(normalize_name "${1:-}")"
      [ -n "$ONLY" ] || { echo "错误：--only 需要仓库名（$VALID_NAMES）" >&2; exit 2; }
      ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数：$1（用 --help 查看用法）" >&2; exit 2 ;;
  esac
  shift
done

if [ -n "$ONLY" ]; then
  case " $VALID_NAMES " in
    *" $ONLY "*) ;;
    *) echo "错误：未知仓库名 $ONLY（可选：$VALID_NAMES）" >&2; exit 2 ;;
  esac
fi

run_push() {
  local name="$1" label="$2"
  local -a args=(push --follow-tags "$name" main)
  if [ "$DRY_RUN" = "1" ]; then
    printf '[dry-run] git %s\n' "${args[*]}"
  else
    echo "==> $label"
    git "${args[@]}"
  fi
}

push_target() {
  case "$1" in
    gitcode) run_push origin "GitCode" ;;
    gitee) run_push gitee "Gitee" ;;
    github) run_push github-badhope "GitHub" ;;
  esac
}

if [ -n "$ONLY" ]; then
  push_target "$ONLY"
else
  for target in $VALID_NAMES; do
    push_target "$target"
  done
fi
