"""F-01 公式报表设计器：安全求值、模板 CRUD、期间变量、同比/环比。"""

from __future__ import annotations

import pytest
from app import auth, db
from app.calculations.formula_report import (
    MAX_FORMULA_LEN,
    MAX_PAREN_DEPTH,
    MAX_UNARY_CHAIN,
    evaluate_formula,
    validate_formula,
)
from app.tz import today_cn

_TODAY = today_cn()


def _period_offset(y: int, m: int, back: int) -> str:
    total = y * 12 + (m - 1) - back
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


_CUR = f"{_TODAY.year:04d}-{_TODAY.month:02d}"
_PREV = _period_offset(_TODAY.year, _TODAY.month, 1)


async def _user(username: str) -> tuple[int, str]:
    uid = await db.user_create(username, "pw-123456", username, "user")
    user = await db.user_get(uid)
    assert user is not None
    return uid, auth._make_jwt(user)


def _h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _open_periods(client, token: str) -> None:
    for p in (_CUR, _PREV):
        r = await client.post(
            "/api/gl/periods",
            json={"year": int(p[:4]), "month": int(p[5:7])},
            headers=_h(token),
        )
        assert r.status_code == 200, r.text


def test_formula_fullwidth_and_dos_guards() -> None:
    """全角括号/运算符归一化；超长/深嵌套/一元链/NaN 一律 ValueError 不递归爆栈。"""
    assert evaluate_formula("（1+2）*3", {}) == 9.0
    assert evaluate_formula("（revenue－cost）＊2", {"revenue": 10, "cost": 2}) == 16.0
    assert evaluate_formula("１２＋３", {}) == 15.0
    validate_formula("（1+2）*3")
    too_long = "1+" * (MAX_FORMULA_LEN // 2 + 1) + "1"
    too_deep = "(" * (MAX_PAREN_DEPTH + 8) + "1" + ")" * (MAX_PAREN_DEPTH + 8)
    too_many_unary = "-" * (MAX_UNARY_CHAIN + 8) + "1"
    for expr, word in (
        (too_long, "长度"),
        (too_deep, "嵌套"),
        (too_many_unary, "一元"),
    ):
        with pytest.raises(ValueError, match=word):
            evaluate_formula(expr, {})
        with pytest.raises(ValueError, match=word):
            validate_formula(expr)
    with pytest.raises(ValueError, match="有限"):
        evaluate_formula("x + 1", {"x": "nan"})


async def test_formula_preview_and_validation(client) -> None:
    _, token = await _user("fr-preview")
    await _open_periods(client, token)
    h = _h(token)
    rows = [
        {"label": "收入", "key": "rev", "formula": "revenue", "unit": "元"},
        {"label": "费用", "key": "exp", "formula": "expenses", "unit": "元"},
        {"label": "利润", "formula": "rev - exp", "unit": "元"},
        {"label": "利润率%", "formula": "利润 / rev * 100", "unit": "%"},
    ]
    r = await client.post(
        "/api/reports/formulas/preview",
        json={"rows": rows, "variables": {"revenue": 1000, "expenses": 600}},
        headers=h,
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["period"] == _CUR
    vals = [float(x["value"]) for x in out["rows"]]
    assert vals == [1000.0, 600.0, 400.0, 40.0]
    assert all(x["previous"] is None and x["pct"] is None for x in out["rows"])

    # 全角括号/运算符同样可求值（不会死循环）
    fw = await client.post(
        "/api/reports/formulas/preview",
        json={
            "rows": [{"label": "全角", "formula": "（revenue－expenses）＊2"}],
            "variables": {"revenue": 1000, "expenses": 600},
        },
        headers=h,
    )
    assert fw.status_code == 200, fw.text
    assert float(fw.json()["rows"][0]["value"]) == 800.0

    # 非法字符 / 除零 / 未知变量 / 非法期间 / 不存在的期间 → 400
    for body in (
        {"rows": [{"label": "x", "formula": "revenue; drop table"}]},
        {"rows": [{"label": "x", "formula": "revenue / 0"}], "variables": {"revenue": 1}},
        {"rows": [{"label": "x", "formula": "not_a_var + 1"}]},
        {"rows": [{"label": "x", "formula": "1+1"}], "period": "2026-13"},
        {"rows": [{"label": "x", "formula": "1+1"}], "period": "1999-01"},
        {"rows": [], "variables": {}},
        {"rows": [{"label": "x", "formula": "1"}], "compare": "bad"},
    ):
        bad = await client.post("/api/reports/formulas/preview", json=body, headers=h)
        assert bad.status_code == 400, (body, bad.text)

    # 期间变量端点
    rv = await client.get(f"/api/reports/formulas/variables?period={_CUR}", headers=h)
    assert rv.status_code == 200, rv.text
    assert rv.json()["period"] == _CUR
    assert "revenue" in rv.json()["variables"] and "total_assets" in rv.json()["variables"]
    assert (
        await client.get("/api/reports/formulas/variables?period=1999-01", headers=h)
    ).status_code == 400


async def test_formula_report_crud_and_compare(client) -> None:
    _, token = await _user("fr-crud")
    await _open_periods(client, token)
    h = _h(token)
    rows = [
        {"label": "收入", "key": "rev", "formula": "revenue"},
        {"label": "成本", "key": "cost", "formula": "expenses"},
        {"label": "利润", "formula": "rev - cost"},
        {"label": "奖金", "formula": "revenue * 0"},
    ]
    r = await client.post(
        "/api/reports/formulas",
        json={"name": "月度经营公式表", "description": "测试", "rows": rows},
        headers=h,
    )
    assert r.status_code == 200, r.text
    rep = r.json()["report"]
    rid = rep["id"]
    assert rep["definition"]["rows"][2]["formula"] == "rev - cost"

    dup = await client.post(
        "/api/reports/formulas", json={"name": "月度经营公式表", "rows": rows}, headers=h
    )
    assert dup.status_code == 400
    assert (await client.get("/api/reports/formulas", headers=h)).json()["reports"][0]["id"] == rid
    got = await client.get(f"/api/reports/formulas/{rid}", headers=h)
    assert got.status_code == 200 and got.json()["name"] == "月度经营公式表"
    assert (await client.get("/api/reports/formulas/999999", headers=h)).status_code == 404

    ev = await client.post(
        f"/api/reports/formulas/{rid}/evaluate",
        json={"variables": {"revenue": 1000, "expenses": 400}, "compare": "mom"},
        headers=h,
    )
    assert ev.status_code == 200, ev.text
    data = ev.json()
    assert data["period"] == _CUR and data["previous_period"] == _PREV
    assert [float(x["value"]) for x in data["rows"]] == [1000.0, 400.0, 600.0, 0.0]
    # 请求变量同时作用于对比期（情景测算）
    assert [float(x["previous"]) for x in data["rows"]] == [1000.0, 400.0, 600.0, 0.0]
    # 上期为 0 时 pct 为 None，避免除零
    assert data["rows"][3]["pct"] is None

    # 修改名称与固定变量，评估时请求变量优先
    up = await client.patch(
        f"/api/reports/formulas/{rid}",
        json={"name": "月度经营公式表v2", "variables": {"expenses": 300}},
        headers=h,
    )
    assert up.status_code == 200, up.text
    assert up.json()["report"]["definition"]["variables"]["expenses"] == 300
    ev2 = await client.post(
        f"/api/reports/formulas/{rid}/evaluate",
        json={"variables": {"revenue": 500}},
        headers=h,
    )
    assert ev2.status_code == 200
    assert [float(x["value"]) for x in ev2.json()["rows"]] == [500.0, 300.0, 200.0, 0.0]

    assert (await client.delete(f"/api/reports/formulas/{rid}", headers=h)).status_code == 200
    assert (await client.get(f"/api/reports/formulas/{rid}", headers=h)).status_code == 404
    assert (await client.delete(f"/api/reports/formulas/{rid}", headers=h)).status_code == 404
    assert (
        await client.post(f"/api/reports/formulas/{rid}/evaluate", json={}, headers=h)
    ).status_code == 400
