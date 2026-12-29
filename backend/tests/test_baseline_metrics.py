"""口径基线（REVIEW-FINDINGS #2 #3）：月收入近 12 月流水月均、必要支出近 3 月月均。

含「改前 vs 改后」对比：旧口径下同一份报告 DTI 与储蓄率各用一个收入；
月初数据不全时应急金月数虚高。这里钉死新口径的数值。
"""

from __future__ import annotations

from datetime import date

import pytest
from app import analysis, analysis_views, db
from app.calculations.baseline import (
    essential_baseline,
    essential_rows_from_transactions,
    income_baseline,
    income_rows_from_transactions,
    resolve_monthly_income,
    shift_month,
)

# ---------------------------------------------------------------------------
# 纯函数
# ---------------------------------------------------------------------------


def test_shift_month_crosses_year() -> None:
    assert shift_month("2026-01", -1) == "2025-12"
    assert shift_month("2026-12", 1) == "2027-01"
    assert shift_month("2026-09", -11) == "2025-10"


def test_income_baseline_averages_months_with_data_only() -> None:
    rows = [
        {"month": "2025-09", "income": 99999, "count": 1},  # 12 个月窗口之外 → 不计
        {"month": "2025-10", "income": 10000, "count": 3},
        {"month": "2026-09", "income": 20000, "count": 2},
        # 中间没记账的月份没有行 → 不进分母
    ]
    out = income_baseline(rows, "2026-09")
    assert out["months"] == 2
    assert out["monthly_income"] == 15000.0
    assert out["source"] == "ledger"


def test_income_baseline_no_income_source_none() -> None:
    out = income_baseline([{"month": "2026-09", "income": 0, "count": 2}], "2026-09")
    assert out["monthly_income"] == 0.0
    assert out["source"] == "none"


def test_resolve_monthly_income_falls_back_to_settings() -> None:
    assert resolve_monthly_income({"monthly_income": 12000, "source": "ledger"}, "24800") == (
        12000.0,
        "ledger_avg",
    )
    assert resolve_monthly_income({"monthly_income": 0, "source": "none"}, "24800") == (
        24800.0,
        "settings",
    )
    assert resolve_monthly_income(None, 0) == (0.0, "none")


def test_essential_baseline_three_month_average() -> None:
    """改前 vs 改后：月初只记了 1 笔 200 元必要支出。
    旧口径（当月）→ 40000/200 = 200.0 个月（虚高）；新口径（近 3 月均值）→ (7000+7000+200)/3。
    """
    rows = [
        {"month": "2026-07", "essential": 7000, "count": 5},
        {"month": "2026-08", "essential": 7000, "count": 6},
        {"month": "2026-09", "essential": 200, "count": 1},
    ]
    out = essential_baseline(rows, "2026-09")
    assert out["essential_monthly"] == pytest.approx(4733.33, abs=0.01)
    assert round(40000 / out["essential_monthly"], 1) == 8.5  # 旧口径会是 200.0


def test_rows_from_transactions_in_window() -> None:
    txs = [
        {"date": "2026-08-15", "amount": 9000, "category": "收入"},
        {"date": "2026-09-02", "amount": 12000, "category": "收入"},
        {"date": "2026-09-03", "amount": -4000, "category": "居住"},
        {"date": "2025-01-01", "amount": 50000, "category": "收入"},  # 窗口外
    ]
    inc = income_baseline(income_rows_from_transactions(txs, "2026-09"), "2026-09")
    assert inc["monthly_income"] == 10500.0  # (9000 + 12000) / 2
    assert inc["months"] == 2

    ess = essential_baseline(
        essential_rows_from_transactions(txs, "2026-09", ["居住", "餐饮"]), "2026-09"
    )
    assert ess["essential_monthly"] == 2000.0  # 4000 / 2 个有流水月份


# ---------------------------------------------------------------------------
# ledger_view：改前 vs 改后
# ---------------------------------------------------------------------------

_SETTINGS = {
    "monthly_income": "24800",
    "emergency_target_months": "6",
    "essential_categories": "居住,餐饮,交通",
}
_CASH = [
    {
        "symbol": "CASH",
        "name": "现金",
        "kind": "现金",
        "industry": "现金",
        "shares": 1,
        "cost": 40000.0,
        "last": 40000.0,
    }
]
_LIVE = {"CASH": 40000.0}


def test_emergency_months_not_inflated_at_month_start(monkeypatch) -> None:
    monkeypatch.setattr(analysis_views, "_month_prefix", lambda: "2026-09")
    txs = [
        {"date": "2026-07-10", "item": "房租", "category": "居住", "amount": -7000.0},
        {"date": "2026-08-10", "item": "房租", "category": "居住", "amount": -7000.0},
        {"date": "2026-09-01", "item": "早饭", "category": "餐饮", "amount": -200.0},
    ]
    led = analysis.ledger_view(txs, [], [], _SETTINGS, _CASH, _LIVE)
    em = led["emergency"]
    # 改前：40000 / 200 = 200.0 个月；改后：近 3 月均值 4733.33 → 8.4 个月
    assert em["essential_monthly"] == pytest.approx(4733.33, abs=0.01)
    assert em["essential_months_used"] == 3
    assert em["months_covered"] == 8.5


def test_dti_and_savings_rate_share_ledger_monthly_income(monkeypatch) -> None:
    monkeypatch.setattr(analysis_views, "_month_prefix", lambda: "2026-09")
    txs = [
        {"date": "2026-07-10", "item": "工资", "category": "收入", "amount": 10000.0},
        {"date": "2026-08-10", "item": "工资", "category": "收入", "amount": 10000.0},
        {"date": "2026-09-10", "item": "工资", "category": "收入", "amount": 10000.0},
        {"date": "2026-09-12", "item": "吃饭", "category": "餐饮", "amount": -2000.0},
    ]
    debts = [{"name": "信用卡", "monthly": 5000.0, "balance": 10000.0, "rate": 0.05}]
    led = analysis.ledger_view(txs, [], debts, _SETTINGS, _CASH, _LIVE)
    assert led["monthly_income"] == 10000.0
    assert led["income_source"] == "ledger_avg"
    # 改前：DTI 用 settings 24800 → 20.2%；改后：用统一月收入 10000 → 50.0%
    assert led["dti_pct"] == 50.0
    # 储蓄率 = (月收入 10000 − 当月支出 2000) / 10000 = 80%
    assert led["savings_rate"] == 80.0


def test_monthly_income_falls_back_to_settings_without_ledger_income(monkeypatch) -> None:
    monkeypatch.setattr(analysis_views, "_month_prefix", lambda: "2026-09")
    txs = [{"date": "2026-09-12", "item": "吃饭", "category": "餐饮", "amount": -2000.0}]
    led = analysis.ledger_view(txs, [], [], _SETTINGS, _CASH, _LIVE)
    assert led["income_source"] == "settings"
    assert led["monthly_income"] == 24800.0


# ---------------------------------------------------------------------------
# DB：SQL 聚合口径与纯函数一致
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_db_baselines_use_window_aggregates(temp_db) -> None:
    await db.execute("DELETE FROM transactions")
    month = date.today().strftime("%Y-%m")
    await db.add_transaction(f"{shift_month(month, -13)}-05", "去年工资", "收入", 99999)
    await db.add_transaction(f"{shift_month(month, -1)}-05", "工资", "收入", 8000)
    await db.add_transaction(f"{month}-05", "工资", "收入", 12000)
    await db.add_transaction(f"{month}-06", "房租", "居住", -3000)

    inc = await db.income_baseline(month)
    assert inc["monthly_income"] == 10000.0  # (8000 + 12000) / 2；13 个月前的不算
    assert inc["months"] == 2
    assert inc["source"] == "ledger"

    ess = await db.essential_baseline(month, ["居住", "餐饮"])
    assert ess["essential_monthly"] == 1500.0  # 3000 / 2 个有流水月份
    assert ess["months"] == 2


@pytest.mark.asyncio
async def test_dashboard_exposes_unified_income_basis(client) -> None:
    await db.execute("DELETE FROM transactions")
    await db.execute("DELETE FROM debts")
    await db.set_setting("monthly_income", "24800")
    month = date.today().strftime("%Y-%m")
    for i in range(6):
        m = shift_month(month, -i)
        await db.add_transaction(f"{m}-10", "工资", "收入", 10000)
        await db.add_transaction(f"{m}-05", "吃饭", "餐饮", -2000)

    dash = (await client.get("/api/dashboard")).json()
    cf = dash["cashflow"]
    assert cf["monthly_income"] == 10000.0
    assert cf["income_source"] == "ledger_avg"
    assert cf["savings_rate"] == 80.0  # (10000 − 2000) / 10000
    assert dash["emergency"]["essential_monthly"] == 2000.0
    assert dash["debts"]["dti_pct"] == 0.0