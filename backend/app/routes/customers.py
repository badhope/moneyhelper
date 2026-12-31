"""客户主数据路由（ERP 补齐）：客户档案 CRUD + 信用额度/占用统计。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from .. import db
from ._responses import bad as _bad
from ._sales_scope import read_scope, write_scope

router = APIRouter()


@router.get("/api/sales/customers")
async def list_customers(
    q: str = "", status: str | None = None, scope: int = Depends(read_scope)
) -> Any:
    return {"customers": await db.customer_list(scope, q, status)}


@router.post("/api/sales/customers")
async def create_customer(payload: dict[str, Any], scope: int = Depends(write_scope)) -> Any:
    d = payload or {}
    try:
        out = await db.customer_create(
            scope,
            str(d.get("name") or ""),
            str(d.get("code") or ""),
            str(d.get("tax_no") or ""),
            str(d.get("contact") or ""),
            str(d.get("phone") or ""),
            str(d.get("email") or ""),
            str(d.get("address") or ""),
            d.get("credit_limit") or 0,
            int(d.get("payment_terms_days") or 0),
            str(d.get("note") or ""),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "customer": out}


@router.get("/api/sales/customers/{customer_id}")
async def get_customer(customer_id: int, scope: int = Depends(read_scope)) -> Any:
    out = await db.customer_get(scope, customer_id)
    if out is None:
        return _bad("客户不存在", 404)
    return out


@router.patch("/api/sales/customers/{customer_id}")
async def update_customer(
    customer_id: int, payload: dict[str, Any], scope: int = Depends(write_scope)
) -> Any:
    try:
        out = await db.customer_update(scope, customer_id, payload or {})
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "customer": out}


@router.delete("/api/sales/customers/{customer_id}")
async def deactivate_customer(customer_id: int, scope: int = Depends(write_scope)) -> Any:
    """停用客户（软删除，保留历史发票关联）。"""
    try:
        out = await db.customer_deactivate(scope, customer_id)
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "customer": out}
