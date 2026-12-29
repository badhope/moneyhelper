"""订阅到期自动入账（对标 Firefly III Recurrence 自动生成交易）：到扣款日自动记流水，同月只记一次。"""

from __future__ import annotations

from datetime import date

import pytest
from app import db


async def _reset_subs() -> None:
    await db.execute("DELETE FROM subscriptions")
    await db.execute("DELETE FROM transactions")


@pytest.mark.asyncio
async def test_due_subscription_posts_transaction_once(temp_db) -> None:
    await _reset_subs()
    await db.add_subscription({"name": "Netflix", "monthly": 45.0, "due_day": "5", "auto_post": True})

    # 还没到扣款日：不记
    out = await db.post_due_subscriptions(as_of=date(2026, 12, 3))
    assert out["posted"] == 0

    # 到扣款日：记一笔
    out = await db.post_due_subscriptions(as_of=date(2026, 12, 5))
    assert out["posted"] == 1
    assert out["items"][0]["name"] == "Netflix"
    txs = await db.fetch_all(
        "SELECT * FROM transactions WHERE item=? AND category=?", ("Netflix", "订阅")
    )
    assert len(txs) == 1
    assert txs[0]["date"] == "2026-12-05"
    assert txs[0]["amount"] == -45.0

    # 同月再跑：不重复
    out = await db.post_due_subscriptions(as_of=date(2026, 12, 20))
    assert out["posted"] == 0
    txs = await db.fetch_all("SELECT * FROM transactions WHERE item=?", ("Netflix",))
    assert len(txs) == 1

    # 下个月：再记一笔
    out = await db.post_due_subscriptions(as_of=date(2027, 1, 5))
    assert out["posted"] == 1
    txs = await db.fetch_all("SELECT * FROM transactions WHERE item=?", ("Netflix",))
    assert len(txs) == 2


@pytest.mark.asyncio
async def test_auto_post_skips_manual_duplicate(temp_db) -> None:
    await _reset_subs()
    await db.add_subscription(
        {"name": "Spotify", "monthly": 15.0, "due_day": "8", "auto_post": True}
    )
    await db.add_transaction("2026-12-08", "Spotify", "娱乐", -15.0)
    out = await db.post_due_subscriptions(as_of=date(2026, 12, 8))
    assert out["posted"] == 0 and out["skipped"] == 1
    txs = await db.fetch_all("SELECT * FROM transactions WHERE item=?", ("Spotify",))
    assert len(txs) == 1


@pytest.mark.asyncio
async def test_auto_post_off_by_default_and_clamps_month_end(temp_db) -> None:
    await _reset_subs()
    await db.add_subscription({"name": "NoAuto", "monthly": 30.0, "due_day": "5"})
    out = await db.post_due_subscriptions(as_of=date(2026, 12, 31))
    assert out["posted"] == 0
    # 2 月只有 28 天：due_day=31 夹到 2 月 28 日
    await db.add_subscription(
        {"name": "EOM", "monthly": 10.0, "due_day": "31", "auto_post": True}
    )
    out = await db.post_due_subscriptions(as_of=date(2026, 2, 27))
    assert out["posted"] == 0
    out = await db.post_due_subscriptions(as_of=date(2026, 2, 28))
    assert out["posted"] == 1
    txs = await db.fetch_all("SELECT date FROM transactions WHERE item=?", ("EOM",))
    assert txs[0]["date"] == "2026-02-28"


@pytest.mark.asyncio
async def test_subscription_api_accepts_auto_post(client) -> None:
    await db.execute("DELETE FROM subscriptions")
    resp = await client.post(
        "/api/subscriptions",
        json={"name": "iCloud", "monthly": 21, "due_day": "10", "auto_post": True},
    )
    assert resp.status_code == 200, resp.text
    lst = (await client.get("/api/subscriptions")).json()["subscriptions"]
    row = next(s for s in lst if s["name"] == "iCloud")
    assert int(row["auto_post"]) == 1