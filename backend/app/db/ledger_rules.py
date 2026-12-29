"""账本自动规则持久化（ledger_rules 表，对标 Firefly III Rules）。

纯匹配/执行逻辑在 app/ledger_rules.py；本模块只管 CRUD 与「入账前按当前用户跑规则」。
"""

from __future__ import annotations

import json
from typing import Any

from ..ledger_rules import apply_rules, compile_rules
from ..timeutil import new_id, now_iso
from ._core import fetch_all, fetch_one, write_txn
from .tenant import current_tenant_id, current_user_id

MAX_RULES = 50


def _decode(row: Any) -> dict[str, Any]:
    out = dict(row)
    try:
        out["triggers"] = json.loads(out.pop("triggers_json") or "[]")
    except (TypeError, ValueError):
        out["triggers"] = []
    try:
        out["actions"] = json.loads(out.pop("actions_json") or "[]")
    except (TypeError, ValueError):
        out["actions"] = []
    out["enabled"] = bool(out.get("enabled", 1))
    out["strict"] = bool(out.get("strict", 1))
    out["stop_processing"] = bool(out.get("stop_processing", 0))
    return out


async def list_rules(
    tenant_id: int | None = None,
    user_id: int | None = None,
    *,
    enabled_only: bool = False,
) -> list[dict[str, Any]]:
    tid = current_tenant_id() if tenant_id is None else tenant_id
    uid = current_user_id() if user_id is None else user_id
    sql = "SELECT * FROM ledger_rules WHERE tenant_id=? AND user_id=?"
    if enabled_only:
        sql += " AND enabled=1"
    sql += " ORDER BY priority ASC, rule_id ASC LIMIT ?"
    rows = await fetch_all(sql, (int(tid), int(uid), MAX_RULES))
    return [_decode(r) for r in rows]


async def get_rule(tenant_id: int, user_id: int, rule_id: str) -> dict[str, Any] | None:
    row = await fetch_one(
        "SELECT * FROM ledger_rules WHERE tenant_id=? AND user_id=? AND rule_id=?",
        (int(tenant_id), int(user_id), str(rule_id)),
    )
    return _decode(row) if row else None


async def create_rule(
    *,
    tenant_id: int,
    user_id: int,
    name: str,
    enabled: bool,
    strict: bool,
    stop_processing: bool,
    priority: int,
    triggers: list[dict[str, Any]],
    actions: list[dict[str, Any]],
) -> dict[str, Any]:
    now = now_iso()
    rule_id = new_id("lr")
    async with write_txn() as conn:
        await conn.execute(
            "INSERT INTO ledger_rules(tenant_id,user_id,rule_id,name,enabled,strict,"
            "stop_processing,priority,triggers_json,actions_json,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                int(tenant_id),
                int(user_id),
                rule_id,
                name,
                1 if enabled else 0,
                1 if strict else 0,
                1 if stop_processing else 0,
                int(priority),
                json.dumps(triggers, ensure_ascii=False),
                json.dumps(actions, ensure_ascii=False),
                now,
                now,
            ),
        )
    return {
        "rule_id": rule_id,
        "name": name,
        "enabled": bool(enabled),
        "strict": bool(strict),
        "stop_processing": bool(stop_processing),
        "priority": int(priority),
        "triggers": triggers,
        "actions": actions,
        "created_at": now,
        "updated_at": now,
    }


async def update_rule(
    tenant_id: int,
    user_id: int,
    rule_id: str,
    *,
    name: str,
    enabled: bool,
    strict: bool,
    stop_processing: bool,
    priority: int,
    triggers: list[dict[str, Any]],
    actions: list[dict[str, Any]],
) -> dict[str, Any] | None:
    current = await get_rule(tenant_id, user_id, rule_id)
    if current is None:
        return None
    now = now_iso()
    async with write_txn() as conn:
        await conn.execute(
            "UPDATE ledger_rules SET name=?,enabled=?,strict=?,stop_processing=?,priority=?,"
            "triggers_json=?,actions_json=?,updated_at=?"
            " WHERE tenant_id=? AND user_id=? AND rule_id=?",
            (
                name,
                1 if enabled else 0,
                1 if strict else 0,
                1 if stop_processing else 0,
                int(priority),
                json.dumps(triggers, ensure_ascii=False),
                json.dumps(actions, ensure_ascii=False),
                now,
                int(tenant_id),
                int(user_id),
                str(rule_id),
            ),
        )
    out = dict(current)
    out.update(
        {
            "name": name,
            "enabled": bool(enabled),
            "strict": bool(strict),
            "stop_processing": bool(stop_processing),
            "priority": int(priority),
            "triggers": triggers,
            "actions": actions,
            "updated_at": now,
        }
    )
    return out


async def delete_rule(tenant_id: int, user_id: int, rule_id: str) -> bool:
    async with write_txn() as conn:
        cur = await conn.execute(
            "DELETE FROM ledger_rules WHERE tenant_id=? AND user_id=? AND rule_id=?",
            (int(tenant_id), int(user_id), str(rule_id)),
        )
        return cur.rowcount > 0


async def apply_for_current_user(tx: dict[str, Any]) -> dict[str, Any]:
    """入账前对一条流水执行当前用户的启用规则；没有规则时原样返回。"""
    rows = await list_rules(enabled_only=True)
    if not rows:
        return {"transaction": dict(tx), "hits": [], "stopped": False}
    return apply_rules(tx, compile_rules(rows))