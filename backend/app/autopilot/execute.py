"""AI 托管台已就绪计划的批量执行（复用既有可审计批量能力）。"""

from __future__ import annotations

from typing import Any

from .. import db
from ..db import attribution as attribution_db
from ..db.tenant import current_tenant_id, current_user_id
from ..provenance import record_provenance
from .catalog import _as_float


async def _execute_invoice_post(plan: dict[str, Any]) -> dict[str, Any]:
    tenant, user = current_tenant_id(), current_user_id()
    items = [
        {
            "invoice_id": str(item["invoice_id"]),
            "invoice_number": str(item.get("invoice_number") or ""),
            "invoice_date": str(item.get("invoice_date") or ""),
            "seller": str(item.get("seller") or ""),
            "total_amount": _as_float(item.get("total_amount"), 0.0),
            "tax_amount": _as_float(item.get("tax_amount"), 0.0),
            "debit_account_id": int(item["debit_account_id"]),
            "tax_account_id": int(item["tax_account_id"]),
            "credit_account_id": int(item["credit_account_id"]),
        }
        for item in (plan.get("items") or [])
    ]
    if not items:
        return {"posted": 0, "items": []}
    written = await db.invoice_post_batch(
        tenant,
        user,
        items,
        period=str(plan.get("period") or ""),
    )
    for row in written:
        item = next(
            (x for x in items if x["invoice_id"] == row["invoice_id"]), {}
        )
        await record_provenance(
            "invoice_post",
            "invoice",
            str(row["invoice_id"]),
            before={"status": "confirmed", "invoice_date": item.get("invoice_date")},
            after={
                "status": "posted",
                "entry_id": row["entry_id"],
                "amount": row["amount"],
            },
            source="autopilot",
            metadata={
                "invoice_number": item.get("invoice_number"),
                "seller": item.get("seller"),
                "tax": row["tax"],
                "batch": True,
                "period": str(plan.get("period") or ""),
            },
        )
    return {"posted": len(written), "items": written[:20]}


async def _execute_bank_match(plan: dict[str, Any]) -> dict[str, Any]:
    tenant, user = current_tenant_id(), current_user_id()
    pairs = [
        {
            "transaction_id": int(item["transaction_id"]),
            "payment_id": int(item["payment_id"]),
        }
        for item in (plan.get("items") or [])
    ]
    if not pairs:
        return {"matched": 0, "items": []}
    matched = await db.bank_match_batch(
        tenant,
        pairs,
        user,
        window_days=int(plan.get("window_days") or 3),
    )
    for item in matched:
        await record_provenance(
            "bank_match",
            "bank_transaction",
            str(item["id"]),
            before={"status": "unmatched"},
            after={"status": "matched", "payment_id": item.get("payment_id")},
            source="autopilot",
            metadata={
                "payment_no": item.get("payment_no"),
                "amount": item.get("amount"),
                "txn_date": item.get("txn_date"),
                "batch": True,
                "period": str(plan.get("period") or ""),
            },
        )
    return {"matched": len(matched), "items": matched[:20]}


async def _execute_attribution(plan: dict[str, Any]) -> dict[str, Any]:
    tenant, user = current_tenant_id(), current_user_id()
    items = [
        {
            "transaction_id": int(item["transaction_id"]),
            "original_category": str(item["current_category"]),
            "confirmed_category": str(item["category"]),
            "source": str(item["source"]),
            "rule_id": str(item.get("rule_id") or ""),
            "confidence": _as_float(item.get("confidence"), 0.0),
            "matched": list(item.get("matched") or []),
        }
        for item in (plan.get("items") or [])
    ]
    if not items:
        return {"confirmed": 0, "items": []}
    written = await attribution_db.batch_apply_confirmations(
        tenant_id=tenant, user_id=user, items=items
    )
    for item in written:
        await record_provenance(
            "attribution_confirm",
            "transaction",
            str(item["transaction_id"]),
            before={"category": item["previous_category"]},
            after={"category": item["category"]},
            source="autopilot",
            metadata={
                "rule_id": item["rule_id"],
                "confidence": item["confidence"],
                "matched": item["matched"],
                "attribution_source": item["source"],
                "batch": True,
                "period": str(plan.get("period") or ""),
            },
        )
    return {"confirmed": len(written), "items": written[:20]}
