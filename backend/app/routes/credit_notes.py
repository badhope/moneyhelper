"""贷项通知单路由（ERP 补齐）：对已确认销售发票开红字、冲减收入/销项税/应收。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from .. import db
from ..db.tenant import current_user_id
from ._responses import bad as _bad
from ._sales_scope import confirm_scope, read_scope

router = APIRouter()


@router.get("/api/credit-notes")
async def list_credit_notes(
    invoice_id: int | None = None, scope: int = Depends(read_scope)
) -> Any:
    return {"credit_notes": await db.credit_note_list(scope, invoice_id)}


@router.get("/api/credit-notes/{credit_id}")
async def get_credit_note(credit_id: int, scope: int = Depends(read_scope)) -> Any:
    out = await db.credit_note_get(scope, credit_id)
    if out is None:
        return _bad("贷项通知单不存在", 404)
    return out


@router.post("/api/sales-invoices/{invoice_id}/credit-notes")
async def create_credit_note(
    invoice_id: int,
    payload: dict[str, Any] | None = None,
    scope: int = Depends(confirm_scope),
) -> Any:
    d = payload or {}
    try:
        out = await db.credit_note_create(
            scope,
            invoice_id,
            d.get("amount"),
            d.get("tax") if "tax" in d else None,
            str(d.get("credit_date") or ""),
            str(d.get("reason") or ""),
            current_user_id(),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "credit_note": out}
