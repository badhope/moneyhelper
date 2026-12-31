"""销售前链路（ERP 补齐）：报价单 Quote → 销售订单 Sales Order → 销售发票。

- 报价单：draft → sent → accepted（或 rejected）→ converted（转销售订单）
- 销售订单：draft → confirmed → fulfilled（开票成功）；draft/confirmed → cancelled
- 开票时复用 `sales_invoice_create`（含客户信用额度校验），并把订单关联到发票。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..calculations.gl import to_cents
from ..timeutil import now_str as _now
from ..tz import today_cn
from ._core import _conn, fetch_all, fetch_one, get_write_lock
from .customer import customer_for_sale
from .procurement_common import _parse_date
from .sales_invoice import sales_invoice_create

_Q_SELECT = (
    "SELECT id,tenant_id,quote_no,customer_id,customer_name,quote_date,valid_until,"
    "amount_cents,tax_cents,status,notes,order_id,created_by,created_at,updated_at"
    " FROM quotes"
)
_O_SELECT = (
    "SELECT id,tenant_id,order_no,quote_id,customer_id,customer_name,order_date,"
    "expected_date,amount_cents,tax_cents,status,invoice_id,created_by,created_at,updated_at"
    " FROM sales_orders"
)


def _decorate(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    d["amount"] = round(int(d.get("amount_cents") or 0) / 100, 2)
    d["tax"] = round(int(d.get("tax_cents") or 0) / 100, 2)
    return d


async def _next_no(
    conn: Any, table: str, col: str, prefix: str, tenant_id: int, month: str
) -> str:
    row = await (
        await conn.execute(
            f"SELECT COUNT(*) AS n FROM {table} WHERE tenant_id=? AND {col} LIKE ?",
            (int(tenant_id), f"{prefix}-{month}-%"),
        )
    ).fetchone()
    seq = int((row or {"n": 0})["n"] if row else 0) + 1
    return f"{prefix}-{month}-{seq:04d}"


def _check_amount(amount: Any, tax: Any) -> tuple[int, int]:
    amount_cents = to_cents(amount)
    tax_cents = to_cents(tax or 0)
    if amount_cents <= 0:
        raise ValueError("金额必须大于 0")
    if tax_cents < 0:
        raise ValueError("税额不能为负")
    if tax_cents > amount_cents:
        raise ValueError("税额不能大于价税合计")
    return amount_cents, tax_cents


async def _resolve_customer(
    tenant_id: int, customer_id: int | None, customer_name: str
) -> tuple[int | None, str]:
    cust = await customer_for_sale(tenant_id, customer_id)
    name = str(customer_name or "").strip()[:120] or (str(cust["name"]) if cust else "")
    if not name:
        raise ValueError("客户名称必填")
    return (int(cust["id"]) if cust else None), name


# ------------------------------- 报价单 -------------------------------


async def quote_get(tenant_id: int, quote_id: int) -> dict[str, Any] | None:
    row = await fetch_one(_Q_SELECT + " WHERE tenant_id=? AND id=?", (int(tenant_id), int(quote_id)))
    return _decorate(row)


async def quote_list(tenant_id: int, status: str | None = None) -> list[dict[str, Any]]:
    sql = _Q_SELECT + " WHERE tenant_id=?"
    params: list[Any] = [int(tenant_id)]
    if status in ("draft", "sent", "accepted", "rejected", "converted", "expired"):
        sql += " AND status=?"
        params.append(status)
    sql += " ORDER BY id DESC LIMIT 300"
    return [_decorate(r) for r in await fetch_all(sql, tuple(params))]  # type: ignore[misc]


async def quote_create(
    tenant_id: int,
    customer_name: str = "",
    customer_id: int | None = None,
    quote_date: str = "",
    valid_until: str = "",
    amount: Any = 0,
    tax: Any = 0,
    notes: str = "",
    created_by: int | None = None,
) -> dict[str, Any]:
    cid, cname = await _resolve_customer(tenant_id, customer_id, customer_name)
    qdate = _parse_date(quote_date, "报价日期") if quote_date else today_cn().isoformat()
    until = _parse_date(valid_until, "有效期") if valid_until else ""
    if until and until < qdate:
        raise ValueError("有效期不能早于报价日期")
    amount_cents, tax_cents = _check_amount(amount, tax)
    month = datetime.now().strftime("%Y%m")
    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            qno = await _next_no(conn, "quotes", "quote_no", "QT", tenant_id, month)
            cur = await conn.execute(
                "INSERT INTO quotes(tenant_id,quote_no,customer_id,customer_name,quote_date,"
                "valid_until,amount_cents,tax_cents,status,notes,created_by,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,'draft',?,?,?,?)",
                (
                    int(tenant_id),
                    qno,
                    cid,
                    cname,
                    qdate,
                    until,
                    amount_cents,
                    tax_cents,
                    str(notes or "").strip()[:500],
                    created_by,
                    _now(),
                    _now(),
                ),
            )
            qid = int(cur.lastrowid)
            await conn.execute("COMMIT")
        except BaseException:
            await conn.execute("ROLLBACK")
            raise
    out = await quote_get(tenant_id, qid)
    assert out is not None
    return out


async def _transition(
    table: str, tenant_id: int, row_id: int, from_status: str | tuple[str, ...], to: str
) -> None:
    froms = (from_status,) if isinstance(from_status, str) else from_status
    marks = ",".join("?" for _ in froms)
    conn = await _conn()
    cur = await conn.execute(
        f"UPDATE {table} SET status=?,updated_at=? WHERE tenant_id=? AND id=?"
        f" AND status IN ({marks})",
        (to, _now(), int(tenant_id), int(row_id), *froms),
    )
    await conn.commit()
    if not cur.rowcount:
        raise ValueError("状态已变化，请刷新后重试")


async def quote_send(tenant_id: int, quote_id: int) -> dict[str, Any]:
    q = await quote_get(tenant_id, quote_id)
    if q is None:
        raise ValueError("报价单不存在")
    if q["status"] != "draft":
        raise ValueError("只有草稿报价单可以发送")
    await _transition("quotes", tenant_id, quote_id, "draft", "sent")
    out = await quote_get(tenant_id, quote_id)
    assert out is not None
    return out


async def quote_accept(tenant_id: int, quote_id: int) -> dict[str, Any]:
    q = await quote_get(tenant_id, quote_id)
    if q is None:
        raise ValueError("报价单不存在")
    if q["status"] != "sent":
        raise ValueError("只有已发送的报价单可以接受")
    until = str(q.get("valid_until") or "")
    if until and until < today_cn().isoformat():
        await _transition("quotes", tenant_id, quote_id, "sent", "expired")
        raise ValueError("报价单已过有效期")
    await _transition("quotes", tenant_id, quote_id, "sent", "accepted")
    out = await quote_get(tenant_id, quote_id)
    assert out is not None
    return out


async def quote_reject(tenant_id: int, quote_id: int) -> dict[str, Any]:
    q = await quote_get(tenant_id, quote_id)
    if q is None:
        raise ValueError("报价单不存在")
    if q["status"] != "sent":
        raise ValueError("只有已发送的报价单可以拒绝")
    await _transition("quotes", tenant_id, quote_id, "sent", "rejected")
    out = await quote_get(tenant_id, quote_id)
    assert out is not None
    return out


async def quote_convert(
    tenant_id: int, quote_id: int, created_by: int | None = None
) -> dict[str, Any]:
    """已接受报价 → 生成草稿销售订单，报价单标记 converted 并回写 order_id。"""
    q = await quote_get(tenant_id, quote_id)
    if q is None:
        raise ValueError("报价单不存在")
    if q["status"] != "accepted":
        raise ValueError("只有已接受的报价单可以转销售订单")
    today = today_cn().isoformat()
    month = datetime.now().strftime("%Y%m")
    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            cur = await conn.execute(
                "UPDATE quotes SET status='converted',updated_at=?"
                " WHERE tenant_id=? AND id=? AND status='accepted'",
                (_now(), int(tenant_id), int(quote_id)),
            )
            if not cur.rowcount:
                raise ValueError("报价单已被处理")
            ono = await _next_no(conn, "sales_orders", "order_no", "SO", tenant_id, month)
            cur2 = await conn.execute(
                "INSERT INTO sales_orders(tenant_id,order_no,quote_id,customer_id,customer_name,"
                "order_date,expected_date,amount_cents,tax_cents,status,created_by,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,'draft',?,?,?)",
                (
                    int(tenant_id),
                    ono,
                    int(quote_id),
                    q.get("customer_id"),
                    q["customer_name"],
                    today,
                    q.get("valid_until") or "",
                    int(q["amount_cents"]),
                    int(q["tax_cents"] or 0),
                    created_by,
                    _now(),
                    _now(),
                ),
            )
            oid = int(cur2.lastrowid)
            await conn.execute(
                "UPDATE quotes SET order_id=? WHERE tenant_id=? AND id=?",
                (oid, int(tenant_id), int(quote_id)),
            )
            await conn.execute("COMMIT")
        except BaseException:
            await conn.execute("ROLLBACK")
            raise
    out = await order_get(tenant_id, oid)
    assert out is not None
    return out


# ------------------------------ 销售订单 ------------------------------


async def order_get(tenant_id: int, order_id: int) -> dict[str, Any] | None:
    row = await fetch_one(_O_SELECT + " WHERE tenant_id=? AND id=?", (int(tenant_id), int(order_id)))
    return _decorate(row)


async def order_list(tenant_id: int, status: str | None = None) -> list[dict[str, Any]]:
    sql = _O_SELECT + " WHERE tenant_id=?"
    params: list[Any] = [int(tenant_id)]
    if status in ("draft", "confirmed", "invoicing", "fulfilled", "cancelled"):
        sql += " AND status=?"
        params.append(status)
    sql += " ORDER BY id DESC LIMIT 300"
    return [_decorate(r) for r in await fetch_all(sql, tuple(params))]  # type: ignore[misc]


async def order_create(
    tenant_id: int,
    customer_name: str = "",
    customer_id: int | None = None,
    order_date: str = "",
    expected_date: str = "",
    amount: Any = 0,
    tax: Any = 0,
    quote_id: int | None = None,
    created_by: int | None = None,
) -> dict[str, Any]:
    cid, cname = await _resolve_customer(tenant_id, customer_id, customer_name)
    odate = _parse_date(order_date, "订单日期") if order_date else today_cn().isoformat()
    exp = _parse_date(expected_date, "预计交付日") if expected_date else ""
    if exp and exp < odate:
        raise ValueError("预计交付日不能早于订单日期")
    amount_cents, tax_cents = _check_amount(amount, tax)
    if quote_id:
        q = await quote_get(tenant_id, int(quote_id))
        if q is None:
            raise ValueError("报价单不存在")
    month = datetime.now().strftime("%Y%m")
    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            ono = await _next_no(conn, "sales_orders", "order_no", "SO", tenant_id, month)
            cur = await conn.execute(
                "INSERT INTO sales_orders(tenant_id,order_no,quote_id,customer_id,customer_name,"
                "order_date,expected_date,amount_cents,tax_cents,status,created_by,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,'draft',?,?,?)",
                (
                    int(tenant_id),
                    ono,
                    int(quote_id) if quote_id else None,
                    cid,
                    cname,
                    odate,
                    exp,
                    amount_cents,
                    tax_cents,
                    created_by,
                    _now(),
                    _now(),
                ),
            )
            oid = int(cur.lastrowid)
            await conn.execute("COMMIT")
        except BaseException:
            await conn.execute("ROLLBACK")
            raise
    out = await order_get(tenant_id, oid)
    assert out is not None
    return out


async def order_confirm(tenant_id: int, order_id: int) -> dict[str, Any]:
    o = await order_get(tenant_id, order_id)
    if o is None:
        raise ValueError("销售订单不存在")
    if o["status"] != "draft":
        raise ValueError("只有草稿销售订单可以确认")
    await _transition("sales_orders", tenant_id, order_id, "draft", "confirmed")
    out = await order_get(tenant_id, order_id)
    assert out is not None
    return out


async def order_cancel(tenant_id: int, order_id: int) -> dict[str, Any]:
    o = await order_get(tenant_id, order_id)
    if o is None:
        raise ValueError("销售订单不存在")
    if o["status"] not in ("draft", "confirmed"):
        raise ValueError("只有草稿或已确认未开票的销售订单可以取消")
    await _transition("sales_orders", tenant_id, order_id, ("draft", "confirmed"), "cancelled")
    out = await order_get(tenant_id, order_id)
    assert out is not None
    return out


async def order_invoice(
    tenant_id: int,
    order_id: int,
    receivable_account_id: int,
    income_account_id: int,
    tax_payable_account_id: int | None = None,
    invoice_date: str = "",
    due_date: str = "",
    created_by: int | None = None,
) -> dict[str, Any]:
    """已确认销售订单 → 销售发票（草稿），订单标记 fulfilled 并回写 invoice_id。"""
    o = await order_get(tenant_id, order_id)
    if o is None:
        raise ValueError("销售订单不存在")
    if o["status"] != "confirmed":
        raise ValueError("只有已确认的销售订单可以开票")
    conn = await _conn()
    cur = await conn.execute(
        "UPDATE sales_orders SET status='invoicing',updated_at=?"
        " WHERE tenant_id=? AND id=? AND status='confirmed'",
        (_now(), int(tenant_id), int(order_id)),
    )
    await conn.commit()
    if not cur.rowcount:
        raise ValueError("销售订单已被处理")
    inv: dict[str, Any] | None = None
    try:
        inv = await sales_invoice_create(
            tenant_id,
            str(o["customer_name"]),
            invoice_date or today_cn().isoformat(),
            due_date,
            f"{int(o['amount_cents']) / 100:.2f}",
            f"{int(o['tax_cents'] or 0) / 100:.2f}",
            int(receivable_account_id),
            int(income_account_id),
            int(tax_payable_account_id) if tax_payable_account_id else None,
            created_by=created_by,
            customer_id=int(o["customer_id"]) if o.get("customer_id") else None,
            sales_order_id=int(order_id),
        )
        await conn.execute(
            "UPDATE sales_orders SET status='fulfilled',invoice_id=?,updated_at=?"
            " WHERE tenant_id=? AND id=? AND status='invoicing'",
            (int(inv["id"]), _now(), int(tenant_id), int(order_id)),
        )
        await conn.commit()
    except BaseException:
        try:
            await conn.execute(
                "UPDATE sales_orders SET status='confirmed',updated_at=?"
                " WHERE tenant_id=? AND id=? AND status='invoicing'",
                (_now(), int(tenant_id), int(order_id)),
            )
            await conn.commit()
        except Exception:  # noqa: BLE001
            pass
        raise
    order = await order_get(tenant_id, order_id)
    assert order is not None and inv is not None
    return {"order": order, "invoice": inv}
