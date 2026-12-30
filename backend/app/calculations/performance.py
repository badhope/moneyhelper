"""组合/净资产绩效（C3-02，对标 Ghostfolio 的 TWR / MWR(XIRR) 与净资产时间线）。

纯函数：输入估值快照序列 + 外部现金流，输出逐日时间线与指标。
- snapshots: [{date: "YYYY-MM-DD", value: float}]（组合/净资产总值；重复日期取最后一条；按日期升序）
- flows: [{date, amount}]（外部现金流：存入为正、取出为负；落在 (前一个估值日, 当前估值日] 的计入当前区间末）
口径：
- 子区间收益 r_t = (V_t − F_t) / V_{t−1} − 1（现金流按区间末发生，与 Ghostfolio TWR 一致）
- 累计 TWR = ∏(1 + r_t) − 1（时间加权，剔除现金流时机影响）
- MWR = XIRR（首日 −V0，各笔外部现金流 −amount，末日 +V_end；资金加权，衡量投资者实际体验）
- 最大回撤：基于以 1.0 起步的 TWR 指数曲线的峰谷最大跌幅（≤0）
- 年化收益：使用 TWR 指数按自然日折算 (index)^(365/days) − 1（不足 1 天或指数≤0 时为 None）
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

from .returns import calculate_xirr


def _parse_day(value: Any, label: str = "日期") -> date:
    try:
        return date.fromisoformat(str(value or "").strip())
    except ValueError:
        raise ValueError(f"{label}需为 YYYY-MM-DD：{value!r}") from None


def _num(value: Any, label: str) -> float:
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label}不是数字") from None
    if not math.isfinite(x):
        raise ValueError(f"{label}不能是 NaN 或无穷")
    return x


def daily_performance(
    snapshots: Any, flows: Any = None
) -> dict[str, Any]:
    """估值快照 + 外部现金流 → 时间线 + TWR / MWR / 最大回撤 / 年化。"""
    if not isinstance(snapshots, list) or len(snapshots) < 2:
        raise ValueError("至少需要 2 个估值快照点")
    by_day: dict[str, tuple[date, float]] = {}
    for i, s in enumerate(snapshots, 1):
        if not isinstance(s, dict):
            raise ValueError(f"第 {i} 个快照不是对象")
        d = _parse_day(s.get("date"), f"第 {i} 个快照日期")
        v = _num(s.get("value"), f"第 {i} 个快照估值")
        if v <= 0:
            raise ValueError("估值金额必须为正数")
        by_day[d.isoformat()] = (d, v)
    pts = [by_day[k] for k in sorted(by_day)]
    if len(pts) < 2:
        raise ValueError("去重后至少需要 2 个不同日期的估值快照")

    flow_list: list[tuple[date, float]] = []
    if flows not in (None, ""):
        if not isinstance(flows, list):
            raise ValueError("flows 必须是数组")
        for i, f in enumerate(flows, 1):
            if not isinstance(f, dict):
                raise ValueError(f"第 {i} 笔现金流不是对象")
            d = _parse_day(f.get("date"), f"第 {i} 笔现金流日期")
            amt = _num(f.get("amount"), f"第 {i} 笔现金流金额")
            if amt != 0:
                flow_list.append((d, amt))

    first_d, first_v = pts[0]
    last_d, last_v = pts[-1]
    index = 1.0
    peak = 1.0
    max_dd = 0.0
    timeline: list[dict[str, Any]] = [
        {
            "date": first_d.isoformat(),
            "value": round(first_v, 2),
            "flow": 0.0,
            "period_return": 0.0,
            "twr": 0.0,
            "index": 1.0,
        }
    ]
    flow_total = 0.0
    xirr_flows: list[tuple[date, float]] = [(first_d, -first_v)]
    prev_d, prev_v = first_d, first_v
    for d, v in pts[1:]:
        f_t = sum(a for fd, a in flow_list if prev_d < fd <= d)
        flow_total += f_t
        for fd, a in flow_list:
            if prev_d < fd <= d:
                xirr_flows.append((fd, -a))
        denom = prev_v
        if denom <= 0:
            raise ValueError(f"期初估值必须为正（{prev_d.isoformat()}）")
        r = (v - f_t) / denom - 1.0
        index *= 1.0 + r
        if index > peak:
            peak = index
        dd = index / peak - 1.0 if peak > 0 else 0.0
        if dd < max_dd:
            max_dd = dd
        timeline.append(
            {
                "date": d.isoformat(),
                "value": round(v, 2),
                "flow": round(f_t, 2),
                "period_return": round(r, 6),
                "twr": round(index - 1.0, 6),
                "index": round(index, 6),
            }
        )
        prev_d, prev_v = d, v
    xirr_flows.append((last_d, last_v))

    mwr: float | None
    try:
        mwr = calculate_xirr(xirr_flows)
    except ValueError:
        mwr = None

    days = (last_d - first_d).days
    twr = index - 1.0
    annualized: float | None = None
    if days > 0 and index > 0:
        annualized = index ** (365.0 / days) - 1.0
    return {
        "start": first_d.isoformat(),
        "end": last_d.isoformat(),
        "days": days,
        "count": len(timeline),
        "start_value": round(first_v, 2),
        "end_value": round(last_v, 2),
        "flow_total": round(flow_total, 2),
        "twr": round(twr, 6),
        "twr_pct": round(twr * 100, 2),
        "mwr": mwr,
        "mwr_pct": round(mwr * 100, 2) if mwr is not None else None,
        "max_drawdown": round(max_dd, 6),
        "max_drawdown_pct": round(max_dd * 100, 2),
        "annualized_return": round(annualized, 6) if annualized is not None else None,
        "annualized_pct": round(annualized * 100, 2) if annualized is not None else None,
        "points": timeline,
    }
