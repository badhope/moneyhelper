"""问答运行记录：保存/删除/列表/搜索/定时任务回执/历史清空。

从 history.py 拆出；连接与助手仍走 _core，租户口径走 tenant。
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ._core import (
    _clamp_limit,
    _conn,
    fetch_all,
    get_write_lock,
)
from .history_sessions import upsert_session
from .tenant import current_user_id


async def save_run(
    thread_id: str,
    question: str,
    answer: str,
    level: str,
    flags: list[dict[str, Any]] | None = None,
    route: str = "",
    llm: str = "",
    route_reason: str = "",
    tools: list[str] | None = None,
    actions: list[dict[str, Any]] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    skip_session: bool = False,
    # tokens 仅记录"成文那一次"的用量，供上下文估算与历史展示；**不参与预算计费**。
    # 计费口径是 llm_calls（每次真实调用一条），见 llm_budget._sum_since。
    tokens: dict[str, int] | None = None,
    sources: list[dict[str, Any]] | None = None,
    steps: list[dict[str, Any]] | None = None,
    plan: list[dict[str, Any]] | None = None,
    stopped: bool = False,
    trace_id: str = "",
) -> dict[str, Any]:
    conn = await _conn()
    created = datetime.now().astimezone().isoformat(timespec="seconds")
    usage = tokens if isinstance(tokens, dict) else {}
    # 共用写锁：单条 commit 会把并发批量事务（BEGIN IMMEDIATE）提前提交掉，
    # 对方 COMMIT 时报 "no transaction is active"（并发确认入账实测）。
    async with get_write_lock():
        cur = await conn.execute(
            "INSERT INTO runs(user_id,thread_id,question,answer,level,flags_json,created_at,"
            "route,llm,route_reason,tools,actions,attachments_json,tokens_in,tokens_out,"
            "sources_json,steps_json,plan_json,stopped,trace_id)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            current_user_id(),
            thread_id or "default",
            question,
            answer,
            level or "",
            json.dumps(flags or [], ensure_ascii=False),
            created,
            route or "",
            llm or "",
            route_reason or "",
            json.dumps(tools or [], ensure_ascii=False),
            json.dumps(actions or [], ensure_ascii=False),
            json.dumps(attachments or [], ensure_ascii=False),
            int(usage.get("prompt") or 0),
            int(usage.get("completion") or 0),
            json.dumps(sources or [], ensure_ascii=False),
            json.dumps(steps or [], ensure_ascii=False),
            json.dumps(plan or [], ensure_ascii=False),
            1 if stopped else 0,
            (trace_id or "")[:32],
            ),
        )
        await conn.commit()
    if not skip_session:
        # 会话列表只收录真实对话；定时晨报等系统归档（thread_id='cron'）不建会话，
        # 晨报历史仍按 thread_id='cron' 从 runs 表读取，不污染「问AI」会话列表。
        await upsert_session(thread_id or "default", question)
    return {"ok": True, "id": cur.lastrowid}

async def delete_last_run(
    thread_id: str, question: str | None = None
) -> dict[str, Any]:
    """删除指定会话中某问题的最近一条问答（'重新生成'用：先移除旧回答再重答）。

    传 question 时精确匹配该问题的最近记录并删除；传了但未命中返回 deleted=0，
    绝不退化为删除线程最后一条（避免误删另一问题的回答）。未传 question 才删线程末条。
    """
    conn = await _conn()
    if question:
        cur = await conn.execute(
            "SELECT id, attachments_json FROM runs WHERE user_id=? AND thread_id=? AND question=?"
            " ORDER BY id DESC LIMIT 1",
            (current_user_id(), thread_id, question),
        )
        row = await cur.fetchone()
        if row:
            await conn.execute(
                "DELETE FROM runs WHERE user_id=? AND id=?",
                (current_user_id(), row["id"]),
            )
            await conn.commit()
            return _deleted_run(row)
        return {"ok": True, "deleted": 0, "attachments": []}
    cur = await conn.execute(
        "SELECT id, attachments_json FROM runs WHERE user_id=? AND thread_id=? ORDER BY id DESC LIMIT 1",
        (current_user_id(), thread_id),
    )
    row = await cur.fetchone()
    if row:
        await conn.execute(
            "DELETE FROM runs WHERE user_id=? AND id=?", (current_user_id(), row["id"])
        )
        await conn.commit()
        return _deleted_run(row)
    return {"ok": True, "attachments": []}


def _deleted_run(row: Any) -> dict[str, Any]:
    try:
        attachments = json.loads(dict(row).get("attachments_json") or "[]")
    except Exception:
        attachments = []
    if not isinstance(attachments, list):
        attachments = []
    return {"ok": True, "deleted": 1, "attachments": attachments}


async def list_runs(
    thread_id: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    clamped = _clamp_limit(limit)
    if thread_id:
        rows = await fetch_all(
            "SELECT * FROM runs WHERE user_id=? AND thread_id=?"
            " ORDER BY id DESC LIMIT ?",
            (current_user_id(), thread_id, clamped),
        )
    else:
        rows = await fetch_all(
            "SELECT * FROM runs WHERE user_id=? ORDER BY id DESC LIMIT ?",
            (current_user_id(), clamped),
        )
    return [_hydrate_run(r) for r in rows]

async def list_scheduled_runs(limit: int = 30) -> list[dict[str, Any]]:
    """定时产出时间线（system 线程）：晨报（thread='cron'）+ 技能触发（thread='skill:*'）。

    这两类线程与「问AI」会话列表隔离（不建会话行），但产出需要可查——
    收件箱统一从 runs 表读取，最新在前。
    """
    clamped = _clamp_limit(limit)
    rows = await fetch_all(
        "SELECT * FROM runs WHERE user_id=? AND (thread_id='cron' OR thread_id LIKE 'skill:%')"
        " ORDER BY id DESC LIMIT ?",
        (current_user_id(), clamped),
    )
    return [_hydrate_run(r) for r in rows]

async def claim_pending_nl(thread_id: str) -> bool:
    """原子消费该线程最后一条 nl_pending run（大额审批回执，确认/取消共用）。

    单条 UPDATE + rowcount 判定：并发回执或断连重试时仅一个能 claim 成功，
    防止同一笔待确认被重复入账；claim 成功后该 run 的 route 记为 nl_pending_consumed。
    """
    conn = await _conn()
    cur = await conn.execute(
        "UPDATE runs SET route='nl_pending_consumed' "
        "WHERE id = (SELECT id FROM runs WHERE user_id=? AND thread_id=?"
        "            ORDER BY id DESC LIMIT 1) "
        "AND route='nl_pending'",
        (current_user_id(), thread_id),
    )
    await conn.commit()
    return cur.rowcount == 1

async def plan_stats(days: int = 30, limit: int = 200) -> dict[str, Any]:
    """计划完成率：只看窗口内真的写过清单的轮次，空计划不算分母。

    口径全是事实——跑了几个计划、共几步、勾掉几步，不推断"该不该完成"。
    """
    from datetime import timedelta

    days = max(1, min(int(days), 365))
    cutoff = (datetime.now().astimezone() - timedelta(days=days)).isoformat(timespec="seconds")
    rows = await fetch_all(
        "SELECT plan_json FROM runs WHERE user_id=? AND plan_json<>'[]' AND created_at>=?"
        " ORDER BY id DESC LIMIT ?",
        (current_user_id(), cutoff, max(1, min(int(limit), 500))),
    )
    plans = steps = done = 0
    for r in rows:
        try:
            items = json.loads(r["plan_json"] or "[]")
        except Exception:  # noqa: BLE001 — 坏行当没写过计划
            continue
        if not isinstance(items, list) or not items:
            continue
        plans += 1
        steps += len(items)
        done += sum(1 for i in items if isinstance(i, dict) and i.get("status") == "done")
    return {
        "days": days,
        "plans": plans,
        "steps": steps,
        "done": done,
        "rate": round(done / steps, 3) if steps else 0.0,
        "avg_steps": round(steps / plans, 1) if plans else 0.0,
    }


def _hydrate_run(r: dict[str, Any]) -> dict[str, Any]:
    """把 runs 行的 JSON 列反序列化（flags/tools/actions），返回可序列化 dict。"""
    out = dict(r)
    for col, field in (
        ("flags_json", "flags"),
        ("tools", "tools"),
        ("actions", "actions"),
        ("attachments_json", "attachments"),
        ("sources_json", "sources"),
        ("steps_json", "steps"),
        ("plan_json", "plan"),
    ):
        try:
            out[field] = json.loads(out.pop(col, "[]") or "[]")
        except Exception:
            out[field] = []
    return out

async def search_runs(q: str, limit: int = 50) -> list[dict[str, Any]]:
    """跨会话全文搜索历次问答（question / answer LIKE），附带所属会话标题，供全局历史跳转。"""
    # 转义 LIKE 通配符：用户输入含 % 或 _ 时按字面字符处理，不可充当通配符（防注入+DoS）
    esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    kw = f"%{esc}%"
    rows = await fetch_all(
        "SELECT r.*, s.title AS session_title, s.archived AS session_archived"
        " FROM runs r LEFT JOIN sessions s"
        "   ON s.thread_id = r.thread_id AND s.user_id = r.user_id"
        " WHERE r.user_id=? AND (r.question LIKE ? ESCAPE '\\' OR r.answer LIKE ? ESCAPE '\\')"
        " ORDER BY r.id DESC LIMIT ?",
        (current_user_id(), kw, kw, _clamp_limit(limit)),
    )
    return [_hydrate_run(r) for r in rows]

async def delete_runs_from(thread_id: str, run_id: int) -> dict[str, Any]:
    """删掉指定 run 及其之后的所有轮次（编辑并重发用）。

    只允许删除该 thread 自己的 run；不按时间猜、不跨会话删。删除后由调用方
    用同一 thread 重新提问，保证「编辑第 N 轮」等于把第 N 轮之后的历史截断。
    """
    conn = await _conn()
    cur = await conn.execute(
        "SELECT id FROM runs WHERE user_id=? AND thread_id=? AND id=?",
        (current_user_id(), thread_id, int(run_id)),
    )
    row = await cur.fetchone()
    if not row:
        raise ValueError("该轮次不属于当前会话")
    cur = await conn.execute(
        "DELETE FROM runs WHERE user_id=? AND thread_id=? AND id>=?",
        (current_user_id(), thread_id, int(run_id)),
    )
    await conn.commit()
    return {"ok": True, "deleted": cur.rowcount or 0}


async def delete_run(run_id: int) -> dict[str, Any]:
    """删除单条历史问答记录。"""
    conn = await _conn()
    cur = await conn.execute(
        "DELETE FROM runs WHERE user_id=? AND id=?", (current_user_id(), int(run_id))
    )
    await conn.commit()
    return {"ok": True, "deleted": cur.rowcount or 0}

async def clear_history() -> dict[str, Any]:
    """清空全部历史：删除所有会话、问答记录与会话摘要。"""
    conn = await _conn()
    uid = current_user_id()
    await conn.execute("DELETE FROM runs WHERE user_id=?", (uid,))
    await conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    await conn.execute("DELETE FROM conversation_summary WHERE user_id=?", (uid,))
    await conn.commit()
    return {"ok": True, "cleared": True}


async def save_run_feedback(
    run_id: int, rating: int, reason: str = ""
) -> dict[str, Any] | None:
    """给某轮回答打赞/踩；rating=0 表示撤销。只允许改自己的 run。"""
    if rating not in (-1, 0, 1):
        raise ValueError("rating 只能是 1 / -1 / 0")
    conn = await _conn()
    cur = await conn.execute(
        "SELECT id, question, tools FROM runs WHERE user_id=? AND id=?",
        (current_user_id(), int(run_id)),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    await conn.execute(
        "UPDATE runs SET feedback_rating=?, feedback_reason=?, feedback_at=?"
        " WHERE user_id=? AND id=?",
        (int(rating), str(reason or "").strip()[:200], now, current_user_id(), int(run_id)),
    )
    await conn.commit()
    cur = await conn.execute(
        "SELECT id, feedback_rating, feedback_reason, feedback_at FROM runs"
        " WHERE user_id=? AND id=?",
        (current_user_id(), int(run_id)),
    )
    out = await cur.fetchone()
    if rating < 0:
        # 点踩即样本：把"问的是什么/当时调了哪些工具"收进候选池，供人工确认后进题库
        from .eval_pool import add_candidate

        try:
            tools = json.loads(row["tools"] or "[]")
        except Exception:  # noqa: BLE001 — 老库/坏 JSON 不影响反馈本身
            tools = []
        await add_candidate(
            row["question"], [str(t) for t in tools], reason=reason, run_id=int(run_id)
        )
    return dict(out) if out is not None else None


async def feedback_summary() -> dict[str, Any]:
    """回答反馈汇总：总数、赞/踩、满意率与常见原因。"""
    rows = await fetch_all(
        "SELECT feedback_rating, feedback_reason FROM runs"
        " WHERE user_id=? AND feedback_rating <> 0",
        (current_user_id(),),
    )
    total = len(rows)
    positive = sum(1 for r in rows if int(r["feedback_rating"]) > 0)
    negative = total - positive
    reasons: dict[str, int] = {}
    for r in rows:
        key = str(r["feedback_reason"] or "").strip()
        if key:
            reasons[key] = reasons.get(key, 0) + 1
    top = sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    return {
        "total": total,
        "positive": positive,
        "negative": negative,
        "satisfaction_pct": round(positive * 100 / total, 1) if total else None,
        "top_reasons": [{"reason": k, "count": v} for k, v in top],
    }
