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
    assert calls == []  # 未设预算不应扫用量表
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

    calls: list[str] = []

    async def fake_sum(since: str) -> int:
        # 先算今日、再算本月（月初当天两个起点相同，不能靠日期字符串区分）
        calls.append(since)
        return 50 if len(calls) == 1 else 600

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


async def test_sum_reads_llm_calls(temp_db) -> None:
    """预算口径以 llm_calls 为准：叙述、JSON、工具轮的花费都要算进去。"""
    from app import db

    await db.record_llm_call(kind="narrate", model="gpt-4o-mini", prompt_tokens=100, completion_tokens=50)
    await db.record_llm_call(kind="tool", model="gpt-4o-mini", prompt_tokens=200, completion_tokens=30)
    assert await llm_budget._sum_since("2000-01-01T00:00:00+08:00") == 380


async def test_real_budget_blocks_when_usage_exceeds(temp_db, monkeypatch) -> None:
    """真库口径：有没有超限要由 llm_calls 的真实行数决定，而不是永远 fail-open。"""
    from app import db

    async def fake_settings():
        return {llm_budget.DAILY_KEY: "100", llm_budget.MONTHLY_KEY: "0"}

    monkeypatch.setattr("app.db.get_settings", fake_settings)
    llm_budget.invalidate()
    await db.record_llm_call(kind="narrate", model="m", prompt_tokens=80, completion_tokens=40)

    st = await llm_budget.state()
    assert st["used_today"] == 120
    assert st["exhausted"] is True and st["reason"] == "daily"
    assert await llm_budget.allow() is False


async def test_sum_counts_legacy_runs_without_double_counting(temp_db) -> None:
    """升级当天：runs 里的历史用量要算进来，但同一次成文不能算两遍。"""
    from app import db

    await db.save_run("t1", "q", "a", "", tokens={"prompt": 60, "completion": 40})
    assert await llm_budget._sum_since("2000-01-01T00:00:00+08:00") == 100

    # 升级后同一次成文在 llm_calls 也留了 narrate 行 → 去重后仍是 100
    await db.record_llm_call(kind="narrate", model="m", prompt_tokens=60, completion_tokens=40)
    assert await llm_budget._sum_since("2000-01-01T00:00:00+08:00") == 100

    # 工具轮多出来的部分照常计入
    await db.record_llm_call(kind="tool", model="m", prompt_tokens=200, completion_tokens=0)
    assert await llm_budget._sum_since("2000-01-01T00:00:00+08:00") == 300
