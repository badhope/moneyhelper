"""应收/应付账龄分析（D-08 ERP 差异补缺：账龄表，口径同 ERPNext/Odoo/Akaunting 的 AR/AP Aging）。

纯函数：输入未结清明细（到期日 + 未结金额分），按 as_of 日期分桶：
current（未到期/无到期日）、1-30 天、31-60 天、61-90 天、90 天以上；
同时按往来单位（客户/供应商）汇总，金额输出元（两位小数）。
"""

from __future__ import annotations

from datetime import date
from typing import Any

BUCKETS = ("current", "1_30", "31_60", "61_90", "90_plus")


def _parse_date(v: Any) -> date | None:
    if not v:
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _bucket_of(days: int) -> str:
    if days <= 0:
        return "current"
    if days <= 30:
        return "1_30"
    if days <= 60:
        return "31_60"
    if days <= 90:
        return "61_90"
    return "90_plus"


def _empty_buckets() -> dict[str, dict[str, Any]]:
    return {b: {"count": 0, "amount": 0.0} for b in BUCKETS}


def aging_buckets(items: list[dict[str, Any]], as_of: Any = None) -> dict[str, Any]:
    """把未结清明细按账龄分桶并按往来单位汇总。

    item 字段：counterparty, doc_no, due_date, outstanding（元）或 outstanding_cents（分）。
    """
    as_of_d = _parse_date(as_of) or date.today()
    buckets = _empty_buckets()
    by_party: dict[str, dict[str, Any]] = {}
    out_items: list[dict[str, Any]] = []
    total_cents = 0
    for it in items:
        if it.get("outstanding_cents") is not None:
            cents = int(it.get("outstanding_cents") or 0)
        else:
            cents = round(float(it.get("outstanding") or 0) * 100)
        if cents <= 0:
            continue
        due = _parse_date(it.get("due_date"))
        days = (as_of_d - due).days if due else 0
        if days < 0:
            days = 0
        b = _bucket_of(days)
        party = str(it.get("counterparty") or "未指定")
        buckets[b]["count"] += 1
        buckets[b]["amount"] += cents
        total_cents += cents
        p = by_party.setdefault(
            party, {"counterparty": party, "count": 0, "total_cents": 0, **_empty_buckets()}
        )
        p["count"] += 1
        p["total_cents"] += cents
        p[b]["count"] += 1
        p[b]["amount"] += cents
        out_items.append(
            {
                "id": it.get("id"),
                "counterparty": party,
                "doc_no": str(it.get("doc_no") or ""),
                "due_date": due.isoformat() if due else "",
                "days_overdue": days if due else 0,
                "outstanding": round(cents / 100, 2),
                "bucket": b,
            }
        )
    for b in BUCKETS:
        buckets[b]["amount"] = round(buckets[b]["amount"] / 100, 2)
    parties: list[dict[str, Any]] = []
    for p in by_party.values():
        row: dict[str, Any] = {
            "counterparty": p["counterparty"],
            "count": p["count"],
            "total": round(p["total_cents"] / 100, 2),
        }
        for b in BUCKETS:
            row[b] = round(p[b]["amount"] / 100, 2)
        parties.append(row)
    parties.sort(key=lambda r: (-r["total"], r["counterparty"]))
    out_items.sort(key=lambda r: (-r["days_overdue"], r["counterparty"], r["doc_no"]))
    return {
        "as_of": as_of_d.isoformat(),
        "buckets": buckets,
        "total": {"count": len(out_items), "amount": round(total_cents / 100, 2)},
        "by_counterparty": parties,
        "items": out_items,
    }
