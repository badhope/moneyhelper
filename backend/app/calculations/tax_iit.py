"""个人所得税（工资薪金累计预扣）：7 级超额累进 + 5000 起征 + 专项附加扣除。"""

from __future__ import annotations

from typing import Any

from .tax_common import _round
from .tax_params import get_tax_params

# 参数来自 tax_params.yaml（C4-02），模块常量在 import 时派生，调用方无需改变。
_IIT = get_tax_params()["iit"]

def _build_brackets(brackets: list[dict]) -> tuple[tuple[float, float, float], ...]:
    out: list[tuple[float, float, float]] = []
    low = 0.0
    for b in brackets:
        high = float(b["up_to"]) if b.get("up_to") is not None else float("inf")
        out.append((low, high, float(b["rate"])))
        low = high if high != float("inf") else low
    return tuple(out)


IIT_BRACKETS: tuple[tuple[float, float, float], ...] = _build_brackets(_IIT["brackets"])

IIT_MONTHLY_THRESHOLD = float(_IIT["monthly_threshold"])

IIT_QUICK_DEDUCTION = tuple(float(b["quick_deduction"]) for b in _IIT["brackets"])

def _iit_annual(taxable: float) -> float:
    """按年应纳税所得额查 7 级超额累进，返回税额。"""
    if taxable <= 0:
        return 0.0
    for idx, (_low, high, rate) in enumerate(IIT_BRACKETS):
        if taxable <= high:
            return _round(taxable * rate - IIT_QUICK_DEDUCTION[idx], 2)
    return _round(taxable * 0.45 - IIT_QUICK_DEDUCTION[-1], 2)

def individual_income_tax(
    *,
    monthly_salary: float,
    months: int = 1,
    social_insurance: float = 0.0,
    housing_fund: float = 0.0,
    special_additional: float = 0.0,
    other_deductions: float = 0.0,
    already_withheld: float = 0.0,
) -> dict[str, Any]:
    """工资薪金个税（累计预扣法）。

    累计应纳税所得额 = 累计收入 - 累计减除费用（5000×月数）- 累计三险一金
                     - 累计专项附加扣除 - 累计其他扣除
    本期应预扣 = 累计应纳税额 - 已预扣税额（可为 0，不倒贴）。

    返回累计口径与本期口径，便于工资条逐月核对。
    """
    if monthly_salary < 0:
        raise ValueError("工资不能为负")
    if months < 1 or months > 12:
        raise ValueError("months 需在 1-12")

    gross = monthly_salary * months
    basic = IIT_MONTHLY_THRESHOLD * months
    social = social_insurance * months
    fund = housing_fund * months
    special = special_additional * months
    other = other_deductions * months
    taxable = max(0.0, gross - basic - social - fund - special - other)
    cumulative_tax = _iit_annual(taxable)
    current = max(0.0, _round(cumulative_tax - max(0.0, already_withheld), 2))
    return {
        "months": months,
        "cumulative_income": _round(gross, 2),
        "cumulative_threshold": _round(basic, 2),
        "cumulative_social": _round(social, 2),
        "cumulative_housing_fund": _round(fund, 2),
        "cumulative_special_additional": _round(special, 2),
        "cumulative_other": _round(other, 2),
        "taxable_income": _round(taxable, 2),
        "cumulative_tax": cumulative_tax,
        "already_withheld": _round(already_withheld, 2),
        "current_withholding": current,
        "effective_rate": _round(cumulative_tax / gross, 4) if gross > 0 else 0.0,
    }
