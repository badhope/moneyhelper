"""C3-03 配置构成（allocation breakdown）与基准对照（benchmark compare）。"""

from __future__ import annotations

import math
import statistics

import pytest
from app import auth, db
from app.calculations.allocation import allocation_breakdown, benchmark_compare


def _pos(symbol: str, kind: str, industry: str, shares: float, last: float) -> dict:
    return {"symbol": symbol, "name": symbol, "kind": kind, "industry": industry, "shares": shares, "last": last}


def test_allocation_breakdown_groups_and_concentration() -> None:
    positions = [
        _pos("A", "股票", "科技", 100, 10),  # 1000
        _pos("B", "股票", "金融", 200, 5),  # 1000
        _pos("C", "基金", "宽基", 100, 10),  # 1000
        _pos("ZERO", "股票", "科技", 0, 10),  # 忽略
        _pos("NEG", "股票", "科技", -5, 10),  # 忽略
    ]
    out = allocation_breakdown(positions, cash=1000)
    assert out["total"] == 4000.0
    kinds = {x["key"]: x["pct"] for x in out["by_kind"]}
    assert kinds == {"股票": 50.0, "基金": 25.0, "现金": 25.0}
    inds = {x["key"]: x["pct"] for x in out["by_industry"]}
    assert inds == {"科技": 25.0, "金融": 25.0, "宽基": 25.0}  # 行业不含现金
    syms = [x["key"] for x in out["by_symbol"]]
    assert syms[0] in ("A", "B", "C", "现金") and sorted(syms) == ["A", "B", "C", "现金"]
    conc = out["concentration"]
    assert conc["count"] == 4 and conc["top1_pct"] == 25.0 and conc["top3_pct"] == 75.0
    assert conc["hhi"] == 0.25 and conc["level"] == "中"

    # 单标的 100% → 高集中
    one = allocation_breakdown([_pos("A", "股票", "科技", 10, 10)])
    assert one["concentration"]["hhi"] == 1.0 and one["concentration"]["level"] == "高"
    assert one["by_kind"][0]["pct"] == 100.0

    # 空仓 → total 0，不抛错
    empty = allocation_breakdown([], 0)
    assert empty["total"] == 0.0 and empty["by_kind"] == [] and empty["concentration"] is None
    # 大量分散（20 只各 5%）→ HHI 0.05 低
    many = allocation_breakdown([_pos(f"S{i}", "股票", "科技", 1, 10) for i in range(20)])
    assert many["concentration"]["hhi"] == 0.05 and many["concentration"]["level"] == "低"


def test_benchmark_compare_metrics() -> None:
    p = [100, 110, 99, 118.8]  # +10%, -10%, +20% → 累计 +18.8%
    b = [100, 105, 102.9, 113.19]  # +5%, -2%, +10% → 累计 +13.19%
    out = benchmark_compare(p, b)
    assert out["points"] == 4
    assert out["portfolio_return_pct"] == 18.8
    assert out["benchmark_return_pct"] == 13.19
    assert out["excess_pct"] == 5.61

    pr = [0.10, -0.10, 0.20]
    br = [0.05, -0.02, 0.10]
    ex = [a - c for a, c in zip(pr, br, strict=True)]
    te = statistics.pstdev(ex) * math.sqrt(252)
    assert out["tracking_error_pct"] == pytest.approx(round(te * 100, 2), abs=0.01)
    ir = (sum(ex) / len(ex)) * 252 / te
    assert out["information_ratio"] == pytest.approx(round(ir, 4), abs=1e-4)
    # 相关系数 = pearson(日收益)
    mp, mb = sum(pr) / 3, sum(br) / 3
    cov = sum((x - mp) * (y - mb) for x, y in zip(pr, br, strict=True)) / 3
    corr = cov / (statistics.pstdev(pr) * statistics.pstdev(br))
    assert out["correlation"] == pytest.approx(round(corr, 4), abs=1e-4)
    assert out["max_drawdown_portfolio_pct"] == -10.0
    assert out["max_drawdown_benchmark_pct"] == -2.0

    # 长度不同：从尾部对齐
    out2 = benchmark_compare([1, 100, 110, 99, 118.8], b)
    assert out2["portfolio_return_pct"] == 18.8
    # 组合与基准完全相同 → 超额 0、跟踪误差 0、IR None、相关性 1
    same = benchmark_compare(p, p)
    assert same["excess_pct"] == 0.0 and same["tracking_error_pct"] == 0.0
    assert same["information_ratio"] is None and same["correlation"] == 1.0

    for bad_p, bad_b in (([100], [100, 101]), ([100, 0], [100, 101]), ("x", [1, 2])):
        with pytest.raises(ValueError):
            benchmark_compare(bad_p, bad_b)


async def test_allocation_and_benchmark_routes(client, monkeypatch) -> None:
    uid = await db.user_create("alloc-user", "pw-123456", "alloc", "user")
    user = await db.user_get(uid)
    assert user is not None
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}
    assert (await client.get("/api/strategy/allocation-breakdown")).status_code == 401

    # 空仓：available False
    r = await client.get("/api/strategy/allocation-breakdown", headers=h)
    assert r.status_code == 200 and r.json()["available"] is False

    await db.execute(
        "INSERT INTO positions(user_id,symbol,name,kind,industry,shares,cost,last) VALUES(?,?,?,?,?,?,?,?)",
        (uid, "000001", "平安银行", "股票", "金融", 100, 10, 12),
    )
    await db.execute(
        "INSERT INTO positions(user_id,symbol,name,kind,industry,shares,cost,last) VALUES(?,?,?,?,?,?,?,?)",
        (uid, "510300", "沪深300ETF", "基金", "宽基", 200, 4, 5),
    )
    r = await client.get("/api/strategy/allocation-breakdown", headers=h)
    d = r.json()
    assert d["available"] is True and d["total"] == 2200.0
    kinds = {x["key"]: x["pct"] for x in d["by_kind"]}
    assert kinds == {"股票": pytest.approx(54.55), "基金": pytest.approx(45.45)}
    assert d["concentration"]["count"] == 2 and d["concentration"]["level"] == "高"

    # 基准对照：无持仓币种接口不受影响；这里改走默认降级路径（行情不可用）
    import app.routes.strategy_risk as sr

    async def empty_kline(symbol: str, days: int = 120):
        return {"points": []}

    # 注入「行情不可用」：不依赖 CI 的网络状态
    monkeypatch.setattr(sr.quotes, "index_kline", empty_kline)
    r = await client.get("/api/strategy/benchmark-compare?benchmark=bad", headers=h)
    assert r.status_code == 400
    r = await client.get("/api/strategy/benchmark-compare?benchmark=sh000300&days=60", headers=h)
    assert r.status_code == 200 and r.json()["available"] is False

    # 注入可用行情：走通计算路径
    async def fake_holdings(limit: int = 750):
        return ([{"symbol": "X", "name": "X", "shares": 1, "last": 1}], 0.0, {"price_history": {}, "diagnostics": {}})

    async def fake_kline(symbol: str, days: int = 120):
        return {"points": [{"close": v} for v in [100, 105, 102.9, 113.19]]}

    monkeypatch.setattr(sr, "_holdings_for_curve", fake_holdings)
    monkeypatch.setattr(sr, "build_equity_curve", lambda holdings, ph, cash: [100, 110, 99, 118.8])
    monkeypatch.setattr(sr.quotes, "index_kline", fake_kline)
    r = await client.get("/api/strategy/benchmark-compare?benchmark=sh000300", headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["available"] is True and out["basis"] == "backtest"
    assert out["benchmark_name"] == "沪深300"
    assert out["portfolio_return_pct"] == 18.8 and out["excess_pct"] == 5.61
    assert out["points"] == 4
