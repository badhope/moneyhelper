"""D-07 版式文本解析（对标 Docling / MinerU / PaddleOCR 后处理）。"""

from __future__ import annotations

import pytest
from app import auth, db
from app.calculations.text_tables import (
    parse_fixed_width_table,
    parse_markdown_table,
    parse_receipt_text,
    parse_tables_auto,
)

FW = """名称    数量    单价    金额
苹果    3       4.50    13.50
牛奶    2       6.00    12.00
-----  ------  ------  ------
"""
MD = """| 日期 | 项目 | 金额 |
|---|---:|---:|
| 2026-12-01 | 咖啡 | 36.00 |
| 2026-12-02 | 面包 | 12.50 |
"""
RECEIPT = """XX便利店
日期：2026-12-01 14:30
拿铁咖啡 x2 36.00
吐司 12.50
合计：48.50
"""


def test_fixed_width_table() -> None:
    out = parse_fixed_width_table(FW)
    assert out["columns"] == ["名称", "数量", "单价", "金额"]
    assert out["count"] == 2 and out["warnings"] == []
    assert out["rows"][0] == {"名称": "苹果", "数量": "3", "单价": "4.50", "金额": "13.50"}
    assert out["rows"][1]["金额"] == "12.00"

    # 显式列名 + 列不足补空 + 列超出并最后一列
    explicit = parse_fixed_width_table("A  1\nB  2  3", columns=["k", "v"])
    assert explicit["rows"] == [{"k": "A", "v": "1"}, {"k": "B", "v": "2 3"}]
    assert explicit["warnings"] and "并入最后一列" in explicit["warnings"][0]
    short = parse_fixed_width_table("只有一列", columns=["a", "b"])
    assert short["rows"] == [{"a": "只有一列", "b": ""}]
    assert parse_fixed_width_table("   \n----\n")["count"] == 0


def test_markdown_and_auto_dispatch() -> None:
    md = parse_markdown_table(MD)
    assert md["columns"] == ["日期", "项目", "金额"] and md["count"] == 2
    assert md["rows"][1] == {"日期": "2026-12-02", "项目": "面包", "金额": "12.50"}
    # 列数不齐告警
    bad = parse_markdown_table("| a | b |\n|---|---|\n| 1 |\n| 2 | 3 | 4 |")
    assert bad["count"] == 2 and len(bad["warnings"]) == 2
    assert bad["rows"][1] == {"a": "2", "b": "3"}
    assert parse_markdown_table("没有表格")["count"] == 0

    auto_md = parse_tables_auto(MD)
    assert auto_md["format"] == "markdown" and auto_md["count"] == 2
    auto_fw = parse_tables_auto(FW)
    assert auto_fw["format"] == "fixed_width" and auto_fw["tables"][0]["count"] == 2
    assert parse_tables_auto("纯文本没有表格").get("format") == "none"


def test_receipt_parse() -> None:
    out = parse_receipt_text(RECEIPT)
    assert out["merchant"] == "XX便利店"
    assert out["date"] == "2026-12-01" and out["currency"] == "CNY"
    assert out["total"] == 48.5 and out["items_total"] == 48.5
    assert out["confidence"] == "high" and out["warnings"] == []
    assert out["items"] == [
        {"name": "拿铁咖啡", "amount": 36.0, "qty": 2, "unit_price": 18.0},
        {"name": "吐司", "amount": 12.5},
    ]
    # 明细与合计不一致 → medium + 警告
    mismatch = parse_receipt_text("小店\n日期 12月3日\n咖啡 30.00\n合计：35.00\n")
    assert mismatch["date"] == "12-03" and mismatch["total"] == 35.0
    assert mismatch["confidence"] == "medium" and "相差 5.00" in mismatch["warnings"][0]
    # 只有合计 → medium；什么都没有 → low
    only_total = parse_receipt_text("总计 20 元")
    assert only_total["total"] == 20.0 and only_total["confidence"] == "medium"
    empty = parse_receipt_text("随便一行字")
    assert empty["confidence"] == "low" and empty["merchant"] == "随便一行字"
    assert "未识别到合计金额" in empty["warnings"]
    with pytest.raises(ValueError):
        parse_receipt_text("  ")
    with pytest.raises(ValueError):
        parse_tables_auto(None)  # type: ignore[arg-type]


async def test_document_endpoints(client) -> None:
    uid = await db.user_create("tab-user", "pw-123456", "tab", "user")
    user = await db.user_get(uid)
    assert user is not None
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}
    assert (await client.post("/api/finance/document-tables", json={"text": FW})).status_code == 401

    r = await client.post("/api/finance/document-tables", json={"text": FW}, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["format"] == "fixed_width" and d["count"] == 2
    assert d["tables"][0]["columns"] == ["名称", "数量", "单价", "金额"]
    r = await client.post("/api/finance/document-tables", json={"text": MD}, headers=h)
    assert r.status_code == 200 and r.json()["format"] == "markdown"
    r = await client.post("/api/finance/document-tables", json={"text": ""}, headers=h)
    assert r.status_code == 400

    r = await client.post("/api/finance/receipt-parse", json={"text": RECEIPT}, headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["total"] == 48.5 and out["confidence"] == "high"
    assert len(out["items"]) == 2
    r = await client.post("/api/finance/receipt-parse", json={"text": "  "}, headers=h)
    assert r.status_code == 400
