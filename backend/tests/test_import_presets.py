"""B-02 CSV 列映射预设与重复检测（对标 firefly-iii/data-importer）。

- 分隔符自动识别（, ; \\t |）；借贷分列（借方=支出 / 贷方=收入）；币种列；英文表头兜底；
- 文件内重复行只保留第一条并写 skip 原因；
- 疑似重复（与库里已有或同批重复）标 duplicate + 计数；提交导入默认跳过、on_duplicate=error 返回 409；
- 列映射预设（/api/import/presets）保存 / 列表 / 套用 / 删除。
"""

from __future__ import annotations

import pytest

from app import csvimport


def test_parse_csv_sniffs_delimiters() -> None:
    semi = "交易日期;金额;摘要\n2026-12-01;-12.5;午餐\n"
    p = csvimport.parse_csv(semi)
    assert p["delimiter"] == ";" and p["columns"] == ["交易日期", "金额", "摘要"]
    assert p["rows"][0] == ["2026-12-01", "-12.5", "午餐"]

    tab = "交易日期\t金额\t摘要\n2026-12-01\t-12.5\t午餐\n"
    assert csvimport.parse_csv(tab)["columns"] == ["交易日期", "金额", "摘要"]

    pipe = "date|amount|description\n2026-12-01|-12.5|lunch\n"
    p3 = csvimport.parse_csv(pipe)
    assert p3["delimiter"] == "|" and p3["columns"] == ["date", "amount", "description"]

    # 普通逗号 CSV 不受影响
    comma = "交易时间,金额,收/支,商品说明\n2026-12-01,-12.5,支出,午餐\n"
    p4 = csvimport.parse_csv(comma)
    assert p4["delimiter"] == "," and len(p4["columns"]) == 4


def test_detect_mapping_debit_credit_and_currency() -> None:
    cols = ["交易日期", "收入/支出", "支出", "收入", "币种", "摘要"]
    m = csvimport.detect_mapping(cols)
    assert m["date"] == 0
    assert m["type"] == 1  # 「收入/支出」是类型列，不能被当成收入/支出金额列
    assert m["debit"] == 2 and m["credit"] == 3
    assert m["amount"] == -1
    assert m["currency"] == 4
    assert m["desc"] == 5

    rows, skips = csvimport.build_rows(
        m,
        cols,
        [
            ["2026-12-01", "支出", "25.5", "", "人民币", "午餐"],
            ["2026-12-02", "收入", "", "1000", "人民币", "工资"],
            ["2026-12-03", "支出", "", "", "CNY", "空金额"],
        ],
        year_fill="2026-12",
    )
    assert [r["amount"] for r in rows] == [-25.5, 1000.0]
    assert rows[0]["currency"] == "CNY"
    assert skips == ["缺金额：空金额"]


def test_detect_mapping_english_headers() -> None:
    cols = ["Posting Date", "Amount", "Type", "Description", "Currency"]
    m = csvimport.detect_mapping(cols)
    assert m["date"] == 0 and m["amount"] == 1 and m["type"] == 2
    assert m["desc"] == 3 and m["currency"] == 4
    assert m["debit"] == -1 and m["credit"] == -1


def test_build_rows_split_currency_and_dup_lines() -> None:
    content = (
        "交易日期,支出,收入,币种,摘要\n"
        "2026-12-01,25.5,,CNY,午餐\n"
        "2026-12-01,25.5,,CNY,午餐\n"
        "2026-12-02,,100,USD,工资\n"
    )
    parsed = csvimport.parse_csv(content)
    m = csvimport.detect_mapping(parsed["columns"])
    rows, skips = csvimport.build_rows(m, parsed["columns"], parsed["rows"], year_fill="2026-12")
    assert len(rows) == 2
    assert rows[0]["amount"] == -25.5 and rows[0]["currency"] == "CNY"
    assert rows[1]["amount"] == 100.0 and rows[1]["currency"] == "USD"
    assert len(skips) == 1 and "文件内重复行" in skips[0] and "同第 2 行" in skips[0]

    # 关掉文件内去重：两条完全相同的行都保留（确实可能同一天买两杯一样的咖啡）
    rows2, skips2 = csvimport.build_rows(
        m, parsed["columns"], parsed["rows"], year_fill="2026-12", drop_duplicate_lines=False
    )
    assert len(rows2) == 3 and skips2 == []


async def test_generic_api_mapping_override_and_duplicates(client) -> None:
    content = "A列,B列,C列\n2032-03-01,测试咖啡,-15\n2032-03-02,测试午餐,-20\n"
    # 表头识别不出 → 422
    r = await client.post("/api/import/generic", json={"content": content})
    assert r.status_code == 422

    # 手动映射（套用预设的形态）：date=0, desc=1, amount=2
    mp = {"date": 0, "amount": 2, "type": -1, "desc": 1, "debit": -1, "credit": -1, "currency": -1}
    r = await client.post("/api/import/generic", json={"content": content, "mapping": mp})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total"] == 2 and d["duplicates"] == 0
    assert all(row["duplicate"] is False for row in d["rows"])
    assert d["rows"][0]["item"] == "测试咖啡" and d["rows"][0]["amount"] == -15.0

    # 提交导入
    r = await client.post("/api/import/commit", json={"rows": d["rows"]})
    assert r.status_code == 200, r.text
    assert len(r.json()["imported"]) == 2 and r.json()["skipped_duplicates"] == 0

    # 再预览：两条都标疑似重复
    r = await client.post("/api/import/generic", json={"content": content, "mapping": mp})
    d2 = r.json()
    assert d2["duplicates"] == 2 and all(row["duplicate"] for row in d2["rows"])

    # 提交（默认 skip）：全跳过，不重复入账
    r = await client.post("/api/import/commit", json={"rows": d2["rows"]})
    assert r.status_code == 200
    assert r.json()["imported"] == [] and r.json()["skipped_duplicates"] == 2

    # on_duplicate=error：409 直接拒绝
    r = await client.post("/api/import/commit", json={"rows": d2["rows"], "on_duplicate": "error"})
    assert r.status_code == 409 and r.json()["duplicates"] == 2
    # 非法值 400
    r = await client.post("/api/import/commit", json={"rows": d2["rows"], "on_duplicate": "boom"})
    assert r.status_code == 400


async def test_generic_file_duplicates_and_existing_db(client) -> None:
    rows = (await client.get("/api/transactions")).json()["transactions"]
    seed = rows[0]
    content = (
        "交易日期,金额,摘要\n"
        f"{seed['date']},{seed['amount']},{seed['item']}\n"
        "2033-01-01,-9.9,独特消费\n"
        "2033-01-01,-9.9,独特消费\n"
    )
    r = await client.post("/api/import/generic", json={"content": content})
    d = r.json()
    # 文件内重复行被 skip（unique 消费只留 1 条）+ 种子那行标 duplicate
    assert d["total"] == 2
    assert d["skipped"] == 1 and any("文件内重复行" in x for x in d["skip_reasons"])
    assert d["duplicates"] == 1
    dup_row = next(x for x in d["rows"] if x["duplicate"])
    assert dup_row["item"] == seed["item"] and dup_row["amount"] == pytest.approx(seed["amount"])
    other = next(x for x in d["rows"] if not x["duplicate"])
    assert other["item"] == "独特消费"

    # 关掉文件内去重：两行都在（但第二行因同批重复也被标 duplicate）
    r2 = await client.post(
        "/api/import/generic", json={"content": content, "drop_duplicate_lines": False}
    )
    d2 = r2.json()
    assert d2["total"] == 3
    assert sum(1 for x in d2["rows"] if x["duplicate"]) == 2

    # 只提交非重复那行 → 导入 1 条
    r = await client.post("/api/import/commit", json={"rows": [other]})
    assert r.status_code == 200
    imported = r.json()["imported"]
    assert len(imported) == 1
    txs = (await client.get("/api/transactions")).json()["transactions"]
    mine = next(t for t in txs if t["id"] == imported[0]["id"])
    assert mine["item"] == "独特消费" and mine["currency"] == "CNY"


async def test_import_presets_crud_and_apply(client) -> None:
    r = await client.get("/api/import/presets")
    assert r.status_code == 200 and r.json()["presets"] == []

    r = await client.post("/api/import/presets", json={"name": "  "})
    assert r.status_code == 400

    mp = {"date": 0, "amount": 2, "type": -1, "desc": 1, "debit": -1, "credit": -1, "currency": -1}
    r = await client.post(
        "/api/import/presets",
        json={"name": "某银行流水", "mapping": mp, "delimiter": ","},
    )
    assert r.status_code == 200 and r.json()["name"] == "某银行流水"

    # 同名覆盖（不产生重复行）
    r = await client.post(
        "/api/import/presets",
        json={"name": "某银行流水", "payload": {"mapping": {**mp, "type": 3}, "delimiter": ";"}},
    )
    assert r.status_code == 200
    presets = (await client.get("/api/import/presets")).json()["presets"]
    assert len(presets) == 1
    assert presets[0]["payload"]["mapping"]["type"] == 3
    assert presets[0]["payload"]["delimiter"] == ";"
    pid = presets[0]["id"]

    # 套用预设映射解析另一份表头完全不认识的 CSV
    content = "X,Y,Z\n2034-05-01,早餐,-8\n"
    r = await client.post(
        "/api/import/generic", json={"content": content, "mapping": presets[0]["payload"]["mapping"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["item"] == "早餐" and r.json()["rows"][0]["amount"] == -8.0

    r = await client.delete(f"/api/import/presets/{pid}")
    assert r.status_code == 200 and r.json()["deleted"] == 1
    assert (await client.get("/api/import/presets")).json()["presets"] == []
    assert (await client.delete("/api/import/presets/999999")).json()["deleted"] == 0