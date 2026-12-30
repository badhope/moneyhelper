"""D-01 信封预算结转（对标 Actual Budget envelope rollover）。"""

from __future__ import annotations

import pytest
from app import db
from app.calculations.budget_rollover import ROLLOVER_MODES, rollover_envelopes


def test_rollover_modes() -> None:
    env = [
        {"category": "餐饮", "budget": 1000, "spent": 600},  # 结余 400
        {"category": "交通", "budget": 500, "spent": 700},  # 超支 -200
        {"category": "娱乐", "budget": 300, "spent": 300},  # 恰好用完
    ]
    pos = rollover_envelopes(env, {"餐饮": 1200}, "positive")
    assert pos["mode"] == "positive" and pos["count"] == 3
    by = {x["category"]: x for x in pos["items"]}
    # 餐饮：基础额度 1200（来自 base_budgets）+ 结余 400
    assert by["餐饮"] == {
        "category": "餐饮", "prev_budget": 1000.0, "prev_spent": 600.0, "surplus": 400.0,
        "carryover": 400.0, "base_budget": 1200.0, "next_budget": 1600.0,
    }
    # 交通：超支不结转，基础额度缺省沿用上期 500
    assert by["交通"]["surplus"] == -200.0 and by["交通"]["carryover"] == 0.0 and by["交通"]["next_budget"] == 500.0
    assert by["娱乐"]["carryover"] == 0.0 and by["娱乐"]["next_budget"] == 300.0
    assert pos["totals"] == {"prev_budget": 1800.0, "prev_spent": 1600.0, "carryover": 400.0, "next_budget": 2400.0}
    assert pos["overspent"] == ["交通"] and pos["carried"] == ["餐饮"]

    allm = rollover_envelopes(env, None, "all")
    by2 = {x["category"]: x for x in allm["items"]}
    assert by2["交通"]["carryover"] == -200.0 and by2["交通"]["next_budget"] == 300.0
    assert by2["餐饮"]["next_budget"] == 1400.0
    assert allm["totals"]["carryover"] == 200.0 and allm["totals"]["next_budget"] == 2000.0

    none = rollover_envelopes(env, {"餐饮": 800}, "none")
    by3 = {x["category"]: x for x in none["items"]}
    assert all(x["carryover"] == 0.0 for x in by3.values()) and by3["餐饮"]["next_budget"] == 800.0
    assert none["carried"] == [] and none["totals"]["next_budget"] == 1600.0
    assert ROLLOVER_MODES == ("positive", "all", "none")


def test_rollover_validation_and_edges() -> None:
    assert rollover_envelopes([], None, "positive")["items"] == []
    assert rollover_envelopes([], None, "positive")["totals"]["next_budget"] == 0.0
    with pytest.raises(ValueError, match="mode 只能是"):
        rollover_envelopes([], None, "carry")
    with pytest.raises(ValueError, match="envelopes 必须是数组"):
        rollover_envelopes({"a": 1}, None, "all")
    with pytest.raises(ValueError, match="base_budgets 必须是对象"):
        rollover_envelopes([], ["x"], "all")
    with pytest.raises(ValueError, match="缺少 category"):
        rollover_envelopes([{"budget": 1, "spent": 0}], None, "all")
    with pytest.raises(ValueError, match="分类重复"):
        rollover_envelopes([{"category": "餐饮", "budget": 1, "spent": 0}, {"category": "餐饮", "budget": 2, "spent": 0}], None, "all")
    with pytest.raises(ValueError, match="非负"):
        rollover_envelopes([{"category": "餐饮", "budget": -1, "spent": 0}], None, "all")
    with pytest.raises(ValueError, match="必须是数字"):
        rollover_envelopes([{"category": "餐饮", "budget": 1, "spent": "abc"}], None, "all")
    with pytest.raises(ValueError, match="非负"):
        rollover_envelopes([{"category": "餐饮", "budget": 1, "spent": 0}], {"餐饮": -5}, "all")
    # 向下取整到分
    out = rollover_envelopes([{"category": "餐饮", "budget": 100.005, "spent": 0.004}], None, "all")
    assert out["items"][0]["surplus"] == 100.0


async def test_rollover_endpoints(client) -> None:
    await db.execute("DELETE FROM budgets")
    await db.execute("DELETE FROM budget_autobudgets")
    await db.execute("DELETE FROM transactions")
    prev = "2026-11"
    cur = "2026-12"
    await db.save_budgets(prev, [
        {"category": "餐饮", "amount": 1000},
        {"category": "交通", "amount": 500},
        {"category": "__total", "amount": 1500},
    ])
    await db.add_transaction(f"{prev}-05", "聚餐", "餐饮", -1200)
    await db.add_transaction(f"{prev}-08", "地铁", "交通", -100)
    # 目标月已有一个手工预算（餐饮 800），应作为基础额度参与
    await db.save_budgets(cur, [{"category": "餐饮", "amount": 800}])

    r = await client.get(f"/api/budgets/rollover?month={cur}&mode=positive")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["month"] == cur and d["prev_month"] == prev and d["mode"] == "positive"
    by = {x["category"]: x for x in d["items"]}
    # 餐饮：上限 1000 花 1200 超支 → 不结转；基础额度取目标月已有 800
    assert by["餐饮"]["surplus"] == -200.0 and by["餐饮"]["carryover"] == 0.0 and by["餐饮"]["next_budget"] == 800.0
    # 交通：500 − 100 = 400 结余 → 结转 400；目标月未设 → 基础沿用 500 → 900
    assert by["交通"]["surplus"] == 400.0 and by["交通"]["next_budget"] == 900.0
    assert d["totals"]["carryover"] == 400.0 and "__total" not in by

    # mode=all：餐饮也把 −200 带入基础 800 → 600；交通 900
    d2 = (await client.get(f"/api/budgets/rollover?month={cur}&mode=all")).json()
    by2 = {x["category"]: x for x in d2["items"]}
    assert by2["餐饮"]["next_budget"] == 600.0 and by2["交通"]["next_budget"] == 900.0

    # 非法参数
    assert (await client.get("/api/budgets/rollover?month=2026-13")).status_code == 400
    assert (await client.get(f"/api/budgets/rollover?month={cur}&mode=bad")).status_code == 400

    # 应用结转：写回目标月（含 __total 重算）
    ap = await client.post("/api/budgets/rollover", json={"month": cur, "mode": "positive"})
    assert ap.status_code == 200, ap.text
    rows = {r["category"]: r["amount"] for r in await db.list_budgets(cur)}
    assert rows == {"餐饮": 800.0, "交通": 900.0}
    assert (await client.post("/api/budgets/rollover", json={"month": "bad"})).status_code == 400
    assert (await client.post("/api/budgets/rollover", json={"month": cur, "mode": "bad"})).status_code == 400
