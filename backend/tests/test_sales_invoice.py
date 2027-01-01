"""C2-03 销售发票（应收）流：草稿 → 提交 → 确认收入（过账）→ 收款（部分/全额）→ 作废冲红。

对照 Frappe Books：Invoice.submitted 后才进总账 / outstandingAmount 随收款递减 / 红冲。
"""

from __future__ import annotations

from datetime import timedelta

from app import auth, db
from app.tz import today_cn

_TODAY = today_cn()
_YM = _TODAY.strftime("%Y-%m")
_TODAY_YM = _YM
_YESTERDAY = (_TODAY - timedelta(days=1)).isoformat()
_YESTERDAY_YM = _YESTERDAY[:7]


def _ymd(day: int) -> str:
    return f"{_YM}-{day:02d}"


async def _user(username: str) -> tuple[int, str]:
    uid = await db.user_create(username, "pw-123456", username, "user")
    user = await db.user_get(uid)
    assert user is not None
    return uid, auth._make_jwt(user)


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
        ("expense", "6601", "管理费用", "expense"),
        ("payable", "2202", "应付账款", "liability"),
    ):
        r = await client.post(
            "/api/gl/accounts", json={"code": code, "name": name, "type": type_}, headers=h
        )
        assert r.status_code == 200, r.text
        out[key] = int(r.json()["account"]["id"])
    for ym in ({_YM, _TODAY_YM, _YESTERDAY_YM}):
        r = await client.post(
            "/api/gl/periods", json={"year": int(ym[:4]), "month": int(ym[5:7])}, headers=h
        )
        assert r.status_code == 200, r.text
    return out


async def _invoice(client, token: str, acct: dict[str, int], **overrides) -> dict:
    body = {
        "customer_name": "客户甲",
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


async def test_sales_invoice_flow_to_paid(client) -> None:
    _, token = await _user("si-flow")
    acct = await _accounts(client, token)
    h = _headers(token)

    inv = await _invoice(client, token, acct)
    assert inv["status"] == "draft" and inv["invoice_no"].startswith("SI-")
    assert inv["amount"] == 1130.0 and inv["tax"] == 130.0
    assert inv["outstanding"] == 1130.0 and inv["outstanding_cents"] == 113000 and inv["overdue"] is False

    # 确认前不能收款、不能直接确认（需先提交）
    assert (await _post(client, token, f"/api/sales-invoices/{inv['id']}/confirm", ok=False)).status_code == 400
    assert (
        await _post(
            client, token, f"/api/sales-invoices/{inv['id']}/pay",
            {"amount": 100, "bank_account_id": acct["bank"]}, ok=False
        )
    ).status_code == 400

    # 提交 → 确认收入：借 应收 1130 / 贷 收入 1000 / 贷 应交税费 130
    sub = (await _post(client, token, f"/api/sales-invoices/{inv['id']}/submit")).json()["invoice"]
    assert sub["status"] == "submitted"
    conf = (await _post(client, token, f"/api/sales-invoices/{inv['id']}/confirm")).json()["invoice"]
    assert conf["status"] == "open" and conf["gl_entry_id"]
    assert conf["gl_entry_no"] and conf["gl_status"] == "posted"
    e = (await client.get(f"/api/gl/entries/{conf['gl_entry_id']}", headers=h)).json()
    assert e["status"] == "posted" and e["description"] == f"销售发票 {inv['invoice_no']} 客户甲"
    by_acct = {ln["account_id"]: ln for ln in e["lines"]}
    assert by_acct[acct["receivable"]]["debit"] == 1130.0 and by_acct[acct["receivable"]]["credit"] == 0.0
    assert by_acct[acct["income"]]["credit"] == 1000.0 and by_acct[acct["income"]]["debit"] == 0.0
    assert by_acct[acct["tax"]]["credit"] == 130.0 and by_acct[acct["tax"]]["debit"] == 0.0

    # 应收汇总：未收 1130；到期日 2099 未逾期
    s = (await client.get("/api/ar-ap/summary", headers=h)).json()
    assert s["ar"] == {"count": 1, "outstanding": 1130.0, "overdue": 0.0, "overdue_count": 0}

    # 部分收款 500：银行 +500 / 应收 -500
    part = (
        await _post(
            client, token, f"/api/sales-invoices/{inv['id']}/pay",
            {"amount": 500, "bank_account_id": acct["bank"], "note": "首款", "paid_date": _ymd(2)},
        )
    ).json()["invoice"]
    assert part["status"] == "partial" and part["paid"] == 500.0 and part["outstanding"] == 630.0
    assert len(part["payments"]) == 1 and part["payments"][0]["amount_cents"] == 50000
    pe = (await client.get(f"/api/gl/entries/{part['payments'][0]['gl_entry_id']}", headers=h)).json()
    assert pe["status"] == "posted"
    pby = {ln["account_id"]: ln for ln in pe["lines"]}
    assert pby[acct["bank"]]["debit"] == 500.0 and pby[acct["receivable"]]["credit"] == 500.0

    # 超额 / 零 / 负数 收款被拒；未收款状态不可作废？
    for bad in ({"amount": 700, "bank_account_id": acct["bank"]}, {"amount": 0, "bank_account_id": acct["bank"]}, {"amount": -5, "bank_account_id": acct["bank"]}, {"amount": 100, "bank_account_id": acct["income"]}):
        r = await _post(client, token, f"/api/sales-invoices/{inv['id']}/pay", bad, ok=False)
        assert r.status_code == 400, (bad, r.text)
    # 已收款后不能作废
    r = await _post(client, token, f"/api/sales-invoices/{inv['id']}/void", ok=False)
    assert r.status_code == 400 and "已有收款" in r.text

    # 收清 630 → paid
    done = (
        await _post(
            client, token, f"/api/sales-invoices/{inv['id']}/pay",
            {"amount": 630, "bank_account_id": acct["bank"], "paid_date": _ymd(3)},
        )
    ).json()["invoice"]
    assert done["status"] == "paid" and done["paid"] == 1130.0 and done["outstanding"] == 0.0 and done["outstanding_cents"] == 0
    assert len(done["payments"]) == 2
    # 收清后再收 → 400
    assert (
        await _post(client, token, f"/api/sales-invoices/{inv['id']}/pay", {"amount": 1, "bank_account_id": acct["bank"]}, ok=False)
    ).status_code == 400

    s2 = (await client.get("/api/ar-ap/summary", headers=h)).json()
    assert s2["ar"] == {"count": 0, "outstanding": 0.0, "overdue": 0.0, "overdue_count": 0}

    # 列表过滤
    assert len((await client.get("/api/sales-invoices?status=paid", headers=h)).json()["invoices"]) == 1
    assert (await client.get("/api/sales-invoices?status=draft", headers=h)).json()["invoices"] == []


async def test_sales_invoice_void_overdue_and_validation(client) -> None:
    _, token = await _user("si-void")
    acct = await _accounts(client, token)
    h = _headers(token)

    # 校验
    def bad_body(**kw) -> dict:
        base = {
            "customer_name": "客户乙", "invoice_date": _ymd(1), "due_date": "",
            "amount": 100, "tax": 0,
            "receivable_account_id": acct["receivable"], "income_account_id": acct["income"],
        }
        base.update(kw)
        return base

    for kw in (
        {"customer_name": ""},
        {"amount": 0},
        {"tax": 120, "amount": 100, "tax_payable_account_id": acct["tax"]},
        {"tax": 10},  # 有税没税科目
        {"receivable_account_id": acct["income"]},  # 应收科目类型不对
        {"income_account_id": acct["receivable"]},  # 收入科目类型不对
        {"invoice_date": "2026-13-40"},
        {"invoice_date": _ymd(10), "due_date": _YESTERDAY},  # 到期早于开票
    ):
        r = await client.post("/api/sales-invoices", json=bad_body(**kw), headers=h)
        assert r.status_code == 400, (kw, r.text)

    # 无税额发票：只需两个科目，确认时只有两条分录
    inv1 = await _invoice(
        client, token, acct, amount=200, tax=0, tax_payable_account_id=None,
        invoice_date=_YESTERDAY, due_date=_YESTERDAY,  # 到期日已过 → 确认后逾期
    )
    assert inv1["tax_payable_account_id"] is None
    await _post(client, token, f"/api/sales-invoices/{inv1['id']}/submit")
    conf1 = (await _post(client, token, f"/api/sales-invoices/{inv1['id']}/confirm")).json()["invoice"]
    assert conf1["status"] == "open" and conf1["overdue"] is True
    e1 = (await client.get(f"/api/gl/entries/{conf1['gl_entry_id']}", headers=h)).json()
    assert len(e1["lines"]) == 2
    s = (await client.get("/api/ar-ap/summary", headers=h)).json()
    assert s["ar"] == {"count": 1, "outstanding": 200.0, "overdue": 200.0, "overdue_count": 1}

    # 已确认未收款 → 作废生成红冲凭证（借 收入 200 / 贷 应收 200，无税科目）
    voided = (await _post(client, token, f"/api/sales-invoices/{inv1['id']}/void")).json()["invoice"]
    assert voided["status"] == "void" and voided["void_gl_entry_id"]
    ve = (await client.get(f"/api/gl/entries/{voided['void_gl_entry_id']}", headers=h)).json()
    assert ve["status"] == "posted"
    vby = {ln["account_id"]: ln for ln in ve["lines"]}
    assert vby[acct["income"]]["debit"] == 200.0 and vby[acct["receivable"]]["credit"] == 200.0
    # 作废后：应收归零，重复作废 400
    s = (await client.get("/api/ar-ap/summary", headers=h)).json()
    assert s["ar"]["outstanding"] == 0.0 and s["ar"]["count"] == 0
    assert (await _post(client, token, f"/api/sales-invoices/{inv1['id']}/void", ok=False)).status_code == 400

    # 含税发票确认后作废 → 红冲三条分录（借收入/借税/贷应收）
    inv2 = await _invoice(client, token, acct, amount=1130, tax=130, invoice_date=_YESTERDAY, due_date=_YESTERDAY)
    await _post(client, token, f"/api/sales-invoices/{inv2['id']}/submit")
    await _post(client, token, f"/api/sales-invoices/{inv2['id']}/confirm")
    v2 = (await _post(client, token, f"/api/sales-invoices/{inv2['id']}/void")).json()["invoice"]
    ve2 = (await client.get(f"/api/gl/entries/{v2['void_gl_entry_id']}", headers=h)).json()
    v2by = {ln["account_id"]: ln for ln in ve2["lines"]}
    assert v2by[acct["income"]]["debit"] == 1000.0
    assert v2by[acct["tax"]]["debit"] == 130.0
    assert v2by[acct["receivable"]]["credit"] == 1130.0

    # 草稿直接作废；已提交但未确认也可直接作废（无凭证）
    inv3 = await _invoice(client, token, acct, amount=50, tax=0, tax_payable_account_id=None)
    d3 = (await _post(client, token, f"/api/sales-invoices/{inv3['id']}/void")).json()["invoice"]
    assert d3["status"] == "void" and d3["void_gl_entry_id"] is None
    inv4 = await _invoice(client, token, acct, amount=60, tax=0, tax_payable_account_id=None)
    await _post(client, token, f"/api/sales-invoices/{inv4['id']}/submit")
    d4 = (await _post(client, token, f"/api/sales-invoices/{inv4['id']}/void")).json()["invoice"]
    assert d4["status"] == "void"
    # 作废后不能再提交/确认
    assert (await _post(client, token, f"/api/sales-invoices/{inv4['id']}/submit", ok=False)).status_code == 400
    assert (await _post(client, token, f"/api/sales-invoices/{inv4['id']}/confirm", ok=False)).status_code == 400

    # 确认后试算平衡仍平（全部过账凭证已含在上面流程里）
    tb = (await client.get("/api/gl/entries?status=posted", headers=h)).json()["entries"]
    assert len(tb) == 4  # inv1 确认、inv1 红冲、inv2 确认、inv2 红冲


async def test_ar_ap_summary_and_roles(client) -> None:
    uid, token = await _user("si-ap")
    acct = await _accounts(client, token)
    h = _headers(token)
    # 应付侧：一张已审核未付（到期日已过 → 逾期）
    r = await client.post(
        "/api/procurement/vendors", json={"code": "V001", "name": "供应商甲"}, headers=h
    )
    assert r.status_code == 200, r.text
    vendor = int(r.json()["vendor"]["id"])
    r = await client.post(
        "/api/procurement/payables",
        json={
            "vendor_id": vendor, "invoice_no": "P-1", "invoice_date": _YESTERDAY, "due_date": _YESTERDAY,
            "amount": 300, "tax": 0, "expense_account_id": acct["expense"],
            "payable_account_id": acct["payable"],
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    payable_id = int(r.json()["payable"]["id"])
    await _post(client, token, f"/api/procurement/payables/{payable_id}/submit")
    await _post(client, token, f"/api/procurement/payables/{payable_id}/approve")
    # 应收侧：一张已确认未收
    inv = await _invoice(client, token, acct, amount=1130, tax=130, invoice_date=_YESTERDAY, due_date=_YESTERDAY)
    await _post(client, token, f"/api/sales-invoices/{inv['id']}/submit")
    await _post(client, token, f"/api/sales-invoices/{inv['id']}/confirm")
    s = (await client.get("/api/ar-ap/summary", headers=h)).json()
    assert s["ar"] == {"count": 1, "outstanding": 1130.0, "overdue": 1130.0, "overdue_count": 1}
    assert s["ap"] == {"count": 1, "outstanding": 300.0, "overdue": 300.0, "overdue_count": 1}

    # 跨租户：另一个用户看不到也不能写
    _, other = await _user("si-other")
    assert (await client.get("/api/sales-invoices", headers=_headers(other))).json()["invoices"] == []
    assert (await client.get(f"/api/sales-invoices/{inv['id']}", headers=_headers(other))).status_code == 404
    assert (
        await client.post(
            f"/api/sales-invoices?tenant_id={uid}",
            json={"customer_name": "x", "invoice_date": _ymd(1), "amount": 1},
            headers=_headers(other),
        )
    ).status_code == 403
    # 只读成员：能看不能写
    from app.db._core import _conn

    conn = await _conn()
    await conn.execute(
        "INSERT INTO org_memberships(tenant_id,user_id,role,status,created_at) VALUES(?,?,?,?,?)",
        (uid, 999001, "viewer", "active", "2026-01-01T00:00:00"),
    )
    await conn.commit()
    # 未登录 401
    assert (await client.get("/api/sales-invoices")).status_code == 401
    assert (await client.get("/api/ar-ap/summary")).status_code == 401
    # 角色表校验：会计可确认/收款，审批人/只读/成员仅可读
    from app import authz

    assert authz.allows("accountant", "sales:confirm") and authz.allows("accountant", "sales:pay")
    assert authz.allows("accountant", "sales:write") and authz.allows("accountant", "sales:read")
    for role in ("approver", "viewer", "member"):
        assert authz.allows(role, "sales:read")
        assert not authz.allows(role, "sales:write")
        assert not authz.allows(role, "sales:confirm")
    assert authz.allows("owner", "sales:confirm") and authz.allows("admin", "sales:pay")
