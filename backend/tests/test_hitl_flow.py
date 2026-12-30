"""A-16 HITL 端到端：取消、重复确认、nl_pending 过期。

已有覆盖：confirm 后内存清空仍可从磁盘恢复（test_graph_hitl_resume_survives_memory_clear）、
pending TTL 过期、/api/confirm 一次性 token。这里补上缺的三种：
1. resume_action(token, "cancel") → 已取消、无持仓变化、token 一次性；
2. 已 confirm 的 token 再 resume → 返回 None、不重复加仓；
3. 大额审批（nl_pending）隔了 2 小时再回「确认」→ 不再被当成审批回执。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app import (  # noqa: F401 — tools 先导入，避免 tools_action 循环导入
    db,
    service,
    tools,
    tools_action,
    tools_market,
)


def _quote_patch():
    async def with_quote(_sym):
        return {"price": 1250.0, "name": "贵州茅台", "symbol": "600519"}

    return with_quote


async def _run_buy():
    return await service.run_question("买入 600519 100 股", _noop_emit, None, "zh")


async def _noop_emit(_ev: dict) -> None:
    return None


async def test_hitl_cancel_does_not_write_and_consumes_token(temp_db, monkeypatch) -> None:  # noqa: ARG001
    from app import agent_graph

    for mod in (tools_action, tools_market):
        monkeypatch.setattr(mod, "quote_now", _quote_patch())

    async def _no_llm():
        return False

    monkeypatch.setattr(service.llm, "llm_available", _no_llm)
    before = {p["symbol"]: p["shares"] for p in await db.list_positions()}

    out = await _run_buy()
    token = out.get("pending_token")
    assert token, "写操作应生成待确认 token"

    ans = await agent_graph.resume_action(token, "cancel")
    assert ans is not None and ans.get("level") == "已取消"
    after = {p["symbol"]: p["shares"] for p in await db.list_positions()}
    assert after == before, "取消后持仓不得变化"
    # token 一次性：取消后再 resume 拿不到上下文
    assert await agent_graph.resume_action(token, "confirm") is None


async def test_hitl_repeat_confirm_is_noop(temp_db, monkeypatch) -> None:  # noqa: ARG001
    from app import agent_graph

    for mod in (tools_action, tools_market):
        monkeypatch.setattr(mod, "quote_now", _quote_patch())

    async def _no_llm():
        return False

    monkeypatch.setattr(service.llm, "llm_available", _no_llm)

    out = await _run_buy()
    token = out.get("pending_token")
    assert token
    first = await agent_graph.resume_action(token, "confirm")
    assert first is not None and first.get("level") == "已执行"
    shares_after_first = next(
        p["shares"] for p in await db.list_positions() if p["symbol"] == "600519"
    )
    # 重复确认：token 已消费 → None，持仓不再增加
    second = await agent_graph.resume_action(token, "confirm")
    assert second is None
    shares_after_second = next(
        p["shares"] for p in await db.list_positions() if p["symbol"] == "600519"
    )
    assert shares_after_second == shares_after_first


async def test_nl_pending_expired_confirm_is_not_approval(temp_db) -> None:  # noqa: ARG001
    from app.agent_pending import _pending_confirm_context

    tid = "thread-expired-approval"
    await db.save_run(tid, "工资 9000 已到账", "需要确认", "待确认", route="nl_pending")

    ctx = await _pending_confirm_context("确认", tid)
    assert ctx is not None and ctx["decision"] == "confirm"

    old = (datetime.now() - timedelta(hours=2)).astimezone().isoformat(timespec="seconds")
    await db.execute("UPDATE runs SET created_at=? WHERE thread_id=?", (old, tid))
    assert await _pending_confirm_context("确认", tid) is None, "过期审批回执不得再生效"