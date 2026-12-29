"""账本自动规则路由（对标 Firefly III Rules）：CRUD + 试跑预览。

规则语义见 app/ledger_rules.py；表 ledger_rules。入账时由 db 层自动执行。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from .. import db
from ..auth import get_current_user
from ..db import ledger_rules as rules_db
from ..db.tenant import current_tenant_id, current_user_id
from ..ledger_rules import (
    ACTION_TYPES,
    MAX_RULES,
    NAME_LIMIT,
    TRIGGER_TYPES,
    apply_rules,
    compile_rules,
    normalize_actions,
    normalize_triggers,
)
from ._responses import bad as _bad

router = APIRouter(dependencies=[Depends(get_current_user)])


def _as_bool(value: Any, default: bool, field: str) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off", ""}:
        return False
    raise ValueError(f"{field} 需为布尔值")


def _fields(body: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    base = current or {}
    name = " ".join(str(body.get("name", base.get("name")) or "").split()).strip()
    if not name:
        raise ValueError("规则名不能为空")
    if len(name) > NAME_LIMIT:
        raise ValueError(f"规则名最多 {NAME_LIMIT} 字")
    enabled = _as_bool(body.get("enabled", base.get("enabled", True)), True, "enabled")
    strict = _as_bool(body.get("strict", base.get("strict", True)), True, "strict")
    stop_processing = _as_bool(
        body.get("stop_processing", base.get("stop_processing", False)), False, "stop_processing"
    )
    try:
        priority = int(body.get("priority", base.get("priority", 0)) or 0)
    except (TypeError, ValueError):
        raise ValueError("优先级必须是整数") from None
    if priority < -100 or priority > 100:
        raise ValueError("优先级需在 -100 到 100 之间")
    triggers = normalize_triggers(body.get("triggers", base.get("triggers")))
    if not triggers:
        raise ValueError("至少需要一条触发条件")
    actions = normalize_actions(body.get("actions", base.get("actions")))
    if not actions:
        raise ValueError("至少需要一条动作")
    return {
        "name": name,
        "enabled": enabled,
        "strict": strict,
        "stop_processing": stop_processing,
        "priority": priority,
        "triggers": triggers,
        "actions": actions,
    }


@router.get("/api/ledger-rules")
async def list_ledger_rules() -> Any:
    rules = await rules_db.list_rules()
    return {
        "rules": rules,
        "count": len(rules),
        "enabled": sum(1 for r in rules if r.get("enabled")),
        "max_rules": MAX_RULES,
        "trigger_types": sorted(TRIGGER_TYPES),
        "action_types": sorted(ACTION_TYPES),
    }


@router.post("/api/ledger-rules")
async def create_ledger_rule(payload: dict[str, Any]) -> Any:
    tenant, user = current_tenant_id(), current_user_id()
    existing = await rules_db.list_rules(tenant, user)
    if len(existing) >= MAX_RULES:
        return _bad(f"最多配置 {MAX_RULES} 条自动规则")
    try:
        fields = _fields(payload or {})
    except ValueError as exc:
        return _bad(str(exc))
    rule = await rules_db.create_rule(tenant_id=tenant, user_id=user, **fields)
    return {"ok": True, "rule": rule}


@router.put("/api/ledger-rules/{rule_id}")
async def update_ledger_rule(rule_id: str, payload: dict[str, Any]) -> Any:
    tenant, user = current_tenant_id(), current_user_id()
    current = await rules_db.get_rule(tenant, user, rule_id)
    if current is None:
        return _bad("规则不存在")
    try:
        fields = _fields(payload or {}, current)
    except ValueError as exc:
        return _bad(str(exc))
    rule = await rules_db.update_rule(tenant, user, rule_id, **fields)
    if rule is None:
        return _bad("规则不存在")
    return {"ok": True, "rule": rule}


@router.delete("/api/ledger-rules/{rule_id}")
async def delete_ledger_rule(rule_id: str) -> Any:
    ok = await rules_db.delete_rule(current_tenant_id(), current_user_id(), rule_id)
    if not ok:
        return _bad("规则不存在")
    return {"ok": True, "rule_id": rule_id}


@router.post("/api/ledger-rules/preview")
async def preview_ledger_rules(payload: dict[str, Any]) -> Any:
    """试跑：给一条流水，看启用规则会命中哪些、最终变成什么（不写库）。"""
    body = payload or {}
    item = " ".join(str(body.get("item") or "").split()).strip()
    if not item:
        return _bad("请填写要试跑的流水摘要（item）")
    category = " ".join(str(body.get("category") or "其他").split()).strip() or "其他"
    try:
        amount = float(body.get("amount") or 0)
    except (TypeError, ValueError):
        return _bad("金额必须是数字")
    tx = {
        "date": str(body.get("date") or ""),
        "item": item[:80],
        "category": category[:20],
        "amount": amount,
    }
    rows = await rules_db.list_rules(enabled_only=True)
    rules = compile_rules(rows)
    result = apply_rules(tx, rules)
    return {"ok": True, "input": tx, "result": result, "rule_count": len(rules)}


@router.post("/api/ledger-rules/{rule_id}/test")
async def test_ledger_rule(rule_id: str, payload: dict[str, Any] | None = None) -> Any:
    """历史流水试跑（对标 Firefly 的 testTriggers）：用这条规则扫最近流水，看会命中哪些。

    试跑不看规则的 enabled 状态（先试后存），只返回命中的前 limit 条（最多 100）。
    """
    body = payload or {}
    try:
        limit = max(1, min(100, int(body.get("limit") or 20)))
    except (TypeError, ValueError):
        limit = 20
    tenant, user = current_tenant_id(), current_user_id()
    rule = await rules_db.get_rule(tenant, user, rule_id)
    if rule is None:
        return _bad("规则不存在")
    compiled = compile_rules([{**rule, "enabled": True}])
    if not compiled:
        return _bad("规则无法编译")
    one = compiled[0]
    txs = await db.list_transactions(limit=500)
    matched: list[dict[str, Any]] = []
    for t in txs:
        base = {
            "id": t.get("id"),
            "date": str(t.get("date") or ""),
            "item": t.get("item") or "",
            "category": t.get("category") or "",
            "amount": t.get("amount") or 0,
        }
        res = apply_rules(base, [one])
        if not res["hits"]:
            continue
        matched.append(
            {
                **base,
                "after": {k: res["transaction"].get(k) for k in ("date", "item", "category", "amount")},
            }
        )
        if len(matched) >= limit:
            break
    return {
        "ok": True,
        "tested": len(txs),
        "matched": len(matched),
        "limit": limit,
        "matches": matched,
    }