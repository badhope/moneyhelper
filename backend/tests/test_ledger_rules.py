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
            "actions": [{"type": "set_bogus", "value": "x"}],
        },
    )
    assert resp2.status_code == 400
    assert "动作" in resp2.json()["error"]

# ---------------------------------------------------------------------------
# Firefly 可映射能力补齐：category_* / date_* / 更多动作 / 历史试跑
# ---------------------------------------------------------------------------


def test_category_and_date_triggers() -> None:
    rule = _rule(
        triggers=[
            Trigger("category_contains", "餐"),
            Trigger("date_after", "2026-09-30"),
        ],
        actions=[Action("set_category", "饮食")],
    )
    tx = {"date": "2026-10-02", "item": "午饭", "category": "餐饮外卖", "amount": -25}
    assert apply_rules(tx, [rule])["transaction"]["category"] == "饮食"
    tx2 = {"date": "2026-09-29", "item": "午饭", "category": "餐饮外卖", "amount": -25}
    assert apply_rules(tx2, [rule])["hits"] == []


def test_date_is_today_token() -> None:
    from datetime import date

    rule = _rule(triggers=[Trigger("date_is", "today")])
    today = date.today().isoformat()
    assert apply_rules(
        {"date": today, "item": "滴滴", "category": "其他", "amount": -12}, [rule]
    )["hits"]
    assert not apply_rules(
        {"date": "2020-01-01", "item": "滴滴", "category": "其他", "amount": -12}, [rule]
    )["hits"]


def test_more_actions() -> None:
    clear = _rule(rule_id="c", actions=[Action("clear_category")])
    out = apply_rules({"item": "滴滴", "category": "交通", "amount": -12}, [clear])
    assert out["transaction"]["category"] == "其他"

    set_amt = _rule(rule_id="a", actions=[Action("set_amount", "100")])
    out = apply_rules({"item": "滴滴", "category": "交通", "amount": -12}, [set_amt])
    assert out["transaction"]["amount"] == -100  # 保留支出方向

    set_date = _rule(rule_id="d", actions=[Action("set_transaction_date", "2026-01-01")])
    out = apply_rules(
        {"date": "2026-12-30", "item": "滴滴", "category": "交通", "amount": -12}, [set_date]
    )
    assert out["transaction"]["date"] == "2026-01-01"

    conv = _rule(rule_id="w", actions=[Action("convert_withdrawal")])
    assert apply_rules({"item": "滴滴", "category": "其他", "amount": 50}, [conv])["transaction"]["amount"] == -50
    dep = _rule(rule_id="p", actions=[Action("convert_deposit")])
    assert apply_rules({"item": "滴滴", "category": "其他", "amount": -50}, [dep])["transaction"]["amount"] == 50


def test_normalize_actions_rejects_bad_amount_or_date() -> None:
    with pytest.raises(ValueError):
        normalize_actions([{"type": "set_amount", "value": "-5"}])
    with pytest.raises(ValueError):
        normalize_actions([{"type": "set_transaction_date", "value": "2026-13-40"}])
    with pytest.raises(ValueError):
        normalize_triggers([{"type": "date_before", "value": "not-a-date"}])
    # 无参数动作不需要 value
    assert normalize_actions([{"type": "clear_category"}]) == [{"type": "clear_category", "value": ""}]


@pytest.mark.asyncio
async def test_ledger_rule_history_test_endpoint(client) -> None:
    await db.execute("DELETE FROM transactions")
    await db.add_transaction("2026-12-29", "滴滴快车", "其他", -32)
    await db.add_transaction("2026-12-29", "超市", "其他", -60)
    resp = await client.post(
        "/api/ledger-rules",
        json={
            "name": "历史试跑",
            "enabled": False,
            "triggers": [{"type": "description_contains", "value": "滴滴"}],
            "actions": [{"type": "set_category", "value": "交通"}],
        },
    )
    assert resp.status_code == 200, resp.text
    rule_id = resp.json()["rule"]["rule_id"]
    res = await client.post(f"/api/ledger-rules/{rule_id}/test", json={"limit": 10})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True and body["matched"] == 1
    hit = body["matches"][0]
    assert hit["item"] == "滴滴快车" and hit["after"]["category"] == "交通"


# ---------------------------------------------------------------------------
# 备注 / 标签 触发与动作（对标 Firefly notes_* / tag_* / set_notes / add_tag 等）
# ---------------------------------------------------------------------------


def test_notes_and_tag_triggers() -> None:
    rule = _rule(
        triggers=[Trigger("notes_contains", "报销"), Trigger("tag_is", "出差")],
        actions=[Action("set_category", "差旅")],
    )
    tx = {
        "item": "打车",
        "category": "其他",
        "amount": -30,
        "note": "打车去机场 报销用",
        "tags": "出差,客户",
    }
    assert apply_rules(tx, [rule])["transaction"]["category"] == "差旅"
    tx2 = dict(tx, tags="客户")
    assert apply_rules(tx2, [rule])["hits"] == []
    tx3 = dict(tx, tags="客户", note="打车去机场")
    assert apply_rules(tx3, [rule])["hits"] == []


def test_note_and_tag_actions() -> None:
    r1 = _rule(rule_id="n", actions=[Action("set_note", "打车报销")])
    out = apply_rules({"item": "滴滴", "category": "其他", "amount": -20, "note": "", "tags": ""}, [r1])
    assert out["transaction"]["note"] == "打车报销"

    r2 = _rule(rule_id="t", actions=[Action("add_tag", "出差"), Action("add_tag", "客户")])
    out = apply_rules({"item": "滴滴", "category": "其他", "amount": -20, "tags": "出差"}, [r2])
    assert out["transaction"]["tags"] == "出差,客户"

    r3 = _rule(rule_id="u", actions=[Action("remove_tag", "出差")])
    out = apply_rules({"item": "滴滴", "category": "其他", "amount": -20, "tags": "出差,客户"}, [r3])
    assert out["transaction"]["tags"] == "客户"

    r4 = _rule(rule_id="v", actions=[Action("remove_all_tags")])
    out = apply_rules({"item": "滴滴", "category": "其他", "amount": -20, "tags": "出差,客户"}, [r4])
    assert out["transaction"]["tags"] == ""

    r5 = _rule(rule_id="w", actions=[Action("clear_note")])
    out = apply_rules({"item": "滴滴", "category": "其他", "amount": -20, "note": "旧备注"}, [r5])
    assert out["transaction"]["note"] == ""


def test_tag_action_validation() -> None:
    with pytest.raises(ValueError):
        normalize_actions([{"type": "add_tag", "value": "a,b"}])
    with pytest.raises(ValueError):
        normalize_actions([{"type": "set_note", "value": "x" * 301}])
    assert normalize_actions([{"type": "remove_all_tags"}]) == [{"type": "remove_all_tags", "value": ""}]


@pytest.mark.asyncio
async def test_rule_sets_tags_and_category_on_add(client) -> None:
    await db.execute("DELETE FROM transactions")
    resp = await client.post(
        "/api/ledger-rules",
        json={
            "name": "报销标记",
            "triggers": [{"type": "notes_contains", "value": "报销"}],
            "actions": [{"type": "add_tag", "value": "报销"}, {"type": "set_category", "value": "报销"}],
        },
    )
    assert resp.status_code == 200, resp.text
    out = await db.add_transaction("2026-12-02", "打车", "其他", -40, note="打车去客户现场 报销")
    row = (await db.fetch_all("SELECT * FROM transactions WHERE id=?", (out["id"],)))[0]
    assert row["category"] == "报销"
    assert row["tags"] == "报销"
