"""模型用量闸：预算判定、缓存与 fail-open。

不碰真库：设置与 token 汇总都用桩替换，验证的是闸门逻辑本身。
"""

from __future__ import annotations

import pytest
from app import llm_budget


@pytest.fixture(autouse=True)
def _clean_cache():
    llm_budget.invalidate()
    yield
    llm_budget.invalidate()


def test_limit_parse() -> None:
    assert llm_budget._limit("") == 0
    assert llm_budget._limit("abc") == 0
    assert llm_budget._limit(-5) == 0
    assert llm_budget._limit("120000") == 120000
    assert llm_budget._limit(1_000_000) == 1_000_000


async def test_no_budget_means_allow(monkeypatch) -> None:
    calls: list[str] = []

    async def fake_settings():
        return {llm_budget.DAILY_KEY: "0", llm_budget.MONTHLY_KEY: "0"}

    async def fake_sum(since: str) -> int:
        calls.append(since)
        return 999

    monkeypatch.setattr("app.db.get_settings", fake_settings)
    monkeypatch.setattr(llm_budget, "_sum_since", fake_sum)
    st = await llm_budget.state()
    assert st["exhausted"] is False
    assert calls == []  # 未设预算不应扫 runs 表
    assert await llm_budget.allow() is True


async def test_daily_exhausted(monkeypatch) -> None:
    async def fake_settings():
        return {llm_budget.DAILY_KEY: "1000", llm_budget.MONTHLY_KEY: "0"}

    async def fake_sum(since: str) -> int:
        return 1200

    monkeypatch.setattr("app.db.get_settings", fake_settings)
    monkeypatch.setattr(llm_budget, "_sum_since", fake_sum)
    st = await llm_budget.state()
    assert st["exhausted"] is True
    assert st["reason"] == "daily"
    assert await llm_budget.allow() is False


async def test_monthly_exhausted(monkeypatch) -> None:
    async def fake_settings():
        return {llm_budget.DAILY_KEY: "0", llm_budget.MONTHLY_KEY: "500"}

    async def fake_sum(since: str) -> int:
        # 月初串是「YYYY-MM-01T00:00:00+08:00」，今日串是当天日期
        return 600 if since[8:10] == "01" and "T00:00:00" in since else 50

    monkeypatch.setattr("app.db.get_settings", fake_settings)
    monkeypatch.setattr(llm_budget, "_sum_since", fake_sum)
    st = await llm_budget.state()
    assert st["used_today"] == 50
    assert st["used_month"] == 600
    assert st["reason"] == "monthly"


async def test_fail_open_on_error(monkeypatch) -> None:
    async def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr("app.db.get_settings", boom)
    st = await llm_budget.state()
    assert st["exhausted"] is False
    assert st["reason"] == "check_failed"
    assert await llm_budget.allow() is True  # 预算查不出来不能卡死问答


async def test_cache_until_invalidate(monkeypatch) -> None:
    calls = {"n": 0}

    async def fake_settings():
        calls["n"] += 1
        return {llm_budget.DAILY_KEY: "1", llm_budget.MONTHLY_KEY: "0"}

    async def fake_sum(since: str) -> int:
        return 1  # 恰好等于上限 → 超限

    monkeypatch.setattr("app.db.get_settings", fake_settings)
    monkeypatch.setattr(llm_budget, "_sum_since", fake_sum)
    await llm_budget.state()
    await llm_budget.state()
    assert calls["n"] == 1  # 60s 内复用
    llm_budget.invalidate()
    await llm_budget.state()
    assert calls["n"] == 2
