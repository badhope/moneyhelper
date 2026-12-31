"""销售前链路路由（ERP 补齐）：报价单 Quote → 销售订单 Sales Order → 销售发票。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from .. import db
from ..db.tenant import current_user_id
from ._responses import bad as _bad
from ._sales_scope import read_scope, write_scope

router = APIRouter()


@router.get("/api/sales/quotes")
async def list_quotes(status: str | None = None, scope: int = Depends(read_scope)) -> Any:
    return {"quotes": await db.quote_list(scope, status)}


@router.post("/api/sales/quotes")
async def create_quote(payload: dict[str, Any], scope: int = Depends(write_scope)) -> Any:
    d = payload or {}
    try:
        q = await db.quote_create(
            scope,
            str(d.get("customer_name") or ""),
            int(d["customer_id"]) if d.get("customer_id") else None,
            str(d.get("quote_date") or ""),
            str(d.get("valid_until") or ""),
            d.get("amount"),
            d.get("tax") or 0,
            str(d.get("notes") or ""),
            current_user_id(),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "quote": q}


@router.get("/api/sales/quotes/{quote_id}")
async def get_quote(quote_id: int, scope: int = Depends(read_scope)) -> Any:
    q = await db.quote_get(scope, quote_id)
    if q is None:
        return _bad("报价单不存在", 404)
    return q


@router.post("/api/sales/quotes/{quote_id}/send")
async def send_quote(quote_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        q = await db.quote_send(scope, quote_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "quote": q}


@router.post("/api/sales/quotes/{quote_id}/accept")
async def accept_quote(quote_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        q = await db.quote_accept(scope, quote_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "quote": q}


@router.post("/api/sales/quotes/{quote_id}/reject")
async def reject_quote(quote_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        q = await db.quote_reject(scope, quote_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "quote": q}


@router.post("/api/sales/quotes/{quote_id}/convert")
async def convert_quote(quote_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        order = await db.quote_convert(scope, quote_id, current_user_id())
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "order": order}


@router.get("/api/sales/orders")
async def list_orders(status: str | None = None, scope: int = Depends(read_scope)) -> Any:
    return {"orders": await db.order_list(scope, status)}


@router.post("/api/sales/orders")
async def create_order(payload: dict[str, Any], scope: int = Depends(write_scope)) -> Any:
    d = payload or {}
    try:
        o = await db.order_create(
            scope,
            str(d.get("customer_name") or ""),
            int(d["customer_id"]) if d.get("customer_id") else None,
            str(d.get("order_date") or ""),
            str(d.get("expected_date") or ""),
            d.get("amount"),
            d.get("tax") or 0,
            int(d["quote_id"]) if d.get("quote_id") else None,
            current_user_id(),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "order": o}


@router.get("/api/sales/orders/{order_id}")
async def get_order(order_id: int, scope: int = Depends(read_scope)) -> Any:
    o = await db.order_get(scope, order_id)
    if o is None:
        return _bad("销售订单不存在", 404)
    return o


@router.post("/api/sales/orders/{order_id}/confirm")
async def confirm_order(order_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        o = await db.order_confirm(scope, order_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "order": o}


@router.post("/api/sales/orders/{order_id}/cancel")
async def cancel_order(order_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        o = await db.order_cancel(scope, order_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "order": o}


@router.post("/api/sales/orders/{order_id}/invoice")
async def invoice_order(
    order_id: int, payload: dict[str, Any], scope: int = Depends(write_scope)
) -> Any:
    """销售订单开票（生成草稿销售发票，订单转 fulfilled）。"""
    d = payload or {}
    try:
        out = await db.order_invoice(
            scope,
            order_id,
            int(d.get("receivable_account_id") or 0),
            int(d.get("income_account_id") or 0),
            int(d["tax_payable_account_id"]) if d.get("tax_payable_account_id") else None,
            str(d.get("invoice_date") or ""),
            str(d.get("due_date") or ""),
            current_user_id(),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, **out}
