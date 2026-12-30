"""B-01d 报表口径与备份：外币流水按基准币汇总；导出/恢复含币种/汇率；旧备份兼容。"""

from __future__ import annotations

import pytest

from app import db
from app.tz import today_cn

cur = db.currency


async def test_dashboard_expense_uses_base_amount(client) -> None:
    """仪表盘本月支出按基准币汇总：USD 5 @7.1 应计 35.5 而不是 5。"""
    before = (await client.get("/api/dashboard")).json()["cashflow"]["expense"]
    today = today_cn().isoformat()
    await cur.upsert_rate("USD", "CNY", 7.1, date=today)
    r = await client.post(
        "/api/transactions",
        json={"date": today, "item": "外币咖啡", "category": "餐饮", "amount": -5, "currency": "USD"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == pytest.approx(-35.5)
    after = (await client.get("/api/dashboard")).json()["cashflow"]["expense"]
    assert after - before == pytest.approx(35.5, abs=0.01)


async def test_monthly_trend_uses_base_amount(temp_db) -> None:
    await cur.upsert_rate("USD", "CNY", 7.1, date="2026-12-01")
    await db.add_transaction("2026-12-01", "外币午餐", "餐饮", -10, currency="USD")
    txs = await db.list_transactions_by_month("2026-12")
    assert any(t["item"] == "外币午餐" and t["amount"] == pytest.approx(-71.0) for t in txs)
    trend = await db.monthly_trend(months=120)
    dec = next(m for m in trend if m["month"] == "2026-12")
    # 2026-12 流水里包含这笔 -71（基准币）
    dec_exp = sum(-t["amount"] for t in txs if t["amount"] < 0)
    assert dec["expense"] == pytest.approx(dec_exp)


async def test_export_import_currency_roundtrip(temp_db) -> None:
    await cur.upsert_currency("XYZ", "测试币", "X", 2)
    await cur.upsert_rate("USD", "CNY", 7.1, date="2026-12-01")
    await cur.upsert_rate("XYZ", "CNY", 2.5, date="2026-12-01")
    ins = await db.add_transaction("2026-12-01", "外币咖啡", "餐饮", -5, currency="USD")
    assert ins["amount"] == pytest.approx(-35.5)

    data = await db.export_data()
    assert data.get("currencies") and data.get("exchange_rates")
    assert any(c["code"] == "XYZ" for c in data["currencies"])
    assert any(r["base"] == "USD" and r["quote"] == "CNY" for r in data["exchange_rates"])

    # 破坏现场：删掉汇率、改掉流水币种字段
    conn = await db._conn()
    await conn.execute("DELETE FROM exchange_rates WHERE base IN ('USD','XYZ')")
    await conn.execute("DELETE FROM currencies WHERE code='XYZ'")
    await conn.execute(
        "UPDATE transactions SET currency='', orig_amount=NULL, fx_rate=1 WHERE item='外币咖啡'"
    )
    await conn.commit()

    counts = await db.import_backup(data)
    assert counts.get("transactions") == len(data["transactions"])
    assert counts.get("exchange_rates") == len(data["exchange_rates"])
    assert counts.get("currencies") == len(data["currencies"])

    tx = next(t for t in await db.list_transactions() if t["item"] == "外币咖啡")
    assert tx["currency"] == "USD" and tx["orig_amount"] == pytest.approx(-5.0)
    assert tx["amount"] == pytest.approx(-35.5) and tx["fx_rate"] == pytest.approx(7.1)
    assert await cur.get_currency("XYZ") is not None
    assert await cur.get_rate("USD", "CNY", "2026-12-01") == pytest.approx(7.1)
    assert await cur.get_rate("XYZ", "CNY", "2026-12-01") == pytest.approx(2.5)


async def test_currency_base_restored_and_validated(temp_db) -> None:
    data = await db.export_data()
    data["settings"]["currency_base"] = "USD"
    await db.import_backup(data)
    assert await cur.get_base_currency() == "USD"

    # 非法/未知币种不写回（保持原值）
    data2 = await db.export_data()
    data2["settings"]["currency_base"] = "ZZZ"
    await db.import_backup(data2)
    assert await cur.get_base_currency() == "USD"


async def test_old_backup_without_currency_fields_restores(temp_db) -> None:
    """旧格式备份（无 currencies/exchange_rates、流水无币种列、设置无 currency_base）仍能恢复。"""
    data = await db.export_data()
    data.pop("currencies", None)
    data.pop("exchange_rates", None)
    data["settings"].pop("currency_base", None)
    old_txs = []
    for t in data["transactions"]:
        r = dict(t)
        for k in ("currency", "orig_amount", "fx_rate", "note", "tags", "reconciled"):
            r.pop(k, None)
        old_txs.append(r)
    data["transactions"] = old_txs

    counts = await db.import_backup(data)
    assert counts.get("transactions") == len(old_txs)
    assert "exchange_rates" not in counts
    rows = await db.list_transactions()
    assert len(rows) == len(old_txs)
    assert all("currency" in t and t["fx_rate"] in (1, 1.0) for t in rows)
    assert await cur.get_base_currency() == "CNY"

async def test_tx_write_invalidates_dashboard_cache(client) -> None:
    """B-01d 顺带真 bug：POST/PUT/DELETE /api/transactions 旧实现没清仪表盘缓存
    → 刚记的一笔/刚改的金额/刚删的流水在 /api/dashboard 里最多 10s 看不见。"""
    today = today_cn().isoformat()
    d0 = (await client.get("/api/dashboard")).json()
    base_expense = d0["cashflow"]["expense"]

    r = await client.post(
        "/api/transactions",
        json={"date": today, "item": "缓存测试", "category": "餐饮", "amount": -12.0},
    )
    assert r.status_code == 200, r.text
    tx_id = r.json()["id"]
    d1 = (await client.get("/api/dashboard")).json()
    assert d1["cashflow"]["expense"] - base_expense == pytest.approx(12.0, abs=0.01)

    r = await client.put(f"/api/transactions/{tx_id}", json={"amount": -20.0})
    assert r.status_code == 200, r.text
    d2 = (await client.get("/api/dashboard")).json()
    assert d2["cashflow"]["expense"] - base_expense == pytest.approx(20.0, abs=0.01)

    await client.delete(f"/api/transactions/{tx_id}")
    d3 = (await client.get("/api/dashboard")).json()
    assert d3["cashflow"]["expense"] == pytest.approx(base_expense, abs=0.01)
