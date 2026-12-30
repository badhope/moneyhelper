"""B-01c 多币种 API：/api/currency*（总览、加币种、基准币切换 409/200、汇率增删、联网刷新）。"""

from __future__ import annotations

import pytest

from app import db

cur = db.currency


async def _clear_tx() -> None:
    for t in await db.list_transactions():
        await db.delete_transaction(t["id"])


async def test_currency_overview_and_add_currency(client) -> None:
    r = await client.get("/api/currency")
    assert r.status_code == 200
    d = r.json()
    assert d["base"] == "CNY"
    codes = {c["code"] for c in d["currencies"]}
    assert {"CNY", "USD", "EUR", "JPY"} <= codes
    assert d["latest_rates"] == []

    assert (await client.post("/api/currency", json={"code": "ab", "name": "x"})).status_code == 400
    assert (await client.post("/api/currency", json={"code": "XYZ", "name": ""})).status_code == 400
    r = await client.post(
        "/api/currency", json={"code": "xyz", "name": "测试币", "symbol": "X", "minor_unit": 2}
    )
    assert r.status_code == 200 and r.json()["code"] == "XYZ"
    codes = {c["code"] for c in (await client.get("/api/currency")).json()["currencies"]}
    assert "XYZ" in codes


async def test_rates_crud_and_validation(client) -> None:
    r = await client.post(
        "/api/currency/rates",
        json={"base": "usd", "quote": "cny", "rate": 7.1, "date": "2026-12-01"},
    )
    assert r.status_code == 200 and r.json()["base"] == "USD" and r.json()["rate"] == 7.1

    for bad in (
        {"base": "USD", "quote": "USD", "rate": 1},
        {"base": "USD", "quote": "CNY", "rate": -1},
        {"base": "USD", "quote": "CNY", "rate": "abc"},
        {"base": "USD", "quote": "CNY", "rate": 7, "date": "2026-13-40"},
        {"base": "USD", "quote": "ZZZ", "rate": 7},
    ):
        rb = await client.post("/api/currency/rates", json=bad)
        assert rb.status_code == 400, (bad, rb.status_code)

    d = (await client.get("/api/currency")).json()
    assert len(d["latest_rates"]) == 1 and d["latest_rates"][0]["quote"] == "CNY"
    assert d["rates"][0]["source"] == "manual"

    rid = d["latest_rates"][0]["id"]
    assert (await client.delete(f"/api/currency/rates/{rid}")).json()["deleted"] == 1
    assert (await client.delete("/api/currency/rates/999999")).json()["deleted"] == 0
    assert (await client.get("/api/currency")).json()["latest_rates"] == []


async def test_put_base_currency_conflict_then_ok(client) -> None:
    await _clear_tx()
    await db.add_transaction("2026-12-01", "午餐", "餐饮", -50)

    r = await client.put("/api/currency/base", json={})
    assert r.status_code == 400
    r = await client.put("/api/currency/base", json={"code": "XXX"})
    assert r.status_code == 400

    # 缺汇率：409 + 可读列出缺哪条，基准币不变
    r = await client.put("/api/currency/base", json={"code": "USD"})
    assert r.status_code == 409 and "CNY→USD" in r.json()["error"]
    assert (await client.get("/api/currency")).json()["base"] == "CNY"

    await cur.upsert_rate("CNY", "USD", 0.14, date="2026-12-01")
    r = await client.put("/api/currency/base", json={"code": "USD"})
    assert r.status_code == 200 and r.json()["base"] == "USD" and r.json()["reconverted"] == 1
    assert (await client.get("/api/currency")).json()["base"] == "USD"
    rows = await db.list_transactions()
    assert rows[0]["amount"] == pytest.approx(-7.0)
    assert rows[0]["currency"] == "CNY" and rows[0]["orig_amount"] == pytest.approx(-50.0)

    # 切回 CNY：原币种就是 CNY，不需要汇率
    r = await client.put("/api/currency/base", json={"code": "CNY"})
    assert r.status_code == 200 and r.json()["base"] == "CNY"
    assert (await db.list_transactions())[0]["amount"] == pytest.approx(-50.0)


async def test_refresh_rates_ok_and_failure(client, monkeypatch) -> None:
    import app.routes.currency as rc

    async def fake_fetch(base: str):
        assert base == "CNY"
        return "2026-12-30", {"USD": 0.14, "EUR": 0.13, "ZZZ": 9.9}

    monkeypatch.setattr(rc, "_fetch_remote_rates", fake_fetch)
    r = await client.post("/api/currency/rates/refresh", json={})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] and d["base"] == "CNY" and d["date"] == "2026-12-30"
    assert d["updated"] == 2 and d["skipped"] == ["ZZZ"]
    latest = (await client.get("/api/currency")).json()["latest_rates"]
    pairs = {(x["base"], x["quote"]): x for x in latest}
    assert pairs[("CNY", "USD")]["rate"] == 0.14
    assert pairs[("CNY", "USD")]["source"] == "refresh"
    assert pairs[("CNY", "EUR")]["date"] == "2026-12-30"

    async def boom(base: str):
        raise RuntimeError("network unreachable")

    monkeypatch.setattr(rc, "_fetch_remote_rates", boom)
    r2 = await client.post("/api/currency/rates/refresh", json={})
    assert r2.status_code == 502
    assert "联网刷新汇率失败" in r2.json()["error"] and "手动录入" in r2.json()["error"]