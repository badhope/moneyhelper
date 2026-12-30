"""Webhook（对标 Firefly III Webhook）：事件匹配 / 签名 / 入队投递 / 重试 / API。"""

from __future__ import annotations

import httpx
import pytest
from app import db
from app.webhooks import build_payload, event_matches, normalize_events, sign_payload


def test_event_matching_and_normalize() -> None:
    assert event_matches("any", "store_transaction")
    assert event_matches("store_transaction,update_budget", "update_budget")
    assert not event_matches("store_transaction", "destroy_transaction")
    assert normalize_events(["Store_Transaction", "update_budget"]) == "store_transaction,update_budget"
    assert normalize_events("any,store_budget") == "any"
    with pytest.raises(ValueError):
        normalize_events("bogus")


def test_payload_and_signature() -> None:
    p = build_payload("store_transaction", {"id": 1}, uuid_hex="abc")
    assert p == {"uuid": "abc", "trigger": "store_transaction", "version": "v1", "content": {"id": 1}}
    sig = sign_payload("secret", b'{"a":1}')
    assert sig.startswith("sha256=") and len(sig) == 7 + 64
    assert sign_payload("", b"x") == ""


async def _clean() -> None:
    await db.execute("DELETE FROM webhooks")
    await db.execute("DELETE FROM webhook_deliveries")
    await db.execute("DELETE FROM transactions")


@pytest.mark.asyncio
async def test_webhook_end_to_end_delivers_and_signs(client) -> None:
    await _clean()
    resp = await client.post(
        "/api/webhooks",
        json={
            "title": "记账回调",
            "url": "https://example.test/hook",
            "events": ["store_transaction"],
            "secret": "s3cret",
        },
    )
    assert resp.status_code == 200, resp.text
    wid = resp.json()["webhook"]["id"]

    out = await db.add_transaction("2026-12-01", "咖啡", "餐饮", -28)
    assert out["ok"]
    rows = await db.fetch_all("SELECT * FROM webhook_deliveries WHERE webhook_id=?", (wid,))
    assert len(rows) == 1
    assert rows[0]["status"] == "pending" and rows[0]["event"] == "store_transaction"

    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = request.content
        return httpx.Response(200, json={"ok": True})

    summary = await db.process_pending_webhooks(transport=httpx.MockTransport(handler))
    assert summary["success"] == 1
    assert seen["url"] == "https://example.test/hook"
    assert seen["headers"].get("x-moneyhelper-event") == "store_transaction"
    assert seen["headers"].get("x-moneyhelper-signature") == sign_payload("s3cret", seen["body"])

    row = (await db.fetch_all("SELECT * FROM webhook_deliveries WHERE webhook_id=?", (wid,)))[0]
    assert row["status"] == "success" and row["attempts"] == 1 and row["http_status"] == 200


@pytest.mark.asyncio
async def test_webhook_retry_then_failed(client) -> None:
    await _clean()
    ok = await client.post("/api/webhooks", json={"url": "https://example.test/fail", "events": "any"})
    wid = ok.json()["webhook"]["id"]
    await db.add_transaction("2026-12-02", "打车", "交通", -20)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    transport = httpx.MockTransport(handler)
    await db.process_pending_webhooks(transport=transport)  # attempts=1 → pending
    await db.process_pending_webhooks(transport=transport)  # attempts=2 → pending
    row = (await db.fetch_all("SELECT * FROM webhook_deliveries WHERE webhook_id=?", (wid,)))[0]
    assert row["status"] == "pending" and row["attempts"] == 2
    await db.process_pending_webhooks(transport=transport)  # attempts=3 → failed
    row = (await db.fetch_all("SELECT * FROM webhook_deliveries WHERE webhook_id=?", (wid,)))[0]
    assert row["status"] == "failed" and row["attempts"] == 3 and row["last_error"] == "HTTP 500"


@pytest.mark.asyncio
async def test_webhook_event_filter_and_budget_event(client) -> None:
    await _clean()
    ok = await client.post("/api/webhooks", json={"url": "https://example.test/budget", "events": "update_budget"})
    wid = ok.json()["webhook"]["id"]

    await db.add_transaction("2026-12-03", "午饭", "餐饮", -30)  # 不是订阅事件 → 不入队
    assert await db.fetch_all("SELECT * FROM webhook_deliveries WHERE webhook_id=?", (wid,)) == []

    r = await client.put(
        "/api/budgets",
        json={"month": "2026-12", "budgets": [{"category": "__total", "amount": 100}]},
    )
    assert r.status_code == 200
    rows = await db.fetch_all("SELECT * FROM webhook_deliveries WHERE webhook_id=?", (wid,))
    assert len(rows) == 1 and rows[0]["event"] == "update_budget"


@pytest.mark.asyncio
async def test_webhook_validation_test_endpoint_and_delete(client, monkeypatch) -> None:
    await _clean()
    bad = await client.post("/api/webhooks", json={"url": "ftp://x"})
    assert bad.status_code == 400
    bad2 = await client.post("/api/webhooks", json={"url": "https://example.test/x", "events": "bogus"})
    assert bad2.status_code == 400

    ok = await client.post("/api/webhooks", json={"url": "https://example.test/t", "events": "any"})
    wid = ok.json()["webhook"]["id"]

    class _FakeResp:
        status_code = 200

    class _FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, content=None, headers=None):
            return _FakeResp()

    monkeypatch.setattr("app.db.webhooks.httpx.AsyncClient", _FakeClient)
    r = await client.post(f"/api/webhooks/{wid}/test")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["delivery"]["event"] == "test"
    assert body["delivery"]["status"] == "success"

    d = await client.delete(f"/api/webhooks/{wid}")
    assert d.status_code == 200
    assert (await client.get("/api/webhooks")).json()["count"] == 0