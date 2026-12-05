"""同轮多只读工具并发：两个工具各自等到对方进场才返回，串行会直接超时。"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from app import agent, llm
from tests.test_agent import _chat_resp, _inject, _tc

CFG = {
    "base": "http://mock.invalid/v1",
    "key": "sk-test",
    "model": "gpt-4o-mini",
    "provider": "openai",
    "litellm_model": "openai/gpt-4o-mini",
}


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    llm.invalidate()
    monkeypatch.setattr(llm, "_client_singleton", None)
    monkeypatch.setattr(llm, "_cfg", None)
    yield
    llm.invalidate()


async def test_two_read_tools_run_concurrently(temp_db, monkeypatch) -> None:  # noqa: ARG001
    import app.agent_tooling as tooling

    gate = asyncio.Event()
    entered: set[str] = set()

    def make(tag: str, text: str):
        async def _impl(_args):
            entered.add(tag)
            if len(entered) >= 2:
                gate.set()
            # 3s 内等不到另一个工具进场就说明是串行执行的
            await asyncio.wait_for(gate.wait(), 3)
            return text

        return _impl

    monkeypatch.setitem(tooling.ALLOWED_IMPL, "get_market_view", make("market", "持仓 12.3 万"))
    monkeypatch.setitem(tooling.ALLOWED_IMPL, "get_budget", make("budget", "本月剩余 2600"))

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        tool_msgs = [m for m in body["messages"] if m["role"] == "tool"]
        if not tool_msgs:
            return _chat_resp(
                tool_calls=[
                    _tc("get_market_view", {}, call_id="c1"),
                    _tc("get_budget", {}, call_id="c2"),
                ]
            )
        assert [m["tool_call_id"] for m in tool_msgs] == ["c1", "c2"]
        assert "12.3" in tool_msgs[0]["content"] and "2600" in tool_msgs[1]["content"]
        return _chat_resp(content="持仓 12.3 万，本月还剩 2600。")

    _inject(monkeypatch, handler)
    llm._cfg = CFG
    events: list[dict] = []

    async def emit(e: dict) -> None:
        events.append(e)

    result = await asyncio.wait_for(agent.run_agent("看持仓和预算", emit), 12)
    assert "2600" in result["answer"]
    assert result["tools_used"] == ["get_market_view", "get_budget"]
    # 两条 running + 两条 done 事件都按原顺序发出
    running = [e["data"]["name"] for e in events if e["type"] == "tool" and e["data"]["status"] == "running"]
    assert running == ["get_market_view", "get_budget"]
