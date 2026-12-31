"""外币应收敞口与未实现汇兑损益（ERP #24）。

对未收清的外币销售发票，按资产负债表日（as_of，缺省今天）汇率重估：
    未收原币金额 × 期末汇率 = 重估后本位币余额
    重估后余额 - 账面未收本位币余额 = 未实现汇兑收益(正)/损失(负)
本模块只做敞口与调整预览，不自动过账；实际结算损益在收款时已入账。
"""

from __future__ import annotations

from typing import Any

from ..tz import today_cn
from ._core import fetch_all
from .currency import RateNotFound, get_base_currency, get_rate, normalize_code


async def fx_exposure(tenant_id: int, as_of: str = "") -> dict[str, Any]:
    base = await get_base_currency()
    day = str(as_of or "").strip() or today_cn().isoformat()
    rows = await fetch_all(
        "SELECT s.id,s.invoice_no,s.customer_name,s.currency,s.fx_rate,s.amount_cents,"
        "s.paid_cents,s.orig_amount_cents,s.status,"
        " (SELECT COALESCE(SUM(p.orig_amount_cents),0) FROM sales_invoice_payments p"
        "   WHERE p.tenant_id=s.tenant_id AND p.invoice_id=s.id) AS paid_orig_cents"
        " FROM sales_invoices s WHERE s.tenant_id=?"
        " AND s.status IN ('open','partial') AND s.currency IS NOT NULL AND s.currency != ''"
        " AND s.currency != ? ORDER BY s.currency,s.id",
        (int(tenant_id), base),
    )
    items: list[dict[str, Any]] = []
    by_currency: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = dict(r)
        code = normalize_code(d["currency"])
        orig = int(d.get("orig_amount_cents") or 0) or int(d["amount_cents"])
        paid_orig = int(d.get("paid_orig_cents") or 0)
        outstanding_orig = orig - paid_orig
        carrying = int(d["amount_cents"]) - int(d["paid_cents"])
        if outstanding_orig <= 0 or carrying <= 0:
            continue
        rate: float | None
        try:
            rate = await get_rate(code, base, day)
        except RateNotFound:
            rate = None
        revalued = round(outstanding_orig * rate) if rate is not None else None
        diff = (revalued - carrying) if revalued is not None else None
        item = {
            "invoice_id": int(d["id"]),
            "invoice_no": d["invoice_no"],
            "customer_name": d["customer_name"],
            "status": d["status"],
            "currency": code,
            "book_fx_rate": float(d.get("fx_rate") or 1),
            "orig_amount_cents": orig,
            "outstanding_orig_cents": outstanding_orig,
            "outstanding_orig": round(outstanding_orig / 100, 2),
            "carrying_cents": carrying,
            "carrying": round(carrying / 100, 2),
            "as_of_rate": rate,
            "revalued_base_cents": revalued,
            "unrealized_gain_cents": diff,
            "unrealized_gain": round(diff / 100, 2) if diff is not None else None,
        }
        items.append(item)
        agg = by_currency.setdefault(
            code,
            {
                "currency": code,
                "invoice_count": 0,
                "outstanding_orig_cents": 0,
                "carrying_cents": 0,
                "revalued_base_cents": 0,
                "unrealized_gain_cents": 0,
                "missing_rate_count": 0,
            },
        )
        agg["invoice_count"] += 1
        agg["outstanding_orig_cents"] += outstanding_orig
        agg["carrying_cents"] += carrying
        if revalued is None:
            agg["missing_rate_count"] += 1
        else:
            agg["revalued_base_cents"] += revalued
            agg["unrealized_gain_cents"] += diff or 0
    summary: list[dict[str, Any]] = []
    for agg in by_currency.values():
        agg["outstanding_orig"] = round(agg["outstanding_orig_cents"] / 100, 2)
        agg["carrying"] = round(agg["carrying_cents"] / 100, 2)
        agg["revalued_base"] = round(agg["revalued_base_cents"] / 100, 2)
        agg["unrealized_gain"] = round(agg["unrealized_gain_cents"] / 100, 2)
        summary.append(agg)
    return {
        "as_of": day,
        "base_currency": base,
        "invoices": items,
        "by_currency": summary,
        "totals": {
            "carrying_cents": sum(x["carrying_cents"] for x in items),
            "revalued_base_cents": sum(x["revalued_base_cents"] or 0 for x in items),
            "unrealized_gain_cents": sum(x["unrealized_gain_cents"] or 0 for x in items),
            "missing_rate_count": sum(
                1 for x in items if x["as_of_rate"] is None
            ),
        },
    }
