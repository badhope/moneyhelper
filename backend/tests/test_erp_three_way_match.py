"""F-02 采购三单匹配：PO 明细 + 收货单 GRN + 应付单行，数量/单价容差与差异码。"""

from __future__ import annotations

from datetime import datetime

from app import auth, db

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
        ("expense", "6601", "采购费用", "expense"),
        ("payable", "2202", "应付账款", "liability"),
        ("bank", "1002", "银行存款", "asset"),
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
    r = await client.post(
        "/api/procurement/vendors",
        json={"code": "V001", "name": "测试供应商", "tax_no": "91310000X"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    out["vendor"] = int(r.json()["vendor"]["id"])
    return out


async def _po(client, token: str, vendor_id: int, lines: list[dict], approve: bool = True) -> dict:
    h = _h(token)
    r = await client.post(
        "/api/procurement/orders",
        json={
            "vendor_id": vendor_id,
            "order_date": _ymd(5),
            "expected_date": _ymd(15),
            "description": "三单匹配测试",
            "lines": lines,
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    po = r.json()["order"]
    if approve:
        assert (await client.post(f"/api/procurement/orders/{po['id']}/submit", headers=h)).status_code == 200
        r = await client.post(f"/api/procurement/orders/{po['id']}/approve", headers=h)
        assert r.status_code == 200, r.text
        po = r.json()["order"]
    return po


async def _payable(
    client,
    token: str,
    env: dict[str, int],
    po_id: int,
    lines: list[dict],
    amount: float | None = None,
    approve: bool = True,
) -> dict:
    h = _h(token)
    body = {
        "vendor_id": env["vendor"],
        "po_id": po_id,
        "invoice_no": "INV-TM-001",
        "invoice_date": _ymd(10),
        "due_date": "2099-12-10",
        "tax": 0,
        "expense_account_id": env["expense"],
        "payable_account_id": env["payable"],
    }
    if lines is not None:
        body["lines"] = lines
    if amount is not None:
        body["amount"] = amount
    r = await client.post("/api/procurement/payables", json=body, headers=h)
    assert r.status_code == 200, r.text
    p = r.json()["payable"]
    if approve:
        assert (await client.post(f"/api/procurement/payables/{p['id']}/submit", headers=h)).status_code == 200
        r = await client.post(f"/api/procurement/payables/{p['id']}/approve", headers=h)
        assert r.status_code == 200, r.text
        p = r.json()["payable"]
    return p


async def test_po_lines_grn_and_matched_payable(client) -> None:
    _, token = await _user("tm-ok")
    h = _h(token)
    env = await _setup(client, token)
    # PO 明细合计自动作为采购单金额
    po = await _po(
        client,
        token,
        env["vendor"],
        [
            {"description": "A 物料", "quantity": 10, "unit_price": 100},
            {"description": "B 物料", "quantity": 5, "unit_price": 200},
        ],
    )
    assert po["amount_cents"] == 200000 and len(po["lines"]) == 2
    l1, l2 = po["lines"][0]["id"], po["lines"][1]["id"]

    detail = await client.get(f"/api/procurement/orders/{po['id']}", headers=h)
    assert detail.status_code == 200 and len(detail.json()["lines"]) == 2

    # 未审核采购单不可收货：另建一张草稿 PO
    draft = await _po(client, token, env["vendor"], [{"quantity": 1, "unit_price": 10}], approve=False)
    bad_draft = await client.post(
        f"/api/procurement/orders/{draft['id']}/receipts",
        json={"lines": [{"po_line_id": draft["lines"][0]["id"], "quantity": 1}]},
        headers=h,
    )
    assert bad_draft.status_code == 400

    # 部分收货
    r = await client.post(
        f"/api/procurement/orders/{po['id']}/receipts",
        json={
            "receipt_date": _ymd(6),
            "note": "首批",
            "lines": [
                {"po_line_id": l1, "quantity": 6},
                {"po_line_id": l2, "quantity": 5},
            ],
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    grn = r.json()["receipt"]
    assert grn["grn_no"].startswith(f"GR-{_YM.replace('-', '')}-")
    assert len(grn["lines"]) == 2 and grn["total_amount_cents"] == 160000

    # 超收被拒绝
    over = await client.post(
        f"/api/procurement/orders/{po['id']}/receipts",
        json={"lines": [{"po_line_id": l1, "quantity": 5}]},
        headers=h,
    )
    assert over.status_code == 400
    assert "超过采购数量" in over.json()["error"]

    # 同一请求里重复明细行必须累计校验：3+3 加上已收 6 超过订购 10
    dup = await client.post(
        f"/api/procurement/orders/{po['id']}/receipts",
        json={
            "lines": [
                {"po_line_id": l1, "quantity": 3},
                {"po_line_id": l1, "quantity": 3},
            ]
        },
        headers=h,
    )
    assert dup.status_code == 400, dup.text
    assert "超过采购数量" in dup.json()["error"]

    listed = await client.get(f"/api/procurement/orders/{po['id']}/receipts", headers=h)
    assert listed.status_code == 200 and len(listed.json()["receipts"]) == 1
    got = await client.get(f"/api/procurement/receipts/{grn['id']}", headers=h)
    assert got.status_code == 200 and got.json()["po_id"] == po["id"]
    assert (await client.get("/api/procurement/receipts/999999", headers=h)).status_code == 404

    # 应付单按实收明细入账，三单完全一致
    p = await _payable(
        client,
        token,
        env,
        po["id"],
        [
            {"po_line_id": l1, "quantity": 6, "unit_price": 100},
            {"po_line_id": l2, "quantity": 5, "unit_price": 200},
        ],
    )
    assert p["amount_cents"] == 160000 and len(p["lines"]) == 2
    m = await client.get(f"/api/procurement/payables/{p['id']}/match", headers=h)
    assert m.status_code == 200, m.text
    d = m.json()
    assert d["matched"] is True and d["discrepancies"] == []
    assert [x["received_qty"] for x in d["lines"]] == [6.0, 5.0]
    assert [x["billed_qty"] for x in d["lines"]] == [6.0, 5.0]
    assert d["totals"]["received_value_cents"] == 160000
    assert d["totals"]["billed_total_cents"] == 160000


async def test_three_way_match_discrepancies_and_tolerance(client) -> None:
    _, token = await _user("tm-bad")
    h = _h(token)
    env = await _setup(client, token)
    po = await _po(
        client, token, env["vendor"], [{"description": "X", "quantity": 10, "unit_price": 100}]
    )
    lid = po["lines"][0]["id"]
    # 无 PO 的应付单 → NO_PO
    r = await client.post(
        "/api/procurement/payables",
        json={
            "vendor_id": env["vendor"],
            "invoice_no": "INV-NOPO",
            "invoice_date": _ymd(10),
            "due_date": "2099-12-10",
            "amount": 50,
            "tax": 0,
            "expense_account_id": env["expense"],
            "payable_account_id": env["payable"],
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    nopo_id = r.json()["payable"]["id"]
    m0 = await client.get(f"/api/procurement/payables/{nopo_id}/match", headers=h)
    assert m0.status_code == 200 and m0.json()["matched"] is False
    assert m0.json()["discrepancies"][0]["code"] == "NO_PO"

    # 有 PO、无 GRN → NO_RECEIPT；有 GRN、应付无明细 → NO_PAYABLE_LINES
    p_noline = await _payable(client, token, env, po["id"], None, amount=1000, approve=False)
    assert p_noline["amount_cents"] == 100000
    m1 = await client.get(f"/api/procurement/payables/{p_noline['id']}/match", headers=h)
    assert m1.status_code == 200
    codes = {x["code"] for x in m1.json()["discrepancies"]}
    assert {"NO_RECEIPT", "NO_PAYABLE_LINES"} <= codes

    # 收货 10 件，应付 8 件 @110 → 数量与单价都不符
    grn = await client.post(
        f"/api/procurement/orders/{po['id']}/receipts",
        json={"lines": [{"po_line_id": lid, "quantity": 10}]},
        headers=h,
    )
    assert grn.status_code == 200, grn.text
    p_bad = await _payable(
        client,
        token,
        env,
        po["id"],
        [{"po_line_id": lid, "quantity": 8, "unit_price": 110}],
        amount=880,
    )
    m2 = await client.get(f"/api/procurement/payables/{p_bad['id']}/match", headers=h)
    assert m2.status_code == 200
    d2 = m2.json()
    assert d2["matched"] is False
    assert {x["code"] for x in d2["discrepancies"]} == {"QTY_MISMATCH", "PRICE_MISMATCH"}
    assert d2["lines"][0]["qty_ok"] is False and d2["lines"][0]["price_ok"] is False

    # 放宽容差（数量 20%、单价 15%）后可匹配
    m3 = await client.get(
        f"/api/procurement/payables/{p_bad['id']}/match"
        "?price_tolerance_pct=15&qty_tolerance_pct=20",
        headers=h,
    )
    assert m3.status_code == 200 and m3.json()["matched"] is True, m3.text

    # 明细合计与应付总额不一致 → AMOUNT_MISMATCH
    p_amt = await _payable(
        client,
        token,
        env,
        po["id"],
        [{"po_line_id": lid, "quantity": 10, "unit_price": 100}],
        amount=900,
        approve=False,
    )
    m4 = await client.get(f"/api/procurement/payables/{p_amt['id']}/match", headers=h)
    assert m4.status_code == 200
    assert "AMOUNT_MISMATCH" in {x["code"] for x in m4.json()["discrepancies"]}

    # 负容差 / 不存在应付单 → 400；跨租户读取 → 404
    assert (
        await client.get(f"/api/procurement/payables/{p_bad['id']}/match?price_tolerance_pct=-1", headers=h)
    ).status_code == 400
    assert (await client.get("/api/procurement/payables/999999/match", headers=h)).status_code == 404
    assert (
        await client.get(
            f"/api/procurement/payables/{p_bad['id']}/match?price_tolerance_pct=nan", headers=h
        )
    ).status_code == 400
    _, other_tok = await _user("tm-other")
    assert (
        await client.get(f"/api/procurement/payables/{p_bad['id']}/match", headers=_h(other_tok))
    ).status_code in (403, 404)


async def test_po_and_grn_reject_non_finite_quantities(client) -> None:
    _, token = await _user("tm-nan")
    h = _h(token)
    env = await _setup(client, token)
    # 采购单数量传字符串 "nan" 必须 400，不能进入 amounts
    bad_po = await client.post(
        "/api/procurement/orders",
        json={
            "vendor_id": env["vendor"],
            "order_date": _ymd(5),
            "description": "非有限数量",
            "lines": [{"quantity": "nan", "unit_price": 10}],
        },
        headers=h,
    )
    assert bad_po.status_code == 400, bad_po.text
    po = await _po(client, token, env["vendor"], [{"quantity": 2, "unit_price": 10}])
    lid = po["lines"][0]["id"]
    bad_grn = await client.post(
        f"/api/procurement/orders/{po['id']}/receipts",
        json={"lines": [{"po_line_id": lid, "quantity": "inf"}]},
        headers=h,
    )
    assert bad_grn.status_code == 400, bad_grn.text
