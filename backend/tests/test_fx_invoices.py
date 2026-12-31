"""F-03 销售发票级多币种、结算汇兑损益与外币应收敞口重估。"""

from __future__ import annotations

from datetime import datetime

from app import auth, db
from app.tz import today_cn

_TODAY = today_cn()
_YM = datetime.now().strftime("%Y-%m")


def _ymd(day: int) -> str:
    return f"{_YM}-{day:02d}"


async def _user(username: str) -> tuple[int, str]:
    uid = await db.user_create(username, "pw-123456", username, "user")
    user = await db.user_get(uid)
    assert user is not None
    return uid, auth._make_jwt(user)


def _h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _setup(client, token: str) -> dict[str, int]:
    h = _h(token)
    out: dict[str, int] = {}
    for key, code, name, type_ in (
        ("receivable", "1122", "应收账款", "asset"),
        ("income", "4001", "营业收入", "income"),
        ("tax", "2221", "应交税费", "liability"),
        ("bank", "1002", "银行存款", "asset"),
        ("fx_loss", "6603", "财务费用-汇兑损失", "expense"),
        ("fx_gain", "6051", "其他收益-汇兑收益", "income"),
    ):
        r = await client.post(
            "/api/gl/accounts", json={"code": code, "name": name, "type": type_}, headers=h
        )
        assert r.status_code == 200, r.text
        out[key] = int(r.json()["account"]["id"])
    r = await client.post(
        "/api/gl/periods", json={"year": int(_YM[:4]), "month": int(_YM[5:7])}, headers=h
    )
    assert r.status_code == 200, r.text
    return out


async def _fx_rate(client, rate: float, date: str, headers: dict[str, str]) -> None:
    r = await client.post(
        "/api/currency/rates",
        json={"base": "USD", "quote": "CNY", "rate": rate, "date": date},
        headers=headers,
    )
    assert r.status_code == 200, r.text


async def _invoice(client, token: str, env: dict[str, int], **overrides) -> dict:
    body = {
        "customer_name": "海外客户",
        "invoice_date": _ymd(2),
        "due_date": "2099-12-31",
        "amount": 100,
        "tax": 0,
        "receivable_account_id": env["receivable"],
        "income_account_id": env["income"],
        "currency": "USD",
        **overrides,
    }
    r = await client.post("/api/sales-invoices", json=body, headers=_h(token))
    assert r.status_code == 200, r.text
    return r.json()["invoice"]


async def _confirm(client, token: str, invoice_id: int) -> dict:
    h = _h(token)
    assert (await client.post(f"/api/sales-invoices/{invoice_id}/submit", headers=h)).status_code == 200
    r = await client.post(f"/api/sales-invoices/{invoice_id}/confirm", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["invoice"]


async def test_fx_invoice_rate_and_settlement_gain_loss(client) -> None:
    _, token = await _user("fx-gainloss")
    h = _h(token)
    env = await _setup(client, token)
    await _fx_rate(client, 7.1, _ymd(1), h)

    # 未传 fx_rate → 取发票日汇率 7.1；100 USD → 本位币 710
    inv = await _invoice(client, token, env)
    assert inv["currency"] == "USD" and inv["fx_rate"] == 7.1
    assert inv["orig_amount"] == 100.0 and inv["amount"] == 710.0 and inv["orig_amount_cents"] == 10000
    inv = await _confirm(client, token, inv["id"])
    assert inv["status"] == "open" and inv["amount_cents"] == 71000

    # 部分收款 40 USD，结算汇率 7.2：冲应收 284、银行入账 288、汇兑收益 4
    r = await client.post(
        f"/api/sales-invoices/{inv['id']}/pay",
        json={
            "amount": 40,
            "bank_account_id": env["bank"],
            "paid_date": _ymd(3),
            "fx_rate": 7.2,
            "fx_gain_loss_account_id": env["fx_gain"],
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    inv = r.json()["invoice"]
    assert inv["status"] == "partial" and inv["paid_cents"] == 28400 and inv["paid"] == 284.0
    assert inv["outstanding_cents"] == 42600
    pay = inv["payments"][0]
    assert pay["orig_amount_cents"] == 4000 and pay["fx_rate"] == 7.2
    assert pay["fx_gain_cents"] == 400
    e = (await client.get(f"/api/gl/entries/{pay['gl_entry_id']}", headers=h)).json()
    m = {ln["account_id"]: ln for ln in e["lines"]}
    assert m[env["bank"]]["debit"] == 288.0
    assert m[env["receivable"]]["credit"] == 284.0
    assert m[env["fx_gain"]]["credit"] == 4.0
    assert round(sum(ln["debit"] for ln in e["lines"]), 2) == round(
        sum(ln["credit"] for ln in e["lines"]), 2
    )

    # 余款 60 USD，结算汇率 7.0：冲剩余应收 426、银行 420、汇兑损失 6
    r = await client.post(
        f"/api/sales-invoices/{inv['id']}/pay",
        json={
            "amount": 60,
            "bank_account_id": env["bank"],
            "paid_date": _ymd(4),
            "fx_rate": 7.0,
            "fx_gain_loss_account_id": env["fx_loss"],
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    inv = r.json()["invoice"]
    assert inv["status"] == "paid" and inv["paid_cents"] == 71000 and inv["outstanding"] == 0.0
    pay2 = inv["payments"][1]
    assert pay2["orig_amount_cents"] == 6000 and pay2["fx_gain_cents"] == -600
    e2 = (await client.get(f"/api/gl/entries/{pay2['gl_entry_id']}", headers=h)).json()
    m2 = {ln["account_id"]: ln for ln in e2["lines"]}
    assert m2[env["bank"]]["debit"] == 420.0
    assert m2[env["receivable"]]["credit"] == 426.0
    assert m2[env["fx_loss"]]["debit"] == 6.0
    assert round(sum(ln["debit"] for ln in e2["lines"]), 2) == round(
        sum(ln["credit"] for ln in e2["lines"]), 2
    )


async def test_fx_invoice_validation_and_exposure(client) -> None:
    _, token = await _user("fx-valid")
    h = _h(token)
    env = await _setup(client, token)
    await _fx_rate(client, 7.1, _ymd(1), h)

    # 币种未知 / fx_rate 非法 / 超过未收原币金额
    for kw in (
        {"currency": "ZZZ"},
        {"fx_rate": -1},
        {"fx_rate": "abc"},
    ):
        bad = await client.post(
            "/api/sales-invoices",
            json={
                "customer_name": "x",
                "invoice_date": _ymd(2),
                "due_date": "2099-12-31",
                "amount": 10,
                "receivable_account_id": env["receivable"],
                "income_account_id": env["income"],
                **kw,
            },
            headers=h,
        )
        assert bad.status_code == 400, (kw, bad.text)

    # 发票日早于所有汇率 → 缺汇率 400；显式 fx_rate 时可用
    early = await client.post(
        "/api/sales-invoices",
        json={
            "customer_name": "x",
            "invoice_date": "2020-01-01",
            "due_date": "2099-12-31",
            "amount": 10,
            "receivable_account_id": env["receivable"],
            "income_account_id": env["income"],
            "currency": "USD",
        },
        headers=h,
    )
    assert early.status_code == 400 and "汇率" in early.json()["error"]

    inv = await _invoice(client, token, env, amount=200, fx_rate=7.2)
    assert inv["fx_rate"] == 7.2 and inv["amount_cents"] == 144000
    inv = await _confirm(client, token, inv["id"])

    # 外币收款必须填损益科目（当结算汇率不同）
    no_acct = await client.post(
        f"/api/sales-invoices/{inv['id']}/pay",
        json={"amount": 10, "bank_account_id": env["bank"], "fx_rate": 7.3},
        headers=h,
    )
    assert no_acct.status_code == 400 and "fx_gain_loss_account_id" in no_acct.json()["error"]
    # 超收原币 200.01 被拒
    over = await client.post(
        f"/api/sales-invoices/{inv['id']}/pay",
        json={"amount": 200.01, "bank_account_id": env["bank"]},
        headers=h,
    )
    assert over.status_code == 400
    # 收款账户必须是资产类
    wrong = await client.post(
        f"/api/sales-invoices/{inv['id']}/pay",
        json={"amount": 10, "bank_account_id": env["income"]},
        headers=h,
    )
    assert wrong.status_code == 400

    # 期末即期汇率 7.3，重估敞口：200 USD×7.3=1460 vs 账面 1440 → 未实现收益 20
    await _fx_rate(client, 7.3, _TODAY.isoformat(), h)
    r = await client.get(f"/api/currency/fx-exposure?as_of={_TODAY.isoformat()}", headers=h)
    assert r.status_code == 200, r.text
    ex = r.json()
    assert ex["base_currency"] == "CNY" and ex["as_of"] == _TODAY.isoformat()
    item = next(x for x in ex["invoices"] if x["invoice_id"] == inv["id"])
    assert item["currency"] == "USD" and item["outstanding_orig_cents"] == 20000
    assert item["carrying_cents"] == 144000
    assert item["as_of_rate"] == 7.3 and item["revalued_base_cents"] == 146000
    assert item["unrealized_gain_cents"] == 2000 and item["unrealized_gain"] == 20.0
    agg = next(x for x in ex["by_currency"] if x["currency"] == "USD")
    assert agg["unrealized_gain_cents"] == 2000 and agg["invoice_count"] == 1
    assert ex["totals"]["unrealized_gain_cents"] == 2000

    # 基准币发票（不传 currency）保持原行为，不进入敞口
    cny = await _invoice(client, token, env, currency="", amount=100, fx_rate=None)
    assert cny["currency"] == "CNY" and cny["fx_rate"] == 1.0 and cny["amount_cents"] == 10000
    assert cny["orig_amount_cents"] == 10000
