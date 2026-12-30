"""只读取数子代理：独立上下文、只给只读工具、只回要点。"""

from __future__ import annotations

import json

import httpx
import pytest
from app import agent_subagent, llm
from app.agent_tooling import ALLOWED_IMPL, READ_TOOLS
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


def test_schemas_only_read() -> None:
    """子代理面只留只读工具：写工具/外部工具一个都不给。"""
    schemas = agent_subagent.schemas_for(READ_TOOLS)
    names = {t["function"]["name"] for t in schemas}
    read_names = {t["function"]["name"] for t in READ_TOOLS}
    assert names <= read_names
    assert names  # 至少有一个可用的


async def test_run_task_tool_then_summary(temp_db, monkeypatch) -> None:  # noqa: ARG001
    """子代理自己调一次只读工具，再只回要点；原始 JSON 不进主对话。"""
    seen: list[dict] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        tools = {t["function"]["name"] for t in (body.get("tools") or [])}
        assert "todo_write" not in tools and "delegate_read" not in tools
        has_tool_msg = any(m["role"] == "tool" for m in body["messages"])
        if not has_tool_msg:
            return _chat_resp(tool_calls=[_tc("get_market_view", {}, call_id="c1")])
        return _chat_resp(content="总市值 12.3 万元，持仓 2 只，集中度 68%。")

    _inject(monkeypatch, handler)
    brief = await agent_subagent.run_task(
        CFG, "查一下持仓总市值和集中度", READ_TOOLS, ALLOWED_IMPL
    )
    assert "12.3" in brief
    assert len(seen) == 2
    # 每轮工具面都只有只读工具；消息栈独立（system 是子代理的，不是主对话的）
    for body in seen:
        assert {t["function"]["name"] for t in (body.get("tools") or [])} <= {
            t["function"]["name"] for t in READ_TOOLS
        }
    assert seen[-1]["messages"][0]["role"] == "system"


async def test_run_task_without_tools_is_safe() -> None:
    assert "没有可用" in await agent_subagent.run_task(CFG, "查点东西", [], {})


async def test_subagent_validates_tool_args(temp_db, monkeypatch) -> None:  # noqa: ARG001
    """子代理调工具前也要过 validate_tool_args：多余字段被拦下并回填「参数校验失败」。"""
    seen: list[dict] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        tool_msgs = [m for m in body["messages"] if m["role"] == "tool"]
        if not tool_msgs:
            return _chat_resp(tool_calls=[_tc("get_trend", {"months": 3, "evil": "x"}, call_id="c1")])
        return _chat_resp(content="无结论")

    _inject(monkeypatch, handler)
    brief = await agent_subagent.run_task(CFG, "看看趋势", READ_TOOLS, ALLOWED_IMPL)
    assert brief == "无结论"
    tool_msg = [m for m in seen[-1]["messages"] if m["role"] == "tool"][-1]
    assert "参数校验失败" in tool_msg["content"]
