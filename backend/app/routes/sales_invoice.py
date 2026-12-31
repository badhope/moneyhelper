"""销售发票（应收）路由（C2-03）：创建/提交/确认收入/收款/作废 + 应收应付汇总。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from .. import auth, db
from ..db.tenant import current_user_id
from ._responses import bad as _bad
from ._scope import tenant_permission_scope

router = APIRouter()


async def _read_scope(
    tenant_id: int | None = Query(default=None),
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await tenant_permission_scope(tenant_id, user, "sales:read")


async def _write_scope(
    tenant_id: int | None = Query(default=None),
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await tenant_permission_scope(tenant_id, user, "sales:write")


async def _confirm_scope(
    tenant_id: int | None = Query(default=None),
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await tenant_permission_scope(
        tenant_id, user, "sales:confirm", denied_detail="需要该租户的销售确认权限"
    )


async def _pay_scope(
    tenant_id: int | None = Query(default=None),
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await tenant_permission_scope(
        tenant_id, user, "sales:pay", denied_detail="需要该租户的销售收款权限"
    )


@router.get("/api/sales-invoices")
async def list_sales_invoices(
    status: str | None = None, scope: int = Depends(_read_scope)
) -> Any:
    return {"invoices": await db.sales_invoice_list(scope, status)}


@router.get("/api/sales-invoices/{invoice_id}")
async def get_sales_invoice(invoice_id: int, scope: int = Depends(_read_scope)) -> Any:
    inv = await db.sales_invoice_get(scope, invoice_id)
    if inv is None:
        return _bad("销售发票不存在", 404)
    return inv


@router.post("/api/sales-invoices")
async def create_sales_invoice(
    payload: dict[str, Any], scope: int = Depends(_write_scope)
) -> Any:
    data = payload or {}
    try:
        inv = await db.sales_invoice_create(
            scope,
            str(data.get("customer_name") or ""),
            str(data.get("invoice_date") or ""),
            str(data.get("due_date") or ""),
            data.get("amount"),
            data.get("tax") or 0,
            int(data.get("receivable_account_id") or 0),
            int(data.get("income_account_id") or 0),
            int(data["tax_payable_account_id"]) if data.get("tax_payable_account_id") not in (None, "") else None,
            str(data.get("invoice_no") or ""),
            current_user_id(),
            customer_id=int(data["customer_id"]) if data.get("customer_id") else None,
            currency=str(data.get("currency") or ""),
            fx_rate=data.get("fx_rate"),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "invoice": inv}


@router.post("/api/sales-invoices/{invoice_id}/submit")
async def submit_sales_invoice(invoice_id: int, scope: int = Depends(_write_scope)) -> Any:
    try:
        inv = await db.sales_invoice_submit(scope, invoice_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "invoice": inv}


@router.post("/api/sales-invoices/{invoice_id}/confirm")
async def confirm_sales_invoice(invoice_id: int, scope: int = Depends(_confirm_scope)) -> Any:
    try:
        inv = await db.sales_invoice_confirm(scope, invoice_id, current_user_id())
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "invoice": inv}


@router.post("/api/sales-invoices/{invoice_id}/pay")
async def pay_sales_invoice(
    invoice_id: int,
    payload: dict[str, Any] | None = None,
    scope: int = Depends(_pay_scope),
) -> Any:
    data = payload or {}
    try:
        inv = await db.sales_invoice_record_payment(
            scope,
            invoice_id,
            data.get("amount"),
            int(data.get("bank_account_id") or 0),
            str(data.get("paid_date") or ""),
            str(data.get("note") or ""),
            current_user_id(),
            fx_rate=data.get("fx_rate"),
            fx_gain_loss_account_id=int(data["fx_gain_loss_account_id"])
            if data.get("fx_gain_loss_account_id") not in (None, "")
            else None,
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "invoice": inv}


@router.post("/api/sales-invoices/{invoice_id}/void")
async def void_sales_invoice(invoice_id: int, scope: int = Depends(_confirm_scope)) -> Any:
    try:
        inv = await db.sales_invoice_void(scope, invoice_id, current_user_id())
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "invoice": inv}


@router.get("/api/ar-ap/summary")
async def get_ar_ap_summary(scope: int = Depends(_read_scope)) -> Any:
    return await db.ar_ap_summary(scope)


@router.get("/api/ar-ap/aging")
async def get_ar_ap_aging(
    as_of: str | None = None, scope: int = Depends(_read_scope)
) -> Any:
    """应收/应付账龄表（D-08）：current / 1-30 / 31-60 / 61-90 / 90+ 分桶与往来单位汇总。"""
    from ..calculations.aging import _parse_date

    if as_of and _parse_date(as_of) is None:
        return _bad("as_of 必须是 YYYY-MM-DD")
    return await db.ar_ap_aging(scope, as_of)
