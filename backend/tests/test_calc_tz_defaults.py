"""A-20 计算内核口径审计：默认「今天 / 本月」统一走北京时间（app.tz）。

审查发现（2026-12-30）：计算内核里多处默认日期用服务器本机时间
（`datetime.now()` / `date.today()` / `datetime.now().astimezone().date()`）：
服务器跑 UTC 时，月初/月末边界与调度器（Asia/Shanghai）差一天 → 月份取错、
距截止月少算/多算一个月、现金流窗口错位。已全部改为 `app.tz` 的
`now_cn()` / `today_cn()`，并用「把北京时间钉在 2026-01-01、系统时间不在 1 月」
的方式钉住 8 个入口的默认口径。
"""

from __future__ import annotations

from datetime import date, datetime

from app.tz import CN_TZ

JAN1 = date(2026, 1, 1)


def test_month_prefix_uses_beijing(monkeypatch) -> None:
    import app.analysis_views as views

    monkeypatch.setattr(
        views, "now_cn", lambda: datetime(2026, 1, 1, 0, 30, tzinfo=CN_TZ)
    )
    assert views._month_prefix() == "2026-01"


def test_goal_progress_months_left_uses_beijing(monkeypatch) -> None:
    import app.analysis_health as health

    monkeypatch.setattr(
        health, "now_cn", lambda: datetime(2026, 1, 1, 0, 30, tzinfo=CN_TZ)
    )
    out = health.goal_progress(
        [{"name": "买房", "target": 100000, "saved": 0, "deadline": "2026-03"}]
    )
    assert out[0]["months_left"] == 2


def test_calculate_goal_progress_default_today_beijing(monkeypatch) -> None:
    import app.calculations.goals as goals_mod

    monkeypatch.setattr(goals_mod, "today_cn", lambda: JAN1)
    out = goals_mod.calculate_goal_progress(
        [{"name": "买房", "target": 120000, "saved": 0,
          "monthly_contribution": 0, "deadline": "2026-03"}]
    )
    assert out[0].months_remaining == 2


def test_calculate_net_worth_default_date_beijing(monkeypatch) -> None:
    import app.calculations.net_worth as nw

    monkeypatch.setattr(nw, "today_cn", lambda: JAN1)
    snap = nw.calculate_net_worth([{"shares": 100, "last": 10.0, "kind": "股票"}])
    assert snap.date == JAN1


def test_plan_payoff_default_start_month_beijing(monkeypatch) -> None:
    import app.calculations.debt_payoff as dp

    monkeypatch.setattr(dp, "today_cn", lambda: date(2026, 1, 15))
    plan = dp.plan_payoff([{"name": "信用卡", "balance": 1000, "rate": 0, "min_payment": 1000}])
    assert plan.debt_free_date and plan.debt_free_date.startswith("2026-02")


def test_next_run_date_default_today_beijing(monkeypatch) -> None:
    import app.calculations.valuation as val

    monkeypatch.setattr(val, "today_cn", lambda: JAN1)
    assert val.next_run_date(15, "monthly") == date(2026, 1, 15)


def test_detect_subscriptions_default_today_beijing(monkeypatch) -> None:
    import importlib

    det = importlib.import_module("app.calculations.cashflow_detect")

    monkeypatch.setattr(det, "today_cn", lambda: JAN1)
    txs = [
        {"date": "2025-10-05", "item": "云盘会员", "category": "订阅", "amount": -30},
        {"date": "2025-11-05", "item": "云盘会员", "category": "订阅", "amount": -30},
        {"date": "2025-12-05", "item": "云盘会员", "category": "订阅", "amount": -30},
    ]
    out = det.detect_subscriptions(txs)
    assert out["count"] == 1
    assert out["items"][0]["next_expected"] == "2026-01-04"  # 中位间隔 30.5 → 30 天
    assert out["items"][0]["days_until_next"] == 3


def test_detect_anomalies_window_uses_beijing(monkeypatch) -> None:
    import importlib

    det = importlib.import_module("app.calculations.cashflow_detect")

    monkeypatch.setattr(det, "today_cn", lambda: JAN1)
    txs = [
        {"date": "2025-11-01", "item": "超市", "category": "购物", "amount": -100},
        {"date": "2025-11-15", "item": "超市", "category": "购物", "amount": -105},
        {"date": "2025-12-01", "item": "超市", "category": "购物", "amount": -95},
        {"date": "2025-12-15", "item": "超市", "category": "购物", "amount": -102},
        {"date": "2025-12-31", "item": "超市", "category": "购物", "amount": -900},
    ]
    out = det.detect_anomalies(txs, lookback_days=120)
    assert out["count"] == 1, out


def test_cashflow_forecast_default_today_beijing(monkeypatch) -> None:
    import importlib

    fc = importlib.import_module("app.calculations.cashflow_forecast")

    monkeypatch.setattr(fc, "today_cn", lambda: JAN1)
    txs = []
    for m in range(7, 13):
        txs.append({"date": f"2025-{m:02d}-05", "item": "工资", "category": "收入", "amount": 10000})
        txs.append({"date": f"2025-{m:02d}-10", "item": "房租", "category": "居住", "amount": -4000})
    default = fc.cashflow_forecast(txs)
    explicit = fc.cashflow_forecast(txs, as_of=JAN1)
    assert default == explicit