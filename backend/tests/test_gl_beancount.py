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
