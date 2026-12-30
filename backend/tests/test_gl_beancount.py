"""轨 C1 对标 Beancount + Fava：试算平衡期初/期末（C1-02）、余额断言（C1-03）等。

测试沿用 test_gl_mvp 的建账方式：db.user_create 建 admin 用户 → JWT → /api/gl/*。
"""

from __future__ import annotations

from app import auth, db


async def _user(username: str, role: str = "admin") -> tuple[int, str]:
    uid = await db.user_create(username, "pw-123456", username, role)
    user = await db.user_get(uid)
    assert user is not None
    return uid, auth._make_jwt(user)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _account(client, token: str, code: str, name: str, type_: str) -> int:
    r = await client.post(
        "/api/gl/accounts",
        json={"code": code, "name": name, "type": type_},
        headers=_headers(token),
    )
    assert r.status_code == 200, r.text
    return int(r.json()["account"]["id"])


async def _period(client, token: str, year: int, month: int) -> int:
    r = await client.post(
        "/api/gl/periods",
        json={"year": year, "month": month},
        headers=_headers(token),
    )
    assert r.status_code == 200, r.text
    return int(r.json()["period"]["id"])


async def _entry(
    client, token: str, date: str, lines: list[dict], desc: str = "", post: bool = True
) -> dict:
    r = await client.post(
        "/api/gl/entries",
        json={"entry_date": date, "description": desc, "lines": lines},
        headers=_headers(token),
    )
    assert r.status_code == 200, r.text
    entry = r.json()["entry"]
    if post:
        r = await client.post(
            f"/api/gl/entries/{entry['id']}/post", headers=_headers(token)
        )
        assert r.status_code == 200, r.text
        entry = r.json()["entry"]
    return entry


def _line(account_id: int, debit: float = 0, credit: float = 0) -> dict:
    return {"account_id": account_id, "debit": debit, "credit": credit}


# ---------------- C1-02：试算平衡（期初 / 本期 / 期末）+ 全量凭证平衡校验 ----------------


async def test_trial_balance_opening_and_closing(client) -> None:
    _, token = await _user("c1-tb")
    cash = await _account(client, token, "1001", "库存现金", "asset")
    revenue = await _account(client, token, "4001", "营业收入", "income")
    expense = await _account(client, token, "6601", "管理费用", "expense")
    nov = await _period(client, token, 2026, 11)
    dec = await _period(client, token, 2026, 12)

    # 11 月：销售收款 1000（借现金 / 贷收入）
    await _entry(
        client, token, "2026-11-15",
        [_line(cash, debit=1000), _line(revenue, credit=1000)], "销售收款",
    )
    # 12 月：管理费用 300（借费用 / 贷现金）+ 一张草稿（不应计入）
    await _entry(
        client, token, "2026-12-05",
        [_line(expense, debit=300), _line(cash, credit=300)], "付管理费",
    )
    await _entry(
        client, token, "2026-12-06",
        [_line(expense, debit=999), _line(cash, credit=999)], "草稿不算", post=False,
    )

    r = await client.get(f"/api/gl/trial-balance?period_id={nov}", headers=_headers(token))
    assert r.status_code == 200, r.text
    tb_nov = r.json()
    assert tb_nov["balanced"] and tb_nov["opening_balanced"] and tb_nov["closing_balanced"]
    cash_nov = next(x for x in tb_nov["items"] if x["code"] == "1001")
    assert cash_nov["opening_balance"] == 0.0
    assert cash_nov["debit"] == 1000.0 and cash_nov["balance"] == 1000.0
    assert cash_nov["closing_balance"] == 1000.0
    rev_nov = next(x for x in tb_nov["items"] if x["code"] == "4001")
    assert rev_nov["balance"] == -1000.0 and rev_nov["closing_balance"] == -1000.0
    assert tb_nov["opening_total"] == 0.0 and tb_nov["closing_total"] == 0.0

    r = await client.get(f"/api/gl/trial-balance?period_id={dec}", headers=_headers(token))
    tb_dec = r.json()
    assert tb_dec["balanced"] and tb_dec["opening_balanced"] and tb_dec["closing_balanced"]
    items = {x["code"]: x for x in tb_dec["items"]}
    # 现金：期初 1000，本期贷 300，期末 700
    assert items["1001"]["opening_balance"] == 1000.0
    assert items["1001"]["credit"] == 300.0 and items["1001"]["debit"] == 0.0
    assert items["1001"]["closing_balance"] == 700.0
    # 收入：本期无发生额，但期初余额仍在表里（期末 = 期初）
    assert items["4001"]["opening_balance"] == -1000.0
    assert items["4001"]["closing_balance"] == -1000.0
    assert items["4001"]["debit"] == 0.0 and items["4001"]["credit"] == 0.0
    # 费用：本期借 300（草稿 999 没算进来）
    assert items["6601"]["debit"] == 300.0 and items["6601"]["closing_balance"] == 300.0

    # 未知期间 → 400
    r = await client.get("/api/gl/trial-balance?period_id=999999", headers=_headers(token))
    assert r.status_code == 400


async def test_gl_integrity_ok_then_detects_dirty_entry(client) -> None:
    _, token = await _user("c1-integrity")
    cash = await _account(client, token, "1001", "库存现金", "asset")
    revenue = await _account(client, token, "4001", "营业收入", "income")
    await _period(client, token, 2026, 11)
    await _entry(client, token, "2026-11-15", [_line(cash, debit=1000), _line(revenue, credit=1000)], "正常")
    await _entry(client, token, "2026-11-16", [_line(cash, debit=50), _line(revenue, credit=50)], "草稿", post=False)

    r = await client.get("/api/gl/integrity", headers=_headers(token))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["balanced"] is True
    assert d["posted_entries"] == 1 and d["draft_entries"] == 1
    assert d["unbalanced_count"] == 0 and d["unbalanced_entries"] == []
    assert d["total_debit"] == 1000.0 and d["total_credit"] == 1000.0

    # 模拟脏数据：把一条已过账分录的贷方改小 → 凭证不平
    conn = await db._conn()
    await conn.execute(
        "UPDATE gl_entry_lines SET credit_cents=80000 WHERE account_id=? AND credit_cents>0",
        (revenue,),
    )
    await conn.commit()

    r = await client.get("/api/gl/integrity", headers=_headers(token))
    d = r.json()
    assert d["ok"] is False and d["balanced"] is False
    assert d["unbalanced_count"] == 1
    bad = d["unbalanced_entries"][0]
    assert bad["debit"] == 1000.0 and bad["credit"] == 800.0 and bad["diff"] == 200.0
    assert d["total_debit"] == 1000.0 and d["total_credit"] == 800.0

    # 未登录/无权限：仍然受 gl_read_scope 拦截（没 token → 401）
    r = await client.get("/api/gl/integrity")
    assert r.status_code == 401


# ---------------- C1-03：余额断言 assert_balance + 差异报告 ----------------


def test_signed_cents_and_tolerance_rules() -> None:
    import pytest

    from app.calculations.gl import balance_tolerance_cents, to_signed_cents

    assert to_signed_cents("-1000.50") == -100050
    assert to_signed_cents("700.00") == 70000
    assert to_signed_cents(0) == 0
    for bad in ("", None, "NaN", float("inf"), "abc"):
        with pytest.raises(ValueError):
            to_signed_cents(bad)

    # Beancount 式：整数 → ±1 元；1 位小数 → ±0.1 元；2 位 → ±0.01 元
    assert balance_tolerance_cents("700") == 100
    assert balance_tolerance_cents("700.0") == 10
    assert balance_tolerance_cents("700.00") == 1
    assert balance_tolerance_cents("700.000") == 0
    assert balance_tolerance_cents("700.00", "0.5") == 50
    with pytest.raises(ValueError):
        balance_tolerance_cents("700", -1)


async def test_balance_assertion_report_and_crud(client) -> None:
    _, token = await _user("c1-assert")
    cash = await _account(client, token, "1001", "库存现金", "asset")
    revenue = await _account(client, token, "4001", "营业收入", "income")
    await _period(client, token, 2026, 11)

    await _entry(client, token, "2026-11-15", [_line(cash, debit=1000), _line(revenue, credit=1000)], "收款")
    # 草稿不影响断言
    await _entry(client, token, "2026-11-20", [_line(cash, debit=500), _line(revenue, credit=500)], "草稿", post=False)

    def body(account: int, date: str, amount, **kw) -> dict:
        return {"account_id": account, "as_of_date": date, "amount": amount, **kw}

    # 1) 通过：断言日含当日（11-15 当天已计入），容差 1 分
    r = await client.post("/api/gl/assertions", json=body(cash, "2026-11-15", "1000.00"), headers=_headers(token))
    assert r.status_code == 200, r.text
    a1 = r.json()["assertion"]
    assert a1["ok"] is True and a1["expected"] == 1000.0 and a1["actual"] == 1000.0
    assert a1["diff"] == 0.0 and a1["tolerance_cents"] == 1

    # 2) 断言日早于记账 → 实际 0
    r = await client.post("/api/gl/assertions", json=body(cash, "2026-11-01", "0"), headers=_headers(token))
    assert r.json()["assertion"]["ok"] is True

    # 3) 差 100 元 → 不通过，差异 -100（报告要能看出差多少）
    r = await client.post("/api/gl/assertions", json=body(cash, "2026-11-30", "900.00"), headers=_headers(token))
    a3 = r.json()["assertion"]
    assert a3["ok"] is False and a3["diff"] == 100.0

    # 4) 差 1 分刚好在 2 位小数容差内 → 通过；差 1 分但显式容差 0 → 不通过
    r = await client.post("/api/gl/assertions", json=body(cash, "2026-11-30", "999.99"), headers=_headers(token))
    assert r.json()["assertion"]["ok"] is True
    r = await client.post(
        "/api/gl/assertions", json=body(cash, "2026-11-30", "999.99", tolerance="0"), headers=_headers(token)
    )
    assert r.json()["assertion"]["ok"] is False
    r = await client.post(
        "/api/gl/assertions", json=body(cash, "2026-11-30", "900", tolerance="100"), headers=_headers(token)
    )
    assert r.json()["assertion"]["ok"] is True

    # 5) 贷方余额科目用负数断言（借正贷负）
    r = await client.post("/api/gl/assertions", json=body(revenue, "2026-11-30", "-1000.00"), headers=_headers(token))
    assert r.json()["assertion"]["ok"] is True

    # 差异报告：共 7 条，失败 2 条
    r = await client.get("/api/gl/assertions", headers=_headers(token))
    d = r.json()
    assert d["summary"] == {"total": 7, "passed": 5, "failed": 2, "all_ok": False}
    failed = [x for x in d["assertions"] if not x["ok"]]
    assert len(failed) == 2 and all("diff" in x for x in failed)

    r = await client.get("/api/gl/assertions?only_failed=true", headers=_headers(token))
    d2 = r.json()
    assert d2["summary"]["total"] == 2 and where_all_not_ok(d2["assertions"])

    # 删除
    r = await client.delete(f"/api/gl/assertions/{a1['id']}", headers=_headers(token))
    assert r.json()["deleted"] == 1
    assert (await client.delete(f"/api/gl/assertions/{a1['id']}", headers=_headers(token))).json()["deleted"] == 0

    # 校验：坏日期 / 不存在科目 / 空金额 / 未登录
    assert (await client.post("/api/gl/assertions", json=body(cash, "2026-13-40", "1"), headers=_headers(token))).status_code == 400
    assert (await client.post("/api/gl/assertions", json=body(999999, "2026-11-30", "1"), headers=_headers(token))).status_code == 400
    assert (await client.post("/api/gl/assertions", json=body(cash, "2026-11-30", None), headers=_headers(token))).status_code == 400
    assert (await client.post("/api/gl/assertions", json=body(cash, "2026-11-30", "1"))).status_code == 401


def where_all_not_ok(items: list[dict]) -> bool:
    return bool(items) and all(not x["ok"] for x in items)
