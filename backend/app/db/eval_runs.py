"""评测记录：能力评测与工具评测共用一张表。

为什么不再各存一套：设置页的 50 题能力评测、夜间的 9 题工具评测，过去
一个存在进程内存、一个只存在 artifact，谁都看不到趋势。统一成
`eval_runs(kind, model, total, passed, score_pct)`，才可能比较"换模型前后、
改提示前后"到底有没有变好。
"""

from __future__ import annotations

import json
from datetime import datetime

from . import _core
from ._core import fetch_all, get_write_lock
from .tenant import current_user_id


async def record_eval(
    *,
    kind: str,
    model: str,
    total: int,
    passed: int,
    score_pct: float | None = None,
    details: list[dict] | None = None,
) -> int:
    """落一条评测结果；score_pct 未给时按 passed/total 折算（不给假分）。"""
    total = max(0, int(total))
    passed = max(0, min(int(passed), total))
    pct = float(score_pct) if score_pct is not None else (passed / total * 100 if total else 0.0)
    conn = await _core._conn()
    async with get_write_lock():
        cur = await conn.execute(
            "INSERT INTO eval_runs(user_id,kind,model,total,passed,score_pct,details,created_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (
                current_user_id(),
                (kind or "capability")[:16],
                (model or "")[:80],
                total,
                passed,
                round(pct, 1),
                json.dumps(details or [], ensure_ascii=False)[:200_000],
                datetime.now().astimezone().isoformat(timespec="seconds"),
            ),
        )
        await conn.commit()
    return int(cur.lastrowid or 0)


async def list_eval_runs(limit: int = 30, kind: str = "") -> list[dict]:
    limit = max(1, min(int(limit or 30), 200))
    if kind:
        rows = await fetch_all(
            "SELECT id,kind,model,total,passed,score_pct,created_at FROM eval_runs"
            " WHERE user_id=? AND kind=? ORDER BY id DESC LIMIT ?",
            (current_user_id(), kind[:16], limit),
        )
    else:
        rows = await fetch_all(
            "SELECT id,kind,model,total,passed,score_pct,created_at FROM eval_runs"
            " WHERE user_id=? ORDER BY id DESC LIMIT ?",
            (current_user_id(), limit),
        )
    return [dict(r) for r in rows]


async def latest_eval(kind: str = "") -> dict | None:
    rows = await list_eval_runs(limit=1, kind=kind)
    if not rows:
        return None
    row = rows[0]
    conn = await _core._conn()
    cur = await conn.execute(
        "SELECT details FROM eval_runs WHERE user_id=? AND id=?",
        (current_user_id(), row["id"]),
    )
    det = await cur.fetchone()
    try:
        row["details"] = json.loads((det or {})["details"] or "[]")
    except Exception:  # noqa: BLE001 — 坏 JSON 退化为空明细，不影响趋势
        row["details"] = []
    return row


async def leaderboard(limit: int = 20, kind: str = "capability") -> list[dict]:
    """每个模型只取最近一次成绩（换模型后再跑会覆盖，不堆历史噪声）。

    默认只排能力评测：它固定 50 题、同一套判据，跨模型可比；
    工具评测只有 9 题，分数混进来会把两个口径排成一张榜（假的可比性）。
    """
    rows = await list_eval_runs(limit=200, kind=kind)
    seen: dict[str, dict] = {}
    for r in rows:  # 已按 id 倒序，先遇到的就是最新
        seen.setdefault(str(r.get("model") or "default"), r)
    out = sorted(seen.values(), key=lambda r: -float(r.get("score_pct") or 0))[:limit]
    return [
        {
            "model": r["model"],
            "score_pct": r["score_pct"],
            "passed": r["passed"],
            "question_count": r["total"],
            "graded_at": r["created_at"],
            "kind": r["kind"],
        }
        for r in out
    ]