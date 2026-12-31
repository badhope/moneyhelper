"""收支归因：确认、批量确认、回滚与统计。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ... import db
from ...db import attribution as attribution_db
from ...db.tenant import current_tenant_id, current_user_id
from ...finance_attribution import validate_category
from ...provenance import record_provenance
from .._responses import bad as _bad

router = APIRouter()


@router.get("/api/finance/attribution/confirmed")
async def attribution_confirmed(limit: int = 20) -> Any:
    rows = await attribution_db.list_confirmed_rows(
        current_tenant_id(), current_user_id(), limit=limit
    )
    return {"items": rows, "count": len(rows)}


@router.post("/api/finance/attribution/confirm-batch")
async def attribution_confirm_batch(payload: dict[str, Any]) -> Any:
    body = payload or {}
    raw_items = body.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        return _bad("items 不能为空")
    if len(raw_items) > 100:
        return _bad("单次最多确认 100 条")
    tenant, user = current_tenant_id(), current_user_id()
    prepared: list[dict[str, Any]] = []
    seen: set[int] = set()
    for idx, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            return _bad(f"第 {idx + 1} 条格式错误")
        try:
            tx_id = int(raw.get("transaction_id") or 0)
            category = validate_category(raw.get("category"))
        except (TypeError, ValueError) as exc:
            return _bad(f"第 {idx + 1} 条：{exc}")
        if tx_id <= 0:
            return _bad(f"第 {idx + 1} 条：transaction_id 必须是正整数")
        if tx_id in seen:
            return _bad(f"第 {idx + 1} 条：流水 {tx_id} 重复")
        seen.add(tx_id)
        tx = await attribution_db.get_transaction(user, tx_id)
        if tx is None:
            return _bad(f"第 {idx + 1} 条：流水 {tx_id} 不存在")
        source = str(raw.get("source") or "manual")
        if source not in {"custom_rule", "rule", "history", "existing", "manual"}:
            source = "manual"
        try:
            confidence = max(0.0, min(float(raw.get("confidence") or 0), 1.0))
        except (TypeError, ValueError):
            confidence = 0.0
        matched = raw.get("matched")
        matched_list = [str(x)[:24] for x in matched][:5] if isinstance(matched, list) else []
        prepared.append({
            "transaction_id": tx_id,
            "original_category": str(tx.get("category") or ""),
            "confirmed_category": category,
            "source": source,
            "rule_id": str(raw.get("rule_id") or "")[:64],
            "confidence": confidence,
            "matched": matched_list,
        })
    try:
        written = await attribution_db.batch_apply_confirmations(
            tenant_id=tenant, user_id=user, items=prepared
        )
    except ValueError as exc:
        return _bad(str(exc))
    for item in written:
        await record_provenance(
            "attribution_confirm", "transaction", str(item["transaction_id"]),
            before={"category": item["previous_category"]},
            after={"category": item["category"]},
            source="api",
            metadata={
                "rule_id": item["rule_id"], "confidence": item["confidence"],
                "matched": item["matched"], "attribution_source": item["source"],
                "batch": True,
            },
        )
    return {"ok": True, "confirmed": len(written), "items": written}


@router.post("/api/finance/attribution/rollback")
async def attribution_rollback(payload: dict[str, Any]) -> Any:
    body = payload or {}
    try:
        tx_id = int(body.get("transaction_id") or 0)
    except (TypeError, ValueError):
        return _bad("transaction_id 必须是正整数")
    if tx_id <= 0:
        return _bad("transaction_id 必须是正整数")
    try:
        out = await attribution_db.rollback_confirmation(
            tenant_id=current_tenant_id(), user_id=current_user_id(), transaction_id=tx_id
        )
    except ValueError as exc:
        return _bad(str(exc))
    await record_provenance(
        "attribution_rollback", "transaction", str(tx_id),
        before={"category": out["reverted_category"]},
        after={"category": out["restored_category"]},
        source="api",
        metadata={
            "rule_id": out["rule_id"], "attribution_source": out["source"],
            "reverted_at": out["reverted_at"],
        },
    )
    return out


@router.get("/api/finance/attribution/stats")
async def attribution_stats() -> Any:
    tenant, user = current_tenant_id(), current_user_id()
    stats = await attribution_db.confirmation_stats(tenant, user)
    by_rule = [dict(r) for r in stats["by_rule"]]
    reverted = [dict(r) for r in stats["reverted_by_rule"]]
    by_source: dict[str, int] = {}
    for row in by_rule:
        by_source[str(row["source"])] = by_source.get(str(row["source"]), 0) + int(row["n"])
    return {
        "confirmed_total": sum(int(r["n"]) for r in by_rule),
        "reverted_total": sum(int(r["n"]) for r in reverted),
        "by_source": by_source,
        "by_rule": by_rule,
        "reverted_by_rule": reverted,
        "boundary": "统计来自真实确认记录与回滚记录，不推算未发生的采纳率。",
    }


@router.post("/api/finance/attribution/confirm")
async def attribution_confirm(payload: dict[str, Any]) -> Any:
    body = payload or {}
    try:
        tx_id = int(body.get("transaction_id") or 0)
        category = validate_category(body.get("category"))
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    if tx_id <= 0:
        return _bad("transaction_id 必须是正整数")

    tx = await attribution_db.get_transaction(current_user_id(), tx_id)
    if tx is None:
        return _bad(f"流水 {tx_id} 不存在")

    source = str(body.get("source") or "manual")
    if source not in {"custom_rule", "rule", "history", "existing", "manual"}:
        source = "manual"
    try:
        confidence = max(0.0, min(float(body.get("confidence") or 0), 1.0))
    except (TypeError, ValueError):
        confidence = 0.0
    matched = body.get("matched")
    matched_list = [str(x)[:24] for x in matched][:5] if isinstance(matched, list) else []

    previous = str(tx.get("category") or "")
    await db.update_transaction(tx_id, category=category)
    confirmation = await attribution_db.upsert_confirmation(
        tenant_id=current_tenant_id(),
        user_id=current_user_id(),
        transaction_id=tx_id,
        original_category=previous,
        confirmed_category=category,
        source=source,
        rule_id=str(body.get("rule_id") or "")[:64],
        confidence=confidence,
        matched=matched_list,
    )
    await record_provenance(
        "attribution_confirm",
        "transaction",
        str(tx_id),
        before={"category": previous},
        after={"category": category},
        source="api",
        metadata={
            "rule_id": confirmation["rule_id"],
            "confidence": confirmation["confidence"],
            "matched": matched_list,
            "attribution_source": source,
        },
    )
    return {
        "ok": True,
        "transaction_id": tx_id,
        "previous_category": previous,
        "category": category,
        "confirmation": confirmation,
    }
