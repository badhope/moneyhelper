"""A-21 导入 / 解析核心审计：nlparse 复杂句、CSV BOM、导入 year_fill 时区。

修复的 bug：
1. 非法日历日期里的数字抢了真金额：「13月40日 午饭 20」旧解析出 amount=-40（取日期里的 40）。
   `_parse_date` 日历非法时把日期片段从文本摘掉（不再留给金额解析）。
2. nlparse 默认「今天」用服务器本地日期 → 改北京时间（today_cn）。
3. 通用 CSV 导入 year_fill（缺年份日期的补年）用服务器本地年月 → 改 now_cn()。
4. CSV 开头 BOM 没剥：首列表头带 \\ufeff（前端列名显示成「\\ufeff交易时间」）。
"""

from __future__ import annotations

from datetime import date, datetime

from app import nlparse
from app.tz import CN_TZ


def test_invalid_calendar_date_does_not_steal_amount() -> None:
    p1 = nlparse.parse("13月40日 午饭 20")
    assert p1 is not None and p1["amount"] == -20.0 and p1["item"] == "午饭"
    p2 = nlparse.parse("2026-13-45 打车 10")
    assert p2 is not None and p2["amount"] == -10.0
    p3 = nlparse.parse("12月32日 聚餐 300")
    assert p3 is not None and p3["amount"] == -300.0
    # 合法日期不受影响
    p4 = nlparse.parse("12月25日 聚餐 300")
    assert p4 is not None and p4["date"].endswith("-12-25") and p4["amount"] == -300.0


def test_nlparse_today_uses_beijing(monkeypatch) -> None:
    import app.nlparse_entry as entry

    monkeypatch.setattr(entry, "today_cn", lambda: date(2026, 1, 1))
    p = nlparse.parse("昨天 打车 32")
    assert p is not None and p["date"] == "2025-12-31"
    p2 = nlparse.parse("打车 32")
    assert p2 is not None and p2["date"] == "2026-01-01"


def test_nlparse_income_repay_multi_and_currency() -> None:
    income = nlparse.parse("工资到账 15000")
    assert income is not None and income["amount"] == 15000.0 and income["category"] == "收入"
    repay = nlparse.parse("还信用卡 3200")
    assert repay is not None and repay["amount"] == -3200.0 and repay["category"] == "还款"

    many = nlparse.parse_many("午餐 45 打车 28")
    assert many is not None and len(many) == 2
    assert {m["amount"] for m in many} == {-45.0, -28.0}

    cur = nlparse.parse("¥1,234.50 买衣服")
    assert cur is not None and cur["amount"] == -1234.5


def test_csv_bom_stripped() -> None:
    from app import csvimport

    content = "\ufeff交易时间,金额,收/支,商品说明\n2026-12-01,10,支出,午餐\n"
    parsed = csvimport.parse_csv(content)
    assert parsed["columns"][0] == "交易时间", repr(parsed["columns"][0])
    mapping = csvimport.detect_mapping(parsed["columns"])
    assert mapping["date"] == 0 and mapping["amount"] == 1
    rows, _ = csvimport.build_rows(mapping, parsed["columns"], parsed["rows"], year_fill="2026-12")
    assert rows and rows[0]["amount"] == -10.0


async def test_import_generic_year_fill_uses_beijing(client, monkeypatch) -> None:
    import app.routes.ledger_imports as li

    monkeypatch.setattr(li, "now_cn", lambda: datetime(2027, 1, 1, 0, 30, tzinfo=CN_TZ))
    content = "日期,金额,摘要\n12-05,-20,早餐\n"
    r = await client.post("/api/import/generic", json={"content": content})
    assert r.status_code == 200, r.text
    preview = r.json()["preview"]
    assert preview and preview[0]["date"] == "2027-12-05"