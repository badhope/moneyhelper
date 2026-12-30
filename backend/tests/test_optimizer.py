"""D-03 组合优化（对标 PyPortfolioOpt / skfolio）：最小方差 / 风险平价 / 最大夏普 / 有效前沿。"""

from __future__ import annotations

import math

import pytest
from app import auth, db
from app.calculations.optimizer import (
    OPTIMIZER_METHODS,
    cov_matrix,
    efficient_frontier,
    mean_vector,
    min_variance_weights,
    optimize_portfolio,
    risk_parity_weights,
)

# 两个零协方差序列（协方差恰好 0）：σ_A² = 4×0.01²/3，σ_B² = 4×0.02²/3 → σ_B = 2σ_A
A = [0.01, -0.01, 0.01, -0.01]
B = [0.02, 0.02, -0.02, -0.02]
INDEP = {"A": A, "B": B}


def _w(out: dict) -> dict[str, float]:
    return {x["symbol"]: x["weight"] for x in out["weights"]}


def test_min_variance_and_risk_parity_analytic() -> None:
    cov = cov_matrix([A, B])
    assert cov[0][1] == 0.0
    assert cov[0][0] == pytest.approx(0.0004 / 3)
    assert cov[1][1] == pytest.approx(0.0016 / 3)

    # 最小方差（零协方差对角阵）：w ∝ 1/σ² → A=0.8、B=0.2
    mv = optimize_portfolio(INDEP, "min_variance")
    assert _w(mv) == {"A": 0.8, "B": 0.2}
    assert mv["volatility"] == pytest.approx(math.sqrt((0.8**2 * cov[0][0] + 0.2**2 * cov[1][1]) * 252), rel=1e-4)
    assert mv["notes"] == []

    # 风险平价：w ∝ 1/σ → A=2/3、B=1/3，两资产风险贡献各 50%
    rp = optimize_portfolio(INDEP, "risk_parity")
    assert _w(rp)["A"] == pytest.approx(2 / 3, abs=1e-5)
    assert _w(rp)["B"] == pytest.approx(1 / 3, abs=1e-5)
    contrib = {x["symbol"]: x["contribution"] for x in rp["risk_contributions"]}
    assert contrib["A"] == pytest.approx(0.5, abs=1e-4) and contrib["B"] == pytest.approx(0.5, abs=1e-4)
    assert rp["notes"] == []
    raw_rp = risk_parity_weights(INDEP, budget=[0.25, 0.75])
    c2 = {s: c for s, c in zip(raw_rp["symbols"], raw_rp["risk_contributions"], strict=True)}
    assert c2["A"] == pytest.approx(0.25, abs=1e-4) and c2["B"] == pytest.approx(0.75, abs=1e-4)  # 风险预算即贡献占比
    assert sum(raw_rp["weights"]) == pytest.approx(1.0)

    # 等权
    eq = optimize_portfolio(INDEP, "equal")
    assert _w(eq) == {"A": 0.5, "B": 0.5}
    assert eq["symbols"] == ["A", "B"] and OPTIMIZER_METHODS == ("min_variance", "risk_parity", "max_sharpe", "equal")


def test_max_sharpe_and_fallback() -> None:
    # 两个均值都为 0：无正超额 → 回退最小方差
    fb = optimize_portfolio(INDEP, "max_sharpe")
    assert fb.get("fallback") == "min_variance" and _w(fb) == {"A": 0.8, "B": 0.2}
    assert any("回退最小方差" in n for n in fb["notes"])

    # 正超额：A 均值 0.016、B 均值 0.008（第 5 期抬高），用粗网格暴力搜索验证最优
    r = {
        "A": [0.01, -0.01, 0.01, -0.01, 0.04],
        "B": [0.02, 0.02, -0.02, -0.02, 0.02],
    }
    ms = optimize_portfolio(r, "max_sharpe")
    w = _w(ms)
    assert abs(sum(w.values()) - 1) < 1e-5 and all(v >= 0 for v in w.values())
    assert ms["sharpe"] == max(ms["sharpe"], 0.0) and ms["notes"] == []

    series = [r["A"], r["B"]]
    cov = cov_matrix(series)
    mu = mean_vector(series)
    rf = 0.02

    def sharpe(wa: float) -> float:
        wb = 1 - wa
        ret = (wa * mu[0] + wb * mu[1]) * 252 - rf
        var = (wa * wa * cov[0][0] + 2 * wa * wb * cov[0][1] + wb * wb * cov[1][1]) * 252
        return ret / math.sqrt(var)

    grid_best = max(sharpe(i / 1000) for i in range(1001))
    ms2 = optimize_portfolio(r, "max_sharpe", risk_free=rf)
    assert ms2["sharpe"] + 1e-4 >= grid_best
    # 全负超额（rf 极高）→ 回退
    fb2 = optimize_portfolio(r, "max_sharpe", risk_free=50.0)
    assert fb2.get("fallback") == "min_variance"
    # 允许做空时权重可出现负值；long_only=True 时全部非负
    long_short = optimize_portfolio(r, "max_sharpe", long_only=False)
    assert abs(sum(_w(long_short).values()) - 1) < 1e-5
    long_only = optimize_portfolio(r, "max_sharpe", long_only=True)
    assert min(_w(long_only).values()) >= 0


def test_efficient_frontier_and_validation() -> None:
    r = {"A": [0.01, -0.01, 0.01, -0.01, 0.04], "B": [0.02, 0.02, -0.02, -0.02, 0.02]}
    ef = efficient_frontier(r, points=5)
    assert ef["count"] == 5 and len(ef["points"]) == 5
    assert ef["min_return"] < ef["max_return"]
    # 每个点的组合期望收益等于目标收益、权重之和为 1
    for pt in ef["points"]:
        assert pt["expected_return"] == pytest.approx(pt["target_return"], abs=1e-4)
        assert sum(x["weight"] for x in pt["weights"]) == pytest.approx(1.0, abs=1e-5)
        assert pt["volatility"] > 0
    # 前沿上的最大夏普不低于最小方差组合的夏普
    mv_sharpe = optimize_portfolio(r, "min_variance")["sharpe"]
    assert max(p["sharpe"] for p in ef["points"]) >= mv_sharpe - 1e-6
    # 两资产情形：前沿就是两资产权重从 0→1 的连线，波动最低点唯一且 ≤ 任一点
    vols = [p["volatility"] for p in ef["points"]]
    assert min(vols) <= vols[0] + 1e-9 and min(vols) <= vols[-1] + 1e-9
    # 同均值 → 无法构造前沿
    with pytest.raises(ValueError, match="期望收益相同"):
        efficient_frontier(INDEP)
    with pytest.raises(ValueError, match="points"):
        efficient_frontier(r, points=1)
    with pytest.raises(ValueError, match="points"):
        efficient_frontier(r, points=101)

    # 非法输入
    with pytest.raises(ValueError, match="至少含 2 个标的"):
        optimize_portfolio({"A": A}, "min_variance")
    with pytest.raises(ValueError, match="至少含 2 个标的"):
        optimize_portfolio([1, 2], "min_variance")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="长度必须一致"):
        optimize_portfolio({"A": A, "B": [0.1, 0.2]}, "min_variance")
    with pytest.raises(ValueError, match="至少需要 2 期"):
        optimize_portfolio({"A": [0.1], "B": [0.1]}, "min_variance")
    with pytest.raises(ValueError, match="必须是数字"):
        optimize_portfolio({"A": ["x", 1], "B": [0.1, 0.2]}, "min_variance")
    with pytest.raises(ValueError, match="有限数字"):
        optimize_portfolio({"A": [float("nan"), 1], "B": [0.1, 0.2]}, "min_variance")
    with pytest.raises(ValueError, match="必须是数组"):
        optimize_portfolio({"A": "bad", "B": [0.1, 0.2]}, "min_variance")
    with pytest.raises(ValueError, match="method 只能是"):
        optimize_portfolio(INDEP, "magic")
    with pytest.raises(ValueError, match="periods_per_year"):
        optimize_portfolio(INDEP, "min_variance", periods_per_year=0)
    with pytest.raises(ValueError, match="risk_free"):
        optimize_portfolio(INDEP, "min_variance", risk_free="abc")
    # 零方差标的退化：等权 + 说明
    zero = {"A": [0.01, 0.01, 0.01], "B": [0.02, -0.02, 0.02]}
    z = min_variance_weights(zero)
    assert z["weights"] == [0.5, 0.5] and any("零方差" in n for n in z["notes"])
    z2 = risk_parity_weights(zero)
    assert z2["weights"] == [0.5, 0.5] and any("零方差" in n for n in z2["notes"])
    with pytest.raises(ValueError, match="budget"):
        risk_parity_weights(INDEP, budget=[1.0])


async def test_optimizer_endpoints(client) -> None:
    uid = await db.user_create("opt-user", "pw-123456", "opt", "user")
    user = await db.user_get(uid)
    assert user is not None
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}
    assert (await client.post("/api/calculations/optimize", json={"returns": INDEP})).status_code == 401

    r = await client.post("/api/calculations/optimize", json={"returns": INDEP, "method": "risk_parity"}, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["method"] == "risk_parity"
    assert {x["symbol"]: x["weight"] for x in d["weights"]}["A"] == pytest.approx(2 / 3, abs=1e-5)
    r = await client.post("/api/calculations/optimize", json={"returns": INDEP, "method": "bad"}, headers=h)
    assert r.status_code == 400 and "method 只能是" in r.json()["error"]
    r = await client.post("/api/calculations/optimize", json={"returns": {"A": A}}, headers=h)
    assert r.status_code == 400

    rr = {"A": [0.01, -0.01, 0.01, -0.01, 0.04], "B": [0.02, 0.02, -0.02, -0.02, 0.02]}
    r = await client.post("/api/calculations/efficient-frontier", json={"returns": rr, "points": 4}, headers=h)
    assert r.status_code == 200, r.text
    f = r.json()
    assert f["ok"] is True and f["count"] == 4 and len(f["points"]) == 4
    r = await client.post("/api/calculations/efficient-frontier", json={"returns": rr, "points": 1}, headers=h)
    assert r.status_code == 400 and "points" in r.json()["error"]
    r = await client.post("/api/calculations/efficient-frontier", json={"returns": {"A": A}}, headers=h)
    assert r.status_code == 400
