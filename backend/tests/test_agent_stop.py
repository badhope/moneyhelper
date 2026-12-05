"""优雅停止 + Anthropic 缓存标记：停止要保留部分回答，缓存只标给认它的端点。"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from app import agent, agent_stop, llm, llm_stream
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
    agent_stop.bind("")
    agent_stop._stops.clear()


# ---------------------------------------------------------------------------
# 停止信号注册表
# ---------------------------------------------------------------------------


def test_stop_registry_request_clear_and_bind() -> None:
    agent_stop.bind("t1")
    assert not agent_stop.stopped()
    agent_stop.request("t1")
    assert agent_stop.stopped()
    agent_stop.request("t1")  # 幂等
    agent_stop.clear("t1")
    assert not agent_stop.stopped()
    # 未绑定的上下文（后台任务）永远不受影响
    agent_stop.bind("")
    agent_stop.request("t2")
    assert not agent_stop.stopped()


def test_stop_registry_evicts_over_cap() -> None:
    for i in range(agent_stop._MAX + 5):
        agent_stop.request(f"t{i}")
    assert len(agent_stop._stops) <= agent_stop._MAX
    assert "t0" not in agent_stop._stops  # 先进先出淘汰


# ---------------------------------------------------------------------------
# agent 循环：工具执行中点停止 → 不再发下一轮模型请求，部分步骤保留
# ---------------------------------------------------------------------------


async def test_run_agent_stops_between_turns(temp_db, monkeypatch) -> None:  # noqa: ARG001
    import app.agent_tooling as tooling

    calls = 0

    async def _impl(_args):
        agent_stop.request("t-stop")  # 工具执行期间用户点了停止
        return "持仓 12.3 万"

    monkeypatch.setitem(tooling.ALLOWED_IMPL, "get_market_view", _impl)

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert calls == 1, "停止后不应再发起模型请求"
        return _chat_resp(tool_calls=[_tc("get_market_view", {})])

    _inject(monkeypatch, handler)
    llm._cfg = CFG

    async def emit(_e: dict) -> None:
        return None

    result = await asyncio.wait_for(
        agent.run_agent("看持仓", emit, thread_id="t-stop"), 10
    )
    assert result["stopped"] is True
    assert result["answer"] == "已停止生成。"
    assert [s["name"] for s in result["steps"]] == ["get_market_view"]
    assert calls == 1


# ---------------------------------------------------------------------------
# 流式收尾：停止时保留已吐出的部分回答
# ---------------------------------------------------------------------------


class _FakeStream:
    def __init__(self, parts: list[str], stop_after_first: bool) -> None:
        self.parts = parts
        self.stop_after_first = stop_after_first
        self.closed = False

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for i, p in enumerate(self.parts):
            if i == 1 and self.stop_after_first:
                agent_stop.request("t-stream")
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=p))])

    async def close(self) -> None:
        self.closed = True


async def test_stream_final_answer_keeps_partial_on_stop() -> None:
    agent_stop.bind("t-stream")
    stream = _FakeStream(["第一段。", "第二段。", "第三段。"], stop_after_first=True)

    async def _create(**_kw):
        return stream

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))

    async def emit(_e: dict) -> None:
        return None

    text = await agent._stream_final_answer(client, CFG, [], None, emit)
    assert text == "第一段。"  # 停止前已吐出的部分保留
    assert stream.closed


async def test_final_answer_result_stopped_empty_is_not_failure(temp_db, monkeypatch) -> None:  # noqa: ARG001
    agent_stop.bind("t-empty")
    agent_stop.request("t-empty")

    async def _empty(*_a, **_kw):
        return ""

    monkeypatch.setattr(agent, "_stream_final_answer", _empty)

    async def emit(_e: dict) -> None:
        return None

    out = await agent.final_answer_result(
        None, CFG, [], None, emit, steps=[], used_tools=[], tool_counts={}
    )
    assert out["answer"] == "已停止生成。"
    assert out["stopped"] is True


async def test_wrap_up_skips_llm_when_stopped() -> None:
    agent_stop.bind("t-wrap")
    agent_stop.request("t-wrap")

    async def _boom(*_a, **_kw):
        raise AssertionError("停止后不应再发收尾请求")

    async def emit(_e: dict) -> None:
        return None

    import app.agent_turn as turn

    orig = agent._stream_final_answer
    agent._stream_final_answer = _boom
    try:
        out = await turn.wrap_up_answer(None, CFG, [], emit, steps=[], max_turns=6)
    finally:
        agent._stream_final_answer = orig
    assert out["stopped"] is True
    assert out["answer"] == "已停止生成。"


# ---------------------------------------------------------------------------
# /api/ask/stop 端点
# ---------------------------------------------------------------------------


async def test_ask_stop_endpoint(client) -> None:  # noqa: ARG001 — 需要 ASGI
    bad = await client.post("/api/ask/stop", json={})
    assert bad.status_code == 400
    ok = await client.post("/api/ask/stop", json={"thread_id": "t-api"})
    assert ok.status_code == 200 and ok.json()["ok"] is True
    assert agent_stop._stops["t-api"].is_set()


# ---------------------------------------------------------------------------
# 缓存标记：只给 Anthropic 系，且真的随请求发出去
# ---------------------------------------------------------------------------


def test_cache_mark_only_for_claude() -> None:
    msgs = [{"role": "system", "content": "你是财务助手"}, {"role": "user", "content": "hi"}]
    assert llm_stream.cache_mark(msgs, "openai/gpt-4o-mini") is msgs
    assert llm_stream.cache_mark(msgs, "doubao/seed") is msgs
    out = llm_stream.cache_mark(msgs, "anthropic/claude-sonnet-4")
    block = out[0]["content"][0]
    assert block["cache_control"] == {"type": "ephemeral"}
    assert block["text"] == "你是财务助手"
    assert out[1] is msgs[1]  # 非 system 不动
    # 幂等：已是块形态不重复标记
    assert llm_stream.cache_mark(out, "anthropic/claude-sonnet-4") is out
    # 原 messages 不被就地修改
    assert isinstance(msgs[0]["content"], str)


def test_cache_mark_marks_last_system() -> None:
    msgs = [
        {"role": "system", "content": "主提示"},
        {"role": "user", "content": "q"},
        {"role": "system", "content": "会话项目指令"},
    ]
    out = llm_stream.cache_mark(msgs, "claude-3-5-sonnet")
    assert isinstance(out[0]["content"], str)
    assert out[2]["content"][0]["cache_control"] == {"type": "ephemeral"}


async def test_cache_control_reaches_wire(temp_db, monkeypatch) -> None:  # noqa: ARG001
    seen: list[dict] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return _chat_resp(content="好")

    _inject(monkeypatch, handler)
    llm._cfg = {**CFG, "model": "claude-sonnet-4", "litellm_model": "anthropic/claude-sonnet-4"}

    async def emit(_e: dict) -> None:
        return None

    await asyncio.wait_for(agent.run_agent("你好", emit, tools_list=[]), 10)
    system = [m for m in seen[0]["messages"] if m["role"] == "system"]
    assert any(
        isinstance(m["content"], list) and m["content"][0].get("cache_control")
        for m in system
    )


# ---------------------------------------------------------------------------
# 缓存命中 token：解析与落库
# ---------------------------------------------------------------------------


def test_cached_of_reads_both_shapes() -> None:
    assert llm_stream._cached_of(None) == 0
    assert llm_stream._cached_of(SimpleNamespace()) == 0
    assert llm_stream._cached_of(
        SimpleNamespace(prompt_tokens_details=SimpleNamespace(cached_tokens=120))
    ) == 120
    assert llm_stream._cached_of(
        SimpleNamespace(prompt_tokens_details={"cached_tokens": 80})
    ) == 80
    assert llm_stream._cached_of(SimpleNamespace(cache_read_input_tokens=200)) == 200


async def test_trace_records_cached_tokens(temp_db) -> None:  # noqa: ARG001 — 需要库
    from app import db

    resp = SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=500,
            completion_tokens=20,
            prompt_tokens_details=SimpleNamespace(cached_tokens=400),
        )
    )
    await llm_stream._trace("tool", CFG, resp, 0.0)
    rows = await db.recent_llm_calls(limit=1)
    assert rows[0]["cached_tokens"] == 400


async def test_save_run_stopped_roundtrip(temp_db) -> None:  # noqa: ARG001 — 需要库
    from app import db

    await db.save_run("t-s", "q", "部分回答", "L1 洞察", stopped=True)
    await db.save_run("t-s", "q2", "完整回答", "L1 洞察")
    rows = await db.list_runs("t-s")
    by_q = {r["question"]: r for r in rows}
    assert by_q["q"]["stopped"] == 1
    assert by_q["q2"]["stopped"] == 0