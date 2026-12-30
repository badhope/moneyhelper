"""交易扩展字段（对标 Firefly III）：备注 note / 标签 tags / 对账标记 reconciled。"""

from __future__ import annotations

import pytest
from app import db
from app.txmeta import (
    add_tag,
    normalize_note,
    normalize_reconciled,
    normalize_tags,
    remove_tag,
    split_tags,
)


def test_note_normalization() -> None:
    assert normalize_note("  买菜   花了 30\n") == "买菜 花了 30"
    assert len(normalize_note("x" * 400)) == 300


def test_tags_normalization() -> None:
    assert split_tags("咖啡, 报销；咖啡 #日常") == ["咖啡", "报销", "日常"]
    assert normalize_tags(["A", "a", "b"]) == "a,b"
    assert normalize_tags("") == ""
    assert len(split_tags(",".join(str(i) for i in range(15)))) == 10


def test_tag_add_remove() -> None:
    assert add_tag("咖啡,报销", "出差") == "咖啡,报销,出差"
    assert add_tag("咖啡", "咖啡") == "咖啡"
    assert remove_tag("咖啡,报销", "咖啡") == "报销"
    assert normalize_reconciled("true") == 1 and normalize_reconciled("0") == 0


@pytest.mark.asyncio
async def test_transaction_note_tags_reconciled_roundtrip(client) -> None:
    await db.execute("DELETE FROM transactions")
    resp = await client.post(
        "/api/transactions",
        json={
            "date": "2026-12-01",
            "item": "咖啡",
            "category": "餐饮",
            "amount": -28,
            "note": "和同事下午茶",
            "tags": "咖啡, 社交",
            "reconciled": True,
        },
    )
    assert resp.status_code == 200, resp.text
    tx_id = resp.json()["id"]
    row = (await db.fetch_all("SELECT * FROM transactions WHERE id=?", (tx_id,)))[0]
    assert row["note"] == "和同事下午茶"
    assert row["tags"] == "咖啡,社交"
    assert row["reconciled"] == 1

    upd = await client.put(
        f"/api/transactions/{tx_id}",
        json={"note": "改成备注", "tags": ["报销"], "reconciled": False},
    )
    assert upd.status_code == 200, upd.text
    row = (await db.fetch_all("SELECT * FROM transactions WHERE id=?", (tx_id,)))[0]
    assert row["note"] == "改成备注"
    assert row["tags"] == "报销"
    assert row["reconciled"] == 0
