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


# ---------------- C1-04：持仓成本法（FIFO / LIFO / HIFO / 移动加权平均） ----------------


def _trades() -> list[dict]:
    return [
        {"date": "2026-01-01", "side": "buy", "shares": 100, "price": 10, "fee": 5},
        {"date": "2026-02-01", "side": "buy", "shares": 100, "price": 12, "fee": 5},
        {"date": "2026-03-01", "side": "sell", "shares": 150, "price": 15, "fee": 10},
    ]


def test_cost_basis_four_methods() -> None:
    import pytest
    from app.calculations.cost_basis import compare_methods, cost_basis

    res = compare_methods(_trades())
    assert set(res) == {"fifo", "lifo", "hifo", "avg"}

    # 买入单位成本：10.05 / 12.05；卖出 150 股 @15 手续费 10 → 所得 2240
    fifo = res["fifo"]
    assert fifo["sold_cost"] == pytest.approx(1607.5)  # 100×10.05 + 50×12.05
    assert fifo["realized_pnl"] == pytest.approx(632.5)
    assert fifo["remaining_shares"] == pytest.approx(50)
    assert fifo["remaining_cost"] == pytest.approx(602.5)
    assert fifo["avg_cost"] == pytest.approx(12.05)
    assert len(fifo["lots"]) == 1 and fifo["lots"][0]["date"] == "2026-02-01"

    lifo = res["lifo"]
    assert lifo["sold_cost"] == pytest.approx(1707.5)  # 100×12.05 + 50×10.05
    assert lifo["realized_pnl"] == pytest.approx(532.5)
    assert lifo["remaining_cost"] == pytest.approx(502.5)

    hifo = res["hifo"]  # 高成本先出：12.05 的批次先卖，同 LIFO
    assert hifo["sold_cost"] == pytest.approx(1707.5)
    assert hifo["realized_pnl"] == pytest.approx(532.5)

    avg = res["avg"]  # 均价 2210/200 = 11.05
    assert avg["sold_cost"] == pytest.approx(1657.5)
    assert avg["realized_pnl"] == pytest.approx(582.5)
    assert avg["remaining_cost"] == pytest.approx(552.5)
    assert avg["avg_cost"] == pytest.approx(11.05)

    for m in res.values():
        assert m["proceeds"] == pytest.approx(2240.0)
        assert m["buy_fees"] == pytest.approx(10.0) and m["sell_fees"] == pytest.approx(10.0)

    # 卖空不允许：写明第几笔
    with pytest.raises(ValueError, match="第 1 笔卖出 100 股超过当前持仓 0 股"):
        cost_basis([{"side": "sell", "shares": 100, "price": 10}], "fifo")
    with pytest.raises(ValueError, match="side 只能是 buy 或 sell"):
        cost_basis([{"side": "hold", "shares": 1, "price": 1}])
    with pytest.raises(ValueError, match="trades 不能为空"):
        cost_basis([])
    with pytest.raises(ValueError, match="method 只能是"):
        cost_basis(_trades(), "nope")
    with pytest.raises(ValueError, match="shares 必须> 0"):
        cost_basis([{"side": "buy", "shares": 0, "price": 1}])


def test_cost_basis_hifo_tie_and_full_close() -> None:
    import pytest
    from app.calculations.cost_basis import cost_basis

    # 两批同价：HIFO 同价先出早的（与 FIFO 一致）
    trades = [
        {"date": "2026-01-01", "side": "buy", "shares": 10, "price": 5},
        {"date": "2026-01-02", "side": "buy", "shares": 10, "price": 5},
        {"date": "2026-02-01", "side": "sell", "shares": 10, "price": 6},
    ]
    r = cost_basis(trades, "hifo")
    assert r["realized_pnl"] == pytest.approx(10.0)
    assert r["lots"][0]["date"] == "2026-01-02"

    # 清仓：剩余 0 股、成本 0、均价 0
    r2 = cost_basis(
        [*trades, {"date": "2026-03-01", "side": "sell", "shares": 10, "price": 4}],
        "avg",
    )
    assert r2["remaining_shares"] == 0.0 and r2["remaining_cost"] == 0.0 and r2["avg_cost"] == 0.0
    assert r2["realized_pnl"] == pytest.approx(10.0 - 10.0)


async def test_cost_basis_api(client) -> None:
    r = await client.post("/api/positions/cost-basis", json={"trades": _trades()})
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d["methods"]) == {"fifo", "lifo", "hifo", "avg"}
    assert d["methods"]["fifo"]["realized_pnl"] == 532.5 + 100.0

    r = await client.post("/api/positions/cost-basis", json={"trades": _trades(), "method": "avg"})
    assert r.status_code == 200
    assert r.json()["result"]["method"] == "avg"
    assert r.json()["result"]["realized_pnl"] == 582.5

    r = await client.post("/api/positions/cost-basis", json={"trades": []})
    assert r.status_code == 400
    r = await client.post(
        "/api/positions/cost-basis",
        json={"trades": [{"side": "sell", "shares": 10, "price": 10}]},
    )
    assert r.status_code == 400 and "超过当前持仓" in r.json()["error"]
    r = await client.post("/api/positions/cost-basis", json={"trades": _trades(), "method": "x"})
    assert r.status_code == 400


# ---------------- C1-05：.beancount 导出 / 导入（与 Fava 互通，严格子集） ----------------


async def test_beancount_export_and_roundtrip_import(client) -> None:
    _, token = await _user("c1-bc-src")
    cash = await _account(client, token, "1001", "库存现金", "asset")
    revenue = await _account(client, token, "4001", "营业收入", "income")
    await _period(client, token, 2026, 11)
    await _entry(client, token, "2026-11-15", [_line(cash, debit=1000), _line(revenue, credit=1000)], "销售收款")
    await _entry(client, token, "2026-11-18", [_line(cash, debit=88.5), _line(revenue, credit=88.5)], "草稿不导出", post=False)

    r = await client.get("/api/gl/beancount/export", headers=_headers(token))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["transactions"] == 1 and d["accounts"] == 2
    content = d["content"]
    assert 'option "operating_currency" "CNY"' in content
    assert "1970-01-01 open Assets:1001" in content
    assert "1970-01-01 open Income:4001" in content
    assert '2026-11-15 * "销售收款"' in content
    assert "  Assets:1001  1000.00 CNY" in content
    assert "  Income:4001  -1000.00 CNY" in content
    assert "草稿不导出" not in content  # 只导出已过账

    # 另一个租户：同 code 科目 + 期间，把导出的文本导进来
    _, token2 = await _user("c1-bc-dst")
    await _account(client, token2, "1001", "库存现金", "asset")
    await _account(client, token2, "4001", "营业收入", "income")
    await _period(client, token2, 2026, 11)

    # 默认 dry_run：只预览不写库
    r = await client.post(
        "/api/gl/beancount/import", json={"content": content}, headers=_headers(token2)
    )
    assert r.status_code == 200, r.text
    pv = r.json()
    assert pv["ok"] and pv["dry_run"] is True and pv["count"] == 1
    assert pv["transactions"][0]["date"] == "2026-11-15"
    assert pv["transactions"][0]["description"] == "销售收款"
    assert (await client.get("/api/gl/entries", headers=_headers(token2))).json()["entries"] == []

    # dry_run=false：生成草稿（不直接过账）
    r = await client.post(
        "/api/gl/beancount/import",
        json={"content": content, "dry_run": False},
        headers=_headers(token2),
    )
    assert r.status_code == 200, r.text
    imp = r.json()
    assert imp["ok"] and imp["count"] == 1 and len(imp["entries"]) == 1
    entry_id = imp["entries"][0]["id"]
    e = (await client.get(f"/api/gl/entries/{entry_id}", headers=_headers(token2))).json()
    assert e["status"] == "draft" and e["entry_date"] == "2026-11-15" and e["description"] == "销售收款"
    assert {ln["debit"] for ln in e["lines"]} == {1000.0, 0.0}
    assert {ln["credit"] for ln in e["lines"]} == {1000.0, 0.0}

    # 导出 → 解析 自洽（纯函数层）
    from app.calculations.beancount_text import parse_beancount

    parsed = parse_beancount(content)
    assert parsed["errors"] == [] and len(parsed["transactions"]) == 1
    assert parsed["transactions"][0]["debit_cents"] == 100000 == parsed["transactions"][0]["credit_cents"]
    assert set(parsed["open_accounts"]) == {"Assets:1001", "Income:4001"}


async def test_beancount_import_rejections(client) -> None:
    _, token = await _user("c1-bc-bad")
    await _account(client, token, "1001", "库存现金", "asset")
    await _account(client, token, "4001", "营业收入", "income")
    await _period(client, token, 2026, 11)

    def post(content: str, **kw):
        return client.post(
            "/api/gl/beancount/import", json={"content": content, **kw}, headers=_headers(token)
        )

    # 借贷不平衡
    r = await post('2026-11-15 * "不平"\n  Assets:1001  100.00 CNY\n  Income:4001  -90.00 CNY\n')
    assert r.status_code == 400 and "借贷不平衡" in r.text
    # 科目不存在
    r = await post('2026-11-15 * "无科目"\n  Assets:9999  10.00 CNY\n  Income:4001  -10.00 CNY\n')
    assert r.status_code == 400 and "Assets:9999" in r.text and "总账里没有" in r.text
    # 币种不是 CNY
    r = await post('2026-11-15 * "美元"\n  Assets:1001  10.00 USD\n  Income:4001  -10.00 CNY\n')
    assert r.status_code == 400 and "CNY" in r.text
    # 省略金额（elision）不支持
    r = await post('2026-11-15 * "省略"\n  Assets:1001  10.00 CNY\n  Income:4001\n')
    assert r.status_code == 400 and "不支持的会计分录" in r.text
    # 期间未打开
    r = await post('2026-12-15 * "未开期间"\n  Assets:1001  10.00 CNY\n  Income:4001  -10.00 CNY\n')
    assert r.status_code == 400 and "会计期间未打开" in r.text
    # 只有 open 没有交易 / 空内容
    r = await post("1970-01-01 open Assets:1001\n")
    assert r.status_code == 400 and "没有找到任何交易" in r.text
    r = await post("   ")
    assert r.status_code == 400 and "content 必填" in r.text
    # 一笔都没写进去
    assert (await client.get("/api/gl/entries", headers=_headers(token))).json()["entries"] == []


def test_parse_beancount_ignores_other_directives() -> None:
    from app.calculations.beancount_text import parse_beancount

    content = '''
; comment
option "title" "demo"
include "other.beancount"
1970-01-01 open Assets:1001
1970-01-01 open Income:4001
2026-01-01 commodity CNY
2026-11-01 price USD 7.15 CNY
2026-11-01 balance Assets:1001 100.00 CNY
2026-11-01 pad Assets:1001 Equity:Opening

2026-11-15 * "销售;收款"
  Assets:1001  1,000.50 CNY  ; 行内注释
  Income:4001  -1000.50 CNY
'''
    p = parse_beancount(content)
    assert p["errors"] == []
    assert p["open_accounts"] == ["Assets:1001", "Income:4001"]
    assert p["ignored"] >= 6
    assert len(p["transactions"]) == 1
    t = p["transactions"][0]
    assert t["description"] == "销售;收款"
    assert t["debit_cents"] == 100050 and t["credit_cents"] == 100050


# ---------------- C1-06：Fava 类 SQL 查询（只读内存 SQLite） ----------------


async def test_gl_sql_query_presets_and_selects(client) -> None:
    _, token = await _user("c1-sql")
    cash = await _account(client, token, "1001", "库存现金", "asset")
    revenue = await _account(client, token, "4001", "营业收入", "income")
    expense = await _account(client, token, "6601", "管理费用", "expense")
    await _period(client, token, 2026, 11)
    await _entry(client, token, "2026-11-15", [_line(cash, debit=1000), _line(revenue, credit=1000)], "收款")
    await _entry(client, token, "2026-11-20", [_line(expense, debit=300), _line(cash, credit=300)], "付费用")
    await _entry(client, token, "2026-11-21", [_line(cash, debit=1), _line(revenue, credit=1)], "草稿", post=False)

    r = await client.get("/api/gl/query/presets", headers=_headers(token))
    assert r.status_code == 200, r.text
    presets = r.json()["presets"]
    assert [p["id"] for p in presets] == ["trial_balance", "monthly", "unbalanced"]

    # 三个预设都能跑通
    for p in presets:
        r = await client.post("/api/gl/query", json={"sql": p["sql"]}, headers=_headers(token))
        assert r.status_code == 200, (p["id"], r.text)
        assert r.json()["ok"] is True

    # 试算平衡预设：现金 借 1000 贷 300 余 700；草稿不计入
    tb_sql = next(p["sql"] for p in presets if p["id"] == "trial_balance")
    d = (await client.post("/api/gl/query", json={"sql": tb_sql}, headers=_headers(token))).json()
    assert d["columns"] == ["code", "name", "type", "debit", "credit", "balance"]
    by_code = {row[0]: row for row in d["rows"]}
    assert by_code["1001"][3] == 1000.0 and by_code["1001"][4] == 300.0 and by_code["1001"][5] == 700.0
    assert by_code["4001"][5] == -1000.0 and by_code["6601"][5] == 300.0

    # 月度预设
    m_sql = next(p["sql"] for p in presets if p["id"] == "monthly")
    d = (await client.post("/api/gl/query", json={"sql": m_sql}, headers=_headers(token))).json()
    assert d["rows"] == [["2026-11", 1300.0, 1300.0]]  # 草稿不算

    # 不平清单：正常为空
    u_sql = next(p["sql"] for p in presets if p["id"] == "unbalanced")
    d = (await client.post("/api/gl/query", json={"sql": u_sql}, headers=_headers(token))).json()
    assert d["rows"] == []

    # 普通 SELECT / WITH / JOIN 聚合
    r = await client.post(
        "/api/gl/query",
        json={"sql": "SELECT code, name FROM accounts ORDER BY code"},
        headers=_headers(token),
    )
    d = r.json()
    assert d["columns"] == ["code", "name"]
    assert d["rows"] == [["1001", "库存现金"], ["4001", "营业收入"], ["6601", "管理费用"]]

    r = await client.post(
        "/api/gl/query",
        json={
            "sql": "SELECT e.status, COUNT(*) AS n FROM entries e GROUP BY e.status ORDER BY e.status"
        },
        headers=_headers(token),
    )
    assert r.json()["rows"] == [["draft", 1], ["posted", 2]]

    r = await client.post(
        "/api/gl/query",
        json={"sql": "WITH t AS (SELECT 1 AS x, 2 AS y) SELECT x + y AS s FROM t"},
        headers=_headers(token),
    )
    assert r.status_code == 200 and r.json()["rows"] == [[3]]

    # 行数上限 + truncated
    r = await client.post(
        "/api/gl/query",
        json={"sql": "SELECT id FROM entry_lines ORDER BY id", "limit": 2},
        headers=_headers(token),
    )
    d = r.json()
    assert d["row_count"] == 2 and d["truncated"] is True

    # 租户隔离：另一个用户查不到本租户科目
    _, token2 = await _user("c1-sql-other")
    r = await client.post(
        "/api/gl/query", json={"sql": "SELECT code FROM accounts"}, headers=_headers(token2)
    )
    assert r.status_code == 200 and r.json()["rows"] == []


async def test_gl_sql_query_is_readonly(client) -> None:
    _, token = await _user("c1-sql-ro")
    await _account(client, token, "1001", "库存现金", "asset")
    await _period(client, token, 2026, 11)

    bad = [
        "DELETE FROM accounts",
        "UPDATE accounts SET name='x'",
        "INSERT INTO accounts(id,code,name,type) VALUES(9,'x','x','asset')",
        "DROP TABLE accounts",
        "CREATE TABLE x(y)",
        "PRAGMA table_info(accounts)",
        "ATTACH DATABASE ':memory:' AS other",
        "VACUUM",
        "SELECT 1; DROP TABLE accounts",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM sqlite_schema",
        "SELECT load_extension('evil')",
        "SELECT 1 -- comment ok\n; DELETE FROM accounts",
        "",
        "   ",
    ]
    for sql in bad:
        r = await client.post("/api/gl/query", json={"sql": sql}, headers=_headers(token))
        assert r.status_code == 400, f"{sql!r} → {r.status_code} {r.text[:120]}"

    # 表还在（没被任何注入删掉）
    accounts = (await client.get("/api/gl/accounts", headers=_headers(token))).json()["accounts"]
    assert [a["code"] for a in accounts] == ["1001"]
    # 无 token → 401
    r = await client.post("/api/gl/query", json={"sql": "SELECT 1"})
    assert r.status_code == 401


# ---------------- C2-02：凭证列表筛选（status / 关键词） ----------------


async def test_gl_entries_filter_status_and_search(client) -> None:
    _, token = await _user("c2-list")
    cash = await _account(client, token, "1001", "库存现金", "asset")
    revenue = await _account(client, token, "4001", "营业收入", "income")
    await _period(client, token, 2026, 11)
    posted_id = (
        await _entry(client, token, "2026-11-15", [_line(cash, debit=1000), _line(revenue, credit=1000)], "销售收款")
    )["id"]
    draft_id = (
        await _entry(
            client, token, "2026-11-16", [_line(cash, debit=50), _line(revenue, credit=50)], "差旅报销 50%_off", post=False
        )
    )["id"]

    async def qs(query: str) -> list[int]:
        r = await client.get(f"/api/gl/entries?{query}", headers=_headers(token))
        assert r.status_code == 200, r.text
        return [e["id"] for e in r.json()["entries"]]

    assert await qs("status=posted") == [posted_id]
    assert await qs("status=draft") == [draft_id]
    assert set(await qs("status=all")) == {posted_id, draft_id}  # 非 draft/posted 视作不过滤
    assert await qs("q=差旅") == [draft_id]
    assert await qs("q=%E9%94%80%E5%94%AE") == [posted_id]  # URL 编码「销售」
    # 通配符按字面：% 和 _ 不会匹配任意字符
    assert await qs("q=50%25_off") == [draft_id]
    assert await qs("q=%25") == [draft_id]
    assert await qs("q=不存在的词") == []
    # 组合：期间 + 状态 + 关键词
    r = await client.get("/api/gl/entries?status=posted&q=差旅", headers=_headers(token))
    assert r.json()["entries"] == []
    # 无 token 401
    assert (await client.get("/api/gl/entries?status=draft")).status_code == 401


async def test_gl_entries_filter_entry_no_match(client) -> None:
    _, token = await _user("c2-list-no")
    cash = await _account(client, token, "1001", "库存现金", "asset")
    revenue = await _account(client, token, "4001", "营业收入", "income")
    await _period(client, token, 2026, 11)
    e = await _entry(client, token, "2026-11-15", [_line(cash, debit=10), _line(revenue, credit=10)], "买菜")
    entry_no = e["entry_no"]
    r = await client.get(f"/api/gl/entries?q={entry_no}", headers=_headers(token))
    assert [x["entry_no"] for x in r.json()["entries"]] == [entry_no]
    # 关键词首尾空格被忽略
    r = await client.get("/api/gl/entries?q=%20%20%E4%B9%B0%E8%8F%9C%20%20", headers=_headers(token))
    assert len(r.json()["entries"]) == 1
