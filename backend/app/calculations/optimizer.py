"""组合优化（D-03，对标 PyPortfolioOpt / skfolio）：最小方差、风险平价、最大夏普、有效前沿。

纯标准库实现（不依赖 numpy/scipy），输入为各标的**同长度的期收益率序列**（如日收益），
年化按 `periods_per_year`（默认 252）。样本协方差用 ddof=1；奇异矩阵/退化输入给出明确
notes 或回退，不伪造结果。
"""

from __future__ import annotations

import math
from typing import Any

OPTIMIZER_METHODS = ("min_variance", "risk_parity", "max_sharpe", "equal")
_EPS = 1e-12


def _clean_returns(returns: Any) -> tuple[list[str], list[list[float]], int]:
    if not isinstance(returns, dict) or len(returns) < 2:
        raise ValueError("returns 必须是至少含 2 个标的的对象 {symbol: [期收益...]}")
    symbols: list[str] = []
    series: list[list[float]] = []
    n: int | None = None
    for k, arr in returns.items():
        sym = str(k).strip()
        if not sym:
            raise ValueError("标的代码不能为空")
        if not isinstance(arr, list):
            raise ValueError(f"{sym} 的收益率必须是数组")
        vals: list[float] = []
        for v in arr:
            try:
                x = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{sym} 的收益率必须是数字") from None
            if not math.isfinite(x):
                raise ValueError(f"{sym} 的收益率必须是有限数字")
            vals.append(x)
        if n is None:
            n = len(vals)
        elif len(vals) != n:
            raise ValueError("各标的收益率序列长度必须一致")
        symbols.append(sym)
        series.append(vals)
    if not n or n < 2:
        raise ValueError("每个标的至少需要 2 期收益率")
    return symbols, series, n


def mean_vector(series: list[list[float]]) -> list[float]:
    n = len(series[0])
    return [sum(s) / n for s in series]


def cov_matrix(series: list[list[float]]) -> list[list[float]]:
    """样本协方差矩阵（ddof=1）。"""
    k = len(series)
    n = len(series[0])
    means = mean_vector(series)
    cov = [[0.0] * k for _ in range(k)]
    for i in range(k):
        for j in range(i, k):
            acc = sum((series[i][t] - means[i]) * (series[j][t] - means[j]) for t in range(n))
            c = acc / (n - 1)
            cov[i][j] = c
            cov[j][i] = c
    return cov


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _mv(m: list[list[float]], v: list[float]) -> list[float]:
    return [_dot(row, v) for row in m]


def _solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """高斯消元（列主元）解 Ax=b；奇异返回 None。"""
    n = len(a)
    m = [[*list(row), b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-15:
            return None
        if piv != col:
            m[col], m[piv] = m[piv], m[col]
        pv = m[col][col]
        for r in range(col + 1, n):
            f = m[r][col] / pv
            if f == 0:
                continue
            for c in range(col, n + 1):
                m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))
        x[r] = s / m[r][r]
    return x


def _invert(mat: list[list[float]]) -> list[list[float]] | None:
    n = len(mat)
    cols: list[list[float]] = []
    for j in range(n):
        e = [1.0 if i == j else 0.0 for i in range(n)]
        col = _solve(mat, e)
        if col is None:
            return None
        cols.append(col)
    return [[cols[j][i] for j in range(n)] for i in range(n)]


def _normalize(w: list[float]) -> list[float]:
    s = sum(w)
    if s <= _EPS:
        n = len(w)
        return [1.0 / n] * n
    return [x / s for x in w]


def _weights_dict(symbols: list[str], w: list[float]) -> list[dict[str, Any]]:
    return [{"symbol": s, "weight": round(x, 6)} for s, x in zip(symbols, w, strict=True)]


def _risk_contributions(w: list[float], cov: list[list[float]]) -> list[float]:
    sw = _mv(cov, w)
    port_var = _dot(w, sw)
    if port_var <= _EPS:
        return [0.0] * len(w)
    return [w[i] * sw[i] / port_var for i in range(len(w))]


def _degenerate_cov(cov: list[list[float]]) -> bool:
    return any(cov[i][i] <= _EPS for i in range(len(cov)))


def min_variance_weights(returns: dict[str, Any]) -> dict[str, Any]:
    symbols, series, _ = _clean_returns(returns)
    cov = cov_matrix(series)
    notes: list[str] = []
    if _degenerate_cov(cov):
        w = [1.0 / len(symbols)] * len(symbols)
        notes.append("存在零方差标的，回退等权")
    else:
        ones = [1.0] * len(symbols)
        inv = _invert(cov)
        raw = _mv(inv, ones) if inv is not None else None
        if raw is None:
            w = [1.0 / len(symbols)] * len(symbols)
            notes.append("协方差矩阵奇异，回退等权")
        else:
            w = _normalize(raw)
    return {"symbols": symbols, "weights": w, "cov": cov, "notes": notes}


def risk_parity_weights(
    returns: dict[str, Any], budget: list[float] | None = None, max_iter: int = 2000, tol: float = 1e-12
) -> dict[str, Any]:
    """等风险贡献（ERC）：求 w_i·(Σw)_i = b_i（b 默认等预算 1/k）。

    用乘法不动点迭代 w_i ← sqrt(w_i · b_i / (Σw)_i)（Spinu 2013），归一化后比较每步变化；
    不收敛时在 notes 里说明，不伪造结果。
    """
    symbols, series, _ = _clean_returns(returns)
    cov = cov_matrix(series)
    k = len(symbols)
    notes: list[str] = []
    if budget is not None:
        if len(budget) != k or any(b <= 0 for b in budget):
            raise ValueError("budget 必须是长度为标的数的正数数组")
        bvec = _normalize([float(b) for b in budget])
    else:
        bvec = [1.0 / k] * k
    if _degenerate_cov(cov):
        w = [1.0 / k] * k
        notes.append("存在零方差标的，回退等权")
    else:
        w = [1.0 / k] * k
        converged = False
        for _ in range(max_iter):
            sw = _mv(cov, w)
            new = [math.sqrt(max(w[i] * bvec[i] / max(sw[i], _EPS), 0.0)) for i in range(k)]
            new = _normalize(new)
            if max(abs(new[i] - w[i]) for i in range(k)) < tol:
                w = new
                converged = True
                break
            w = new
        if not converged:
            notes.append(f"风险平价迭代 {max_iter} 次未完全收敛")
    rc = _risk_contributions(w, cov)
    return {"symbols": symbols, "weights": w, "cov": cov, "risk_contributions": rc, "notes": notes}


def max_sharpe_weights(
    returns: dict[str, Any], risk_free: float = 0.0, periods_per_year: int = 252, long_only: bool = True
) -> dict[str, Any]:
    """最大夏普（切点组合）：w ∝ Σ⁻¹(μ − rf_p)；全负超额或奇异时回退最小方差。"""
    if periods_per_year <= 0:
        raise ValueError("periods_per_year 必须为正数")
    symbols, series, _ = _clean_returns(returns)
    cov = cov_matrix(series)
    mu = mean_vector(series)
    rf_p = risk_free / periods_per_year
    notes: list[str] = []
    excess = [m - rf_p for m in mu]
    if _degenerate_cov(cov) or max(excess) <= 0:
        mv = min_variance_weights(returns)
        notes = list(mv["notes"]) + (["无正超额收益，回退最小方差"] if max(excess) <= 0 and not _degenerate_cov(cov) else [])
        return {"symbols": symbols, "weights": mv["weights"], "cov": cov, "notes": notes, "fallback": "min_variance"}
    inv = _invert(cov)
    raw = _mv(inv, excess) if inv is not None else None
    if raw is None or sum(raw) <= _EPS:
        mv = min_variance_weights(returns)
        return {
            "symbols": symbols, "weights": mv["weights"], "cov": cov,
            "notes": ["协方差矩阵奇异或无可行切点组合，回退最小方差"], "fallback": "min_variance",
        }
    w = _normalize(raw)
    if long_only and min(w) < -1e-9:
        w = _normalize([max(0.0, x) for x in w])
        notes.append("空头权重已截断为非负并重新归一（long_only）")
    return {"symbols": symbols, "weights": w, "cov": cov, "notes": notes, "fallback": None}


def equal_weights(returns: dict[str, Any]) -> dict[str, Any]:
    symbols, series, _ = _clean_returns(returns)
    cov = cov_matrix(series)
    return {"symbols": symbols, "weights": [1.0 / len(symbols)] * len(symbols), "cov": cov, "notes": []}


def _metrics(w: list[float], mu: list[float], cov: list[list[float]], rf: float, ppy: int) -> dict[str, Any]:
    ret = _dot(w, mu) * ppy
    var = max(0.0, _dot(w, _mv(cov, w))) * ppy
    vol = math.sqrt(var)
    sharpe = (ret - rf) / vol if vol > _EPS else None
    return {
        "expected_return": round(ret, 6),
        "volatility": round(vol, 6),
        "sharpe": round(sharpe, 6) if sharpe is not None else None,
    }


def optimize_portfolio(
    returns: dict[str, Any],
    method: str = "max_sharpe",
    risk_free: float = 0.0,
    periods_per_year: int = 252,
    long_only: bool = True,
) -> dict[str, Any]:
    """组合优化入口：method ∈ min_variance / risk_parity / max_sharpe / equal。"""
    if method not in OPTIMIZER_METHODS:
        raise ValueError(f"method 只能是 {'/'.join(OPTIMIZER_METHODS)}")
    if periods_per_year <= 0:
        raise ValueError("periods_per_year 必须为正数")
    try:
        rf = float(risk_free)
    except (TypeError, ValueError):
        raise ValueError("risk_free 必须是数字") from None
    if not math.isfinite(rf):
        raise ValueError("risk_free 必须是有限数字")

    symbols, series, _ = _clean_returns(returns)
    if method == "min_variance":
        res = min_variance_weights(returns)
    elif method == "risk_parity":
        res = risk_parity_weights(returns)
    elif method == "max_sharpe":
        res = max_sharpe_weights(returns, rf, periods_per_year, long_only)
    else:
        res = equal_weights(returns)

    w = res["weights"]
    mu = mean_vector(series)
    cov = res["cov"]
    rc = _risk_contributions(w, cov)
    met = _metrics(w, mu, cov, rf, periods_per_year)
    return {
        "method": method,
        "symbols": symbols,
        "weights": _weights_dict(symbols, w),
        "risk_contributions": [{"symbol": s, "contribution": round(c, 6)} for s, c in zip(symbols, rc, strict=True)],
        **met,
        "notes": res["notes"],
        **({"fallback": res["fallback"]} if res.get("fallback") else {}),
    }


def efficient_frontier(
    returns: dict[str, Any],
    points: int = 10,
    risk_free: float = 0.0,
    periods_per_year: int = 252,
    long_only: bool = False,
) -> dict[str, Any]:
    """有效前沿：对目标年化收益等距取点，解 KKT 二次规划 minimize ½wᵀΣw s.t. Σw=1, μᵀw=target。

    返回每个点的目标收益/组合收益/年化波动/夏普/权重；不可行的点跳过并记 skipped。
    """
    symbols, series, _ = _clean_returns(returns)
    if not isinstance(points, int) or points < 2 or points > 100:
        raise ValueError("points 必须是 2~100 的整数")
    k = len(symbols)
    mu = mean_vector(series)
    cov = cov_matrix(series)
    all_mu = {m * periods_per_year for m in mu}
    lo, hi = min(all_mu), max(all_mu)
    if hi - lo < 1e-12:
        raise ValueError("各标的期望收益相同，无法构造有效前沿")
    grid = [lo + (hi - lo) * i / (points - 1) for i in range(points)]
    out: list[dict[str, Any]] = []
    skipped: list[float] = []
    for target in grid:
        # KKT：[Σ 1 μ; 1ᵀ 0 0; μᵀ 0 0] [w; λ; γ] = [0; 1; target/ppy]
        n = k + 2
        a = [[0.0] * n for _ in range(n)]
        for i in range(k):
            for j in range(k):
                a[i][j] = cov[i][j]
            a[i][k] = 1.0
            a[i][k + 1] = mu[i]
            a[k][i] = 1.0
            a[k + 1][i] = mu[i]
        b = [0.0] * n
        b[k] = 1.0
        b[k + 1] = target / periods_per_year
        sol = _solve(a, b)
        if sol is None:
            skipped.append(round(target, 6))
            continue
        w = sol[:k]
        if long_only and min(w) < -1e-9:
            skipped.append(round(target, 6))
            continue
        met = _metrics(w, mu, cov, risk_free, periods_per_year)
        out.append(
            {
                "target_return": round(target, 6),
                "expected_return": met["expected_return"],
                "volatility": met["volatility"],
                "sharpe": met["sharpe"],
                "weights": _weights_dict(symbols, w),
            }
        )
    return {
        "symbols": symbols,
        "points": out,
        "count": len(out),
        "skipped": skipped,
        "min_return": round(lo, 6),
        "max_return": round(hi, 6),
    }
