"""税算路由（C4）：参数/变量图/求值 + 四税种测算/税负汇总 + 月结清单。

从原 `finance_tax.py` 巨石拆分而来；接口路径与行为不变。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from .. import db
from ..auth import get_current_user
from ..calculations import (
    corporate_income_tax,
    individual_income_tax,
    month_end_checklist,
    payroll,
    tax_summary,
    vat,
)
from ._finance_common import _f
from ._responses import bad as _bad

router = APIRouter(dependencies=[Depends(get_current_user)])


# ---------------------------------------------------------------------------
# 税算参数（C4-02，对标 OpenFisca 参数 YAML + 版本号）
# ---------------------------------------------------------------------------


@router.get("/api/tax/params")
async def tax_params_view() -> dict[str, Any]:
    """返回内置税算参数（来自 calculations/tax_params.yaml）与版本号。"""
    from ..calculations.tax_params import get_tax_params, tax_params_version

    params = get_tax_params()
    return {
        "version": tax_params_version(),
        "effective_from": params.get("effective_from"),
        "source": params.get("source"),
        "disclaimer": params.get("disclaimer"),
        "params": params,
    }


@router.get("/api/tax/variables")
async def tax_variables_view(group: str | None = None) -> Any:
    """税算变量依赖图（C4-03，对标 OpenFisca 变量/公式体系）：节点、边、拓扑序。"""
    from ..calculations.tax_variables import tax_variable_graph

    try:
        return tax_variable_graph(group or None)
    except ValueError as exc:
        return _bad(str(exc))


@router.post("/api/tax/evaluate")
async def tax_evaluate(payload: dict[str, Any] | None = None) -> Any:
    """按变量依赖图求值：body {group: vat|cit|iit|payroll, inputs: {变量名: 值}}。"""
    from ..calculations.tax_variables import evaluate_tax

    data = payload or {}
    try:
        return {"ok": True, **evaluate_tax(str(data.get("group") or ""), data.get("inputs"))}
    except ValueError as exc:
        return _bad(str(exc))


# ---------------------------------------------------------------------------
# 税负
# ---------------------------------------------------------------------------


@router.post("/api/finance/tax/vat")
async def calc_vat(payload: dict[str, Any]) -> Any:
    try:
        return vat(
            sales=_f(payload, "sales"),
            purchases=_f(payload, "purchases"),
            rate=_f(payload, "rate", 0.13),
            simple=bool((payload or {}).get("simple")),
            simple_rate=_f(payload, "simple_rate", 0.03),
            location=str((payload or {}).get("location") or "city"),
            exempt_threshold=_f(payload, "exempt_threshold"),
        )
    except ValueError as exc:
        return _bad(str(exc))


@router.post("/api/finance/tax/cit")
async def calc_cit(payload: dict[str, Any]) -> Any:
    try:
        return corporate_income_tax(
            revenue=_f(payload, "revenue"),
            cost=_f(payload, "cost"),
            expenses=_f(payload, "expenses"),
            other_deductions=_f(payload, "other_deductions"),
            loss_carryforward=_f(payload, "loss_carryforward"),
            category=str((payload or {}).get("category") or "standard"),
            tax_adjustments=_f(payload, "tax_adjustments"),
        )
    except ValueError as exc:
        return _bad(str(exc))


@router.post("/api/finance/tax/iit")
async def calc_iit(payload: dict[str, Any]) -> Any:
    try:
        return individual_income_tax(
            monthly_salary=_f(payload, "monthly_salary"),
            months=int((payload or {}).get("months") or 1),
            social_insurance=_f(payload, "social_insurance"),
            housing_fund=_f(payload, "housing_fund"),
            special_additional=_f(payload, "special_additional"),
            other_deductions=_f(payload, "other_deductions"),
            already_withheld=_f(payload, "already_withheld"),
        )
    except ValueError as exc:
        return _bad(str(exc))


@router.post("/api/finance/tax/payroll")
async def calc_payroll(payload: dict[str, Any]) -> Any:
    try:
        result = payroll(
            gross_salary=_f(payload, "gross_salary"),
            social_base=_f(payload, "social_base") if (payload or {}).get("social_base") else None,
            housing_base=_f(payload, "housing_base") if (payload or {}).get("housing_base") else None,
            base_min=_f(payload, "base_min", 3500),
            base_max=_f(payload, "base_max", 35000),
            # 公积金上下限独立：多数城市公积金上限高于社保，共用 base_max
            # 会把用户显式传入的高基数悄悄压回社保上限。不传则沿用社保口径。
            housing_base_min=(
                _f(payload, "housing_base_min") if (payload or {}).get("housing_base_min") else None
            ),
            housing_base_max=(
                _f(payload, "housing_base_max") if (payload or {}).get("housing_base_max") else None
            ),
            special_additional=_f(payload, "special_additional"),
            other_deductions=_f(payload, "other_deductions"),
            already_withheld=_f(payload, "already_withheld"),
            months=int((payload or {}).get("months") or 1),
            employee_rates=(payload or {}).get("employee_rates") or None,
            employer_rates=(payload or {}).get("employer_rates") or None,
        )
    except ValueError as exc:
        return _bad(str(exc))
    return {
        "gross": result.gross,
        "employee": result.employee,
        "employer": result.employer,
        "employee_total": result.employee_total,
        "employer_total": result.employer_total,
        "taxable_income": result.taxable_income,
        "income_tax": result.income_tax,
        # months>1 时 income_tax 是累计口径：单月与期间两个实发都给出，
        # 前端不必自己猜该减哪一份。
        "current_month_tax": result.current_month_tax,
        "net_pay": result.net_pay,
        "period_net_pay": result.period_net_pay,
        "employer_cost": result.employer_cost,
        "notes": result.notes,
        "disclaimer": "社保/公积金比例按通用城镇职工默认值，各地差异大，请按本地口径调整参数。",
    }


@router.post("/api/finance/tax/summary")
async def calc_tax_summary(payload: dict[str, Any]) -> Any:
    try:
        return tax_summary(
            revenue=_f(payload, "revenue"),
            cost=_f(payload, "cost"),
            expenses=_f(payload, "expenses"),
            vat_rate=_f(payload, "vat_rate", 0.13),
            vat_simple=bool((payload or {}).get("vat_simple")),
            location=str((payload or {}).get("location") or "city"),
            cit_category=str((payload or {}).get("cit_category") or "standard"),
            payroll_gross=_f(payload, "payroll_gross"),
            payroll_months=int((payload or {}).get("payroll_months") or 12),
        )
    except ValueError as exc:
        return _bad(str(exc))


@router.get("/api/finance/month-end/{month}")
async def get_month_end(month: str, completed: str = "") -> Any:
    """月度结账清单：已完成项从服务端读取（按当前租户共享），可附加 completed 查询参数兼容旧调用。"""
    from ..db.tenant import current_tenant_id

    try:
        # 先校验月份格式：非法月份不查库
        month_end_checklist(month)
        saved = await db.month_end.get_completed(current_tenant_id(), month)
        extra = [c for c in completed.split(",") if c]
        merged = list(dict.fromkeys([*saved, *extra]))
        data = month_end_checklist(month, completed=merged)
        data["persisted"] = True
        data["updated"] = await db.month_end.get_progress_rows(current_tenant_id(), month)
        return data
    except ValueError as exc:
        return _bad(str(exc))


@router.put("/api/finance/month-end/{month}/items/{item_id}")
async def set_month_end_item(month: str, item_id: str, payload: dict[str, Any] | None = None) -> Any:
    """勾选/取消月结清单项：落库到当前租户并写审计（多人共享，换设备可见）。"""
    from ..db.tenant import current_tenant_id, current_user_id

    valid_ids = {item["id"] for item in month_end_checklist(month)["items"]}
    if item_id not in valid_ids:
        return JSONResponse({"error": f"未知月结清单项：{item_id}"}, status_code=400)
    body = payload or {}
    if "done" not in body or not isinstance(body.get("done"), bool):
        return JSONResponse({"error": "done 字段必须是布尔值"}, status_code=400)
    done = bool(body["done"])
    tid = current_tenant_id()
    uid = current_user_id()
    await db.month_end.set_item(tid, month, item_id, done, uid)
    saved = await db.month_end.get_completed(tid, month)
    data = month_end_checklist(month, completed=saved)
    data["persisted"] = True
    data["updated"] = await db.month_end.get_progress_rows(tid, month)
    return {"ok": True, **data}
