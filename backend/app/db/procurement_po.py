"""采购单：查询/创建/提交/审批，关联供应商。"""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime
from typing import Any

from ..calculations.gl import to_cents
from ..timeutil import now_str as _now
from ._core import _conn, fetch_all, fetch_one, get_write_lock
from .procurement_common import _amount, _parse_date
from .procurement_vendor import _assert_vendor

_PO_SELECT = (
    "SELECT po.id,po.tenant_id,po.po_no,po.vendor_id,po.order_date,po.expected_date,"
    "po.amount_cents,po.description,po.status,po.approved_by,po.approved_at,"
    "po.created_at,po.updated_at,v.code AS vendor_code,v.name AS vendor_name"
    " FROM purchase_orders po"
    " LEFT JOIN vendors v ON v.id=po.vendor_id AND v.tenant_id=po.tenant_id"
)


async def po_lines_list(tenant_id: int, po_id: int) -> list[dict[str, Any]]:
    rows = await fetch_all(
        "SELECT id,po_id,line_no,description,quantity,unit_price_cents,amount_cents"
        " FROM purchase_order_lines WHERE tenant_id=? AND po_id=? ORDER BY line_no,id",
        (int(tenant_id), int(po_id)),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d["line_id"] = int(d["id"])
        d["quantity"] = float(d.get("quantity") or 0)
        d["unit_price"] = round(int(d.get("unit_price_cents") or 0) / 100, 2)
        d["amount"] = round(int(d.get("amount_cents") or 0) / 100, 2)
        out.append(d)
    return out


async def po_get(tenant_id: int, po_id: int) -> dict[str, Any] | None:
    row = await fetch_one(
        _PO_SELECT + " WHERE po.tenant_id=? AND po.id=?",
        (int(tenant_id), int(po_id)),
    )
    if row is None:
        return None
    po = _amount(row)
    po["lines"] = await po_lines_list(tenant_id, po_id)
    return po


def normalize_po_lines(lines: Any) -> list[dict[str, Any]]:
    """校验采购单明细行：数量 > 0、单价 >= 0，返回落库结构（金额分）。"""
    if not isinstance(lines, list) or not lines:
        raise ValueError("采购单明细 lines 至少需要一行")
    out: list[dict[str, Any]] = []
    for i, item in enumerate(lines):
        if not isinstance(item, dict):
            raise ValueError(f"采购单第 {i + 1} 行格式错误")
        try:
            qty = float(item.get("quantity"))
        except (TypeError, ValueError):
            raise ValueError(f"采购单第 {i + 1} 行数量不合法") from None
        if not math.isfinite(qty) or qty <= 0:
            raise ValueError(f"采购单第 {i + 1} 行数量必须大于 0")
        unit_cents = to_cents(item.get("unit_price"))
        if unit_cents < 0:
            raise ValueError(f"采购单第 {i + 1} 行单价不能为负")
        amount_cents = round(qty * unit_cents)
        out.append(
            {
                "line_no": i + 1,
                "description": str(item.get("description") or "").strip()[:300],
                "quantity": qty,
                "unit_price_cents": unit_cents,
                "amount_cents": amount_cents,
            }
        )
    return out


async def po_list(tenant_id: int) -> list[dict[str, Any]]:
    return [
        _amount(r)
        for r in await fetch_all(
            _PO_SELECT + " WHERE po.tenant_id=? ORDER BY po.id DESC LIMIT 300",
            (int(tenant_id),),
        )
    ]


async def po_create(
    tenant_id: int,
    vendor_id: int,
    order_date: str,
    expected_date: str,
    amount: Any,
    description: str = "",
    lines: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    await _assert_vendor(tenant_id, vendor_id)
    order_day = _parse_date(order_date, "采购日期")
    expected = _parse_date(expected_date, "预计到货日期") if expected_date else ""
    norm_lines: list[dict[str, Any]] = []
    if lines is not None:
        norm_lines = normalize_po_lines(lines)
        derived = sum(int(x["amount_cents"]) for x in norm_lines)
        if amount in (None, ""):
            amount_cents = derived
        else:
            amount_cents = to_cents(amount)
            if amount_cents != derived:
                raise ValueError("采购单金额与明细合计不一致")
    else:
        amount_cents = to_cents(amount)
    if amount_cents <= 0:
        raise ValueError("采购金额必须大于 0")
    month = datetime.now().strftime("%Y%m")
    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            row = await (
                await conn.execute(
                    "SELECT COUNT(*) AS n FROM purchase_orders"
                    " WHERE tenant_id=? AND po_no LIKE ?",
                    (int(tenant_id), f"PO-{month}-%"),
                )
            ).fetchone()
            seq = int(row["n"]) + 1 if row else 1
            po_no = f"PO-{month}-{seq:04d}"
            cur = await conn.execute(
                "INSERT INTO purchase_orders(tenant_id,po_no,vendor_id,order_date,"
                "expected_date,amount_cents,description,status,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,'draft',?,?)",
                (
                    int(tenant_id),
                    po_no,
                    int(vendor_id),
                    order_day,
                    expected,
                    amount_cents,
                    str(description or "")[:300],
                    _now(),
                    _now(),
                ),
            )
            po_id = int(cur.lastrowid)
            for ln in norm_lines:
                await conn.execute(
                    "INSERT INTO purchase_order_lines(tenant_id,po_id,line_no,description,"
                    "quantity,unit_price_cents,amount_cents,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        int(tenant_id),
                        po_id,
                        int(ln["line_no"]),
                        ln["description"],
                        float(ln["quantity"]),
                        int(ln["unit_price_cents"]),
                        int(ln["amount_cents"]),
                        _now(),
                    ),
                )
            await conn.execute("COMMIT")
        except sqlite3.IntegrityError as exc:
            await conn.execute("ROLLBACK")
            raise ValueError("采购单号冲突，请重试") from exc
        except BaseException:
            await conn.execute("ROLLBACK")
            raise
    created = await po_get(tenant_id, int(cur.lastrowid))
    assert created is not None
    return created


async def po_submit(tenant_id: int, po_id: int) -> dict[str, Any]:
    conn = await _conn()
    cur = await conn.execute(
        "UPDATE purchase_orders SET status='submitted',updated_at=?"
        " WHERE tenant_id=? AND id=? AND status='draft'",
        (_now(), int(tenant_id), int(po_id)),
    )
    await conn.commit()
    if not cur.rowcount:
        raise ValueError("只有草稿采购单可以提交")
    po = await po_get(tenant_id, po_id)
    assert po is not None
    return po


async def po_approve(tenant_id: int, po_id: int, approved_by: int) -> dict[str, Any]:
    conn = await _conn()
    cur = await conn.execute(
        "UPDATE purchase_orders SET status='approved',approved_by=?,approved_at=?,"
        "updated_at=? WHERE tenant_id=? AND id=? AND status='submitted'",
        (_now(), int(approved_by), _now(), int(tenant_id), int(po_id)),
    )
    await conn.commit()
    if not cur.rowcount:
        raise ValueError("只有已提交采购单可以审核")
    po = await po_get(tenant_id, po_id)
    assert po is not None
    return po
