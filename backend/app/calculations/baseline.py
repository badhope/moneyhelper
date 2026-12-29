"""口径基线（纯函数）：月收入与必要支出。

修 docs/REVIEW-FINDINGS.md 的两条口径问题：
2. DTI 用 settings.monthly_income，储蓄率用当月流水收入 —— 同一报告两个「收入」口径；
3. 应急金月数 = 当月现金 / 当月必要支出 —— 月初数据不全时月数虚高。

统一口径：
- **月收入** = 近 12 个自然月（含当月）有流水月份的月均收入；窗口内没有任何收入流水时
  回退 settings.monthly_income（再没有就 0）。DTI 与储蓄率共用这一个「月收入」。
- **必要支出月均** = 近 3 个自然月（含当月）有流水月份的必要支出均值；应急金月数 =
  现金 / 必要支出月均。

为什么用「有流水的月份数」做分母：没记账的月份不等于 0 收入 / 0 支出，
把它们算进分母会把均值拉低、制造假信号；只有真记了账的月份才进分母。
"""

from __future__ import annotations

from typing import Any

from ..numeric import to_float

INCOME_MONTHS = 12
ESSENTIAL_MONTHS = 3


def shift_month(month: str, delta: int) -> str:
    """'YYYY-MM' 平移 delta 个月（负数往前）。"""
    year, mon = int(month[:4]), int(month[5:7])
    total = year * 12 + (mon - 1) + delta
    y, m = divmod(total, 12)
    return f"{y:04d}-{m + 1:02d}"


def _window(month: str, months: int) -> tuple[str, str]:
    """以 month 为终点、往前共 months 个自然月的窗口 [start, end]。"""
    safe = max(1, int(months))
    return shift_month(month, -(safe - 1)), month


def income_baseline(
    rows: list[dict[str, Any]], month: str, months: int = INCOME_MONTHS
) -> dict[str, Any]:
    """近 N 个自然月（含当月）的月均收入。

    rows: [{"month": "YYYY-MM", "income": float, "count": int}]（按月聚合结果）。
    窗口内没有收入（或没有流水）时 source="none"，由 resolve_monthly_income 回退设置。
    """
    start, end = _window(month, months)
    picked = [
        r
        for r in rows
        if str(r.get("month") or "") and start <= str(r.get("month")) <= end and int(r.get("count") or 0) > 0
    ]
    months_with_data = len(picked)
    total = sum(float(r.get("income") or 0) for r in picked)
    avg = round(total / months_with_data, 2) if months_with_data else 0.0
    return {
        "monthly_income": avg,
        "months": months_with_data,
        "window_months": max(1, int(months)),
        "total_income": round(total, 2),
        "source": "ledger" if avg > 0 else "none",
    }


def income_rows_from_transactions(
    transactions: list[dict[str, Any]], month: str, months: int = INCOME_MONTHS
) -> list[dict[str, Any]]:
    """只有明细流水时，汇总成 income_baseline 需要的按月行。"""
    start, end = _window(month, months)
    agg: dict[str, dict[str, Any]] = {}
    for t in transactions:
        m = str(t.get("date") or "")[:7]
        if not (start <= m <= end):
            continue
        row = agg.setdefault(m, {"month": m, "income": 0.0, "count": 0})
        row["count"] += 1
        amt = float(t.get("amount") or 0)
        if amt > 0:
            row["income"] = round(float(row["income"]) + amt, 2)
    return [agg[k] for k in sorted(agg)]


def resolve_monthly_income(
    baseline: dict[str, Any] | None, settings_monthly_income: Any = 0
) -> tuple[float, str]:
    """基线 + 设置 → 统一的「月收入」与来源（ledger_avg / settings / none）。"""
    if baseline and baseline.get("source") == "ledger" and float(baseline.get("monthly_income") or 0) > 0:
        return round(float(baseline["monthly_income"]), 2), "ledger_avg"
    fallback = to_float(settings_monthly_income) or 0.0
    if fallback > 0:
        return round(fallback, 2), "settings"
    return 0.0, "none"


def essential_baseline(
    rows: list[dict[str, Any]], month: str, months: int = ESSENTIAL_MONTHS
) -> dict[str, Any]:
    """近 N 个自然月（含当月）的必要支出月均。

    rows: [{"month": "YYYY-MM", "essential": float, "count": int}]。
    """
    start, end = _window(month, months)
    picked = [
        r
        for r in rows
        if str(r.get("month") or "") and start <= str(r.get("month")) <= end and int(r.get("count") or 0) > 0
    ]
    months_with_data = len(picked)
    total = sum(float(r.get("essential") or 0) for r in picked)
    avg = round(total / months_with_data, 2) if months_with_data else 0.0
    return {
        "essential_monthly": avg,
        "months": months_with_data,
        "window_months": max(1, int(months)),
        "total_essential": round(total, 2),
        "source": "ledger" if avg > 0 else "none",
    }


def essential_rows_from_transactions(
    transactions: list[dict[str, Any]],
    month: str,
    essential_categories: list[str],
    months: int = ESSENTIAL_MONTHS,
) -> list[dict[str, Any]]:
    """只有明细流水时，汇总成 essential_baseline 需要的按月行。"""
    start, end = _window(month, months)
    cats = {str(c).strip() for c in (essential_categories or []) if str(c).strip()}
    agg: dict[str, dict[str, Any]] = {}
    for t in transactions:
        m = str(t.get("date") or "")[:7]
        if not (start <= m <= end):
            continue
        row = agg.setdefault(m, {"month": m, "essential": 0.0, "count": 0})
        row["count"] += 1
        amt = float(t.get("amount") or 0)
        if amt < 0 and str(t.get("category") or "").strip() in cats:
            row["essential"] = round(float(row["essential"]) + (-amt), 2)
    return [agg[k] for k in sorted(agg)]