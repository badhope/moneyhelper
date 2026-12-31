"""公式报表设计器路由（ERP #4）：模板 CRUD、变量查看、预览与按期间/同比环比求值。"""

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
    return await tenant_permission_scope(tenant_id, user, "gl:read")


async def _write_scope(
    tenant_id: int | None = Query(default=None),
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await tenant_permission_scope(tenant_id, user, "gl:write")


@router.get("/api/reports/formulas")
async def list_formula_reports(scope: int = Depends(_read_scope)) -> Any:
    return {"reports": await db.formula_report_list(scope)}


@router.post("/api/reports/formulas")
async def create_formula_report(
    payload: dict[str, Any], scope: int = Depends(_write_scope)
) -> Any:
    d = payload or {}
    try:
        rep = await db.formula_report_create(
            scope,
            str(d.get("name") or ""),
            str(d.get("description") or ""),
            d.get("rows"),
            d.get("variables"),
            current_user_id(),
        )
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "report": rep}


@router.post("/api/reports/formulas/preview")
async def preview_formula_report(
    payload: dict[str, Any], scope: int = Depends(_read_scope)
) -> Any:
    d = payload or {}
    try:
        out = await db.formula_report_evaluate(
            scope,
            rows=d.get("rows"),
            variables=d.get("variables"),
            period=str(d.get("period") or ""),
            compare=str(d.get("compare") or ""),
        )
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, **out}


@router.get("/api/reports/formulas/variables")
async def list_formula_variables(
    period: str = "", scope: int = Depends(_read_scope)
) -> Any:
    try:
        return await db.formula_report_variables(scope, period)
    except ValueError as exc:
        return _bad(str(exc))


@router.get("/api/reports/formulas/{report_id}")
async def get_formula_report(report_id: int, scope: int = Depends(_read_scope)) -> Any:
    rep = await db.formula_report_get(scope, report_id)
    if rep is None:
        return _bad("公式报表不存在", 404)
    return rep


@router.patch("/api/reports/formulas/{report_id}")
async def update_formula_report(
    report_id: int, payload: dict[str, Any], scope: int = Depends(_write_scope)
) -> Any:
    try:
        rep = await db.formula_report_update(scope, report_id, payload or {})
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "report": rep}


@router.delete("/api/reports/formulas/{report_id}")
async def delete_formula_report(report_id: int, scope: int = Depends(_write_scope)) -> Any:
    deleted = await db.formula_report_delete(scope, report_id)
    if not deleted:
        return _bad("公式报表不存在", 404)
    return {"ok": True}


@router.post("/api/reports/formulas/{report_id}/evaluate")
async def evaluate_formula_report(
    report_id: int, payload: dict[str, Any] | None = None, scope: int = Depends(_read_scope)
) -> Any:
    d = payload or {}
    try:
        out = await db.formula_report_evaluate(
            scope,
            report_id=report_id,
            variables=d.get("variables"),
            period=str(d.get("period") or ""),
            compare=str(d.get("compare") or ""),
        )
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, **out}
