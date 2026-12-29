"""负债与订阅域。"""
from __future__ import annotations

from datetime import date
from typing import Any

from ._core import (
    _clean_due_day,
    _conn,
    _mark_user_data,
)
from .undo import _record_snapshot, _row_to_json


async def add_debt(d: dict[str, Any]) -> dict[str, Any]:
    conn = await _conn()
    clean = {
        "name": str(d.get("name", "")).strip(),
        "monthly": float(d.get("monthly", 0) or 0),
        "balance": float(d.get("balance", 0) or 0),
        "rate": float(d.get("rate", 0) or 0),
        "due_day": _clean_due_day(d.get("due_day", "")),
    }
    if not clean["name"]:
        raise ValueError("名称不能为空")
    from .tenant import current_user_id

    uid = current_user_id()
    # 撤销快照：upsert 前的状态（已存在=旧行，新增='{}'）
    existing = await (
        await conn.execute(
            "SELECT * FROM debts WHERE user_id=? AND name=?", (uid, clean["name"])
        )
    ).fetchone()
    await _record_snapshot("debt", clean["name"], _row_to_json(existing))
    await conn.execute(
        "INSERT INTO debts(user_id,name,monthly,balance,rate,due_day)"
        " VALUES(:user_id,:name,:monthly,:balance,:rate,:due_day)"
        " ON CONFLICT(user_id,name) DO UPDATE SET monthly=excluded.monthly,"
        " balance=excluded.balance, rate=excluded.rate, due_day=excluded.due_day",
        {**clean, "user_id": uid},
    )
    await _mark_user_data(conn)
    await conn.commit()
    return {"ok": True, "name": clean["name"]}


async def _delete_by_name(table: str, kind: str, name: str) -> dict[str, Any]:
    """按「用户 + 名称」删一行，删前写撤销快照。

    `delete_debt` / `delete_subscription` 原本是逐字复制的两份实现，只有表名与
    快照 kind 不同。收敛成一份后，新增同类实体（如保险、学费）只要调用本函数。
    table 只允许传本模块内的常量，不来自请求参数，因此不存在注入面。
    """
    from .tenant import current_user_id

    conn = await _conn()
    uid = current_user_id()
    # 撤销快照：记录删除前的完整旧行，撤回时 INSERT OR REPLACE 恢复
    old = await (
        await conn.execute(f"SELECT * FROM {table} WHERE user_id=? AND name=?", (uid, name))
    ).fetchone()
    if old is None:
        return {"ok": False, "deleted": 0}
    await _record_snapshot(kind, name, _row_to_json(old))
    cur = await conn.execute(f"DELETE FROM {table} WHERE user_id=? AND name=?", (uid, name))
    await _mark_user_data(conn)
    await conn.commit()
    return {"ok": True, "deleted": cur.rowcount}


async def delete_debt(name: str) -> dict[str, Any]:
    return await _delete_by_name("debts", "debt", name)


async def add_subscription(s: dict[str, Any]) -> dict[str, Any]:
    conn = await _conn()
    auto_post = s.get("auto_post", False)
    if isinstance(auto_post, str):
        auto_post = auto_post.strip().lower() in {"1", "true", "yes", "on"}
    clean = {
        "name": str(s.get("name", "")).strip(),
        "monthly": float(s.get("monthly", 0) or 0),
        "note": str(s.get("note", "")).strip(),
        "due_day": _clean_due_day(s.get("due_day", "")),
        "auto_post": 1 if auto_post else 0,
    }
    if not clean["name"]:
        raise ValueError("名称不能为空")
    if clean["monthly"] <= 0:
        raise ValueError("月支出需大于 0")
    from .tenant import current_user_id

    uid = current_user_id()
    # 撤销快照：upsert 前的状态（已存在=旧行，新增='{}'）
    existing = await (
        await conn.execute(
            "SELECT * FROM subscriptions WHERE user_id=? AND name=?", (uid, clean["name"])
        )
    ).fetchone()
    await _record_snapshot("subscription", clean["name"], _row_to_json(existing))
    await conn.execute(
        "INSERT INTO subscriptions(user_id,name,monthly,note,due_day,auto_post)"
        " VALUES(:user_id,:name,:monthly,:note,:due_day,:auto_post)"
        " ON CONFLICT(user_id,name) DO UPDATE SET monthly=excluded.monthly,"
        " note=excluded.note, due_day=excluded.due_day, auto_post=excluded.auto_post",
        {**clean, "user_id": uid},
    )
    await _mark_user_data(conn)
    await conn.commit()
    return {"ok": True, "name": clean["name"]}


async def delete_subscription(name: str) -> dict[str, Any]:
    return await _delete_by_name("subscriptions", "subscription", name)


async def post_due_subscriptions(as_of: date | None = None) -> dict[str, Any]:
    """到扣款日自动记一笔流水（对标 Firefly III Recurrence 自动生成交易）。

    - 只处理 auto_post=1 且 due_day 有效（1–31）的订阅；
    - 当月扣款日已到（as_of >= 当月 due_day；当月不足 31 号时夹到月末）且本月还没自动记过
      （last_posted != YYYY-MM）→ 记一笔：date=扣款日、item=订阅名、category=订阅、amount=-monthly；
    - 同月只记一次（last_posted）；如果库里已有同名同日同额的流水（手工记过）→ 只标已记、不重复入账。
    返回 {"posted": n, "items": [...], "skipped": n}。
    """
    import calendar
    from datetime import date as _date

    from ._core import fetch_one
    from .ledger_write import add_transaction
    from .queries import list_subscriptions

    day = as_of or _date.today()
    month = day.strftime("%Y-%m")
    from .tenant import current_user_id

    uid = current_user_id()
    posted: list[dict[str, Any]] = []
    skipped = 0
    for sub in await list_subscriptions():
        if not int(sub.get("auto_post") or 0):
            continue
        dd = str(sub.get("due_day") or "").strip()
        if not dd.isdigit():
            continue
        due_day = int(dd)
        if not 1 <= due_day <= 31:
            continue
        if str(sub.get("last_posted") or "") == month:
            continue
        last_dom = calendar.monthrange(day.year, day.month)[1]
        due = _date(day.year, day.month, min(due_day, last_dom))
        if day < due:
            continue
        name = str(sub.get("name") or "").strip()
        amount = -round(float(sub.get("monthly") or 0), 2)
        if not name or amount >= 0:
            continue
        exists = await fetch_one(
            "SELECT id FROM transactions WHERE user_id=? AND date=? AND item=?"
            " AND ABS(amount - ?) < 0.005 LIMIT 1",
            (uid, due.isoformat(), name, amount),
        )
        if exists is None:
            await add_transaction(due.isoformat(), name, "订阅", amount)
        conn = await _conn()
        await conn.execute(
            "UPDATE subscriptions SET last_posted=? WHERE user_id=? AND name=?",
            (month, uid, name),
        )
        await conn.commit()
        if exists is None:
            posted.append({"name": name, "date": due.isoformat(), "amount": amount})
        else:
            skipped += 1
    return {"posted": len(posted), "items": posted, "skipped": skipped}
