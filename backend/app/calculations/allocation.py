"""配置构成与基准对照（C3-03，对标 Ghostfolio 的 allocation 视图 / benchmark 对比）。

- `allocation_breakdown(positions, cash=0)`：按资产类别（kind）/ 行业（industry）/ 单标的（symbol）
  汇总市值与权重，并给出集中度（top1 / top3 / HHI）。
- `benchmark_compare(portfolio_values, benchmark_values)`：同区间组合 vs 基准，输出
  区间收益、超额、跟踪误差（日超额收益年化）、信息比率、相关系数、双方最大回撤。
"""

from __future__ import annotations

import math
import statistics
from typing import Any

_BAND_LOW = 0.15
_BAND_MID = 0.25


def _group(weights: dict[str, float], total: float) -> list[dict[str, Any]]:
    rows = [
        {"key": k, "value": round(v, 2), "pct": round(v / total * 100, 2) if total else 0.0}
        for k, v in weights.items()
        if v > 0
    ]
    rows.sort(key=lambda x: (-x["value"], x["key"]))
    return rows


def allocation_breakdown(
    positions: list[dict[str, Any]] | None, cash: float = 0.0
) -> dict[str, Any]:
    """持仓 → 按类别 / 行业 / 单标的的配置构成 + 集中度。"""
    by_kind: dict[str, float] = {}
    by_industry: dict[str, float] = {}
    by_symbol: dict[str, float] = {}
    total = 0.0
    for p in positions or []:
        if not isinstance(p, dict):
            continue
        try:
            value = float(p.get("shares") or 0) * float(p.get("last") or 0)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value) or value <= 0:
            continue
        kind = str(p.get("kind") or "其他").strip() or "其他"
        industry = str(p.get("industry") or "其他").strip() or "其他"
        symbol = str(p.get("symbol") or p.get("name") or "?").strip() or "?"
        by_kind[kind] = by_kind.get(kind, 0.0) + value
        by_industry[industry] = by_industry.get(industry, 0.0) + value
        by_symbol[symbol] = by_symbol.get(symbol, 0.0) + value
        total += value
    cash_v = float(cash or 0)
    if math.isfinite(cash_v) and cash_v > 0:
        by_kind["现金"] = by_kind.get("现金", 0.0) + cash_v
        by_symbol["现金"] = by_symbol.get("现金", 0.0) + cash_v
        total += cash_v
    if total <= 0:
        return {
            "total": 0.0,
            "by_kind": [],
            "by_industry": [],
            "by_symbol": [],
            "concentration": None,
        }
    symbol_rows = _group(by_symbol, total)
    w = [r["value"] / total for r in symbol_rows]
    hhi = round(sum(x * x for x in w), 4)
    if hhi <= _BAND_LOW:
        level = "低"
    elif hhi <= _BAND_MID:
        level = "中"
    else:
        level = "高"
    return {
        "total": round(total, 2),
        "by_kind": _group(by_kind, total),
        "by_industry": _group(by_industry, total),
        "by_symbol": symbol_rows,
        "concentration": {
            "top1_pct": symbol_rows[0]["pct"] if symbol_rows else 0.0,
            "top3_pct": round(sum(r["pct"] for r in symbol_rows[:3]), 2),
            "hhi": hhi,
            "level": level,
            "count": len(symbol_rows),
        },
    }


def _max_drawdown(values: list[float]) -> float:
    peak = values[0]
    mdd = 0.0
    for v in values:
        if v > peak:
            peak = v
        dd = v / peak - 1.0
        if dd < mdd:
            mdd = dd
    return mdd


def _daily_returns(values: list[float]) -> list[float]:
    return [values[i] / values[i - 1] - 1.0 for i in range(1, len(values))]


def benchmark_compare(
    portfolio_values: list[Any], benchmark_values: list[Any]
) -> dict[str, Any]:
    """同区间组合净值 vs 基准点位序列 → 收益、超额、跟踪误差、信息比率、相关性、回撤。"""
    if not isinstance(portfolio_values, list) or not isinstance(benchmark_values, list):
        raise ValueError("组合与基准序列都必须是数组")
    p = [float(x) for x in portfolio_values]
    b = [float(x) for x in benchmark_values]
    n = min(len(p), len(b))
    if n < 2:
        raise ValueError("基准对照至少需要 2 个对齐的净值点")
    p = p[-n:]
    b = b[-n:]
    for seq, label in ((p, "组合"), (b, "基准")):
        for x in seq:
            if not math.isfinite(x) or x <= 0:
                raise ValueError(f"{label}净值必须为正数")
    pr = _daily_returns(p)
    br = _daily_returns(b)
    port_ret = p[-1] / p[0] - 1.0
    bench_ret = b[-1] / b[0] - 1.0
    excess = [a - c for a, c in zip(pr, br, strict=True)]
    n_days = len(excess)
    mean_ex = sum(excess) / n_days
    te = statistics.pstdev(excess) * math.sqrt(252) if n_days > 0 else 0.0
    ir = (mean_ex * 252 / te) if te > 1e-12 else None
    corr: float | None = None
    if n_days >= 2:
        sp = statistics.pstdev(pr)
        sb = statistics.pstdev(br)
        if sp > 1e-12 and sb > 1e-12:
            mp = sum(pr) / n_days
            mb = sum(br) / n_days
            cov = sum((a - mp) * (c - mb) for a, c in zip(pr, br, strict=True)) / n_days
            corr = round(cov / (sp * sb), 4)
    return {
        "points": n,
        "portfolio_return_pct": round(port_ret * 100, 2),
        "benchmark_return_pct": round(bench_ret * 100, 2),
        "excess_pct": round((port_ret - bench_ret) * 100, 2),
        "tracking_error_pct": round(te * 100, 2),
        "information_ratio": round(ir, 4) if ir is not None else None,
        "correlation": corr,
        "max_drawdown_portfolio_pct": round(_max_drawdown(p) * 100, 2),
        "max_drawdown_benchmark_pct": round(_max_drawdown(b) * 100, 2),
    }
