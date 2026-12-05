"""模型用量闸：按租户的日/月 token 预算做软熔断，超限降级到模板而不是烧钱。

设计取向（与项目其余部分一致）：
- 统计口径：`llm_calls` 表里每次模型调用真实回传的 token（叙述/摘要/JSON/工具/chat 全覆盖），
  不估算、不按字符折算。升级前只有 `runs` 记录了成文那一次调用，漏了工具轮与 JSON，
  因此预算一度只看到零头——改读 `llm_calls` 后闸门才和"实际花了多少"对齐；
- 预算 = 0 表示不限（默认），升级不影响任何现有实例；
- 检查失败一律放行（fail-open）：预算查不出来不能把财务问答卡死；
- 结果按租户缓存 60s，避免每次调用都扫 runs 表（大表上 SUM 会拖慢首字）。
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from .logging_utils import get_logger

log = get_logger("llm_budget")

DAILY_KEY = "ai_daily_token_budget"
MONTHLY_KEY = "ai_monthly_token_budget"
_TTL = 60.0
# {tenant: (到期时间, 状态快照)}
_cache: dict[int, tuple[float, dict[str, Any]]] = {}


def _tenant() -> int:
    try:
        from .db.tenant import current_user_id

        return int(current_user_id() or 0)
    except Exception:  # noqa: BLE001 — CLI/测试无租户上下文
        return 0


def _limit(raw: Any) -> int:
    """预算值转整数；非法/负数按 0（不限）。"""
    try:
        return max(0, int(float(str(raw).strip() or 0)))
    except (TypeError, ValueError):
        return 0


def _month_start(now: datetime) -> str:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat(
        timespec="seconds"
    )


async def _sum_since(since: str) -> int:
    from .db import fetch_one

    # 每条 llm_calls 就是一次真实调用；created_at 与 since 同为本地时区 ISO 串，可直接比较
    row = await fetch_one(
        "SELECT COALESCE(SUM(prompt_tokens + completion_tokens), 0) AS n FROM llm_calls"
        " WHERE user_id=? AND created_at>=?",
        (_tenant(), since),
    )
    return int(row["n"] or 0) if row else 0


async def state(force: bool = False) -> dict[str, Any]:
    """当前租户的预算状态。任何异常都按"未超限"处理并记录原因。"""
    tenant = _tenant()
    hit = _cache.get(tenant)
    if hit and not force and hit[0] > time.monotonic():
        return hit[1]

    now = datetime.now().astimezone()
    result: dict[str, Any] = {
        "daily_limit": 0,
        "monthly_limit": 0,
        "used_today": 0,
        "used_month": 0,
        "exhausted": False,
        "reason": "",
    }
    try:
        from .db import get_settings

        s = await get_settings()
        result["daily_limit"] = _limit(s.get(DAILY_KEY))
        result["monthly_limit"] = _limit(s.get(MONTHLY_KEY))
        if result["daily_limit"] or result["monthly_limit"]:
            today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            result["used_today"] = await _sum_since(today_start.isoformat(timespec="seconds"))
            result["used_month"] = await _sum_since(_month_start(now))
            if result["daily_limit"] and result["used_today"] >= result["daily_limit"]:
                result["exhausted"] = True
                result["reason"] = "daily"
            elif result["monthly_limit"] and result["used_month"] >= result["monthly_limit"]:
                result["exhausted"] = True
                result["reason"] = "monthly"
    except Exception as exc:  # noqa: BLE001 — 预算查不出来不能挡住问答
        log.warning("budget.state_failed（放行）: %s", exc)
        result["reason"] = "check_failed"

    _cache[tenant] = (time.monotonic() + _TTL, result)
    return result


async def allow() -> bool:
    """是否允许再发一次模型请求。"""
    st = await state()
    if st["exhausted"]:
        log.warning("budget.exhausted: reason=%s used_today=%s used_month=%s",
                    st["reason"], st["used_today"], st["used_month"])
        return False
    return True


def invalidate() -> None:
    """设置变更后清缓存（预算调整立即生效）。"""
    _cache.clear()
