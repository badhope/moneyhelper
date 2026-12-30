"""D-08 ERP 差异补缺：应收/应付账龄表。"""

from __future__ import annotations

from app import auth, db
from app.calculations.aging import aging_buckets
from app.tz import today_cn


def test_aging_buckets_boundaries_and_parties() -> None:
    items = [
        {"counterparty": "甲", "doc_no": "D1", "due_date": "2026-12-31", "outstanding_cents": 10000},  # 当天 → current
        {"counterparty": "甲", "doc_no": "D2", "due_date": "2026-12-30", "outstanding_cents": 10000},  # 1 天
        {"counterparty": "乙", "doc_no": "D3", "due_date": "2026-12-01", "outstanding_cents": 5000},  # 30 天
        {"counterparty": "乙", "doc_no": "D4", "due_date": "2026-11-30", "outstanding_cents": 5000},  # 31 天
        {"counterparty": "丙", "doc_no": "D5", "due_date": "2026-11-01", "outstanding_cents": 2000},  # 60 天
        {"counterparty": "丙", "doc_no": "D6", "due_date": "2026-10-31", "outstanding_cents": 2000},  # 61 天
        {"counterparty": "丁", "doc_no": "D7", "due_date": "2026-10-02", "outstanding_cents": 3000},  # 90 天
        {"counterparty": "丁", "doc_no": "D8", "due_date": "2026-10-01", "outstanding_cents": 3000},  # 91 天 → 90+
        {"counterparty": "戊", "doc_no": "D9", "due_date": "", "outstanding_cents": 700},  # 无到期日 → current
        {"counterparty": "戊", "doc_no": "D10", "due_date": "2020-01-01", "outstanding_cents": 0},  # 已结清 → 忽略
        {"counterparty": "戊", "doc_no": "D11", "due_date": "2020-01-01", "outstanding": 12.34},  # 元输入
    ]
    out = aging_buckets(items, "2026-12-31")
    assert out["as_of"] == "2026-12-31"
    b = out["buckets"]
    assert (b["current"]["count"], b["current"]["amount"]) == (2, 107.0)
    assert (b["1_30"]["count"], b["1_30"]["amount"]) == (2, 150.0)
    assert (b["31_60"]["count"], b["31_60"]["amount"]) == (2, 70.0)
    assert (b["61_90"]["count"], b["61_90"]["amount"]) == (2, 50.0)
    assert (b["90_plus"]["count"], b["90_plus"]["amount"]) == (2, 42.34)
    assert out["total"] == {"count": 10, "amount": round((100+100+50+50+20+20+30+30+7+12.34), 2)}
    assert [p["counterparty"] for p in out["by_counterparty"]] == ["甲", "乙", "丁", "丙", "戊"]
    top = out["by_counterparty"][0]
    assert top == {"counterparty": "甲", "count": 2, "total": 200.0, "current": 100.0, "1_30": 100.0,
                   "31_60": 0.0, "61_90": 0.0, "90_plus": 0.0}
    # 明细按逾期天数降序
    assert out["items"][0]["doc_no"] == "D11" and out["items"][0]["bucket"] == "90_plus"
    assert out["items"][1]["doc_no"] == "D8" and out["items"][1]["bucket"] == "90_plus"
    item_d1 = next(i for i in out["items"] if i["doc_no"] == "D1")
    assert item_d1["days_overdue"] == 0 and item_d1["bucket"] == "current"
    no_due = next(i for i in out["items"] if i["doc_no"] == "D9")
    assert no_due["due_date"] == "" and no_due["days_overdue"] == 0
    # 空输入
    empty = aging_buckets([], "2026-12-31")
    assert empty["total"] == {"count": 0, "amount": 0.0}
    assert empty["by_counterparty"] == [] and empty["items"] == []


async def test_ar_aging_endpoint(client) -> None:
    uid = await db.user_create("aging-user", "pw-123456", "aging", "user")
    user = await db.user_get(uid)
    assert user is not None
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}
    assert (await client.get("/api/ar-ap/aging")).status_code == 401

    accts: dict[str, int] = {}
    for key, code, name, type_ in (
        ("receivable", "1122", "应收账款", "asset"),
        ("income", "4001", "营业收入", "income"),
        ("tax", "2221", "应交税费", "liability"),
        ("bank", "1002", "银行存款", "asset"),
    ):
        r = await client.post("/api/gl/accounts", json={"code": code, "name": name, "type": type_}, headers=h)
        assert r.status_code == 200, r.text
        accts[key] = int(r.json()["account"]["id"])
    today = today_cn()
    for ym in {today.strftime("%Y-%m"), "2020-01"}:
        r = await client.post("/api/gl/periods", json={"year": int(ym[:4]), "month": int(ym[5:7])}, headers=h)
        assert r.status_code == 200, r.text
    # 一张陈旧逾期未收（2020-01-01 到期，1130 未收），一张已全额收款（排除）
    def body(customer: str, due: str) -> dict:
        return {
            "customer_name": customer, "invoice_date": "2020-01-01", "due_date": due,
            "amount": 1130, "tax": 130, "receivable_account_id": accts["receivable"],
            "income_account_id": accts["income"], "tax_payable_account_id": accts["tax"],
        }
    ids = []
    for customer, due in (("客户老赖", "2020-01-01"), ("客户已付", "2020-01-01")):
        r = await client.post("/api/sales-invoices", json=body(customer, due), headers=h)
        assert r.status_code == 200, r.text
        inv_id = int(r.json()["invoice"]["id"])
        ids.append(inv_id)
        for act in ("submit", "confirm"):
            r = await client.post(f"/api/sales-invoices/{inv_id}/{act}", json={}, headers=h)
            assert r.status_code == 200, r.text
    r = await client.post(f"/api/sales-invoices/{ids[1]}/pay", json={"amount": 1130, "bank_account_id": accts["bank"]}, headers=h)
    assert r.status_code == 200, r.text

    r = await client.get("/api/ar-ap/aging?as_of=2026-12-31", headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["as_of"] == "2026-12-31"
    ar = out["ar"]
    assert ar["total"] == {"count": 1, "amount": 1130.0}
    assert ar["buckets"]["90_plus"] == {"count": 1, "amount": 1130.0}
    assert ar["by_counterparty"][0]["counterparty"] == "客户老赖" and ar["by_counterparty"][0]["90_plus"] == 1130.0
    assert ar["items"][0]["doc_no"].startswith("SI-") and ar["items"][0]["days_overdue"] > 90
    assert out["ap"]["total"] == {"count": 0, "amount": 0.0}

    bad = await client.get("/api/ar-ap/aging?as_of=不是日期", headers=h)
    assert bad.status_code == 400 and "as_of" in bad.json()["error"]
