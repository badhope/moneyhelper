"""C3-02 组合绩效：TWR / MWR(XIRR) / 最大回撤 / 年化 + 净资产时间线接口。"""

from __future__ import annotations

from datetime import date

import pytest
from app import auth, db
from app.calculations.performance import daily_performance
from app.calculations.returns import calculate_xirr


def _snaps() -> list[dict]:
    return [
        {"date": "2026-01-01", "value": 1000},
        {"date": "2026-04-01", "value": 1075},
        {"date": "2026-07-01", "value": 1200},
    ]


def _flows() -> list[dict]:
    return [
        {"date": "2026-02-15", "amount": 100},
        {"date": "2026-05-01", "amount": -50},
    ]


def test_daily_performance_twr_mwr_drawdown() -> None:
    out = daily_performance(_snaps(), _flows())
    r1 = (1075 - 100) / 1000 - 1  # 期初 1000，区间流入 100 → -2.5%
    r2 = (1200 - (-50)) / 1075 - 1  # 区间流出 50：分母 V_prev + F = 1075 - 50
    twr = (1 + r1) * (1 + r2) - 1
    assert out["twr"] == pytest.approx(twr, abs=1e-6)
    assert out["twr_pct"] == pytest.approx(round(twr * 100, 2))
    assert out["days"] == 181 and out["count"] == 3
    assert out["start_value"] == 1000.0 and out["end_value"] == 1200.0
    assert out["flow_total"] == 50.0
    # 指数 1.0 → 0.975 → 1.1337：最大回撤就是第一段 -2.5%
    assert out["max_drawdown"] == pytest.approx(r1, abs=1e-6)
    assert out["max_drawdown_pct"] == pytest.approx(round(r1 * 100, 2))
    # MWR = XIRR(首日 -1000，流入 -100，流出 +50，末日 +1200)
    expected_mwr = calculate_xirr(
        [
            (date(2026, 1, 1), -1000),
            (date(2026, 2, 15), -100),
            (date(2026, 5, 1), 50),
            (date(2026, 7, 1), 1200),
        ]
    )
    assert out["mwr"] == pytest.approx(expected_mwr, abs=1e-6)
    assert out["mwr_pct"] == pytest.approx(round(expected_mwr * 100, 2))
    assert out["annualized_return"] == pytest.approx((1 + twr) ** (365 / 181) - 1, abs=1e-5)
    p0, p1, p2 = out["points"]
    assert p0["twr"] == 0.0 and p0["index"] == 1.0
    assert p1["flow"] == 100.0 and p1["period_return"] == pytest.approx(r1, abs=1e-6)
    assert p2["flow"] == -50.0 and p2["twr"] == pytest.approx(twr, abs=1e-6)
    assert p2["index"] == pytest.approx(1 + twr, abs=1e-6)


def test_daily_performance_no_flows_dedupe_and_errors() -> None:
    # 无现金流：TWR 就是区间涨幅；重复日期取最后一条（120 → +20%，10 天）
    out = daily_performance(
        [
            {"date": "2026-01-01", "value": 100},
            {"date": "2026-01-11", "value": 110},
            {"date": "2026-01-11", "value": 120},
        ]
    )
    assert out["count"] == 2 and out["days"] == 10
    assert out["twr"] == pytest.approx(0.2, abs=1e-6)
    assert out["flow_total"] == 0.0 and out["max_drawdown"] == 0.0
    # 单笔投入一年期 XIRR ≈ 1.2^(365/10) − 1
    assert out["mwr"] == pytest.approx(1.2 ** (365 / 10) - 1, rel=1e-3)

    with pytest.raises(ValueError, match="至少需要 2 个"):
        daily_performance([{"date": "2026-01-01", "value": 1}])
    with pytest.raises(ValueError, match="为正数"):
        daily_performance([{"date": "2026-01-01", "value": 0}, {"date": "2026-01-02", "value": 5}])
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        daily_performance([{"date": "bad"}, {"date": "2026-01-02", "value": 5}])
    with pytest.raises(ValueError, match="flows 必须是数组"):
        daily_performance(_snaps(), {"a": 1})
    with pytest.raises(ValueError, match="去重后"):
        daily_performance([{"date": "2026-01-01", "value": 1}, {"date": "2026-01-01", "value": 2}])
    # 现金流在首日前/末日后的忽略；首日当天的视为已在 V0 里
    out2 = daily_performance(
        [{"date": "2026-01-01", "value": 100}, {"date": "2026-01-02", "value": 110}],
        [
            {"date": "2025-12-31", "amount": 999},
            {"date": "2026-01-01", "amount": 50},
            {"date": "2026-01-03", "amount": 888},
        ],
    )
    assert out2["twr"] == pytest.approx(0.1) and out2["flow_total"] == 0.0


async def test_performance_endpoints(client) -> None:
    uid = await db.user_create("perf-user", "pw-123456", "perf", "user")
    user = await db.user_get(uid)
    assert user is not None
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}

    # POST 任意序列
    r = await client.post(
        "/api/calculations/performance", json={"snapshots": _snaps(), "flows": _flows()}, headers=h
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["days"] == 181 and len(d["points"]) == 3
    assert d["mwr"] is not None and d["twr"] > 0.12
    # 非法 → 400
    r = await client.post(
        "/api/calculations/performance", json={"snapshots": [{"date": "2026-01-01", "value": 1}]}, headers=h
    )
    assert r.status_code == 400 and "至少需要 2 个" in r.json()["error"]

    # GET：没有快照 → available=False
    r = await client.get("/api/portfolio/performance", headers=h)
    assert r.status_code == 200 and r.json()["available"] is False

    # 写入三条净资产快照：1000 → 1100 → 1200（无外部现金流，TWR = 20%）
    for d_, v in (("2026-01-01", 1000), ("2026-06-01", 1100), ("2026-11-01", 1200)):
        await db.execute(
            "INSERT INTO net_worth_snapshots(user_id,date,total_assets,total_liabilities,net_worth,"
            "cash,market_value,source,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (uid, d_, v, 0, v, v, 0, "quotes", "2026-01-01T00:00:00"),
        )
    r = await client.get("/api/portfolio/performance?days=365", headers=h)
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["available"] is True and g["count"] == 3
    assert g["twr_pct"] == 20.0 and g["max_drawdown"] == 0.0
    assert len(g["points"]) == 3 and g["points"][-1]["value"] == 1200.0

    # 未登录 401
    assert (await client.post("/api/calculations/performance", json={"snapshots": _snaps()})).status_code == 401
    assert (await client.get("/api/portfolio/performance")).status_code == 401
