"""模型调用级追踪：回答"钱花在哪、为什么慢"。

只记调用事实（模型/延迟/token/成本/是否走了备选/成败），不记 prompt 正文——
财务问答里 prompt 含资产负债明细，落库会把"数据不出本机"的边界又撕开一道口子。
写入 best-effort：追踪失败绝不影响问答。
"""

from __future__ import annotations

import asyncio
from datetime import datetime

from . import _core
from ._core import fetch_all, get_write_lock
from .tenant import current_user_id


async def record_llm_call(
    *,
    kind: str,
    model: str,
    provider: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cost: float = 0.0,
    latency_ms: int = 0,
    fallback_count: int = 0,
    status: str = "ok",
    error: str = "",
    thread_id: str = "",
    trace_id: str = "",
    trim_clipped: int = 0,
    trim_dropped: int = 0,
    cached_tokens: int = 0,
) -> None:
    try:
        # 只观测已建好的库：追踪是旁路，绝不为了记一条日志去建库/迁移；
        # 连接若属于别的事件循环（测试多次 asyncio.run），直接放弃而不是挂死。
        if not _core._inited or _core._db is None:
            return
        if _core._db_loop is not asyncio.get_running_loop():
            return
        conn = await _core._conn()
        async with get_write_lock():
            await conn.execute(
                "INSERT INTO llm_calls(user_id,thread_id,trace_id,kind,model,provider,prompt_tokens,"
                "completion_tokens,cost,latency_ms,fallback_count,status,error,"
                "trim_clipped,trim_dropped,cached_tokens,created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    current_user_id(),
                    thread_id or "",
                    (trace_id or "")[:32],
                    (kind or "")[:16],
                    (model or "")[:80],
                    (provider or "")[:24],
                    max(0, int(prompt_tokens)),
                    max(0, int(completion_tokens)),
                    max(0.0, float(cost)),
                    max(0, int(latency_ms)),
                    max(0, int(fallback_count)),
                    (status or "ok")[:10],
                    (error or "")[:200],
                    max(0, int(trim_clipped)),
                    max(0, int(trim_dropped)),
                    max(0, int(cached_tokens)),
                    datetime.now().astimezone().isoformat(timespec="seconds"),
                ),
            )
            await conn.commit()
    except Exception:  # noqa: BLE001 — 追踪不该影响问答
        # 调用量大，这里不打 warning（否则日志比业务还吵）
        pass


async def recent_turns(limit: int = 10) -> list[dict]:
    """最近 N 次问答的汇总：一问花了多少钱、多少 token、多少时间。

    只聚合有 trace_id 的轮次——老数据没有串联标记，硬凑会给出错误的归属。
    """
    limit = max(1, min(int(limit or 10), 50))
    rows = await fetch_all(
        "SELECT r.trace_id, r.question, r.created_at, r.route, r.llm,"
        " COUNT(c.id) AS calls,"
        " SUM(c.prompt_tokens) AS prompt_tokens, SUM(c.completion_tokens) AS completion_tokens,"
        " SUM(c.cost) AS cost, SUM(c.latency_ms) AS latency_ms"
        " FROM runs r LEFT JOIN llm_calls c"
        "   ON c.trace_id=r.trace_id AND c.user_id=r.user_id"
        " WHERE r.user_id=? AND r.trace_id<>''"
        " GROUP BY r.trace_id ORDER BY r.id DESC LIMIT ?",
        (current_user_id(), limit),
    )
    out = []
    for r in rows:
        d = dict(r)
        d["question"] = (d.get("question") or "")[:80]
        d["cost"] = round(float(d.get("cost") or 0), 4)
        d["latency_ms"] = int(d.get("latency_ms") or 0)
        out.append(d)
    return out


async def prune_llm_calls(days: int = 90, keep_rows: int = 50_000) -> int:
    """追踪表生命周期：先按天数删老记录，再按行数兜底。返回删除条数。"""
    from datetime import timedelta

    cutoff = (datetime.now().astimezone() - timedelta(days=max(1, int(days)))).isoformat(
        timespec="seconds"
    )
    conn = await _core._conn()
    async with get_write_lock():
        cur = await conn.execute(
            "DELETE FROM llm_calls WHERE user_id=? AND created_at<?", (current_user_id(), cutoff)
        )
        deleted = int(cur.rowcount or 0)
        # 高频调用（每天上千条）90 天也可能过大：再按 id 从旧到新裁掉超出的
        cur = await conn.execute(
            "DELETE FROM llm_calls WHERE user_id=? AND id IN ("
            " SELECT id FROM llm_calls WHERE user_id=? ORDER BY id DESC LIMIT -1 OFFSET ?)",
            (current_user_id(), current_user_id(), max(1, int(keep_rows))),
        )
        deleted += int(cur.rowcount or 0)
        await conn.commit()
    return deleted


async def recent_llm_calls(limit: int = 50) -> list[dict]:
    """最近 N 次调用（当前租户）。limit 夹在 1..200。"""
    limit = max(1, min(int(limit or 50), 200))
    return await fetch_all(
        "SELECT id, trace_id, kind, model, provider, prompt_tokens, completion_tokens, cost,"
        " latency_ms, fallback_count, trim_clipped, trim_dropped, cached_tokens, status, error, created_at"
        " FROM llm_calls WHERE user_id=? ORDER BY id DESC LIMIT ?",
        (current_user_id(), limit),
    )
