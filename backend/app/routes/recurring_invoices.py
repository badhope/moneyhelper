"""循环发票路由（ERP 补齐）：模板创建/暂停/恢复/结束/手动出票/批量补跑。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from .. import db
from ..db.tenant import current_user_id
from ._responses import bad as _bad
from ._sales_scope import read_scope, write_scope

router = APIRouter()


@router.get("/api/recurring-invoices")
async def list_recurring_invoices(
    status: str | None = None, scope: int = Depends(read_scope)
) -> Any:
    return {"recurring_invoices": await db.recurring_invoice_list(scope, status)}


@router.post("/api/recurring-invoices")
async def create_recurring_invoice(
    payload: dict[str, Any], scope: int = Depends(write_scope)
) -> Any:
    d = payload or {}
    try:
        out = await db.recurring_invoice_create(
            scope,
            str(d.get("name") or ""),
            str(d.get("customer_name") or ""),
            int(d["customer_id"]) if d.get("customer_id") else None,
            str(d.get("frequency") or "monthly"),
            int(d.get("interval_count") or 1),
            str(d.get("start_date") or ""),
            str(d.get("end_date") or ""),
            int(d["due_days"]) if d.get("due_days") not in (None, "") else None,
            d.get("amount"),
            d.get("tax") or 0,
            int(d.get("receivable_account_id") or 0),
            int(d.get("income_account_id") or 0),
            int(d["tax_payable_account_id"]) if d.get("tax_payable_account_id") else None,
            bool(d.get("auto_confirm")),
            current_user_id(),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "recurring_invoice": out}


@router.post("/api/recurring-invoices/run-due")
async def run_due_recurring_invoices(
    payload: dict[str, Any] | None = None, scope: int = Depends(write_scope)
) -> Any:
    """把到期模板补跑到 as_of（缺省今天）；单条失败在 errors 中返回。"""
    d = payload or {}
    try:
        out = await db.run_due_recurring_invoices(scope, str(d.get("as_of") or "") or None)
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, **out}


@router.get("/api/recurring-invoices/{rec_id}")
async def get_recurring_invoice(rec_id: int, scope: int = Depends(read_scope)) -> Any:
    out = await db.recurring_invoice_get(scope, rec_id)
    if out is None:
        return _bad("循环发票不存在", 404)
    return out


@router.post("/api/recurring-invoices/{rec_id}/pause")
async def pause_recurring_invoice(rec_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        out = await db.recurring_invoice_pause(scope, rec_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "recurring_invoice": out}


@router.post("/api/recurring-invoices/{rec_id}/resume")
async def resume_recurring_invoice(rec_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        out = await db.recurring_invoice_resume(scope, rec_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "recurring_invoice": out}


@router.post("/api/recurring-invoices/{rec_id}/end")
async def end_recurring_invoice(rec_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        out = await db.recurring_invoice_end(scope, rec_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "recurring_invoice": out}


@router.post("/api/recurring-invoices/{rec_id}/run")
async def run_recurring_invoice(rec_id: int, scope: int = Depends(write_scope)) -> Any:
    try:
        out = await db.recurring_invoice_run(scope, rec_id, current_user_id())
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, **out}
