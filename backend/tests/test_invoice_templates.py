"""D-06 模板化发票文本抽取（对标 invoice2data）。"""

from __future__ import annotations

import pytest
from app import auth, db
from app.calculations.invoice_templates import extract_invoice, list_templates

VAT_E = """增值税电子普通发票
发票代码：044001900111
发票号码：12345678
开票日期：2026年11月20日
购买方 名称：韩山师范学院
销售方 名称：某某科技有限公司
项目名称：*信息技术服务*技术服务费
金额 1000.00 税率 6% 税额 60.00
价税合计（大写）壹仟零陆拾元整 （小写）￥1060.00
"""

RECEIPT = """收据
收据号：NO-2026-001
日期：2026-12-01
商户：楼下便利店
合计：￥35.50
"""


def test_list_templates_and_electronic_extract() -> None:
    tpls = list_templates()
    assert [t["name"] for t in tpls] == ["vat_electronic", "vat_special", "receipt"]
    assert "价税合计" in tpls[0]["keywords"]
    assert "invoice_number" in tpls[0]["fields"]
    assert len(tpls[0]["fields"]) == 9

    out = extract_invoice(VAT_E)
    assert out["template"] == "vat_electronic" and out["confidence"] == "high"
    assert out["missing"] == [] and out["matched"] == 9
    assert out["fields"] == {
        "invoice_code": "044001900111",
        "invoice_number": "12345678",
        "invoice_date": "2026-11-20",
        "buyer": "韩山师范学院",
        "seller": "某某科技有限公司",
        "total_amount": 1060.0,
        "tax_amount": 60.0,
        "tax_rate": "6%",
        "item": "*信息技术服务*技术服务费",
    }


def test_receipt_special_and_partial() -> None:
    r = extract_invoice(RECEIPT)
    assert r["template"] == "receipt" and r["confidence"] == "high"
    assert r["fields"]["invoice_date"] == "2026-12-01"
    assert r["fields"]["seller"] == "楼下便利店" and r["fields"]["total_amount"] == 35.5
    # 收据号去非字母数字：NO-2026-001 → NO2026001
    assert r["fields"]["invoice_number"] == "NO2026001"

    # 增值税专用发票：关键词命中专用发票；iso 日期；显式指定模板
    txt = """增值税专用发票
发票代码 044001900222
发票号码 87654321
开票日期 2026-01-02
购买方名称：甲公司
销售方名称：乙公司
项目名称：办公用品
税率：13%
税额：130.00
价税合计（小写）¥1130.00
"""
    out = extract_invoice(txt)
    assert out["template"] == "vat_special"
    assert out["fields"]["invoice_date"] == "2026-01-02"
    assert out["fields"]["buyer"] == "甲公司" and out["fields"]["seller"] == "乙公司"
    assert out["fields"]["total_amount"] == 1130.0 and out["fields"]["tax_amount"] == 130.0
    assert out["fields"]["tax_rate"] == "13%"
    explicit = extract_invoice(txt, "vat_special")
    assert explicit["template"] == "vat_special" and explicit["confidence"] == "high"

    # 只命中部分字段：缺失列出来，置信度 medium / low
    partial = extract_invoice("增值税电子普通发票\n发票号码：12345678")
    assert partial["template"] == "vat_electronic" and partial["confidence"] == "medium"
    assert "total_amount" in partial["missing"] and "invoice_date" in partial["missing"]
    assert partial["fields"] == {"invoice_number": "12345678"}
    low = extract_invoice("增值税电子普通发票\n本行无关键字段", "vat_electronic")
    assert low["matched"] == 0 and low["confidence"] == "low"


def test_fallback_errors_and_validation() -> None:
    # 无模板关键词 → 回落到通用解析 parse_invoice_text
    generic = "某张单据\n发票号码：55667788\n开票日期：2026-03-04"
    fb = extract_invoice(generic)
    assert fb["template"] is None and fb.get("fallback") == "parse_invoice_text"
    assert fb["fields"]["invoice_number"] == "55667788"
    assert fb["fields"]["invoice_date"] == "2026-03-04"
    assert "total_amount" not in fb["fields"]
    assert any("价税合计" in w for w in fb["warnings"])

    with pytest.raises(ValueError, match="未知模板"):
        extract_invoice(VAT_E, "nope")
    with pytest.raises(ValueError, match="必须是非空字符串"):
        extract_invoice("")
    with pytest.raises(ValueError, match="必须是非空字符串"):
        extract_invoice(None)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="custom_templates"):
        extract_invoice(VAT_E, custom_templates=[{"name": "x"}])


async def test_invoice_template_endpoints(client) -> None:
    uid = await db.user_create("inv-user", "pw-123456", "inv", "user")
    user = await db.user_get(uid)
    assert user is not None
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}
    assert (await client.get("/api/finance/invoice-templates")).status_code == 401

    r = await client.get("/api/finance/invoice-templates", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["count"] == 3 and [t["name"] for t in d["templates"]] == ["vat_electronic", "vat_special", "receipt"]

    r = await client.post("/api/finance/invoice-extract", json={"text": VAT_E}, headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["template"] == "vat_electronic"
    assert out["fields"]["total_amount"] == 1060.0 and out["confidence"] == "high"
    r = await client.post("/api/finance/invoice-extract", json={"text": VAT_E, "template": "nope"}, headers=h)
    assert r.status_code == 400 and "未知模板" in r.json()["error"]
    r = await client.post("/api/finance/invoice-extract", json={"text": "  "}, headers=h)
    assert r.status_code == 400
    r = await client.post("/api/finance/invoice-extract", json={"text": RECEIPT, "template": "receipt"}, headers=h)
    assert r.status_code == 200 and r.json()["fields"]["total_amount"] == 35.5
