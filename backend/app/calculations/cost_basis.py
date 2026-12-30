"""持仓成本核算（C1-04，对标 Beancount cost / booking 的 FIFO / LIFO / HIFO / AVERAGE）。

纯函数，不碰数据库：给一串买卖流水，按成本法算 剩余持仓 / 剩余成本 / 平均成本 / 已实现盈亏。
- 买入：单位成本 = (股数 × 价格 + 手续费) / 股数（买入费用计入成本）
- 卖出：卖出所得 = 股数 × 价格 − 手续费；已实现盈亏 = 卖出所得 − 本次结转成本
- 成本法：fifo（先进先出）| lifo（后进先出）| hifo（高成本先出）| avg（移动加权平均）
- 不允许卖空：卖出超过当前持仓直接报错（写明第几笔）
- `price` 价格换算：币种价格走 B-01 的 exchange_rates（等价 Beancount price 指令）；证券价格换算用现有行情
"""

from __future__ import annotations

import math
from typing import Any

COST_METHODS = ("fifo", "lifo", "hifo", "avg")


def _num(v: Any, field: str, idx: int, allow_zero: bool = False) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"第 {idx} 笔 {field} 不是数字") from None
    if not math.isfinite(x):
        raise ValueError(f"第 {idx} 笔 {field} 不能是 NaN 或无穷")
    if x < 0 or (x == 0 and not allow_zero):
        raise ValueError(f"第 {idx} 笔 {field} 必须{'≥' if allow_zero else '>'} 0")
    return x


def _normalize_trades(trades: Any) -> list[dict[str, Any]]:
    if not isinstance(trades, list) or not trades:
        raise ValueError("trades 不能为空（至少 1 笔买卖）")
    out: list[dict[str, Any]] = []
    for i, t in enumerate(trades, 1):
        if not isinstance(t, dict):
            raise ValueError(f"第 {i} 笔不是对象")
        side = str(t.get("side") or "").strip().lower()
        if side not in ("buy", "sell"):
            raise ValueError(f"第 {i} 笔 side 只能是 buy 或 sell")
        shares = _num(t.get("shares"), "shares", i)
        price = _num(t.get("price"), "price", i, allow_zero=True)
        fee_raw = t.get("fee")
        fee = 0.0 if fee_raw in (None, "") else _num(fee_raw, "fee", i, allow_zero=True)
        out.append(
            {
                "index": i,
                "date": str(t.get("date") or ""),
                "side": side,
                "shares": shares,
                "price": price,
                "fee": fee,
            }
        )
    return out


def cost_basis(trades: Any, method: str = "fifo") -> dict[str, Any]:
    """按指定成本法核算：返回剩余股数/剩余成本/平均成本/已实现盈亏/剩余批次。"""
    m = str(method or "fifo").strip().lower()
    if m not in COST_METHODS:
        raise ValueError(f"method 只能是 {' / '.join(COST_METHODS)}")
    rows = _normalize_trades(trades)

    lots: list[dict[str, Any]] = []  # fifo / lifo / hifo 的剩余批次
    avg_shares = 0.0
    avg_cost = 0.0
    realized = 0.0
    sold_cost = 0.0
    proceeds = 0.0
    buy_fees = 0.0
    sell_fees = 0.0

    for r in rows:
        if r["side"] == "buy":
            buy_fees += r["fee"]
            unit_cost = (r["shares"] * r["price"] + r["fee"]) / r["shares"]
            if m == "avg":
                avg_cost += r["shares"] * unit_cost
                avg_shares += r["shares"]
            else:
                lots.append({"date": r["date"], "shares": r["shares"], "unit_cost": unit_cost})
            continue

        # ---- 卖出 ----
        sell_fees += r["fee"]
        held = avg_shares if m == "avg" else sum(x["shares"] for x in lots)
        if r["shares"] > held + 1e-9:
            raise ValueError(f"第 {r['index']} 笔卖出 {r['shares']:g} 股超过当前持仓 {held:g} 股（不支持卖空）")
        proceeds_i = r["shares"] * r["price"] - r["fee"]
        proceeds += proceeds_i
        if m == "avg":
            unit = (avg_cost / avg_shares) if avg_shares > 0 else 0.0
            cost_sold = unit * r["shares"]
            avg_cost -= cost_sold
            avg_shares -= r["shares"]
            if avg_shares <= 1e-9:
                avg_shares = 0.0
                avg_cost = 0.0
        else:
            need = r["shares"]
            cost_sold = 0.0
            while need > 1e-9 and lots:
                if m == "fifo":
                    j = 0
                elif m == "lifo":
                    j = len(lots) - 1
                else:  # hifo：单位成本最高的批次先出（同价先出早的）
                    j = max(range(len(lots)), key=lambda k: (lots[k]["unit_cost"], -k))
                lot = lots[j]
                take = min(need, lot["shares"])
                cost_sold += take * lot["unit_cost"]
                lot["shares"] -= take
                need -= take
                if lot["shares"] <= 1e-9:
                    lots.pop(j)
        sold_cost += cost_sold
        realized += proceeds_i - cost_sold

    if m == "avg":
        rem_shares, rem_cost = avg_shares, avg_cost
        rem_lots = (
            [
                {
                    "date": "",
                    "shares": round(rem_shares, 6),
                    "unit_cost": round(rem_cost / rem_shares, 4),
                }
            ]
            if rem_shares > 1e-9
            else []
        )
    else:
        rem_shares = sum(x["shares"] for x in lots)
        rem_cost = sum(x["shares"] * x["unit_cost"] for x in lots)
        rem_lots = [
            {
                "date": x["date"],
                "shares": round(x["shares"], 6),
                "unit_cost": round(x["unit_cost"], 4),
            }
            for x in lots
        ]
    return {
        "method": m,
        "remaining_shares": round(rem_shares, 6),
        "remaining_cost": round(rem_cost, 2),
        "avg_cost": round(rem_cost / rem_shares, 4) if rem_shares > 1e-9 else 0.0,
        "realized_pnl": round(realized, 2),
        "proceeds": round(proceeds, 2),
        "sold_cost": round(sold_cost, 2),
        "buy_fees": round(buy_fees, 2),
        "sell_fees": round(sell_fees, 2),
        "lots": rem_lots,
    }


def compare_methods(trades: Any) -> dict[str, dict[str, Any]]:
    """同一串流水在四种成本法下的对照结果。"""
    return {m: cost_basis(trades, m) for m in COST_METHODS}
