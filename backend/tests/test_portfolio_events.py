"""C3-04 交易事件重放（BUY/SELL/DIVIDEND/INTEREST/FEE）。"""

from __future__ import annotations

import pytest
from app import auth, db
from app.calculations.dividend import replay_events


def _events() -> list[dict]:
    return [
        {"date": "2026-02-10", "type": "buy", "symbol": "A", "quantity": 100, "price": 12, "fee": 5},
        {"date": "2026-01-05", "type": "BUY", "symbol": "A", "quantity": 100, "price": 10, "fee": 5},
        {"date": "2026-03-01", "type": "DIVIDEND", "symbol": "A", "amount": 50, "fee": 10},
        {"date": "2026-04-01", "type": "SELL", "symbol": "A", "quantity": 150, "price": 13, "fee": 6},
        {"date": "2026-05-01", "type": "interest", "amount": 20},
        {"date": "2026-06-01", "type": "FEE", "amount": 8},
    ]


def test_replay_events_full_lifecycle() -> None:
    out = replay_events(_events())
    assert out["events_count"] == 6
    # 两次买入后 200 股 / 成本 1005 + 1205 = 2210，均价 11.05
    # 卖 150 股 @13 扣费 6：净收入 1944，成本 11.05×150=1657.5，已实现 286.5；剩 50 股成本 552.5
    assert out["realized_pnl"] == 286.5
    assert out["dividends"] == 40.0 and out["interest"] == 20.0 and out["fees"] == 8.0
    assert out["total_return"] == 338.5
    assert len(out["holdings"]) == 1
    h = out["holdings"][0]
    assert h["symbol"] == "A" and h["shares"] == 50.0
    assert h["cost_basis"] == 552.5 and h["avg_cost"] == 11.05
    assert "market_value" not in h  # 未给行情不臆造市值
    assert out["realized_by_symbol"] == [{"symbol": "A", "value": 286.5}]
    assert out["dividends_by_symbol"] == [{"symbol": "A", "value": 40.0}]
    assert out["income_by_year"] == [{"year": "2026", "dividends": 40.0, "interest": 20.0, "fees": 8.0}]
    # 投资者现金流：-1005、-1205、+40、+1944、+20、-8（按日期序）
    assert [c["amount"] for c in out["investor_cashflows"]] == [-1005.0, -1205.0, 40.0, 1944.0, 20.0, -8.0]
    sell = next(p for p in out["processed"] if p["type"] == "SELL")
    assert sell["realized_pnl"] == 286.5 and sell["amount"] == 1944.0

    # 给行情：期末市值 50×15=750，浮盈 197.5（成本 552.5），成本收益率 35.75%
    with_px = replay_events(_events(), {"A": 15})
    hx = with_px["holdings"][0]
    assert hx["market_value"] == 750.0 and hx["unrealized_pnl"] == 197.5 and hx["unrealized_pct"] == 35.75
    assert with_px["market_value"] == 750.0 and with_px["unrealized_pnl"] == 197.5
    assert with_px["investor_cashflows"][-1] == {"date": "2026-06-01", "amount": 750.0}


def test_replay_events_errors() -> None:
    with pytest.raises(ValueError, match="events 必须是数组"):
        replay_events({"a": 1})
    with pytest.raises(ValueError, match="必须是对象"):
        replay_events(["x"])
    with pytest.raises(ValueError, match="事件类型"):
        replay_events([{"date": "2026-01-01", "type": "SPLIT"}])
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        replay_events([{"date": "2026/01/01", "type": "FEE", "amount": 1}])
    with pytest.raises(ValueError, match="缺少 symbol"):
        replay_events([{"date": "2026-01-01", "type": "BUY", "quantity": 1, "price": 1}])
    with pytest.raises(ValueError, match="超过"):
        replay_events([
            {"date": "2026-01-01", "type": "BUY", "symbol": "A", "quantity": 10, "price": 1},
            {"date": "2026-01-02", "type": "SELL", "symbol": "A", "quantity": 11, "price": 1},
        ])
    with pytest.raises(ValueError, match="正数"):
        replay_events([{"date": "2026-01-01", "type": "DIVIDEND", "symbol": "A", "amount": 0}])
    with pytest.raises(ValueError, match="正数"):
        replay_events([{"date": "2026-01-01", "type": "BUY", "symbol": "A", "quantity": 0, "price": 1}])
    with pytest.raises(ValueError, match="market_prices"):
        replay_events(_events(), {"A": -1})
    with pytest.raises(ValueError, match="market_prices"):
        replay_events(_events(), {"A": "bad"})
    # 清仓后持仓归零：不留 0 股残留
    flat = replay_events([
        {"date": "2026-01-01", "type": "BUY", "symbol": "B", "quantity": 10, "price": 2},
        {"date": "2026-01-02", "type": "SELL", "symbol": "B", "quantity": 10, "price": 3},
    ])
    assert flat["holdings"] == [] and flat["realized_pnl"] == 10.0


async def test_portfolio_events_endpoint(client) -> None:
    uid = await db.user_create("evt-user", "pw-123456", "evt", "user")
    user = await db.user_get(uid)
    assert user is not None
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}
    assert (await client.post("/api/calculations/portfolio-events", json={"events": []})).status_code == 401

    r = await client.post(
        "/api/calculations/portfolio-events",
        json={"events": _events(), "market_prices": {"A": 15}},
        headers=h,
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["realized_pnl"] == 286.5 and d["total_return"] == 338.5
    assert d["market_value"] == 750.0
    r = await client.post(
        "/api/calculations/portfolio-events",
        json={"events": [{"date": "2026-01-01", "type": "SELL", "symbol": "A", "quantity": 1, "price": 1}]},
        headers=h,
    )
    assert r.status_code == 400 and "超过" in r.json()["error"]
