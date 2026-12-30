"""投资组合交易事件重放（C3-04，对标 Ghostfolio 活动模型：BUY / SELL / DIVIDEND / INTEREST / FEE）。

说明：本应用 `transactions` 表是个人收支流水（date/item/category/amount），没有证券活动表；
这里不新建持久表，接受事件列表做**确定性重放**：按日期排序，逐笔更新持仓数量、摊薄平均成本、
已实现盈亏、分红 / 利息 / 费用收入与投资者视角的现金流序列（可直接喂给 calculate_xirr）。
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

_EVENT_TYPES = ("BUY", "SELL", "DIVIDEND", "INTEREST", "FEE")


def _num(v: Any, name: str, *, allow_zero: bool = False) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} 必须是数字") from None
    if not math.isfinite(x):
        raise ValueError(f"{name} 必须是有限数字")
    if x < 0 or (x == 0 and not allow_zero):
        raise ValueError(f"{name} 必须为{'非负' if allow_zero else '正'}数")
    return x


def _date(val: Any, idx: int) -> str:
    s = str(val or "").strip()
    try:
        d = date.fromisoformat(s)
    except ValueError:
        raise ValueError(f"第 {idx + 1} 条事件日期必须是 YYYY-MM-DD") from None
    return d.isoformat()


def _symbol(e: dict[str, Any], idx: int, typ: str) -> str:
    sym = str(e.get("symbol") or "").strip()
    if not sym:
        raise ValueError(f"第 {idx + 1} 条 {typ} 事件缺少 symbol")
    return sym


def replay_events(events: Any, market_prices: dict[str, Any] | None = None) -> dict[str, Any]:
    """按时间顺序重放交易事件。

    事件字段：{date, type, symbol?, quantity?, price?, amount?, fee?}
    - BUY：quantity>0、price>=0；成本 = 数量×价格 + fee（费用计入摊薄成本）。
    - SELL：数量不能超过当前持仓；净收入 = 数量×价格 − fee；已实现盈亏 = 净收入 − 平均成本×数量。
    - DIVIDEND / INTEREST：amount>0，可选 fee（预扣税/手续费）→ 净收入 = amount − fee。
    - FEE：amount>0 的独立费用支出。
    返回：holdings 明细、realized_pnl、dividends、interest、fees、total_return、income_by_year、
    investor_cashflows（投资者视角：买入/费用为负，卖出/分红/利息为正；给了 market_prices 时末尾追加期末市值）。
    """
    if not isinstance(events, list):
        raise ValueError("events 必须是数组")
    if market_prices is not None and not isinstance(market_prices, dict):
        raise ValueError("market_prices 必须是对象（symbol → 价格）")

    rows: list[tuple[str, int, dict[str, Any]]] = []
    for i, raw in enumerate(events):
        if not isinstance(raw, dict):
            raise ValueError(f"第 {i + 1} 条事件必须是对象")
        typ = str(raw.get("type") or "").strip().upper()
        if typ not in _EVENT_TYPES:
            raise ValueError(f"第 {i + 1} 条事件类型必须是 {'/'.join(_EVENT_TYPES)} 之一")
        rows.append((_date(raw.get("date"), i), i, {**raw, "type": typ}))
    rows.sort(key=lambda r: (r[0], r[1]))

    shares: dict[str, float] = {}
    basis: dict[str, float] = {}
    realized = 0.0
    dividends = 0.0
    interest = 0.0
    fees_total = 0.0
    realized_by_symbol: dict[str, float] = {}
    dividends_by_symbol: dict[str, float] = {}
    income_by_year: dict[str, dict[str, float]] = {}
    cashflows: list[dict[str, Any]] = []
    processed: list[dict[str, Any]] = []

    def _year(d: str) -> dict[str, float]:
        return income_by_year.setdefault(d[:4], {"dividends": 0.0, "interest": 0.0, "fees": 0.0})

    for d, _, e in rows:
        typ = e["type"]
        fee = _num(e.get("fee", 0) or 0, "fee（费用）", allow_zero=True)
        if typ == "BUY":
            sym = _symbol(e, _, typ)
            qty = _num(e.get("quantity"), "quantity（数量）")
            price = _num(e.get("price", 0) or 0, "price（价格）", allow_zero=True)
            cost = qty * price + fee
            shares[sym] = shares.get(sym, 0.0) + qty
            basis[sym] = basis.get(sym, 0.0) + cost
            cashflows.append({"date": d, "amount": -round(cost, 2)})
            processed.append({"date": d, "type": typ, "symbol": sym, "quantity": qty, "price": price, "fee": fee, "amount": round(cost, 2)})
        elif typ == "SELL":
            sym = _symbol(e, _, typ)
            qty = _num(e.get("quantity"), "quantity（数量）")
            price = _num(e.get("price", 0) or 0, "price（价格）", allow_zero=True)
            held = shares.get(sym, 0.0)
            if qty > held + 1e-9:
                raise ValueError(f"第 {_ + 1} 条 SELL 数量 {qty:g} 超过 {sym} 当前持仓 {held:g}")
            avg = basis.get(sym, 0.0) / held if held > 0 else 0.0
            proceeds = qty * price - fee
            pnl = proceeds - avg * qty
            shares[sym] = max(0.0, held - qty)
            basis[sym] = max(0.0, basis.get(sym, 0.0) - avg * qty)
            if shares[sym] <= 1e-9:
                shares[sym] = 0.0
                basis[sym] = 0.0
            realized += pnl
            realized_by_symbol[sym] = realized_by_symbol.get(sym, 0.0) + pnl
            cashflows.append({"date": d, "amount": round(proceeds, 2)})
            processed.append({"date": d, "type": typ, "symbol": sym, "quantity": qty, "price": price, "fee": fee, "amount": round(proceeds, 2), "realized_pnl": round(pnl, 2)})
        elif typ == "DIVIDEND":
            sym = _symbol(e, _, typ)
            gross = _num(e.get("amount"), "amount（金额）")
            net = gross - fee
            dividends += net
            dividends_by_symbol[sym] = dividends_by_symbol.get(sym, 0.0) + net
            _year(d)["dividends"] += net
            cashflows.append({"date": d, "amount": round(net, 2)})
            processed.append({"date": d, "type": typ, "symbol": sym, "amount": round(net, 2), "fee": fee})
        elif typ == "INTEREST":
            gross = _num(e.get("amount"), "amount（金额）")
            net = gross - fee
            interest += net
            _year(d)["interest"] += net
            cashflows.append({"date": d, "amount": round(net, 2)})
            processed.append({"date": d, "type": typ, "amount": round(net, 2), "fee": fee})
        else:  # FEE
            amt = _num(e.get("amount"), "amount（金额）")
            fees_total += amt
            _year(d)["fees"] += amt
            cashflows.append({"date": d, "amount": -round(amt, 2)})
            processed.append({"date": d, "type": typ, "amount": round(amt, 2)})

    prices = {}
    if market_prices:
        for k, v in market_prices.items():
            try:
                px = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"market_prices[{k}] 必须是数字") from None
            if not math.isfinite(px) or px < 0:
                raise ValueError(f"market_prices[{k}] 必须是非负有限数字")
            prices[str(k)] = px

    holdings: list[dict[str, Any]] = []
    market_value = 0.0
    unrealized = 0.0
    for sym in sorted(shares):
        sh = shares[sym]
        if sh <= 0:
            continue
        b = basis.get(sym, 0.0)
        avg = b / sh
        h: dict[str, Any] = {"symbol": sym, "shares": round(sh, 6), "cost_basis": round(b, 2), "avg_cost": round(avg, 4)}
        px = prices.get(sym)
        if px is not None:
            mv = sh * px
            ur = mv - b
            market_value += mv
            unrealized += ur
            h.update({"last_price": px, "market_value": round(mv, 2), "unrealized_pnl": round(ur, 2), "unrealized_pct": round(ur / b * 100, 2) if b > 0 else None})
        holdings.append(h)

    total_return = realized + dividends + interest - fees_total
    out: dict[str, Any] = {
        "events_count": len(rows),
        "holdings": holdings,
        "realized_pnl": round(realized, 2),
        "dividends": round(dividends, 2),
        "interest": round(interest, 2),
        "fees": round(fees_total, 2),
        "total_return": round(total_return, 2),
        "realized_by_symbol": [{"symbol": k, "value": round(v, 2)} for k, v in sorted(realized_by_symbol.items(), key=lambda kv: -kv[1])],
        "dividends_by_symbol": [{"symbol": k, "value": round(v, 2)} for k, v in sorted(dividends_by_symbol.items(), key=lambda kv: -kv[1])],
        "income_by_year": [{"year": y, **{k: round(v, 2) for k, v in vals.items()}} for y, vals in sorted(income_by_year.items())],
        "investor_cashflows": cashflows,
        "processed": processed,
    }
    if prices:
        out["market_value"] = round(market_value, 2)
        out["unrealized_pnl"] = round(unrealized, 2)
        if cashflows:
            cf = list(cashflows)
            cf.append({"date": rows[-1][0] if rows else "", "amount": round(market_value, 2)})
            out["investor_cashflows"] = cf
    return out
