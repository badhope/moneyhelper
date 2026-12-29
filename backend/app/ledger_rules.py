"""账本自动规则（对标 Firefly III 的 Rules / RuleTrigger / RuleAction）。

Firefly III 的规则模型（见 docs/reference/firefly-iii.md）：
- Rule：title / order / active / strict / stop_processing
- RuleTrigger：trigger_type（"-" 前缀表示取反）+ trigger_value，可多条
- RuleAction：action_type + action_value
- strict=True → 全部 trigger 都命中才执行；strict=False → 任一命中即执行
- 命中后若 stop_processing=True → 后续规则不再参与

MoneyHelper 的字段映射（名字不同，语义对齐）：
- description_* → transactions.item（摘要）
- amount_more / amount_less / amount_is → abs(amount)
- type_is → 收入 / 支出（按 amount 正负）
- category_is → transactions.category
- 动作：set_category → category 列；set_item → item 列（Firefly 的 set_description）

本模块是纯函数（不触库），DB 与路由在 app/db/ledger_rules.py、app/routes/ledger_rules.py。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

MAX_RULES = 50
MAX_TRIGGERS = 20
MAX_ACTIONS = 10
NAME_LIMIT = 40
TEXT_LIMIT = 120
CATEGORY_LIMIT = 20
ITEM_LIMIT = 80

TRIGGER_TYPES = frozenset(
    {
        "description_contains",
        "description_starts",
        "description_ends",
        "description_is",
        "amount_more",
        "amount_less",
        "amount_is",
        "type_is",
        "category_is",
    }
)
ACTION_TYPES = frozenset({"set_category", "set_item"})
DIRECTIONS = frozenset({"收入", "支出"})


def clean_text(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


@dataclass(frozen=True)
class Trigger:
    type: str
    value: str
    negate: bool = False

    def matches(self, tx: dict[str, Any]) -> bool:
        t, v = self.type, self.value
        item = str(tx.get("item") or "").strip().lower()
        cat = str(tx.get("category") or "").strip()
        try:
            amount = float(tx.get("amount") or 0)
        except (TypeError, ValueError):
            amount = 0.0
        low = v.lower()
        if t == "description_contains":
            ok = low in item
        elif t == "description_starts":
            ok = item.startswith(low)
        elif t == "description_ends":
            ok = item.endswith(low)
        elif t == "description_is":
            ok = item == low
        elif t == "amount_more":
            ok = abs(amount) > float(v)
        elif t == "amount_less":
            ok = abs(amount) < float(v)
        elif t == "amount_is":
            ok = abs(abs(amount) - float(v)) < 0.005
        elif t == "type_is":
            ok = ("收入" if amount > 0 else "支出") == v
        elif t == "category_is":
            ok = cat == v
        else:  # 未知类型不命中（落库前已校验，防御历史脏数据）
            ok = False
        return (not ok) if self.negate else ok


@dataclass(frozen=True)
class Action:
    type: str
    value: str


@dataclass
class Rule:
    rule_id: str
    name: str = ""
    enabled: bool = True
    strict: bool = True
    stop_processing: bool = False
    priority: int = 0
    triggers: list[Trigger] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)

    def matches(self, tx: dict[str, Any]) -> bool:
        if not self.triggers:
            return False
        flags = [t.matches(tx) for t in self.triggers]
        return all(flags) if self.strict else any(flags)


def normalize_triggers(raw: Any) -> list[dict[str, Any]]:
    """校验并归一化触发条件列表（落库前）。"""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("triggers 需为数组")
    if len(raw) > MAX_TRIGGERS:
        raise ValueError(f"触发条件最多 {MAX_TRIGGERS} 条")
    out: list[dict[str, Any]] = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"第 {i + 1} 条触发条件需为对象")
        trigger_type = clean_text(item.get("type"))
        negate = bool(item.get("negate")) or trigger_type.startswith("-")
        if trigger_type.startswith("-"):
            trigger_type = trigger_type[1:]
        if trigger_type not in TRIGGER_TYPES:
            raise ValueError(f"不支持的触发类型：{trigger_type or '空'}")
        value = clean_text(item.get("value"))
        if not value:
            raise ValueError(f"第 {i + 1} 条触发条件缺少 value")
        if len(value) > TEXT_LIMIT:
            raise ValueError(f"第 {i + 1} 条触发条件的值过长（最多 {TEXT_LIMIT} 字）")
        if trigger_type.startswith("amount_"):
            try:
                num = float(value)
            except ValueError:
                raise ValueError(f"第 {i + 1} 条触发条件的金额必须是数字") from None
            if not math.isfinite(num) or num < 0:
                raise ValueError(f"第 {i + 1} 条触发条件的金额必须是非负有限数")
            value = str(num)
        if trigger_type == "type_is" and value not in DIRECTIONS:
            raise ValueError("type_is 的值只能是 收入 / 支出")
        out.append({"type": trigger_type, "value": value, "negate": negate})
    return out


def normalize_actions(raw: Any) -> list[dict[str, Any]]:
    """校验并归一化动作列表（落库前）。"""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("actions 需为数组")
    if len(raw) > MAX_ACTIONS:
        raise ValueError(f"动作最多 {MAX_ACTIONS} 条")
    out: list[dict[str, Any]] = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"第 {i + 1} 条动作需为对象")
        action_type = clean_text(item.get("type"))
        if action_type not in ACTION_TYPES:
            raise ValueError(f"不支持的动作类型：{action_type or '空'}")
        value = clean_text(item.get("value"))
        if not value:
            raise ValueError(f"第 {i + 1} 条动作缺少 value")
        if action_type == "set_category" and len(value) > CATEGORY_LIMIT:
            raise ValueError(f"分类名最多 {CATEGORY_LIMIT} 字")
        if action_type == "set_item" and len(value) > ITEM_LIMIT:
            raise ValueError(f"摘要最多 {ITEM_LIMIT} 字")
        out.append({"type": action_type, "value": value})
    return out


def compile_rules(rows: list[dict[str, Any]]) -> list[Rule]:
    """把存储行编译为 Rule；过滤停用规则，按 priority（小者先）排序。"""
    compiled: list[Rule] = []
    for row in rows:
        if not row.get("enabled", 1):
            continue
        try:
            triggers = [
                Trigger(
                    type=str(tr.get("type") or ""),
                    value=str(tr.get("value") or ""),
                    negate=bool(tr.get("negate")),
                )
                for tr in (row.get("triggers") or [])
                if isinstance(tr, dict)
            ]
            actions = [
                Action(type=str(ac.get("type") or ""), value=str(ac.get("value") or ""))
                for ac in (row.get("actions") or [])
                if isinstance(ac, dict)
            ]
        except (TypeError, ValueError):
            continue
        compiled.append(
            Rule(
                rule_id=str(row.get("rule_id") or ""),
                name=str(row.get("name") or ""),
                enabled=True,
                strict=bool(row.get("strict", 1)),
                stop_processing=bool(row.get("stop_processing", 0)),
                priority=int(row.get("priority") or 0),
                triggers=triggers,
                actions=actions,
            )
        )
    compiled.sort(key=lambda r: (r.priority, r.rule_id))
    return compiled


def apply_rules(tx: dict[str, Any], rules: list[Rule]) -> dict[str, Any]:
    """对一条流水按规则执行动作（不修改入参）。

    返回 {"transaction": {...}, "hits": [...], "stopped": bool}；
    hits 每条含 rule_id / name / actions（可解释）。
    """
    out = dict(tx)
    hits: list[dict[str, Any]] = []
    stopped = False
    for rule in sorted(rules, key=lambda r: (r.priority, r.rule_id)):
        if not rule.enabled or not rule.matches(out):
            continue
        applied: list[dict[str, str]] = []
        for action in rule.actions:
            if action.type == "set_category":
                out["category"] = action.value
            elif action.type == "set_item":
                out["item"] = action.value
            applied.append({"type": action.type, "value": action.value})
        hits.append({"rule_id": rule.rule_id, "name": rule.name, "actions": applied})
        if rule.stop_processing:
            stopped = True
            break
    return {"transaction": out, "hits": hits, "stopped": stopped}