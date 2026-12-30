"""回测费用与滑点模型（D-04，对标 QuantConnect Lean 的 FeeModel / SlippageModel）。

现有回测（`backtest_ma.py` / `backtest_dca.py`）只用一个固定比例 `cost` 近似全部摩擦。
这里补齐 Lean 风格的显式模型，供回测与实盘前估算复用：
- 手续费：`percent`（比例 + 最低/最高）、`fixed`（每笔固定）、`zero`；
- 滑点：`constant`（按比例）、`volume_share`（按成交量占比平方冲击，Lean VolumeShareSlippageModel 口径）、`spread`（半个买卖价差）；
- `execution_fill()`：单笔委托 → 成交价/成交额/手续费/滑点成本/现金流；
- `cost_summary()`：多笔成交汇总换手、手续费、滑点、总成本与成本基点（bps）。
纯函数，无 IO。
"""

from __future__ import annotations

import math
from typing import Any

COMMISSION_MODELS = ("percent", "fixed", "zero")
SLIPPAGE_MODELS = ("constant", "volume_share", "spread", "none")
SIDES = ("buy", "sell")


def _finite(v: Any, name: str) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} 必须是数字") from None
    if not math.isfinite(x):
        raise ValueError(f"{name} 必须是有限数字")
    return x


def _nonneg(v: Any, name: str) -> float:
    x = _finite(v, name)
    if x < 0:
        raise ValueError(f"{name} 不能为负")
    return x


def commission(value: float, model: str = "percent", **params: Any) -> float:
    """单笔成交额的手续费。

    - percent：rate（默认 0.0003）、min_fee（默认 0）、max_fee（可选上限）；
    - fixed：per_order（默认 0）；
    - zero：恒 0。
    """
    val = _nonneg(value, "value")
    if model == "zero":
        return 0.0
    if model == "fixed":
        return round(_nonneg(params.get("per_order", 0.0), "per_order"), 2)
    if model == "percent":
        rate = _nonneg(params.get("rate", 0.0003), "rate")
        min_fee = _nonneg(params.get("min_fee", 0.0), "min_fee")
        fee = val * rate
        if min_fee:
            fee = max(fee, min_fee)
        max_fee = params.get("max_fee")
        if max_fee is not None:
            mx = _nonneg(max_fee, "max_fee")
            fee = min(fee, mx)
        return round(fee, 2)
    raise ValueError(f"手续费模型只能是 {'/'.join(COMMISSION_MODELS)}")


def slippage_price(
    price: float,
    side: str,
    model: str = "constant",
    *,
    quantity: float = 0.0,
    volume: float | None = None,
    **params: Any,
) -> tuple[float, float]:
    """返回 (成交价, 单位滑点成本绝对值)。买单向上滑、卖单向下滑。"""
    px = _finite(price, "price")
    if px <= 0:
        raise ValueError("price 必须为正数")
    if side not in SIDES:
        raise ValueError("side 只能是 buy/sell")
    qty = _nonneg(quantity, "quantity")
    if model == "none":
        ratio = 0.0
    elif model == "constant":
        ratio = _nonneg(params.get("rate", 0.001), "rate")
    elif model == "spread":
        half = _nonneg(params.get("half_spread", 0.0), "half_spread")
        ratio = half / px
    elif model == "volume_share":
        if volume is None:
            raise ValueError("volume_share 模型需要 volume（当期成交量）")
        vol = _finite(volume, "volume")
        if vol <= 0:
            raise ValueError("volume 必须为正数")
        impact = _nonneg(params.get("price_impact", 0.1), "price_impact")
        ratio = impact * (qty / vol) ** 2
    else:
        raise ValueError(f"滑点模型只能是 {'/'.join(SLIPPAGE_MODELS)}")
    if ratio >= 1:
        raise ValueError("滑点比例过大（≥100%）")
    fill = px * (1 + ratio) if side == "buy" else px * (1 - ratio)
    return round(fill, 6), round(abs(fill - px), 6)


def execution_fill(
    *,
    price: float,
    side: str,
    quantity: float,
    commission_model: str = "percent",
    commission_params: dict[str, Any] | None = None,
    slippage_model: str = "constant",
    slippage_params: dict[str, Any] | None = None,
    volume: float | None = None,
) -> dict[str, Any]:
    """单笔委托撮合：参考价 + 滑点 → 成交价 → 成交额 → 手续费 → 现金流。

    买入 cash_flow 为负（成交额 + 手续费），卖出为正（成交额 − 手续费）。
    """
    qty = _nonneg(quantity, "quantity")
    if qty <= 0:
        raise ValueError("quantity 必须为正数")
    px = _finite(price, "price")
    fill_price, unit_slip = slippage_price(
        px, side, slippage_model, quantity=qty, volume=volume, **(slippage_params or {})
    )
    gross = round(fill_price * qty, 2)
    fee = commission(gross, commission_model, **(commission_params or {}))
    slip_cost = round(unit_slip * qty, 2)
    cash_flow = round(-(gross + fee) if side == "buy" else gross - fee, 2)
    return {
        "side": side,
        "quantity": round(qty, 6),
        "ref_price": px,
        "fill_price": fill_price,
        "gross_value": gross,
        "commission": fee,
        "slippage_cost": slip_cost,
        "total_cost": round(fee + slip_cost, 2),
        "cash_flow": cash_flow,
    }


def cost_summary(fills: list[dict[str, Any]]) -> dict[str, Any]:
    """多笔成交汇总：换手（买卖成交额合计）、手续费、滑点、成本合计与成本 bps。"""
    if not isinstance(fills, list):
        raise ValueError("fills 必须是数组")
    turnover = 0.0
    fee = 0.0
    slip = 0.0
    buys = 0
    sells = 0
    for i, f in enumerate(fills):
        if not isinstance(f, dict):
            raise ValueError(f"第 {i + 1} 笔成交必须是对象")
        turnover += _nonneg(f.get("gross_value", 0.0), f"fills[{i}].gross_value")
        fee += _nonneg(f.get("commission", 0.0), f"fills[{i}].commission")
        slip += _nonneg(f.get("slippage_cost", 0.0), f"fills[{i}].slippage_cost")
        if f.get("side") == "buy":
            buys += 1
        elif f.get("side") == "sell":
            sells += 1
        else:
            raise ValueError(f"fills[{i}].side 只能是 buy/sell")
    total = fee + slip
    return {
        "count": len(fills),
        "buy_count": buys,
        "sell_count": sells,
        "turnover": round(turnover, 2),
        "commission": round(fee, 2),
        "slippage_cost": round(slip, 2),
        "total_cost": round(total, 2),
        "cost_bps": round(total / turnover * 10000, 2) if turnover > 0 else 0.0,
    }
