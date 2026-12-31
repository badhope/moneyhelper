"""收支归因：候选推荐、自定义规则 CRUD 与规则试算。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ... import db
from ...db import attribution as attribution_db
from ...db.tenant import current_tenant_id, current_user_id
from ...finance_attribution import suggest_attributions, validate_category
from .._responses import bad as _bad

router = APIRouter()


@router.get("/api/finance/attribution/candidates")
async def attribution_candidates(limit: int = 50) -> Any:
    rows = await db.list_transactions(limit=800)
    confirmations = await attribution_db.list_confirmations(
        current_tenant_id(), current_user_id()
    )
    rules = await attribution_db.list_rules(
        current_tenant_id(), current_user_id(), enabled_only=True
    )
    out = suggest_attributions(
        rows, confirmations, limit=limit, custom_rules=rules
    )
    out["scan_limit"] = 800
    return out


def _rule_text(value: Any, field: str, limit: int) -> str:
    text = " ".join(str(value or "").split()).strip()
    if not text:
        raise ValueError(f"{field}不能为空")
    if len(text) > limit:
        raise ValueError(f"{field}不能超过 {limit} 个字")
    if any(ord(ch) < 32 for ch in text):
        raise ValueError(f"{field}不能包含控制字符")
    return text


def _rule_fields(body: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    base = current or {}
    keyword = _rule_text(body.get("keyword", base.get("keyword")), "关键词", 30)
    name = _rule_text(body.get("name", base.get("name")) or keyword, "规则名", 40)
    category = validate_category(body.get("category", base.get("category")))
    direction = str(body.get("direction", base.get("direction")) or "").strip()
    if direction not in {"", "收入", "支出"}:
        raise ValueError("方向只能是空、收入或支出")
    try:
        priority = int(body.get("priority", base.get("priority", 0)) or 0)
    except (TypeError, ValueError):
        raise ValueError("优先级必须是整数") from None
    if priority < -100 or priority > 100:
        raise ValueError("优先级需在 -100 到 100 之间")
    raw_enabled = body.get("enabled", base.get("enabled", True))
    enabled = bool(int(raw_enabled)) if isinstance(raw_enabled, (int, bool)) else bool(raw_enabled)
    merchant = " ".join(str(body.get("merchant", base.get("merchant")) or "").split()).strip()
    if len(merchant) > 30:
        raise ValueError("商户不能超过 30 个字")
    try:
        min_cents = int(body.get("min_amount_cents", base.get("min_amount_cents", 0)) or 0)
        max_cents = int(body.get("max_amount_cents", base.get("max_amount_cents", 0)) or 0)
    except (TypeError, ValueError):
        raise ValueError("金额区间必须是整数分") from None
    if min_cents < 0 or max_cents < 0:
        raise ValueError("金额区间不能为负")
    if min_cents and max_cents and max_cents < min_cents:
        raise ValueError("金额上限不能小于下限")
    raw_member = body.get("member_id", base.get("member_id"))
    if raw_member in (None, "", 0, "0"):
        member_id = None
    else:
        try:
            member_id = int(raw_member)
        except (TypeError, ValueError):
            raise ValueError("成员必须是整数 id") from None
        if member_id <= 0:
            raise ValueError("成员 id 必须是正整数")
    return {
        "name": name,
        "keyword": keyword,
        "category": category,
        "direction": direction,
        "priority": priority,
        "enabled": enabled,
        "merchant": merchant,
        "min_amount_cents": min_cents,
        "max_amount_cents": max_cents,
        "member_id": member_id,
    }


@router.get("/api/finance/attribution/rules")
async def attribution_rules() -> Any:
    tenant, user = current_tenant_id(), current_user_id()
    rules = await attribution_db.list_rules(tenant, user)
    stats = await attribution_db.confirmation_stats(tenant, user)
    confirmed = {(r["rule_id"], r["source"]): int(r["n"]) for r in stats["by_rule"]}
    reverted = {str(r["rule_id"]): int(r["n"]) for r in stats["reverted_by_rule"]}
    for rule in rules:
        rule["confirmed"] = confirmed.get((rule["rule_id"], "custom_rule"), 0)
        rule["reverted"] = reverted.get(rule["rule_id"], 0)
    return {
        "rules": rules,
        "count": len(rules),
        "enabled": sum(1 for r in rules if int(r.get("enabled") or 0) == 1),
        "max_rules": 20,
        "categories": [
            c for c in suggest_attributions([], {}, limit=1, custom_rules=rules)["categories"]
        ],
        "boundary": "自定义规则只影响候选，不自动改账；按优先级从高到低取第一条命中。",
    }


@router.post("/api/finance/attribution/rules")
async def attribution_rule_create(payload: dict[str, Any]) -> Any:
    body = payload or {}
    tenant, user = current_tenant_id(), current_user_id()
    existing = await attribution_db.list_rules(tenant, user)
    if len(existing) >= 20:
        return _bad("最多配置 20 条归因规则")
    try:
        fields = _rule_fields(body)
    except ValueError as exc:
        return _bad(str(exc))
    try:
        rule = await attribution_db.create_rule(
            tenant_id=tenant,
            user_id=user,
            name=fields["name"],
            keyword=fields["keyword"],
            category=fields["category"],
            direction=fields["direction"],
            priority=fields["priority"],
            merchant=fields["merchant"],
            min_amount_cents=fields["min_amount_cents"],
            max_amount_cents=fields["max_amount_cents"],
            member_id=fields["member_id"],
        )
    except Exception as exc:  # noqa: BLE001 — 唯一约束等数据库错误要变 400 而不是 500
        return _bad(f"规则保存失败：{str(exc)[:80]}")
    if not fields["enabled"]:
        rule = await attribution_db.update_rule(
            tenant, user, rule["rule_id"], enabled=False
        ) or rule
    return {"ok": True, "rule": rule}


@router.put("/api/finance/attribution/rules/{rule_id}")
async def attribution_rule_update(rule_id: str, payload: dict[str, Any]) -> Any:
    body = payload or {}
    tenant, user = current_tenant_id(), current_user_id()
    current = next(
        (r for r in await attribution_db.list_rules(tenant, user) if r["rule_id"] == rule_id),
        None,
    )
    if current is None:
        return _bad("规则不存在")
    try:
        fields = _rule_fields(body, current)
    except ValueError as exc:
        return _bad(str(exc))
    rule = await attribution_db.update_rule(
        tenant, user, rule_id,
        name=fields["name"], keyword=fields["keyword"], category=fields["category"],
        direction=fields["direction"], priority=fields["priority"],
        enabled=fields["enabled"], merchant=fields["merchant"],
        min_amount_cents=fields["min_amount_cents"],
        max_amount_cents=fields["max_amount_cents"],
        member_id=fields["member_id"] or 0,
    )
    if rule is None:
        return _bad("规则不存在")
    return {"ok": True, "rule": rule}


@router.delete("/api/finance/attribution/rules/{rule_id}")
async def attribution_rule_delete(rule_id: str) -> Any:
    ok = await attribution_db.delete_rule(current_tenant_id(), current_user_id(), rule_id)
    if not ok:
        return _bad("规则不存在")
    return {"ok": True, "rule_id": rule_id}


@router.post("/api/finance/attribution/rules/test")
async def attribution_rule_test(payload: dict[str, Any]) -> Any:
    body = payload or {}
    item = " ".join(str(body.get("item") or "").split()).strip()
    if not item:
        return _bad("请填写要测试的流水摘要")
    try:
        amount = float(body.get("amount") or 0)
    except (TypeError, ValueError):
        return _bad("金额必须是数字")
    direction = str(body.get("direction") or "").strip()
    if direction not in {"收入", "支出"}:
        direction = "收入" if amount > 0 else "支出"
    rules = await attribution_db.list_rules(
        current_tenant_id(), current_user_id(), enabled_only=True
    )
    raw_rule = body.get("rule")
    if isinstance(raw_rule, dict):
        try:
            fields = _rule_fields(raw_rule)
        except ValueError as exc:
            return _bad(str(exc))
        rules = [{
            "rule_id": "preview", "name": fields["name"], "keyword": fields["keyword"],
            "category": fields["category"], "direction": fields["direction"],
            "priority": fields["priority"], "merchant": fields["merchant"],
            "min_amount_cents": fields["min_amount_cents"],
            "max_amount_cents": fields["max_amount_cents"],
            "member_id": fields["member_id"], "enabled": 1, "created_at": "",
        }]
    out = suggest_attributions(
        [{"id": 1, "date": "", "item": item, "amount": amount, "category": "其他"}],
        {}, limit=1, custom_rules=rules,
    )
    row = (out.get("transactions") or [None])[0]
    candidate = row.get("candidate") if row else None
    matched = bool(candidate and candidate.get("source") == "custom_rule")
    return {
        "matched": matched,
        "candidate": candidate,
        "direction": direction,
        "rules_checked": len(rules),
    }
