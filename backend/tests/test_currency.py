"""B-01a 多币种数据层：币种字典、历史汇率、换算、基准币种切换（重算/缺汇率拒绝）。"""

from __future__ import annotations

import pytest

from app import db

cur = db.currency


async def _clear_tx() -> None:
    """清掉 reset_to_seed 种下的示例流水，换算出可精确断言的干净账本。"""
    for t in await db.list_transactions():
        await db.delete_transaction(t["id"])
    assert await db.list_transactions() == []


async def test_currency_tables_and_defaults(temp_db) -> None:
    codes = {c["code"] for c in await cur.list_currencies()}
    assert {"CNY", "USD", "EUR", "JPY", "HKD", "GBP"} <= codes
    jpy = await cur.get_currency("jpy")
    assert jpy is not None and jpy["minor_unit"] == 0
    assert await cur.get_base_currency() == "CNY"
    assert (await db.get_settings())["currency_base"] == "CNY"

    # 流水表补列（currency / orig_amount / fx_rate）
    cols = {r["name"] for r in await db.fetch_all("PRAGMA table_info(transactions)")}
    assert {"currency", "orig_amount", "fx_rate"} <= cols


async def test_upsert_rate_validation(temp_db) -> None:
    with pytest.raises(ValueError):
        await cur.upsert_rate("CNY", "CNY", 1.0)
    with pytest.raises(ValueError):
        await cur.upsert_rate("CN", "USD", 1.0)
    with pytest.raises(ValueError):
        await cur.upsert_rate("CNY", "USD", -1.0)
    with pytest.raises(ValueError):
        await cur.upsert_rate("CNY", "USD", float("nan"))
    with pytest.raises(ValueError):
        await cur.upsert_rate("CNY", "USD", 0.14, date="2026-13-40")
    with pytest.raises(ValueError):
        await cur.upsert_rate("CNY", "ZZZ", 0.14)

    r = await cur.upsert_rate("cny", "usd", 0.14, date="2026-12-01")
    assert r["ok"] and r["base"] == "CNY" and r["quote"] == "USD"
    # 同日同方向覆盖（UPSERT），不产生重复行
    await cur.upsert_rate("CNY", "USD", 0.15, date="2026-12-01")
    rows = [x for x in await cur.list_rates() if x["base"] == "CNY" and x["quote"] == "USD"]
    assert len(rows) == 1 and rows[0]["rate"] == 0.15


async def test_rate_lookup_direct_reverse_pivot_date(temp_db) -> None:
    await cur.upsert_rate("CNY", "USD", 0.14, date="2026-12-01")
    await cur.upsert_rate("CNY", "USD", 0.15, date="2026-12-10")
    await cur.upsert_rate("CNY", "JPY", 21.0, date="2026-12-01")

    # 生效日 <= date 的最近一条
    assert await cur.get_rate("CNY", "USD", "2026-12-01") == pytest.approx(0.14)
    assert await cur.get_rate("CNY", "USD", "2026-12-05") == pytest.approx(0.14)
    assert await cur.get_rate("CNY", "USD", "2026-12-10") == pytest.approx(0.15)
    # 反向
    assert await cur.get_rate("USD", "CNY", "2026-12-05") == pytest.approx(1 / 0.14)
    # 三角：USD → JPY 经 CNY
    assert await cur.get_rate("USD", "JPY", "2026-12-05") == pytest.approx((1 / 0.14) * 21.0)
    # 日期之前没有汇率 → 抛 RateNotFound（不静默 1:1）
    with pytest.raises(cur.RateNotFound):
        await cur.get_rate("CNY", "USD", "2026-11-30")
    assert await cur.try_get_rate("USD", "EUR", "2026-12-05") is None
    assert await cur.get_rate("USD", "USD") == 1.0

    assert await cur.convert(100, "USD", "CNY", "2026-12-05") == pytest.approx(714.29, abs=0.01)


async def test_latest_rates_and_delete(temp_db) -> None:
    await cur.upsert_rate("CNY", "USD", 0.14, date="2026-12-01")
    await cur.upsert_rate("CNY", "USD", 0.15, date="2026-12-10")
    await cur.upsert_rate("CNY", "JPY", 21.0, date="2026-12-01")
    latest = await cur.latest_rates()
    by_pair = {(x["base"], x["quote"]): x for x in latest}
    assert len(latest) == 2
    assert by_pair[("CNY", "USD")]["rate"] == 0.15
    assert by_pair[("CNY", "USD")]["date"] == "2026-12-10"

    rid = by_pair[("CNY", "JPY")]["id"]
    assert (await cur.delete_rate(rid))["deleted"] == 1
    assert (await cur.delete_rate(999999))["deleted"] == 0


async def test_set_base_currency_without_tx(temp_db) -> None:
    await _clear_tx()
    r = await cur.set_base_currency("usd")
    assert r["ok"] and r["base"] == "USD" and r["reconverted"] == 0
    assert await cur.get_base_currency() == "USD"
    with pytest.raises(ValueError):
        await cur.set_base_currency("XXX")


async def test_set_base_currency_reconverts_and_requires_rates(temp_db) -> None:
    await _clear_tx()
    await db.add_transaction("2026-12-01", "午餐", "餐饮", -50)

    # 没汇率：整体拒绝，基准币不变
    with pytest.raises(cur.RateNotFound) as ei:
        await cur.set_base_currency("USD")
    assert "CNY→USD" in str(ei.value) and "2026-12-01" in str(ei.value)
    assert await cur.get_base_currency() == "CNY"
    rows = await db.list_transactions()
    assert rows[0]["amount"] == -50

    # 录好汇率后再切：金额按汇率重算，原始币种/原始金额保留
    await cur.upsert_rate("CNY", "USD", 0.14, date="2026-12-01")
    r = await cur.set_base_currency("USD")
    assert r["ok"] and r["base"] == "USD" and r["reconverted"] == 1
    tx = (await db.list_transactions())[0]
    assert tx["amount"] == pytest.approx(-7.0)
    assert tx["currency"] == "CNY"
    assert tx["orig_amount"] == pytest.approx(-50.0)
    assert tx["fx_rate"] == pytest.approx(0.14)

    # 切回 CNY：原始币种就是 CNY，直接还原，不依赖汇率
    r2 = await cur.set_base_currency("CNY")
    assert r2["ok"] and r2["base"] == "CNY"
    tx2 = (await db.list_transactions())[0]
    assert tx2["amount"] == pytest.approx(-50.0)
    assert tx2["orig_amount"] == pytest.approx(-50.0)
    assert tx2["fx_rate"] == pytest.approx(1.0)


async def test_switch_base_to_third_currency(temp_db) -> None:
    await _clear_tx()
    await db.add_transaction("2026-12-01", "午餐", "餐饮", -50)
    await cur.upsert_rate("CNY", "JPY", 21.0, date="2026-12-01")
    r = await cur.set_base_currency("JPY")
    assert r["ok"] and r["base"] == "JPY"
    tx = (await db.list_transactions())[0]
    assert tx["amount"] == pytest.approx(-1050.0)
    assert tx["currency"] == "CNY" and tx["orig_amount"] == pytest.approx(-50.0)
    assert tx["fx_rate"] == pytest.approx(21.0)

    # 新基准币下三角换算：USD→JPY 需经 JPY 基准？先录 USD 汇率，验证 CNY→JPY 直连仍在
    assert await cur.get_rate("CNY", "JPY", "2026-12-05") == pytest.approx(21.0)

    await cur.set_base_currency("CNY")
    tx3 = (await db.list_transactions())[0]
    assert tx3["amount"] == pytest.approx(-50.0)