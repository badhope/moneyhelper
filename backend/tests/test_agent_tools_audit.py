"""A-08 只读工具审计：空库不造假象 + 时间口径统一北京时间。

探针（2026-12-30）逐个别名跑过 42 个只读工具（种子库 + 空库），发现的真问题：
1. `get_health_check` 空库（没持仓也没流水）返回 score=100 / grade=A「配置较为分散」——
   与 finalize 确定性体检的「空库走记账引导，不给 60 分假象」不一致，Agent 会照念「很好」。
2. 默认月份/日期用 `datetime.now()` / `date.today()`（服务器本地时区）：服务器跑 UTC 时，
   月初/月末边界与调度器（Asia/Shanghai）口径不一致 → 统一用 `app.tz` 的北京时间。
   - `tool_get_budget` / `tool_get_monthly_review` 的默认 month
   - `tool_get_fire_plan` 的当月统计
   - `tool_get_now` 直接回「服务器本地时间」→ 改北京时间
"""

from __future__ import annotations

import json
from datetime import date, datetime

from app import db, tools
from app.tz import CN_TZ


async def _clear_ledger() -> None:
    for t in ("positions", "transactions", "subscriptions", "debts", "goals"):
        await db.execute(f"DELETE FROM {t}")


async def test_health_check_tool_empty_ledger_has_no_fake_score(temp_db) -> None:
    await _clear_ledger()
    out = json.loads(await tools.tool_get_health_check({}))
    assert out.get("empty") is True
    assert "score" not in out


async def test_budget_default_month_is_beijing_month(temp_db, monkeypatch) -> None:
    import app.tools_views as views

    monkeypatch.setattr(views, "now_cn", lambda: datetime(2026, 1, 1, 0, 30, tzinfo=CN_TZ))
    out = json.loads(await tools.tool_get_budget({}))
    assert out["month"] == "2026-01"


async def test_monthly_review_default_month_is_beijing_month(temp_db, monkeypatch) -> None:
    import app.tools_views as views

    monkeypatch.setattr(views, "now_cn", lambda: datetime(2026, 1, 1, 0, 30, tzinfo=CN_TZ))
    out = json.loads(await tools.tool_get_monthly_review({}))
    assert out["month"] == "2026-01"


async def test_fire_plan_uses_beijing_month(temp_db, monkeypatch) -> None:
    await _clear_ledger()
    await db.add_transaction("2026-01-05", "工资", "收入", 10000)
    await db.add_transaction("2026-01-06", "房租", "居住", -3000)

    monkeypatch.setattr("app.tz.today_cn", lambda: date(2026, 1, 15))
    out = await tools.tool_get_fire_plan({})
    data = json.loads(out)
    assert "annual_expense" in data
    assert data["annual_expense"] == 36000.0


async def test_get_now_is_beijing_time(temp_db, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.tz.now_cn",
        lambda: datetime(2026, 1, 1, 0, 30, 0, tzinfo=CN_TZ),
    )
    out = await tools.tool_get_now({})
    assert "2026-01-01 00:30:00" in out and "北京" in out