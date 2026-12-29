"""自动预算（对标 Firefly III AutoBudget）：reset / rollover / adjusted + 月度自动补缺。"""

from __future__ import annotations

from datetime import date

import pytest
from app import db
from app.calculations.baseline import shift_month
from app.calculations.budget_auto import compute_next_budget

# ---------------------------------------------------------------------------
# 纯函数
# ---------------------------------------------------------------------------


def test_compute_reset() -> None:
    assert compute_next_budget("reset", 1000, prev_budget=800, prev_spent=200) == 1000.0


def test_compute_rollover() -> None:
    # 上月预算 1000 花 600 → 结余 400 → 本月 1000 + 400
    assert compute_next_budget("rollover", 1000, prev_budget=1000, prev_spent=600) == 1400.0
    # 上月超支 → 不结转，按设定金额
    assert compute_next_budget("rollover", 1000, prev_budget=1000, prev_spent=1300) == 1000.0


def test_compute_adjusted() -> None:
    # 上月 1000 + 本月 1000 − 上月支出 600 = 1400 > 1000 → 1400
    assert compute_next_budget("adjusted", 1000, prev_budget=1000, prev_spent=600) == 1400.0
    # 上月 1000 + 1000 − 1500 = 500 → 用 500
    assert compute_next_budget("adjusted", 1000, prev_budget=1000, prev_spent=1500) == 500.0
    # 上月 1000 + 1000 − 2500 = −500 → 回落到设定金额
    assert compute_next_budget("adjusted", 1000, prev_budget=1000, prev_spent=2500) == 1000.0


def test_first_month_and_invalid() -> None:
    assert compute_next_budget("rollover", 800, prev_budget=None, prev_spent=0) == 800.0
    assert compute_next_budget("reset", 0) == 0.0
    assert compute_next_budget("unknown", 500) == 500.0


# ---------------------------------------------------------------------------
# API + 月度补缺
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auto_budget_generates_missing_month_budgets(client) -> None:
    await db.execute("DELETE FROM budgets")
    await db.execute("DELETE FROM budget_autobudgets")
    await db.execute("DELETE FROM transactions")

    month = date.today().strftime("%Y-%m")
    prev = shift_month(month, -1)
    await db.save_budgets(prev, [{"category": "餐饮", "amount": 1000}])
    await db.add_transaction(f"{prev}-10", "吃饭", "餐饮", -600)

    rules = [
        {"category": "餐饮", "mode": "rollover", "amount": 1000, "enabled": True},
        {"category": "__total", "mode": "reset", "amount": 3000, "enabled": True},
    ]
    put = await client.put("/api/budgets/auto", json={"rules": rules})
    assert put.status_code == 200, put.text
    assert put.json()["count"] == 2

    got = (await client.get(f"/api/budgets?month={month}")).json()
    by_key = {b["key"]: b["amount"] for b in got["budgets"]}
    assert by_key["餐饮"] == 1400.0  # 1000 + (1000 − 600)
    assert by_key["__total"] == 3000.0  # 上月无总预算 → 按设定金额

    # 幂等：再打开一次不会重复叠加
    got2 = (await client.get(f"/api/budgets?month={month}")).json()
    assert {b["key"]: b["amount"] for b in got2["budgets"]} == by_key

    # 手工改过的预算不会被自动规则覆盖
    await client.put("/api/budgets", json={"month": month, "budgets": [{"category": "餐饮", "amount": 999}]})
    got3 = (await client.get(f"/api/budgets?month={month}")).json()
    assert {b["key"]: b["amount"] for b in got3["budgets"]}["餐饮"] == 999.0


@pytest.mark.asyncio
async def test_auto_budget_validation_and_list(client) -> None:
    resp = await client.put(
        "/api/budgets/auto",
        json={"rules": [{"category": "餐饮", "mode": "wrong", "amount": 100}]},
    )
    assert resp.status_code == 400
    assert "模式" in resp.json()["error"]

    resp2 = await client.put(
        "/api/budgets/auto",
        json={"rules": [{"category": "餐饮", "mode": "reset", "amount": -5}]},
    )
    assert resp2.status_code == 400

    ok = await client.put(
        "/api/budgets/auto",
        json={"rules": [{"category": "餐饮", "mode": "adjusted", "amount": 800}]},
    )
    assert ok.status_code == 200
    lst = (await client.get("/api/budgets/auto")).json()
    assert lst["count"] == 1 and lst["rules"][0]["mode"] == "adjusted"
    assert lst["period"] == "monthly"