"""点踩回答 → 候选评测题池。

为什么值得做：题库是拍脑袋写的，故障是从真实使用里冒出来的。用户点踩的回答
带着「问的是什么、当时调了哪些工具」，正是评测最缺的样本。这里只收集与去重，
是否进题库由人确认（accept），不自动改题库——避免把偶发误判固化成判据。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime

from . import _core
from ._core import fetch_all, get_write_lock
from .tenant import current_user_id


def _hash(question: str) -> str:
    return hashlib.sha1(
        question.strip().lower().encode("utf-8"), usedforsecurity=False
    ).hexdigest()[:16]


async def add_candidate(
    question: str, tools: list[str], reason: str = "", run_id: int = 0
) -> bool:
    """收一条候选；同一问题重复点踩只留一条。返回是否新插入。"""
    q = (question or "").strip()[:500]
    if not q:
        return False
    conn = await _core._conn()
    async with get_write_lock():
        cur = await conn.execute(
            "INSERT OR IGNORE INTO eval_candidates"
            "(user_id,question,tools,reason,run_id,status,qhash,created_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (
                current_user_id(),
                q,
                json.dumps(sorted({str(t) for t in tools if t}), ensure_ascii=False),
                (reason or "")[:200],
                int(run_id),
                "pending",
                _hash(q),
                datetime.now().astimezone().isoformat(timespec="seconds"),
            ),
        )
        await conn.commit()
    return bool(cur.rowcount)


async def list_candidates(status: str = "pending", limit: int = 50) -> list[dict]:
    limit = max(1, min(int(limit or 50), 200))
    rows = await fetch_all(
        "SELECT id,question,tools,reason,run_id,status,created_at FROM eval_candidates"
        " WHERE user_id=? AND status=? ORDER BY id DESC LIMIT ?",
        (current_user_id(), (status or "pending")[:12], limit),
    )
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["tools"] = json.loads(d.get("tools") or "[]")
        except ValueError:
            d["tools"] = []
        out.append(d)
    return out


async def set_candidate_status(cid: int, status: str) -> bool:
    if status not in ("pending", "accepted", "rejected"):
        raise ValueError("status 只能是 pending / accepted / rejected")
    conn = await _core._conn()
    async with get_write_lock():
        cur = await conn.execute(
            "UPDATE eval_candidates SET status=? WHERE user_id=? AND id=?",
            (status, current_user_id(), int(cid)),
        )
        await conn.commit()
    return bool(cur.rowcount)


async def export_cases() -> list[dict]:
    """已采纳的候选导出成 ai_finance_eval.py 的 CASES 片段（复制进脚本即生效）。"""
    rows = await list_candidates("accepted", limit=200)
    return [
        {
            "id": f"feedback-{r['id']}",
            "q": r["question"],
            "expect_tools": r["tools"],
            "need_number": False,  # 点踩不代表数字必错，交给人工复核时再打开
        }
        for r in rows
    ]