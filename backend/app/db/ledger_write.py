"""单笔流水增删改：金额/分类校验与回滚快照。"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from typing import Any

from ._core import (
    _ACTIVE_KEY,
    _active_member_id,
    _conn,
    _fetch_member,
    _mark_user_data,
)
from .tenant import current_user_id
from .undo import _record_snapshot, _row_to_json


async def add_transaction(
    date: str,
    item: str,
    category: str,
    amount: float,
    owner_id: int | None = None,
    is_shared: bool | None = None,
    note: str = "",
    tags: str | list[str] = "",
    reconciled: bool | int = 0,
    currency: str = "",
    fx_rate: float | None = None,
) -> dict[str, Any]:
    """入账唯一入口：所有路径（手动 / 一句话记账 / CSV 导入）都必须经过这里。

    currency / fx_rate（多币种 B-01）：currency 为空或等于基准币时按基准币原样入账；
    外币时 amount 视为该币种的原币金额，按 fx_rate（缺省取 date 当日汇率）折算成
    基准币金额写入 amount（既有报表口径不变）；缺汇率抛 ValueError。

    在此统一做真实日历校验与金额校验——`2026-13-99` 这类正则放行的
    脏日期会污染月度统计（趋势 / 预算 / 现金流），必须在写入前拦截。

    owner_id: 归属成员 id；未指定时尝试取当前活跃成员，无活跃成员则为 NULL（我的账本模式）
    is_shared: 是否共享；未指定时 owner 身份自动 1，viewer/member 默认 0（私有）
    note / tags / reconciled: 对标 Firefly III 的交易备注 / 标签 / 对账标记（txmeta 归一化）
    """
    d = str(date).strip()
    amt = float(amount)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        raise ValueError(f"日期需为 YYYY-MM-DD：{d!r}") from None
    try:
        datetime.strptime(d, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"日期不是有效日历日：{d!r}") from None
    # 拒绝 0 / NaN / ±Inf：SQLite 会把 Inf 原样存下，而 JSONResponse 用
    # allow_nan=False 序列化时抛 ValueError → 整个 dashboard/持仓接口持续 500，
    # 用户连打开列表删掉这条坏数据都做不到。
    if amt == 0 or not math.isfinite(amt):
        raise ValueError("金额必须是有限非零数字")

    # 解析 owner_id
    resolved_owner = owner_id
    if resolved_owner is None:
        active = _active_member_id.get(_ACTIVE_KEY)
        if active is not None:
            resolved_owner = active

    # 解析 is_shared
    resolved_shared = is_shared
    if resolved_shared is None and resolved_owner is not None:
        # 查成员角色：owner/admin 的流水自动共享
        m = await _fetch_member(resolved_owner)
        resolved_shared = bool(m and m.get("role") in ("owner", "admin"))
    if resolved_shared is None:
        resolved_shared = 1  # 默认值：无 owner 时保持向后兼容

    from ..txmeta import normalize_note, normalize_reconciled, normalize_tags
    from .tenant import current_user_id

    item_text = str(item).strip()[:80] or "未命名"
    category_text = str(category).strip()[:20] or "其他"
    note_text = normalize_note(note)
    tags_text = normalize_tags(tags)
    rec = normalize_reconciled(reconciled)
    # 账本自动规则（Firefly III Rules 语义）：入账前按当前用户规则改字段
    from .ledger_rules import apply_for_current_user

    applied = await apply_for_current_user(
        {
            "date": d,
            "item": item_text,
            "category": category_text,
            "amount": amt,
            "note": note_text,
            "tags": tags_text,
        }
    )
    tx_out = applied["transaction"]
    item_text = tx_out.get("item", item_text)
    category_text = tx_out.get("category", category_text)
    note_text = normalize_note(tx_out.get("note", note_text))
    tags_text = normalize_tags(tx_out.get("tags", tags_text))
    new_date = str(tx_out.get("date") or d)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", new_date):
        d = new_date
    new_amount = tx_out.get("amount", amt)
    if isinstance(new_amount, (int, float)) and math.isfinite(float(new_amount)) and float(new_amount) != 0:
        amt = float(new_amount)

    # 多币种换算：amt 是原币金额（currency 为空/基准币时即基准币金额）
    from . import currency as _currency

    cur_code, orig_amt, base_amt, fx = await _currency.resolve_entry(
        amt, currency, d, fx_rate
    )

    conn = await _conn()
    cur = await conn.execute(
        "INSERT INTO transactions(user_id,date,item,category,amount,owner_id,is_shared,note,tags,reconciled,"
        "currency,orig_amount,fx_rate)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            current_user_id(),
            d,
            item_text,
            category_text,
            base_amt,
            resolved_owner,
            1 if resolved_shared else 0,
            note_text,
            tags_text,
            rec,
            cur_code,
            orig_amt,
            fx,
        ),
    )
    # 撤销快照：新增前 before_json='{}'，撤回时按 entity_id(=id) 可以直接 DELETE 这条新流水
    await _record_snapshot("transaction", str(cur.lastrowid), "{}")
    await _mark_user_data(conn)
    await conn.commit()
    try:
        from .webhooks import enqueue_event

        await enqueue_event(
            "store_transaction",
            {
                "id": cur.lastrowid,
                "date": d,
                "item": item_text,
                "category": category_text,
                "amount": base_amt,
                "currency": cur_code,
                "orig_amount": orig_amt,
                "fx_rate": fx,
                "note": note_text,
                "tags": tags_text,
                "reconciled": rec,
            },
        )
    except Exception:  # noqa: BLE001 — webhook 入队失败不能影响入账
        pass
    return {
        "ok": True,
        "id": cur.lastrowid,
        "amount": base_amt,
        "currency": cur_code,
        "orig_amount": orig_amt,
        "fx_rate": fx,
    }


async def delete_transaction(tx_id: int) -> dict[str, Any]:
    conn = await _conn()
    # 撤销快照：记录删除前的全量旧行，撤回时 INSERT OR REPLACE 恢复
    old = await (
        await conn.execute(
            "SELECT * FROM transactions WHERE user_id=? AND id=?",
            (current_user_id(), int(tx_id)),
        )
    ).fetchone()
    if old is None:
        return {"ok": False, "deleted": 0}
    await _record_snapshot("transaction", str(tx_id), _row_to_json(old))
    cur = await conn.execute(
        "DELETE FROM transactions WHERE user_id=? AND id=?", (current_user_id(), int(tx_id))
    )
    await _mark_user_data(conn)
    await conn.commit()
    if cur.rowcount:
        try:
            from .webhooks import enqueue_event

            await enqueue_event("destroy_transaction", {"id": int(tx_id)})
        except Exception:  # noqa: BLE001 — webhook 入队失败不能影响删除
            pass
    return {"ok": True, "deleted": cur.rowcount}


async def update_transaction(
    tx_id: int,
    *,
    date: str | None = None,
    item: str | None = None,
    category: str | None = None,
    amount: float | None = None,
    owner_id: int | str | None = None,
    is_shared: bool | None = None,
    note: str | None = None,
    tags: str | list[str] | None = None,
    reconciled: bool | int | None = None,
    currency: str | None = None,
    fx_rate: float | None = None,
) -> dict[str, Any]:
    """编辑一条流水。只传需要改的字段（None 表示不动），金额 0 / NaN 拒绝。

    多币种（B-01b）：
    - 显式传 currency：amount（若传）视为该币种的原币金额，按 fx_rate / 当日汇率折算；
    - 不传 currency 只传 amount：按基准币金额改（兼容旧前端），原币金额按 fx 反推；
    - 只改日期（外币流水）：按新日期汇率重算基准币金额。
    """

    from ..txmeta import normalize_note, normalize_reconciled, normalize_tags

    conn = await _conn()
    cur = await conn.execute(
        "SELECT date,item,category,amount,owner_id,is_shared,note,tags,reconciled,"
        "currency,orig_amount,fx_rate FROM transactions"
        " WHERE user_id=? AND id=?",
        (current_user_id(), int(tx_id)),
    )
    row = await cur.fetchone()
    if row is None:
        raise ValueError(f"流水 {tx_id} 不存在")
    old_date, old_item, old_cat, old_amt = (
        row["date"],
        row["item"],
        row["category"],
        row["amount"],
    )
    old_owner = row["owner_id"]
    old_shared = row["is_shared"]
    old_note = row["note"] or ""
    old_tags = row["tags"] or ""
    old_rec = int(row["reconciled"] or 0)
    old_cur = str(row["currency"] or "")
    old_orig = row["orig_amount"]
    old_fx = float(row["fx_rate"] or 1.0)
    # 撤销快照：写入操作前的全量旧行（含 note/tags/reconciled/币种），撤回时恢复
    await _record_snapshot(
        "transaction",
        str(tx_id),
        json.dumps(
            {
                "id": int(tx_id),
                "date": old_date,
                "item": old_item,
                "category": old_cat,
                "amount": old_amt,
                "owner_id": old_owner,
                "is_shared": old_shared,
                "note": old_note,
                "tags": old_tags,
                "reconciled": old_rec,
                "currency": old_cur,
                "orig_amount": old_orig if old_orig is not None else old_amt,
                "fx_rate": old_fx,
            },
            ensure_ascii=False,
        ),
    )

    d = str(date).strip() if date is not None else old_date
    it = str(item).strip()[:80] if item is not None else old_item
    cat = (str(category).strip()[:20] or "其他") if category is not None else old_cat
    amt = float(amount) if amount is not None else old_amt
    own = int(owner_id) if owner_id is not None and owner_id != "" else old_owner
    shr = (1 if is_shared else 0) if is_shared is not None else old_shared
    nt = normalize_note(note) if note is not None else old_note
    tg = normalize_tags(tags) if tags is not None else old_tags
    rc = normalize_reconciled(reconciled) if reconciled is not None else old_rec

    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        raise ValueError(f"日期需为 YYYY-MM-DD：{d!r}")
    try:
        datetime.strptime(d, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"日期不是有效日历日：{d!r}") from None
    if not it:
        it = "未命名"
    if amt == 0 or not math.isfinite(amt):
        raise ValueError("金额不能为 0、NaN 或无穷")

    # 多币种字段（B-01b）：见 docstring 三条口径
    from . import currency as _currency

    base_code = await _currency.get_base_currency()
    if currency is not None:
        orig_candidate = (
            float(amount)
            if amount is not None
            else (float(old_orig) if old_orig is not None else old_amt)
        )
        cur_code, orig_amt, amt, fx = await _currency.resolve_entry(
            orig_candidate, currency, d, fx_rate
        )
    else:
        cur_code = old_cur or base_code
        if amount is not None:
            if cur_code == base_code:
                orig_amt, fx = amt, 1.0
            else:
                orig_amt = round(amt / old_fx, 2) if old_fx > 0 else amt
                fx = old_fx
        else:
            orig_amt = float(old_orig) if old_orig is not None else old_amt
            if cur_code == base_code:
                fx, amt = 1.0, orig_amt
            elif d != old_date or fx_rate is not None:
                _, _, amt, fx = await _currency.resolve_entry(
                    orig_amt, cur_code, d, fx_rate
                )
            else:
                fx, amt = old_fx, old_amt

    await conn.execute(
        "UPDATE transactions SET date=?,item=?,category=?,amount=?,owner_id=?,is_shared=?,"
        "note=?,tags=?,reconciled=?,currency=?,orig_amount=?,fx_rate=?"
        " WHERE user_id=? AND id=?",
        (d, it, cat, amt, own, shr, nt, tg, rc, cur_code, orig_amt, fx, current_user_id(), int(tx_id)),
    )
    await _mark_user_data(conn)
    await conn.commit()
    try:
        from .webhooks import enqueue_event

        await enqueue_event(
            "update_transaction",
            {
                "id": int(tx_id),
                "date": d,
                "item": it,
                "category": cat,
                "amount": amt,
                "currency": cur_code,
                "orig_amount": orig_amt,
                "fx_rate": fx,
                "note": nt,
                "tags": tg,
                "reconciled": rc,
            },
        )
    except Exception:  # noqa: BLE001 — webhook 入队失败不能影响编辑
        pass
    return {
        "ok": True,
        "id": int(tx_id),
        "amount": amt,
        "currency": cur_code,
        "orig_amount": orig_amt,
        "fx_rate": fx,
    }
