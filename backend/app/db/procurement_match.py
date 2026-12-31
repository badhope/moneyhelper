"""采购三单匹配（ERP #12）：采购单(PO)明细 / 收货单(GRN) / 应付单行 → 数量与单价核对。

比对口径：
- 数量：应付行累计数量 vs 该采购行的累计收货数量（容差 `qty_tolerance_pct`，默认 0）；
- 单价：应付行加权单价 vs 采购行单价（容差 `price_tolerance_pct`，默认 2%）；
- 总额：应付明细合计 vs 应付单总额（差额 > 1 分报 AMOUNT_MISMATCH）；
- 没有 PO / 没录 GRN / 应付没录明细行都会给出明确 discrepancy code，不伪造 matched=true。
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from ..timeutil import now_str as _now
from ._core import _conn, fetch_all, fetch_one, get_write_lock
from .procurement_common import _parse_date
from .procurement_payable import payable_get
from .procurement_po import po_get

_GRN_SELECT = (
    "SELECT g.id,g.tenant_id,g.grn_no,g.po_id,g.vendor_id,g.receipt_date,g.note,"
    "g.status,g.created_by,g.created_at,po.po_no,v.name AS vendor_name"
    " FROM goods_receipts g"
    " LEFT JOIN purchase_orders po ON po.id=g.po_id AND po.tenant_id=g.tenant_id"
    " LEFT JOIN vendors v ON v.id=g.vendor_id AND v.tenant_id=g.tenant_id"
)


def _decorate_grn(row: Any) -> dict[str, Any]:
    return dict(row)


async def _grn_lines(tenant_id: int, grn_id: int) -> list[dict[str, Any]]:
    rows = await fetch_all(
        "SELECT l.id,l.grn_id,l.po_line_id,l.quantity,pl.line_no,pl.description,"
        "pl.unit_price_cents"
        " FROM goods_receipt_lines l"
        " LEFT JOIN purchase_order_lines pl ON pl.id=l.po_line_id AND pl.tenant_id=l.tenant_id"
        " WHERE l.tenant_id=? AND l.grn_id=? ORDER BY l.id",
        (int(tenant_id), int(grn_id)),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d["line_id"] = int(d["id"])
        d["quantity"] = float(d.get("quantity") or 0)
        up = int(d.get("unit_price_cents") or 0)
        d["unit_price"] = round(up / 100, 2)
        d["amount_cents"] = round(d["quantity"] * up)
        d["amount"] = round(d["amount_cents"] / 100, 2)
        out.append(d)
    return out


async def grn_get(tenant_id: int, grn_id: int) -> dict[str, Any] | None:
    row = await fetch_one(
        _GRN_SELECT + " WHERE g.tenant_id=? AND g.id=?",
        (int(tenant_id), int(grn_id)),
    )
    if row is None:
        return None
    out = _decorate_grn(row)
    out["lines"] = await _grn_lines(tenant_id, grn_id)
    out["total_amount_cents"] = sum(int(x["amount_cents"]) for x in out["lines"])
    out["total_amount"] = round(out["total_amount_cents"] / 100, 2)
    return out


async def grn_list_by_po(tenant_id: int, po_id: int) -> list[dict[str, Any]]:
    rows = await fetch_all(
        _GRN_SELECT + " WHERE g.tenant_id=? AND g.po_id=? ORDER BY g.id DESC LIMIT 300",
        (int(tenant_id), int(po_id)),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        g = _decorate_grn(r)
        g["lines"] = await _grn_lines(tenant_id, int(g["id"]))
        g["total_amount_cents"] = sum(int(x["amount_cents"]) for x in g["lines"])
        g["total_amount"] = round(g["total_amount_cents"] / 100, 2)
        out.append(g)
    return out


async def grn_create(
    tenant_id: int,
    po_id: int,
    receipt_date: str = "",
    lines: list[dict[str, Any]] | None = None,
    note: str = "",
    created_by: int | None = None,
) -> dict[str, Any]:
    po = await po_get(tenant_id, int(po_id or 0))
    if po is None:
        raise ValueError("采购单不存在")
    if po["status"] != "approved":
        raise ValueError("只有已审核采购单可以登记收货")
    po_lines = {int(x["id"]): x for x in (po.get("lines") or [])}
    if not po_lines:
        raise ValueError("该采购单没有明细行，无法收货")
    rdate = _parse_date(receipt_date, "收货日期") if receipt_date else _now()[:10]
    if not isinstance(lines, list) or not lines:
        raise ValueError("收货明细 lines 至少需要一行")
    norm: list[dict[str, Any]] = []
    for i, item in enumerate(lines):
        if not isinstance(item, dict):
            raise ValueError(f"收货第 {i + 1} 行格式错误")
        try:
            plid = int(item.get("po_line_id") or 0)
        except (TypeError, ValueError):
            raise ValueError(f"收货第 {i + 1} 行 po_line_id 不合法") from None
        pol = po_lines.get(plid)
        if pol is None:
            raise ValueError(f"收货第 {i + 1} 行采购明细不存在")
        try:
            qty = float(item.get("quantity"))
        except (TypeError, ValueError):
            raise ValueError(f"收货第 {i + 1} 行数量不合法") from None
        if not math.isfinite(qty) or qty <= 0:
            raise ValueError(f"收货第 {i + 1} 行数量必须大于 0")
        norm.append({"po_line_id": plid, "quantity": qty})

    month = datetime.now().strftime("%Y%m")
    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            pending: dict[int, float] = {}
            for ln in norm:
                plid = int(ln["po_line_id"])
                row = await (
                    await conn.execute(
                        "SELECT COALESCE(SUM(l.quantity),0) AS q FROM goods_receipt_lines l"
                        " JOIN goods_receipts g ON g.id=l.grn_id AND g.tenant_id=l.tenant_id"
                        " WHERE l.tenant_id=? AND l.po_line_id=?",
                        (int(tenant_id), plid),
                    )
                ).fetchone()
                already = float(row["q"] if row else 0)
                ordered = float(po_lines[plid]["quantity"])
                # 同一请求里重复出现的明细行要累计校验，不能逐行各算各的。
                pending[plid] = pending.get(plid, 0.0) + float(ln["quantity"])
                if already + pending[plid] > ordered + 1e-9:
                    raise ValueError(
                        f"收货数量超过采购数量：第 {po_lines[plid]['line_no']} 行"
                        f"已收 {already:g}，本单 {pending[plid]:g}，订购 {ordered:g}"
                    )
            row = await (
                await conn.execute(
                    "SELECT COUNT(*) AS n FROM goods_receipts WHERE tenant_id=? AND grn_no LIKE ?",
                    (int(tenant_id), f"GR-{month}-%"),
                )
            ).fetchone()
            seq = (int(row["n"]) if row else 0) + 1
            grn_no = f"GR-{month}-{seq:04d}"
            cur = await conn.execute(
                "INSERT INTO goods_receipts(tenant_id,grn_no,po_id,vendor_id,receipt_date,"
                "note,status,created_by,created_at) VALUES(?,?,?,?,?,?,'posted',?,?)",
                (
                    int(tenant_id),
                    grn_no,
                    int(po_id),
                    int(po["vendor_id"]),
                    rdate,
                    str(note or "").strip()[:300],
                    created_by,
                    _now(),
                ),
            )
            gid = int(cur.lastrowid)
            for ln in norm:
                await conn.execute(
                    "INSERT INTO goods_receipt_lines(tenant_id,grn_id,po_line_id,quantity,created_at)"
                    " VALUES(?,?,?,?,?)",
                    (int(tenant_id), gid, int(ln["po_line_id"]), float(ln["quantity"]), _now()),
                )
            await conn.execute("COMMIT")
        except Exception as exc:
            await conn.execute("ROLLBACK")
            if type(exc).__name__ == "IntegrityError":
                raise ValueError("收货单号冲突，请重试") from exc
            raise
    out = await grn_get(tenant_id, gid)
    assert out is not None
    return out


async def match_payable(
    tenant_id: int,
    payable_id: int,
    price_tolerance_pct: float = 2.0,
    qty_tolerance_pct: float = 0.0,
) -> dict[str, Any]:
    try:
        ptol = float(price_tolerance_pct)
        qtol = float(qty_tolerance_pct)
    except (TypeError, ValueError):
        raise ValueError("容差必须是非负数字") from None
    if not math.isfinite(ptol) or not math.isfinite(qtol) or ptol < 0 or qtol < 0:
        raise ValueError("容差必须是非负有限数字")
    payable = await payable_get(tenant_id, payable_id)
    if payable is None:
        raise ValueError("应付单不存在")
    base = {
        "payable_id": int(payable_id),
        "payable_no": payable["payable_no"],
        "po_id": payable.get("po_id"),
        "price_tolerance_pct": ptol,
        "qty_tolerance_pct": qtol,
    }
    if not payable.get("po_id"):
        return {
            **base,
            "matched": False,
            "reason": "未关联采购单",
            "discrepancies": [{"code": "NO_PO", "message": "应付单未关联采购单"}],
            "lines": [],
            "totals": {},
        }
    po = await po_get(tenant_id, int(payable["po_id"]))
    if po is None:
        raise ValueError("关联采购单不存在")
    po_lines = po.get("lines") or []
    pay_lines = payable.get("lines") or []
    disc: list[dict[str, Any]] = []
    if not po_lines:
        disc.append({"code": "NO_PO_LINES", "message": "采购单没有明细行，无法三单匹配"})
    if not pay_lines:
        disc.append({"code": "NO_PAYABLE_LINES", "message": "应付单没有明细行，无法三单匹配"})
    rec_rows = await fetch_all(
        "SELECT l.po_line_id,COALESCE(SUM(l.quantity),0) AS qty"
        " FROM goods_receipt_lines l JOIN goods_receipts g ON g.id=l.grn_id"
        " AND g.tenant_id=l.tenant_id WHERE l.tenant_id=? AND g.po_id=? GROUP BY l.po_line_id",
        (int(tenant_id), int(po["id"])),
    )
    received_map = {int(r["po_line_id"]): float(r["qty"] or 0) for r in rec_rows}
    if sum(received_map.values()) <= 0:
        disc.append({"code": "NO_RECEIPT", "message": "尚未登记任何收货单(GRN)"})
    billed_by_line: dict[int, list[dict[str, Any]]] = {}
    for pl in pay_lines:
        plid = pl.get("po_line_id")
        if plid is None:
            continue
        billed_by_line.setdefault(int(plid), []).append(pl)
    matched_lines: list[dict[str, Any]] = []
    for line in po_lines:
        lid = int(line["id"])
        ordered = float(line.get("quantity") or 0)
        received = received_map.get(lid, 0.0)
        billed = billed_by_line.get(lid, [])
        billed_qty = sum(float(x.get("quantity") or 0) for x in billed)
        billed_amount = sum(int(x.get("amount_cents") or 0) for x in billed)
        po_price = int(line.get("unit_price_cents") or 0)
        billed_price = (billed_amount / billed_qty) if billed_qty > 0 else 0.0
        qty_ok = True
        if abs(billed_qty - received) > max(abs(received) * qtol / 100.0, 1e-6):
            qty_ok = False
            disc.append(
                {
                    "code": "QTY_MISMATCH",
                    "po_line_id": lid,
                    "message": f"第{line['line_no']}行数量不符：应收/收 {received:g}，应付 {billed_qty:g}",
                }
            )
        price_ok = True
        if billed_qty > 0 and abs(billed_price - po_price) > max(po_price * ptol / 100.0, 0.01):
            price_ok = False
            disc.append(
                {
                    "code": "PRICE_MISMATCH",
                    "po_line_id": lid,
                    "message": (
                        f"第{line['line_no']}行单价不符：采购 {po_price / 100:.2f}，"
                        f"应付 {billed_price / 100:.2f}（容差 {ptol:g}%）"
                    ),
                }
            )
        if billed_qty > ordered + 1e-6:
            disc.append(
                {
                    "code": "OVER_BILLED",
                    "po_line_id": lid,
                    "message": f"第{line['line_no']}行应付数量 {billed_qty:g} 超过采购数量 {ordered:g}",
                }
            )
        matched_lines.append(
            {
                "po_line_id": lid,
                "line_no": line["line_no"],
                "description": line.get("description") or "",
                "ordered_qty": ordered,
                "received_qty": received,
                "billed_qty": billed_qty,
                "po_unit_price_cents": po_price,
                "billed_unit_price_cents": round(billed_price, 4),
                "po_unit_price": round(po_price / 100, 2),
                "billed_unit_price": round(billed_price / 100, 2),
                "qty_ok": qty_ok,
                "price_ok": price_ok,
            }
        )
    po_amount = int(po.get("amount_cents") or 0)
    payable_amount = int(payable.get("amount_cents") or 0)
    billed_total = sum(int(x.get("amount_cents") or 0) for x in pay_lines)
    if pay_lines and abs(billed_total - payable_amount) > 1:
        disc.append(
            {
                "code": "AMOUNT_MISMATCH",
                "message": (
                    f"应付明细合计 {billed_total / 100:.2f} 与应付单总额 "
                    f"{payable_amount / 100:.2f} 不一致"
                ),
            }
        )
    received_value = sum(
        round(received_map.get(int(x["id"]), 0.0) * int(x.get("unit_price_cents") or 0))
        for x in po_lines
    )
    return {
        **base,
        "matched": bool(not disc and po_lines and pay_lines),
        "reason": "" if not disc else disc[0]["code"],
        "discrepancies": disc,
        "lines": matched_lines,
        "totals": {
            "po_amount_cents": po_amount,
            "po_amount": round(po_amount / 100, 2),
            "received_value_cents": int(received_value),
            "received_value": round(received_value / 100, 2),
            "billed_total_cents": int(billed_total),
            "billed_total": round(billed_total / 100, 2),
            "payable_amount_cents": payable_amount,
            "payable_amount": round(payable_amount / 100, 2),
        },
    }
