"""D-04 回测费用/滑点模型（对标 QuantConnect Lean FeeModel / SlippageModel）。"""

from __future__ import annotations

import pytest
from app import auth, db
from app.calculations.backtest_costs import (
    COMMISSION_MODELS,
    SLIPPAGE_MODELS,
    commission,
    cost_summary,
    execution_fill,
    slippage_price,
)


def test_commission_models() -> None:
    # zero 恒 0；fixed 每笔固定
    assert commission(1_000_000, "zero") == 0.0
    assert commission(100, "fixed", per_order=5) == 5.0
    # percent：0.03% → 10000×0.0003=3 < 最低 5 → 收 5
    assert commission(10000, "percent", rate=0.0003, min_fee=5) == 5.0
    # 100000×0.0003 = 30（高于最低 5）
    assert commission(100000, "percent", rate=0.0003, min_fee=5) == 30.0
    # 上限封顶 20
    assert commission(1_000_000, "percent", rate=0.0003, min_fee=5, max_fee=20) == 20.0
    # 缺省 rate=0.0003、无最低
    assert commission(10000) == 3.0
    assert COMMISSION_MODELS == ("percent", "fixed", "zero")
    with pytest.raises(ValueError, match="手续费模型"):
        commission(100, "magic")
    with pytest.raises(ValueError, match="不能为负"):
        commission(-1)
    with pytest.raises(ValueError, match="不能为负"):
        commission(100, "percent", rate=-0.01)
    with pytest.raises(ValueError, match="必须是数字"):
        commission("abc")


def test_slippage_models() -> None:
    # constant 0.1%：买 10 → 10.01；卖 10 → 9.99
    assert slippage_price(10, "buy", "constant", rate=0.001) == (10.01, 0.01)
    assert slippage_price(10, "sell", "constant", rate=0.001) == (9.99, 0.01)
    # none：原价
    assert slippage_price(10, "buy", "none") == (10.0, 0.0)
    # spread：半个价差 0.05 → 买 10.05 / 卖 9.95
    assert slippage_price(10, "buy", "spread", half_spread=0.05) == (10.05, 0.05)
    assert slippage_price(10, "sell", "spread", half_spread=0.05) == (9.95, 0.05)
    # volume_share：冲击 = 0.1 × (qty/volume)²；qty 100 / volume 1000 = 0.1 → 0.1×0.01 = 0.001
    px, slip = slippage_price(10, "buy", "volume_share", quantity=100, volume=1000, price_impact=0.1)
    assert px == 10.01 and slip == 0.01
    # 参与率越高冲击按平方放大：qty 500 → 0.1×0.25=0.025 → 10.25
    assert slippage_price(10, "buy", "volume_share", quantity=500, volume=1000)[0] == 10.25
    assert SLIPPAGE_MODELS == ("constant", "volume_share", "spread", "none")
    with pytest.raises(ValueError, match="side 只能是"):
        slippage_price(10, "hold")
    with pytest.raises(ValueError, match="滑点模型"):
        slippage_price(10, "buy", "magic")
    with pytest.raises(ValueError, match="需要 volume"):
        slippage_price(10, "buy", "volume_share", quantity=10)
    with pytest.raises(ValueError, match="volume 必须为正数"):
        slippage_price(10, "buy", "volume_share", quantity=10, volume=0)
    with pytest.raises(ValueError, match="price 必须为正数"):
        slippage_price(0, "buy")
    with pytest.raises(ValueError, match="滑点比例过大"):
        slippage_price(10, "buy", "constant", rate=1.0)


def test_execution_fill_and_cost_summary() -> None:
    # 买 100 股 @10，百分比佣金 0.03% 最低 5，滑点 0.1%：
    # 成交价 10.01 → 成交额 1001 → 佣金 max(0.30, 5)=5 → 滑点成本 0.01×100=1 → 总成本 6 → 现金流 -1006
    buy = execution_fill(
        price=10, side="buy", quantity=100,
        commission_model="percent", commission_params={"rate": 0.0003, "min_fee": 5},
        slippage_model="constant", slippage_params={"rate": 0.001},
    )
    assert buy == {
        "side": "buy", "quantity": 100.0, "ref_price": 10.0, "fill_price": 10.01,
        "gross_value": 1001.0, "commission": 5.0, "slippage_cost": 1.0, "total_cost": 6.0, "cash_flow": -1006.0,
    }
    # 卖 100 股 @10，固定佣金 5，无滑点：成交额 1000，现金流 +995
    sell = execution_fill(
        price=10, side="sell", quantity=100,
        commission_model="fixed", commission_params={"per_order": 5}, slippage_model="none",
    )
    assert sell["fill_price"] == 10.0 and sell["gross_value"] == 1000.0
    assert sell["commission"] == 5.0 and sell["slippage_cost"] == 0.0 and sell["cash_flow"] == 995.0
    # 卖出滑点：10 → 9.99，成交额 999、滑点 1
    sell2 = execution_fill(
        price=10, side="sell", quantity=100,
        commission_model="zero", slippage_model="constant", slippage_params={"rate": 0.001},
    )
    assert sell2["fill_price"] == 9.99 and sell2["gross_value"] == 999.0 and sell2["slippage_cost"] == 1.0
    assert sell2["cash_flow"] == 999.0

    s = cost_summary([buy, sell])
    assert s == {
        "count": 2, "buy_count": 1, "sell_count": 1, "turnover": 2001.0,
        "commission": 10.0, "slippage_cost": 1.0, "total_cost": 11.0,
        # 11 / 2001 × 10000 = 54.97
        "cost_bps": 54.97,
    }
    assert cost_summary([])["cost_bps"] == 0.0 and cost_summary([])["count"] == 0
    with pytest.raises(ValueError, match="quantity 必须为正数"):
        execution_fill(price=10, side="buy", quantity=0)
    with pytest.raises(ValueError, match="fills 必须是数组"):
        cost_summary({"a": 1})
    with pytest.raises(ValueError, match="必须是对象"):
        cost_summary(["x"])
    with pytest.raises(ValueError, match="side 只能是"):
        cost_summary([{"gross_value": 1, "side": "hold"}])
    with pytest.raises(ValueError, match="不能为负"):
        cost_summary([{"gross_value": 1, "side": "buy", "commission": -1}])


async def test_execution_cost_endpoint(client) -> None:
    uid = await db.user_create("cost-user", "pw-123456", "cost", "user")
    user = await db.user_get(uid)
    assert user is not None
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}
    body = {
        "orders": [
            {"price": 10, "side": "buy", "quantity": 100},
            {"price": 10, "side": "sell", "quantity": 100, "volume": 1000},
        ],
        "commission": {"model": "percent", "rate": 0.0003, "min_fee": 5},
        "slippage": {"model": "constant", "rate": 0.001},
    }
    assert (await client.post("/api/calculations/execution-cost", json=body)).status_code == 401
    r = await client.post("/api/calculations/execution-cost", json=body, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and len(d["fills"]) == 2
    assert d["fills"][0]["cash_flow"] == -1006.0 and d["fills"][1]["cash_flow"] == 994.0
    assert d["summary"]["turnover"] == 2000.0
    assert d["summary"]["commission"] == 10.0 and d["summary"]["slippage_cost"] == 2.0
    assert d["summary"]["total_cost"] == 12.0 and d["summary"]["cost_bps"] == 60.0
    assert d["commission_models"] == ["percent", "fixed", "zero"]
    assert set(d["slippage_models"]) == {"constant", "volume_share", "spread", "none"}

    # 缺省佣金/滑点：0.03% 最低 5、0.1% 滑点
    r2 = await client.post("/api/calculations/execution-cost", json={"orders": [{"price": 100, "side": "buy", "quantity": 1000}]}, headers=h)
    d2 = r2.json()
    assert d2["fills"][0]["gross_value"] == 100100.0 and d2["fills"][0]["commission"] == 30.03

    # 非法：空 orders、非对象佣金、非法模型、volume_share 缺 volume、负数量
    assert (await client.post("/api/calculations/execution-cost", json={"orders": []}, headers=h)).status_code == 400
    assert (await client.post("/api/calculations/execution-cost", json={"orders": [{}], "commission": "x"}, headers=h)).status_code == 400
    bad = await client.post("/api/calculations/execution-cost", json={"orders": [{"price": 10, "side": "buy", "quantity": 1}], "commission": {"model": "bad"}}, headers=h)
    assert bad.status_code == 400 and "手续费模型" in bad.json()["error"]
    bad2 = await client.post("/api/calculations/execution-cost", json={"orders": [{"price": 10, "side": "buy", "quantity": 1}], "slippage": {"model": "volume_share"}}, headers=h)
    assert bad2.status_code == 400 and "volume" in bad2.json()["error"]
    bad3 = await client.post("/api/calculations/execution-cost", json={"orders": [{"price": 10, "side": "sell", "quantity": -5}]}, headers=h)
    assert bad3.status_code == 400
    bad4 = await client.post("/api/calculations/execution-cost", json={"orders": ["x"]}, headers=h)
    assert bad4.status_code == 400
