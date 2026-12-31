"""应收应付汇总与账龄表。"""

from __future__ import annotations

from typing import Any

from ...tz import today_cn
from .._core import fetch_all


async def ar_ap_summary(tenant_id: int) -> dict[str, Any]:
    """应收应付汇总（元）：未收/未付余额、逾期金额与笔数。"""
    today = today_cn().isoformat()
    ar_rows = await fetch_all(
        "SELECT amount_cents,paid_cents,due_date,status FROM sales_invoices"
        " WHERE tenant_id=? AND status IN ('open','partial')",
        (int(tenant_id),),
    )
    ap_rows = await fetch_all(
        "SELECT amount_cents,due_date FROM payables WHERE tenant_id=? AND status='approved'",
        (int(tenant_id),),
    )
    ar_out = ar_over = 0
    ar_overdue_n = 0
    for r in ar_rows:
        out = int(r["amount_cents"] or 0) - int(r["paid_cents"] or 0)
        ar_out += out
        if r["due_date"] and str(r["due_date"]) < today:
            ar_over += out
            ar_overdue_n += 1
    ap_out = ap_over = 0
    ap_overdue_n = 0
    for r in ap_rows:
        out = int(r["amount_cents"] or 0)
        ap_out += out
        if r["due_date"] and str(r["due_date"]) < today:
            ap_over += out
            ap_overdue_n += 1
    return {
        "ar": {
            "count": len(ar_rows),
            "outstanding": round(ar_out / 100, 2),
            "overdue": round(ar_over / 100, 2),
            "overdue_count": ar_overdue_n,
        },
        "ap": {
            "count": len(ap_rows),
            "outstanding": round(ap_out / 100, 2),
            "overdue": round(ap_over / 100, 2),
            "overdue_count": ap_overdue_n,
        },
    }


async def ar_ap_aging(tenant_id: int, as_of: str | None = None) -> dict[str, Any]:
    """应收/应付账龄表（D-08）：未结清明细 → 分桶 + 往来单位汇总。"""
    from ...calculations.aging import aging_buckets

    day = str(as_of or today_cn().isoformat())[:10]
    ar_rows = await fetch_all(
        "SELECT id, invoice_no, customer_name, due_date, amount_cents - paid_cents AS outstanding_cents"
        " FROM sales_invoices WHERE tenant_id=? AND status IN ('open','partial')",
        (int(tenant_id),),
    )
    ap_rows = await fetch_all(
        "SELECT p.id, p.payable_no, COALESCE(v.name,'') AS vendor_name, p.due_date, p.amount_cents AS outstanding_cents"
        " FROM payables p LEFT JOIN vendors v ON v.id=p.vendor_id AND v.tenant_id=p.tenant_id"
        " WHERE p.tenant_id=? AND p.status='approved'",
        (int(tenant_id),),
    )
    ar_items = [
        {
            "id": r["id"],
            "counterparty": r["customer_name"],
            "doc_no": r["invoice_no"],
            "due_date": r["due_date"],
            "outstanding_cents": int(r["outstanding_cents"] or 0),
        }
        for r in ar_rows
    ]
    ap_items = [
        {
            "id": r["id"],
            "counterparty": r["vendor_name"] or "未指定供应商",
            "doc_no": r["payable_no"],
            "due_date": r["due_date"],
            "outstanding_cents": int(r["outstanding_cents"] or 0),
        }
        for r in ap_rows
    ]
    return {
        "as_of": day,
        "ar": aging_buckets(ar_items, day),
        "ap": aging_buckets(ap_items, day),
    }
