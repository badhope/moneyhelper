"""账本自动规则（Firefly III Rules 语义）：校验、匹配、CRUD、入账自动执行。"""

from __future__ import annotations

import pytest
from app import db
from app.ledger_rules import (
    Action,
    Rule,
    Trigger,
    apply_rules,
    compile_rules,
    normalize_actions,
    normalize_triggers,
)

# ---------------------------------------------------------------------------
# 纯函数：归一化
# ---------------------------------------------------------------------------


def test_normalize_triggers_negation_prefix() -> None:
    out = normalize_triggers([{"type": "-description_contains", "value": "退款"}])
    assert out == [{"type": "description_contains", "value": "退款", "negate": True}]


def test_normalize_triggers_rejects_unknown_type() -> None:
    with pytest.raises(ValueError):
        normalize_triggers([{"type": "foo_bar", "value": "x"}])


def test_normalize_triggers_amount_must_be_number() -> None:
    with pytest.raises(ValueError):
        normalize_triggers([{"type": "amount_more", "value": "abc"}])


def test_normalize_triggers_type_is_limited() -> None:
    with pytest.raises(ValueError):
        normalize_triggers([{"type": "type_is", "value": "其他"}])


def test_normalize_actions_limits() -> None:
    with pytest.raises(ValueError):
        normalize_actions([{"type": "set_category", "value": "x" * 21}])
    assert normalize_actions([{"type": "set_category", "value": "餐饮"}]) == [
        {"type": "set_category", "value": "餐饮"}
    ]


# ---------------------------------------------------------------------------
# 纯函数：匹配语义
# ---------------------------------------------------------------------------


def _rule(**kw) -> Rule:
    base = dict(
        rule_id="lr_test",
        name="测试",
        strict=True,
        stop_processing=False,
        priority=0,
        triggers=[Trigger("description_contains", "滴滴")],
        actions=[Action("set_category", "交通")],
    )
    base.update(kw)
    return Rule(**base)


def test_strict_requires_all_triggers() -> None:
    rule = _rule(
        triggers=[Trigger("description_contains", "滴滴"), Trigger("amount_more", "50")],
        strict=True,
    )
    miss = apply_rules({"item": "滴滴出行", "category": "其他", "amount": -30}, [rule])
    assert miss["hits"] == []
    hit = apply_rules({"item": "滴滴出行", "category": "其他", "amount": -66}, [rule])
    assert hit["transaction"]["category"] == "交通"


def test_non_strict_any_trigger_matches() -> None:
    rule = _rule(
        triggers=[Trigger("description_contains", "滴滴"), Trigger("amount_more", "500")],
        strict=False,
    )
    out = apply_rules({"item": "超市", "category": "其他", "amount": -600}, [rule])
    assert out["transaction"]["category"] == "交通"


def test_negated_trigger() -> None:
    rule = _rule(triggers=[Trigger("description_contains", "退款", negate=True)])
    assert apply_rules({"item": "外卖退款", "category": "其他", "amount": 20}, [rule])["hits"] == []
    assert apply_rules({"item": "外卖", "category": "其他", "amount": -20}, [rule])["hits"]


def test_amount_and_type_triggers() -> None:
    rule = _rule(
        triggers=[Trigger("type_is", "支出"), Trigger("amount_less", "100")],
        actions=[Action("set_item", "小额支出")],
    )
    out = apply_rules({"item": "早餐", "category": "其他", "amount": -15}, [rule])
    assert out["transaction"]["item"] == "小额支出"
    assert apply_rules({"item": "工资", "category": "其他", "amount": 8000}, [rule])["hits"] == []


def test_priority_and_stop_processing() -> None:
    first = _rule(rule_id="a", priority=1, actions=[Action("set_category", "A")], stop_processing=True)
    second = _rule(rule_id="b", priority=2, actions=[Action("set_category", "B")])
    out = apply_rules({"item": "滴滴", "category": "其他", "amount": -10}, [second, first])
    assert out["transaction"]["category"] == "A"
    assert out["stopped"] is True
    assert [h["rule_id"] for h in out["hits"]] == ["a"]


def test_compile_rules_skips_disabled_and_sorts() -> None:
    rows = [
        {"rule_id": "b", "name": "B", "enabled": 1, "strict": 1, "priority": 5,
         "triggers": [{"type": "description_contains", "value": "x"}],
         "actions": [{"type": "set_category", "value": "甲"}]},
        {"rule_id": "off", "name": "停用", "enabled": 0, "strict": 1, "priority": 0,
         "triggers": [{"type": "description_contains", "value": "x"}],
         "actions": [{"type": "set_category", "value": "乙"}]},
        {"rule_id": "a", "name": "A", "enabled": 1, "strict": 1, "priority": 1,
         "triggers": [{"type": "description_contains", "value": "x"}],
         "actions": [{"type": "set_category", "value": "丙"}]},
    ]
    compiled = compile_rules(rows)
    assert [r.rule_id for r in compiled] == ["a", "b"]


# ---------------------------------------------------------------------------
# API + 入账自动执行
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ledger_rule_crud_and_auto_apply(client) -> None:
    resp = await client.post(
        "/api/ledger-rules",
        json={
            "name": "滴滴归交通",
            "triggers": [{"type": "description_contains", "value": "滴滴"}],
            "actions": [{"type": "set_category", "value": "交通"}],
        },
    )
    assert resp.status_code == 200, resp.text
    rule = resp.json()["rule"]
    assert rule["enabled"] is True and rule["strict"] is True
    rule_id = rule["rule_id"]

    # 入账时自动执行规则
    await db.add_transaction("2026-12-30", "滴滴快车", "其他", -32.5)
    rows = [r for r in await db.list_transactions() if r["item"] == "滴滴快车"]
    assert rows and rows[0]["category"] == "交通"

    # 批量入账同样执行
    await db.add_transactions_batch([
        {"date": "2026-12-30", "item": "滴滴顺风车", "category": "其他", "amount": -18},
    ])
    rows = [r for r in await db.list_transactions() if r["item"] == "滴滴顺风车"]
    assert rows and rows[0]["category"] == "交通"

    # 试跑预览（不写库）
    prev = await client.post("/api/ledger-rules/preview", json={"item": "滴滴打车", "amount": -20})
    assert prev.status_code == 200
    body = prev.json()
    assert body["result"]["transaction"]["category"] == "交通"
    assert body["result"]["hits"][0]["rule_id"] == rule_id

    # 更新 → 停用后不再自动改
    upd = await client.put(f"/api/ledger-rules/{rule_id}", json={"enabled": False})
    assert upd.status_code == 200 and upd.json()["rule"]["enabled"] is False
    await db.add_transaction("2026-12-30", "滴滴专车", "其他", -40)
    rows = [r for r in await db.list_transactions() if r["item"] == "滴滴专车"]
    assert rows and rows[0]["category"] == "其他"

    # 删除
    dele = await client.delete(f"/api/ledger-rules/{rule_id}")
    assert dele.status_code == 200
    got = await client.get("/api/ledger-rules")
    assert got.json()["count"] == 0


@pytest.mark.asyncio
async def test_ledger_rule_validation_errors(client) -> None:
    resp = await client.post(
        "/api/ledger-rules",
        json={"name": "空触发", "triggers": [], "actions": [{"type": "set_category", "value": "交通"}]},
    )
    assert resp.status_code == 400
    assert "触发条件" in resp.json()["error"]

    resp2 = await client.post(
        "/api/ledger-rules",
        json={
            "name": "坏动作",
            "triggers": [{"type": "description_contains", "value": "x"}],
            "actions": [{"type": "set_note", "value": "x"}],
        },
    )
    assert resp2.status_code == 400
    assert "动作" in resp2.json()["error"]