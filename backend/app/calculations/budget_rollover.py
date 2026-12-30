"""信封预算结转（D-01，对标 Actual Budget 的 envelope rollover）。

按上期「预算 − 实际支出」计算每个信封的结余，并按模式结转进下期：
- positive：只把结余（surplus>0）转入下期，超支不追补（Actual Budget 默认）；
- all：结余和超支都结转（超支从下期额度里扣）；
- none：不结转，下期预算回到基础额度。

下期预算 = 基础额度（base_budgets，缺省沿用上期预算）+ 结转额。
纯函数，不读写数据库；路由层负责取数/落库。
"""

from __future__ import annotations

import math
from typing import Any

ROLLOVER_MODES = ("positive", "all", "none")


def _n(v: Any, name: str) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} 必须是数字") from None
    if not math.isfinite(x) or x < 0:
        raise ValueError(f"{name} 必须是非负有限数字")
    return x


def rollover_envelopes(
    envelopes: Any,
    base_budgets: dict[str, Any] | None = None,
    mode: str = "positive",
) -> dict[str, Any]:
    """计算信封结转。

    envelopes: [{category, budget, spent}]（上期各分类的预算额与实际支出）
    base_budgets: {category: 下期基础额度}，未列出的分类沿用上期预算
    mode: positive | all | none
    返回 items: [{category, prev_budget, prev_spent, surplus, carryover, base_budget, next_budget}]，
    以及 totals 汇总与 overspent / carried 列表。
    """
    if mode not in ROLLOVER_MODES:
        raise ValueError(f"mode 只能是 {'/'.join(ROLLOVER_MODES)}")
    if not isinstance(envelopes, list):
        raise ValueError("envelopes 必须是数组")
    if base_budgets is not None and not isinstance(base_budgets, dict):
        raise ValueError("base_budgets 必须是对象")
    base = base_budgets or {}

    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for i, raw in enumerate(envelopes):
        if not isinstance(raw, dict):
            raise ValueError(f"第 {i + 1} 个信封必须是对象")
        cat = str(raw.get("category") or "").strip()
        if not cat:
            raise ValueError(f"第 {i + 1} 个信封缺少 category")
        if cat in seen:
            raise ValueError(f"信封分类重复：{cat}")
        seen.add(cat)
        budget = _n(raw.get("budget"), f"{cat}.budget")
        spent = _n(raw.get("spent"), f"{cat}.spent")
        surplus = round(budget - spent, 2)
        if mode == "all":
            carry = surplus
        elif mode == "positive":
            carry = max(0.0, surplus)
        else:
            carry = 0.0
        base_amt = _n(base.get(cat, budget), f"base_budgets.{cat}")
        next_budget = round(base_amt + carry, 2)
        items.append(
            {
                "category": cat,
                "prev_budget": round(budget, 2),
                "prev_spent": round(spent, 2),
                "surplus": surplus,
                "carryover": round(carry, 2),
                "base_budget": round(base_amt, 2),
                "next_budget": next_budget,
            }
        )
    items.sort(key=lambda x: x["category"])
    totals = {
        "prev_budget": round(sum(x["prev_budget"] for x in items), 2),
        "prev_spent": round(sum(x["prev_spent"] for x in items), 2),
        "carryover": round(sum(x["carryover"] for x in items), 2),
        "next_budget": round(sum(x["next_budget"] for x in items), 2),
    }
    return {
        "mode": mode,
        "items": items,
        "totals": totals,
        "overspent": [x["category"] for x in items if x["surplus"] < 0],
        "carried": [x["category"] for x in items if x["carryover"] != 0],
        "count": len(items),
    }
