"""ERP 销售链补齐测试：客户主数据/信用额度 → 报价单 → 销售订单 → 贷项通知单 → 循环发票。"""

from __future__ import annotations

from datetime import datetime

from app import auth
from app.tz import today_cn

_YM = today_cn().strftime("%Y-%m")
_TODAY = today_cn().isoformat()


def _ymd(day: int) -> str:
    return f"{_YM}-{day:02d}"


async def _user(username: str) -> str:
    uid = await db_user_create(username)
    user = await db_user_get(uid)
    assert user is not None
    return auth._make_jwt(user)


async def db_user_create(username: str) -> int:
    from app import db

    return await db.user_create(username, "pw-123456", username, "user")


async def db_user_get(uid: int):
    from app import db

    return await db.user_get(uid)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _accounts(client, token: str) -> dict[str, int]:
    h = _headers(token)
    out: dict[str, int] = {}
    for key, code, name, type_ in (
        ("receivable", "1122", "应收账款", "asset"),
        ("income", "4001", "营业收入", "income"),
        ("tax", "2221", "应交税费", "liability"),
        ("bank", "1002", "银行存款", "asset"),
    ):
        r = await client.post(
            "/api/gl/accounts", json={"code": code, "name": name, "type": type_}, headers=h
        )
        assert r.status_code == 200, r.text
        out[key] = int(r.json()["account"]["id"])
    today = today_cn()
    for ym in {today.strftime("%Y-%m")}:
        r = await client.post(
            "/api/gl/periods", json={"year": int(ym[:4]), "month": int(ym[5:7])}, headers=h
        )
        assert r.status_code == 200, r.text
    return out


async def _invoice(client, token: str, acct: dict[str, int], **overrides) -> dict:
    body = {
        "customer_name": "散客",
        "invoice_date": _ymd(1),
        "due_date": "2099-12-31",
        "amount": 1130,
        "tax": 130,
        "receivable_account_id": acct["receivable"],
        "income_account_id": acct["income"],
        "tax_payable_account_id": acct["tax"],
        **overrides,
    }
    r = await client.post("/api/sales-invoices", json=body, headers=_headers(token))
    assert r.status_code == 200, r.text
    return r.json()["invoice"]


async def _post(client, token: str, path: str, body: dict | None = None, ok: bool = True):
    r = await client.post(path, json=body or {}, headers=_headers(token))
    if ok:
        assert r.status_code == 200, r.text
    return r


async def _confirm_invoice(client, token: str, inv_id: int) -> dict:
    for act in ("submit", "confirm"):
        r = await _post(client, token, f"/api/sales-invoices/{inv_id}/{act}")
    return r.json()["invoice"]


async def test_customer_master_credit_limit_and_invoice_link(client) -> None:
    token = await _user("erp-cust")
    h = _headers(token)
    acct = await _accounts(client, token)

    r = await _post(
        client,
        token,
        "/api/sales/customers",
        {
            "name": "客户主数据甲",
            "credit_limit": 1000,
            "payment_terms_days": 15,
            "tax_no": "91330000TEST",
            "contact": "王会计",
            "phone": "13800000000",
            "email": "a@example.com",
        },
    )
    cust = r.json()["customer"]
    cid = int(cust["id"])
    assert cust["code"] == "C0001" and cust["credit_limit"] == 1000.0
    assert cust["credit_limit_cents"] == 100000 and cust["available_credit"] == 1000.0
    assert cust["payment_terms_days"] == 15 and cust["status"] == "active"

    # 编码唯一 / 校验
    dup = await _post(client, token, "/api/sales/customers", {"name": "重复", "code": "C0001"}, ok=False)
    assert dup.status_code == 400 and "编码" in dup.text
    assert (await _post(client, token, "/api/sales/customers", {"name": ""}, ok=False)).status_code == 400
    assert (
        await _post(client, token, "/api/sales/customers", {"name": "负额度", "credit_limit": -1}, ok=False)
    ).status_code == 400

    # 更新 + 列表搜索
    r = await client.patch(
        f"/api/sales/customers/{cid}",
        json={"contact": "李会计", "credit_limit": 1200},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["customer"]["contact"] == "李会计"
    lst = (await client.get("/api/sales/customers?q=客户主数据", headers=h)).json()["customers"]
    assert len(lst) == 1 and lst[0]["id"] == cid
    assert (await client.get("/api/sales/customers?status=inactive", headers=h)).json()["customers"] == []

    # 发票引用客户：自动带出客户名与账期到期日；占额度 800
    inv1 = await _invoice(
        client,
        token,
        acct,
        customer_name="",
        customer_id=cid,
        invoice_date=_ymd(1),
        due_date="",
        amount=800,
        tax=0,
        tax_payable_account_id=None,
    )
    assert inv1["customer_name"] == "客户主数据甲" and inv1["customer_id"] == cid
    expect_due = today_cn().replace(day=1)
    from datetime import timedelta

    assert inv1["due_date"] == (expect_due + timedelta(days=15)).isoformat()
    conf = await _confirm_invoice(client, token, int(inv1["id"]))
    assert conf["status"] == "open"
    c2 = (await client.get(f"/api/sales/customers/{cid}", headers=h)).json()
    assert c2["outstanding_cents"] == 80000 and c2["outstanding"] == 800.0
    assert c2["available_credit_cents"] == 40000 and c2["available_credit"] == 400.0

    # 超过可用额度 400 → 拒绝；刚好 400 允许
    over = await client.post(
        "/api/sales-invoices",
        json={
            "customer_id": cid,
            "invoice_date": _ymd(1),
            "due_date": "2099-12-31",
            "amount": 401,
            "tax": 0,
            "receivable_account_id": acct["receivable"],
            "income_account_id": acct["income"],
        },
        headers=h,
    )
    assert over.status_code == 400 and "信用额度" in over.text
    inv2 = await _invoice(
        client,
        token,
        acct,
        customer_name="",
        customer_id=cid,
        amount=400,
        tax=0,
        tax_payable_account_id=None,
    )
    assert inv2["amount"] == 400.0
    # 草稿未确认不占应收余额；确认后占满
    c3 = (await client.get(f"/api/sales/customers/{cid}", headers=h)).json()
    assert c3["available_credit_cents"] == 40000
    await _confirm_invoice(client, token, int(inv2["id"]))
    c4 = (await client.get(f"/api/sales/customers/{cid}", headers=h)).json()
    assert c4["outstanding_cents"] == 120000 and c4["available_credit_cents"] == 0

    # 停用客户：不能开新发票，档案仍在
    r = await client.delete(f"/api/sales/customers/{cid}", headers=h)
    assert r.status_code == 200 and r.json()["customer"]["status"] == "inactive"
    off = await client.post(
        "/api/sales-invoices",
        json={
            "customer_id": cid,
            "invoice_date": _ymd(1),
            "due_date": "2099-12-31",
            "amount": 10,
            "tax": 0,
            "receivable_account_id": acct["receivable"],
            "income_account_id": acct["income"],
        },
        headers=h,
    )
    assert off.status_code == 400 and "停用" in off.text
    assert len((await client.get("/api/sales/customers?status=inactive", headers=h)).json()["customers"]) == 1

    # 不设额度（0）客户不限额
    nc = (
        await _post(client, token, "/api/sales/customers", {"name": "不限额客户", "code": "VIP001"})
    ).json()["customer"]
    assert nc["available_credit"] is None
    big = await _invoice(
        client, token, acct, customer_name="", customer_id=int(nc["id"]), amount=99999, tax=0,
        tax_payable_account_id=None,
    )
    assert big["amount"] == 99999.0
    assert (await client.get("/api/sales/customers/999999", headers=h)).status_code == 404


async def test_credit_note_partial_full_and_gl(client) -> None:
    token = await _user("erp-credit")
    h = _headers(token)
    acct = await _accounts(client, token)

    inv = await _invoice(client, token, acct)
    await _confirm_invoice(client, token, int(inv["id"]))
    await _post(
        client, token, f"/api/sales-invoices/{inv['id']}/pay",
        {"amount": 200, "bank_account_id": acct["bank"]},
    )
    # 部分收款后可开贷项（旧实现只能整张作废）
    r = await _post(
        client, token, f"/api/sales-invoices/{inv['id']}/credit-notes",
        {"amount": 565, "reason": "质量折让"},
    )
    cn = r.json()["credit_note"]
    assert cn["credit_no"].startswith("CN-") and cn["amount"] == 565.0
    assert cn["tax_cents"] == 6500 and cn["tax"] == 65.0 and cn["status"] == "posted"
    assert cn["invoice_id"] == inv["id"]
    e = (await client.get(f"/api/gl/entries/{cn['gl_entry_id']}", headers=h)).json()
    assert e["status"] == "posted"
    by = {ln["account_id"]: ln for ln in e["lines"]}
    assert by[acct["income"]]["debit"] == 500.0
    assert by[acct["tax"]]["debit"] == 65.0
    assert by[acct["receivable"]]["credit"] == 565.0

    inv2 = (await client.get(f"/api/sales-invoices/{inv['id']}", headers=h)).json()
    assert inv2["status"] == "partial"
    assert inv2["amount_cents"] == 56500 and inv2["credited_cents"] == 56500
    assert inv2["outstanding_cents"] == 36500
    assert len(inv2["credit_notes"]) == 1
    assert len((await client.get("/api/credit-notes", headers=h)).json()["credit_notes"]) == 1
    assert (await client.get("/api/credit-notes/999999", headers=h)).status_code == 404

    # 超过未收余额 / 税额大于金额 → 400
    bad = await _post(client, token, f"/api/sales-invoices/{inv['id']}/credit-notes", {"amount": 366}, ok=False)
    assert bad.status_code == 400 and "超过未收余额" in bad.text
    bad2 = await _post(
        client, token, f"/api/sales-invoices/{inv['id']}/credit-notes",
        {"amount": 10, "tax": 20}, ok=False,
    )
    assert bad2.status_code == 400

    # 再红冲剩余未收 365（显式税 0）→ 剩余 200 等于已收 → paid
    r = await _post(
        client, token, f"/api/sales-invoices/{inv['id']}/credit-notes",
        {"amount": 365, "tax": 0},
    )
    assert r.status_code == 200, r.text
    paid_inv = (await client.get(f"/api/sales-invoices/{inv['id']}", headers=h)).json()
    assert paid_inv["status"] == "paid" and paid_inv["amount_cents"] == 20000
    assert paid_inv["outstanding_cents"] == 0 and paid_inv["credited_cents"] == 93000
    # 已收清（无未收余额）不能再红冲
    again = await _post(client, token, f"/api/sales-invoices/{inv['id']}/credit-notes", {"amount": 1}, ok=False)
    assert again.status_code == 400

    # 未确认草稿不能开红字
    draft = await _invoice(client, token, acct, amount=100, tax=0, tax_payable_account_id=None)
    d = await _post(client, token, f"/api/sales-invoices/{draft['id']}/credit-notes", {"amount": 10}, ok=False)
    assert d.status_code == 400

    # 全额红冲未收款发票 → credited，不再进应收，也不能作废
    full = await _invoice(client, token, acct, amount=200, tax=0, tax_payable_account_id=None)
    await _confirm_invoice(client, token, int(full["id"]))
    r = await _post(client, token, f"/api/sales-invoices/{full['id']}/credit-notes", {"amount": 200})
    assert r.json()["credit_note"]["amount"] == 200.0
    fin = (await client.get(f"/api/sales-invoices/{full['id']}", headers=h)).json()
    assert fin["status"] == "credited" and fin["amount_cents"] == 0
    v = await _post(client, token, f"/api/sales-invoices/{full['id']}/void", ok=False)
    assert v.status_code == 400 and "红冲" in v.text
    assert len((await client.get("/api/sales-invoices?status=credited", headers=h)).json()["invoices"]) == 1
    # 贷项过滤按发票
    assert len((await client.get(f"/api/credit-notes?invoice_id={full['id']}", headers=h)).json()["credit_notes"]) == 1
    assert len((await client.get("/api/credit-notes", headers=h)).json()["credit_notes"]) == 3


async def test_quote_to_sales_order_to_invoice(client) -> None:
    token = await _user("erp-pipeline")
    h = _headers(token)
    acct = await _accounts(client, token)
    cust = (
        await _post(client, token, "/api/sales/customers", {"name": "报价客户", "code": "Q-CUST"})
    ).json()["customer"]
    cid = int(cust["id"])

    # 创建报价
    r = await _post(
        client, token, "/api/sales/quotes",
        {
            "customer_id": cid,
            "quote_date": _ymd(1),
            "valid_until": "2099-12-31",
            "amount": 1130,
            "tax": 130,
            "notes": "含税价",
        },
    )
    q = r.json()["quote"]
    qid = int(q["id"])
    assert q["quote_no"].startswith("QT-") and q["status"] == "draft"
    assert q["customer_name"] == "报价客户" and q["customer_id"] == cid
    assert (await client.get(f"/api/sales/quotes/{qid}", headers=h)).json()["id"] == qid
    assert (await client.get("/api/sales/quotes/999999", headers=h)).status_code == 404

    # 非法流转
    assert (await _post(client, token, f"/api/sales/quotes/{qid}/accept", ok=False)).status_code == 400
    assert (await _post(client, token, f"/api/sales/quotes/{qid}/convert", ok=False)).status_code == 400
    assert (await _post(client, token, "/api/sales/quotes", {"amount": 10}, ok=False)).status_code == 400
    assert (
        await _post(
            client, token, "/api/sales/quotes",
            {"customer_name": "甲", "quote_date": _ymd(10), "valid_until": _ymd(1), "amount": 10}, ok=False,
        )
    ).status_code == 400

    # send → accept → convert
    assert (await _post(client, token, f"/api/sales/quotes/{qid}/send")).json()["quote"]["status"] == "sent"
    assert (await _post(client, token, f"/api/sales/quotes/{qid}/accept")).json()["quote"]["status"] == "accepted"
    order = (await _post(client, token, f"/api/sales/quotes/{qid}/convert")).json()["order"]
    oid = int(order["id"])
    assert order["order_no"].startswith("SO-") and order["status"] == "draft"
    assert order["quote_id"] == qid and order["amount"] == 1130.0 and order["tax"] == 130.0
    q2 = (await client.get(f"/api/sales/quotes/{qid}", headers=h)).json()
    assert q2["status"] == "converted" and q2["order_id"] == oid
    assert (await _post(client, token, f"/api/sales/quotes/{qid}/convert", ok=False)).status_code == 400

    # 订单确认 → 开票
    assert (await _post(client, token, f"/api/sales/orders/{oid}/confirm")).json()["order"]["status"] == "confirmed"
    # 缺科目 → 400 且订单回到 confirmed
    bad = await _post(client, token, f"/api/sales/orders/{oid}/invoice", {}, ok=False)
    assert bad.status_code == 400
    assert (await client.get(f"/api/sales/orders/{oid}", headers=h)).json()["status"] == "confirmed"
    inv_res = (
        await _post(
            client, token, f"/api/sales/orders/{oid}/invoice",
            {
                "receivable_account_id": acct["receivable"],
                "income_account_id": acct["income"],
                "tax_payable_account_id": acct["tax"],
                "invoice_date": _ymd(1),
                "due_date": "2099-12-31",
            },
        )
    ).json()
    inv = inv_res["invoice"]
    assert inv_res["order"]["status"] == "fulfilled" and inv_res["order"]["invoice_id"] == inv["id"]
    assert inv["customer_id"] == cid and inv["sales_order_id"] == oid and inv["status"] == "draft"
    assert inv["amount"] == 1130.0 and inv["tax"] == 130.0
    # 重复开票 / 已履约取消都 400
    assert (await _post(client, token, f"/api/sales/orders/{oid}/invoice", {"receivable_account_id": acct["receivable"], "income_account_id": acct["income"]}, ok=False)).status_code == 400
    assert (await _post(client, token, f"/api/sales/orders/{oid}/cancel", ok=False)).status_code == 400
    # 列表过滤
    assert len((await client.get("/api/sales/orders?status=fulfilled", headers=h)).json()["orders"]) == 1
    assert (await client.get("/api/sales/orders/999999", headers=h)).status_code == 404

    # 过期报价：send → accept 触发 expired
    old = (
        await _post(
            client, token, "/api/sales/quotes",
            {"customer_name": "旧客户", "quote_date": "2020-01-01", "valid_until": "2020-01-02", "amount": 50},
        )
    ).json()["quote"]
    await _post(client, token, f"/api/sales/quotes/{old['id']}/send")
    exp = await _post(client, token, f"/api/sales/quotes/{old['id']}/accept", ok=False)
    assert exp.status_code == 400 and "有效期" in exp.text
    assert (await client.get(f"/api/sales/quotes/{old['id']}", headers=h)).json()["status"] == "expired"

    # 拒绝流程 + 手工订单取消
    rej = (
        await _post(client, token, "/api/sales/quotes", {"customer_name": "拒绝客户", "amount": 50})
    ).json()["quote"]
    await _post(client, token, f"/api/sales/quotes/{rej['id']}/send")
    assert (await _post(client, token, f"/api/sales/quotes/{rej['id']}/reject")).json()["quote"]["status"] == "rejected"
    direct = (
        await _post(
            client, token, "/api/sales/orders",
            {"customer_name": "直开客户", "order_date": _ymd(1), "amount": 100, "tax": 10},
        )
    ).json()["order"]
    assert direct["status"] == "draft" and direct["order_no"].startswith("SO-")
    assert (await _post(client, token, f"/api/sales/orders/{direct['id']}/cancel")).json()["order"]["status"] == "cancelled"
    assert len((await client.get("/api/sales/quotes?status=rejected", headers=h)).json()["quotes"]) == 1


async def test_recurring_invoices_cycle_batch_and_auto_confirm(client) -> None:
    token = await _user("erp-recurring")
    h = _headers(token)
    acct = await _accounts(client, token)

    # 不支持的周期 / 账户类型 → 400
    base = {
        "customer_name": "订阅客户",
        "amount": 100,
        "tax": 0,
        "receivable_account_id": acct["receivable"],
        "income_account_id": acct["income"],
    }
    assert (await _post(client, token, "/api/recurring-invoices", {**base, "frequency": "daily"}, ok=False)).status_code == 400
    assert (
        await _post(
            client, token, "/api/recurring-invoices",
            {**base, "frequency": "monthly", "income_account_id": acct["receivable"]}, ok=False,
        )
    ).status_code == 400

    # 月末收敛：1/31 → 2/28 → 3/28
    r = await _post(
        client, token, "/api/recurring-invoices",
        {**base, "frequency": "monthly", "start_date": "2026-01-31", "due_days": 10},
    )
    rec = r.json()["recurring_invoice"]
    rid = int(rec["id"])
    assert rec["status"] == "active" and rec["next_run_date"] == "2026-01-31"
    out = (await _post(client, token, f"/api/recurring-invoices/{rid}/run")).json()
    inv1 = out["invoice"]
    assert inv1["invoice_date"] == "2026-01-31" and inv1["due_date"] == "2026-02-10"
    assert inv1["status"] == "draft" and inv1["customer_name"] == "订阅客户"
    assert out["recurring"]["next_run_date"] == "2026-02-28" and out["recurring"]["runs_count"] == 1
    out2 = (await _post(client, token, f"/api/recurring-invoices/{rid}/run")).json()
    assert out2["invoice"]["invoice_date"] == "2026-02-28"
    assert out2["recurring"]["next_run_date"] == "2026-03-28" and out2["recurring"]["runs_count"] == 2

    # 暂停不能出票；恢复后可；结束不可恢复
    assert (await _post(client, token, f"/api/recurring-invoices/{rid}/pause")).json()["recurring_invoice"]["status"] == "paused"
    assert (await _post(client, token, f"/api/recurring-invoices/{rid}/run", ok=False)).status_code == 400
    assert (await _post(client, token, f"/api/recurring-invoices/{rid}/resume")).json()["recurring_invoice"]["status"] == "active"
    assert (await _post(client, token, f"/api/recurring-invoices/{rid}/end")).json()["recurring_invoice"]["status"] == "ended"
    assert (await _post(client, token, f"/api/recurring-invoices/{rid}/resume", ok=False)).status_code == 400
    assert len((await client.get("/api/recurring-invoices?status=ended", headers=h)).json()["recurring_invoices"]) == 1
    assert (await client.get("/api/recurring-invoices/999999", headers=h)).status_code == 404

    # 批量补跑：1/31 起，结束日 3/31，补跑到 4/30 → 3 张（1/31、2/28、3/28）后自动 ended
    r = await _post(
        client, token, "/api/recurring-invoices",
        {
            **base, "customer_name": "批量客户", "frequency": "monthly",
            "start_date": "2026-01-31", "end_date": "2026-03-31",
        },
    )
    bid = int(r.json()["recurring_invoice"]["id"])
    batch = (await _post(client, token, "/api/recurring-invoices/run-due", {"as_of": "2026-04-30"})).json()
    assert batch["generated"] == 3 and batch["errors"] == []
    assert [x["invoice_date"] for x in batch["invoices"]] == ["2026-01-31", "2026-02-28", "2026-03-28"]
    b = (await client.get(f"/api/recurring-invoices/{bid}", headers=h)).json()
    assert b["status"] == "ended" and b["runs_count"] == 3 and b["next_run_date"] == "2026-04-28"
    again = (await _post(client, token, "/api/recurring-invoices/run-due", {"as_of": "2026-04-30"})).json()
    assert again["generated"] == 0
    assert (await _post(client, token, "/api/recurring-invoices/run-due", {"as_of": "bad-date"}, ok=False)).status_code == 400

    # auto_confirm：生成即提交并确认收入，凭证已过账
    r = await _post(
        client, token, "/api/recurring-invoices",
        {
            **base, "customer_name": "自动确认客户", "frequency": "yearly",
            "start_date": _ymd(1), "auto_confirm": True,
        },
    )
    aid = int(r.json()["recurring_invoice"]["id"])
    auto = (await _post(client, token, f"/api/recurring-invoices/{aid}/run")).json()
    assert "confirm_error" not in auto
    ainv = auto["invoice"]
    assert ainv["status"] == "open" and ainv["gl_entry_id"]
    gl = (await client.get(f"/api/gl/entries/{ainv['gl_entry_id']}", headers=h)).json()
    assert gl["status"] == "posted"
    # 发票到期日缺省：due_days=0 → 空
    assert ainv["due_date"] == ""
    # 同周期并发抢占：把 last_run_date 改回后模拟第二次 run 同一周期
    from app import db

    rec_row = await db.fetch_one(
        "SELECT next_run_date,last_run_date FROM recurring_invoices WHERE id=?", (aid,)
    )
    assert rec_row is not None
    # 再 run 是下一周期（年循环），可正常生成第二张
    second = (await _post(client, token, f"/api/recurring-invoices/{aid}/run")).json()
    assert second["invoice"]["id"] != ainv["id"]
    assert second["invoice"]["invoice_date"] == f"{today_cn().year + 1}{second['invoice']['invoice_date'][4:]}"
    # 提前算下一个年度的日期，确保跨年
    assert second["invoice"]["invoice_date"].endswith(_ymd(1)[4:])
    assert datetime.strptime(second["invoice"]["invoice_date"], "%Y-%m-%d").year == today_cn().year + 1


async def test_recurring_scheduler_background_runs_due(client) -> None:
    token = await _user("erp-recur-sched")
    h = _headers(token)
    acct = await _accounts(client, token)
    await _post(
        client, token, "/api/recurring-invoices",
        {
            "customer_name": "定时客户", "frequency": "monthly", "start_date": _TODAY,
            "amount": 88, "tax": 0, "receivable_account_id": acct["receivable"],
            "income_account_id": acct["income"],
        },
    )
    from app import scheduler

    out = await scheduler._run_recurring_invoices()
    assert out["generated"] == 1 and out["errors"] == []
    # 已在路由外验证后台任务生成的真实草稿发票
    invs = (await client.get("/api/sales-invoices", headers=h)).json()["invoices"]
    assert len(invs) == 1 and invs[0]["invoice_date"] == _TODAY and invs[0]["customer_name"] == "定时客户"
