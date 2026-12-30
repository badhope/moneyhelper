"""B-01b 多币种记账接入：add/update/batch/API/nl-add 的币种换算与缺汇率拒绝。"""

from __future__ import annotations

import pytest
from app import db, nlparse
from app.nlparse_lexicon import detect_currency
from app.tz import today_cn

cur = db.currency


async def _clear_tx() -> None:
    for t in await db.list_transactions():
        await db.delete_transaction(t["id"])


# ---------- db 层 ----------


async def test_add_transaction_foreign_currency_converts(temp_db) -> None:
    await _clear_tx()
    await cur.upsert_rate("USD", "CNY", 7.1, date="2026-12-01")

    r = await db.add_transaction("2026-12-01", "咖啡", "餐饮", -5, currency="USD")
    assert r["currency"] == "USD"
    assert r["orig_amount"] == pytest.approx(-5.0)
    assert r["amount"] == pytest.approx(-35.5)
    assert r["fx_rate"] == pytest.approx(7.1)

    r2 = await db.add_transaction("2026-12-01", "午餐", "餐饮", -30)
    assert r2["currency"] == "CNY" and r2["orig_amount"] == pytest.approx(-30.0)
    assert r2["amount"] == pytest.approx(-30.0) and r2["fx_rate"] == 1.0

    rows = {t["item"]: t for t in await db.list_transactions()}
    assert rows["咖啡"]["amount"] == pytest.approx(-35.5)
    assert rows["咖啡"]["currency"] == "USD"
    assert rows["咖啡"]["orig_amount"] == pytest.approx(-5.0)
    assert rows["咖啡"]["fx_rate"] == pytest.approx(7.1)
    assert rows["午餐"]["currency"] == "CNY"


async def test_add_transaction_missing_rate_raises(temp_db) -> None:
    await _clear_tx()
    with pytest.raises(ValueError) as ei:
        await db.add_transaction("2026-12-02", "咖啡", "餐饮", -5, currency="USD")
    assert "缺少 2026-12-02 USD→CNY 汇率" in str(ei.value)
    assert await db.list_transactions() == []

    with pytest.raises(ValueError, match="未知币种"):
        await db.add_transaction("2026-12-02", "咖啡", "餐饮", -5, currency="GBX")
    with pytest.raises(ValueError, match="汇率"):
        await db.add_transaction("2026-12-02", "咖啡", "餐饮", -5, currency="USD", fx_rate=-1)

    # 显式 fx_rate 可不依赖当日汇率表
    r = await db.add_transaction("2026-12-02", "咖啡", "餐饮", -5, currency="USD", fx_rate=7.2)
    assert r["amount"] == pytest.approx(-36.0) and r["fx_rate"] == pytest.approx(7.2)


async def test_update_transaction_currency_paths(temp_db) -> None:
    await _clear_tx()
    await cur.upsert_rate("USD", "CNY", 7.1, date="2026-12-01")
    await cur.upsert_rate("USD", "CNY", 7.3, date="2026-12-05")
    await cur.upsert_rate("EUR", "CNY", 7.8, date="2026-12-01")

    r = await db.add_transaction("2026-12-01", "咖啡", "餐饮", -5, currency="USD")
    tx_id = r["id"]

    async def _get() -> dict:
        return (await db.list_transactions())[0]

    # ① 不传 currency 只改金额：按基准币金额改，原币金额按 fx 反推
    res = await db.update_transaction(tx_id, amount=-71.0)
    assert res["amount"] == pytest.approx(-71.0)
    tx = await _get()
    assert tx["currency"] == "USD" and tx["orig_amount"] == pytest.approx(-10.0)
    assert tx["fx_rate"] == pytest.approx(7.1)

    # ② 显式换币种：amount 视为原币金额，按当日汇率折算
    res2 = await db.update_transaction(tx_id, currency="EUR", amount=-10)
    assert res2["amount"] == pytest.approx(-78.0) and res2["currency"] == "EUR"
    tx = await _get()
    assert tx["orig_amount"] == pytest.approx(-10.0) and tx["fx_rate"] == pytest.approx(7.8)

    # ③ 只改日期（外币流水、不传 currency）：按新日期汇率重算基准币
    await cur.upsert_rate("EUR", "CNY", 7.85, date="2026-12-05")
    res3 = await db.update_transaction(tx_id, date="2026-12-05")
    assert res3["amount"] == pytest.approx(-78.5)
    tx = await _get()
    assert tx["date"] == "2026-12-05" and tx["fx_rate"] == pytest.approx(7.85)
    assert tx["currency"] == "EUR" and tx["orig_amount"] == pytest.approx(-10.0)

    # ③b 显式换币种（不传 amount）：沿用原币金额，按新币种当日汇率折算
    res4 = await db.update_transaction(tx_id, currency="USD")
    assert res4["amount"] == pytest.approx(-73.0) and res4["currency"] == "USD"
    tx = await _get()
    assert tx["fx_rate"] == pytest.approx(7.3) and tx["orig_amount"] == pytest.approx(-10.0)

    # ④ 改日期到早于任何汇率的日期：拒绝且有可读提示，数据不动
    with pytest.raises(ValueError, match="缺少 2026-11-20 USD→CNY 汇率"):
        await db.update_transaction(tx_id, date="2026-11-20")
    tx = await _get()
    assert tx["date"] == "2026-12-05" and tx["amount"] == pytest.approx(-73.0)

    # ⑤ 换回人民币：原样入账
    res5 = await db.update_transaction(tx_id, currency="CNY", amount=-50)
    assert res5["currency"] == "CNY" and res5["amount"] == pytest.approx(-50.0)
    tx = await _get()
    assert tx["orig_amount"] == pytest.approx(-50.0) and tx["fx_rate"] == 1.0


async def test_batch_atomic_with_currency(temp_db) -> None:
    await _clear_tx()
    await cur.upsert_rate("USD", "CNY", 7.1, date="2026-12-01")

    with pytest.raises(ValueError, match="第 2 条"):
        await db.add_transactions_batch(
            [
                {"date": "2026-12-01", "item": "咖啡", "category": "餐饮", "amount": -5, "currency": "USD"},
                {"date": "2026-12-01", "item": "鞋", "category": "购物", "amount": -100, "currency": "EUR"},
            ]
        )
    assert await db.list_transactions() == []  # 整批回滚，一条都不写

    out = await db.add_transactions_batch(
        [
            {"date": "2026-12-01", "item": "咖啡", "category": "餐饮", "amount": -5, "currency": "USD"},
            {"date": "2026-12-01", "item": "午餐", "category": "餐饮", "amount": -20},
        ]
    )
    assert len(out) == 2
    rows = {t["item"]: t for t in await db.list_transactions()}
    assert rows["咖啡"]["amount"] == pytest.approx(-35.5)
    assert rows["咖啡"]["currency"] == "USD"
    assert rows["午餐"]["amount"] == pytest.approx(-20.0)
    assert rows["午餐"]["currency"] == "CNY"


# ---------- API ----------


async def test_api_transactions_currency_roundtrip(client) -> None:
    body = {"date": "2030-01-05", "item": "咖啡", "category": "餐饮", "amount": -5, "currency": "USD"}
    r = await client.post("/api/transactions", json=body)
    assert r.status_code == 400 and "缺少 2030-01-05 USD→CNY 汇率" in r.json()["error"]

    await cur.upsert_rate("USD", "CNY", 7.1, date="2030-01-05")
    await cur.upsert_rate("EUR", "CNY", 7.8, date="2030-01-05")
    await cur.upsert_rate("EUR", "CNY", 7.9, date="2030-01-06")
    r = await client.post("/api/transactions", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["currency"] == "USD" and data["amount"] == pytest.approx(-35.5)
    tx_id = data["id"]

    rows = (await client.get("/api/transactions")).json()["transactions"]
    mine = next(t for t in rows if t["id"] == tx_id)
    assert mine["currency"] == "USD" and mine["orig_amount"] == pytest.approx(-5.0)
    assert mine["fx_rate"] == pytest.approx(7.1)

    # PUT 换币种
    r = await client.put(f"/api/transactions/{tx_id}", json={"currency": "EUR", "amount": -5})
    assert r.status_code == 200 and r.json()["amount"] == pytest.approx(-39.0)
    # PUT 改日期（外币按新日期汇率重算）
    r = await client.put(f"/api/transactions/{tx_id}", json={"date": "2030-01-06"})
    assert r.status_code == 200 and r.json()["amount"] == pytest.approx(-39.5)


async def test_nl_add_api_foreign_currency(client) -> None:
    today = today_cn().isoformat()
    await cur.upsert_rate("USD", "CNY", 7.1, date=today)

    r = await client.post("/api/nl-add", json={"text": "买咖啡 $5"})
    assert r.status_code == 200, r.text
    tx = r.json()["transaction"]
    assert tx["currency"] == "USD" and tx["amount"] == pytest.approx(-35.5)
    assert tx["orig_amount"] == pytest.approx(-5.0)

    r2 = await client.post("/api/nl-add", json={"text": "买手办 3000日元"})
    assert r2.status_code == 400 and "JPY→CNY" in r2.json()["error"]


# ---------- nlparse ----------


def test_nlparse_currency_detection() -> None:
    assert detect_currency("买咖啡 $5") == "USD"
    assert detect_currency("午餐 45") == ""
    assert detect_currency("100欧元 买鞋") == "EUR"
    assert detect_currency("¥100 午餐") == "CNY"

    p = nlparse.parse("买咖啡 $5")
    assert p is not None and p["amount"] == -5.0 and p["currency"] == "USD" and p["item"] == "咖啡"
    p2 = nlparse.parse("100 USD 买书")
    assert p2 is not None and p2["currency"] == "USD" and p2["amount"] == -100.0
    p3 = nlparse.parse("日元 5000 买手办")
    assert p3 is not None and p3["currency"] == "JPY" and p3["amount"] == -5000.0
    # 无币种特征不带 currency 键（旧返回形状不变）
    p4 = nlparse.parse("午餐 45")
    assert p4 is not None and "currency" not in p4

async def test_import_commit_currency_passthrough(client) -> None:
    today = today_cn().isoformat()
    await cur.upsert_rate("USD", "CNY", 7.1, date=today)
    r = await client.post(
        "/api/import/commit",
        json={
            "rows": [
                {"date": today, "item": "咖啡豆", "category": "餐饮", "amount": -5, "currency": "USD"},
                {"date": today, "item": "午餐", "category": "餐饮", "amount": -20},
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert len(r.json()["imported"]) == 2
    rows = (await client.get("/api/transactions")).json()["transactions"]
    usd = next(t for t in rows if t["item"] == "咖啡豆")
    assert usd["currency"] == "USD" and usd["amount"] == pytest.approx(-35.5)

    # 缺汇率的行整批拒绝：400 可读文案，且一条都不写
    before = len(rows)
    r2 = await client.post(
        "/api/import/commit",
        json={"rows": [{"date": "2031-02-02", "item": "鞋", "category": "购物", "amount": -10, "currency": "EUR"}]},
    )
    assert r2.status_code == 400 and "缺少 2031-02-02 EUR→CNY 汇率" in r2.json()["error"]
    rows2 = (await client.get("/api/transactions")).json()["transactions"]
    assert len(rows2) == before
