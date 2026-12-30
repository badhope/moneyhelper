"""Agent 核心审计修复的回归测试。

覆盖这一批从 `agent.py` / `agent_toolset.py` / `agent_pending.py` 里查出来的真问题：

1. 重复调用守卫（RepeatGuard）触发后旧实现往 messages 里塞 role=system 然后 break，
   assistant(tool_calls) 缺 tool 回应（同轮剩余 tool_call 也没回应）→ 下一轮请求
   被 OpenAI 兼容端点判 400，整轮问答降级成模板。现在必须用 role=tool 回填，
   同一轮剩下的调用也补上回应，消息序列保持合法。
2. 轮次用尽兜底成文把 MAX_TURNS 常量写死，没用按设置算出来的 turn_cap。
3. build_toolset 在有技能被关闭时把 tool_map 重置回全量 ALLOWED_IMPL，
   路由收窄（market/ledger）只收窄了 schema、没收窄执行层：模型喊一个没暴露的
   工具名也能被执行。
4. _pending_confirm_context 对旧数据里的无时区 created_at 做 aware - naive 相减
   抛 TypeError（只 catch 了 ValueError），「确认」审批回执直接炸。
"""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest
from app import agent, agent_config, db
from app.agent_pending import _pending_confirm_context


class _FakeLLM:
    def __init__(self, script: list[Any]) -> None:
        self.script = script
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        idx = min(len(self.calls) - 1, len(self.script) - 1)
        return self.script[idx]


def _tool_call(name: str, args: dict, cid: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=cid or f"call_{name}",
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(args)),
    )


def _fake_client(create) -> SimpleNamespace:
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def _assistant(content: str = "", tool_calls: list | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls))]
    )


@pytest.fixture
async def patch_model(monkeypatch, temp_db):
    def _install(script: list[Any]) -> _FakeLLM:
        fake = _FakeLLM(script)

        async def _create(**kwargs):
            return await fake(**kwargs)

        monkeypatch.setattr(agent.llm, "_get_client", lambda *a, **kw: _fake_client(_create))

        async def _cfg():
            return {"key": "test", "base": "http://fake", "model": "test-model",
                    "litellm_model": "openai/test-model"}

        monkeypatch.setattr(agent.llm, "_config", _cfg)
        return fake

    return _install


async def _noop_emit(_ev: dict) -> None:
    return None


def _assert_tool_pairs(messages: list[dict[str, Any]]) -> None:
    """每条 assistant(tool_calls) 里的每个 id 都必须有对应 role=tool 回应。"""
    pending: set[str] = set()
    for m in messages:
        role = m.get("role")
        if role == "assistant" and m.get("tool_calls"):
            assert not pending, f"上一轮 tool_calls 未被回应就来了新 assistant：{pending}"
            pending = {tc["id"] for tc in m["tool_calls"]}
        elif role == "tool":
            pending.discard(str(m.get("tool_call_id")))
        elif role == "system" and pending:
            raise AssertionError(f"tool_calls 未闭合就插入了 system 消息：{pending}")
        elif role == "user":
            assert not pending, f"user 消息前还有未回应的 tool_call：{pending}"
    assert not pending, f"未回填的 tool_call_id：{pending}"


async def test_repeat_guard_keeps_tool_call_pairing(patch_model) -> None:
    """连续 3 次同工具同参数 → 守卫叫停后消息仍合法，模型下一轮能正常成文。"""
    call = _tool_call("get_now", {})
    fake = patch_model([
        _assistant(tool_calls=[call]),  # 第 1 次：执行
        _assistant(tool_calls=[call]),  # 第 2 次：执行
        _assistant(tool_calls=[call]),  # 第 3 次：守卫叫停，只回 tool 消息不执行
        _assistant("最终答案"),
    ])

    out = await agent.run_agent(
        "现在几点",
        _noop_emit,
        [],
        "zh",
        system=agent.GENERAL_SYSTEM,
        tools_list=agent.GENERAL_TOOLS,
        impl_map=agent.GENERAL_IMPL,
        inject_memories=False,
    )

    assert out["answer"].strip() == "最终答案"
    assert out["tools_used"] == ["get_now", "get_now"]  # 第 3 次被跳过，不计入已用工具
    # 第 4 次决策调用带上了完整合法的消息序列
    assert len(fake.calls) >= 4
    msgs = fake.calls[3]["messages"]
    _assert_tool_pairs(msgs)
    last_tool = [m for m in msgs if m.get("role") == "tool"][-1]
    assert "已跳过" in last_tool["content"]


async def test_repeat_guard_fills_remaining_calls_in_same_turn(patch_model) -> None:
    """同一轮里先重复触发守卫、后面还挂着一个 tool_call：也要补上 role=tool 回应。"""
    call_a = _tool_call("get_now", {}, cid="c_a")
    call_b = _tool_call("get_now", {}, cid="c_b")
    fake = patch_model([
        _assistant(tool_calls=[call_a]),
        _assistant(tool_calls=[call_a]),
        _assistant(tool_calls=[call_a, call_b]),
        _assistant("收尾答案"),
    ])

    out = await agent.run_agent(
        "现在几点",
        _noop_emit,
        [],
        "zh",
        system=agent.GENERAL_SYSTEM,
        tools_list=agent.GENERAL_TOOLS,
        impl_map=agent.GENERAL_IMPL,
        inject_memories=False,
    )

    assert out["answer"].strip() == "收尾答案"
    msgs = fake.calls[3]["messages"]
    _assert_tool_pairs(msgs)
    answered = {m["tool_call_id"] for m in msgs if m.get("role") == "tool"}
    assert {"c_a", "c_b"} <= answered


async def test_parallel_batch_validates_tool_args(patch_model, monkeypatch) -> None:
    """同轮 2 个只读调用走并发预跑时，非法入参（多余字段）不能进 impl，只回填校验错误。"""
    seen: list[dict] = []

    async def _spy(args):
        seen.append(dict(args))
        return json.dumps({"points": []})

    monkeypatch.setitem(agent.ALLOWED_IMPL, "get_trend", _spy)
    good = _tool_call("get_trend", {"months": 3}, cid="ok")
    bad = _tool_call("get_trend", {"months": 3, "evil": "x"}, cid="bad")
    fake = patch_model([
        _assistant(tool_calls=[good, bad]),
        _assistant("答案"),
    ])
    out = await agent.run_agent("看趋势", _noop_emit, [], "zh")
    assert out["answer"].strip() == "答案"
    second = fake.calls[1]["messages"]
    tool_msgs = {m["tool_call_id"]: m["content"] for m in second if m.get("role") == "tool"}
    assert "参数校验失败" in tool_msgs["bad"]
    assert "参数校验失败" not in tool_msgs["ok"]
    # 修复前：并发预跑不做入参校验，带 evil 字段的参数会被原样送进 impl
    assert seen and all("evil" not in a for a in seen), seen


async def test_route_narrowing_not_undone_by_disabled_skill(temp_db) -> None:
    """关掉任一技能后，路由收窄的 tool_map 不能再悄悄放回全量工具。"""
    from app.agent_toolset import build_toolset

    cfg = await agent_config.get_config()
    skills = cfg.setdefault("skills", {})
    skills.setdefault("long_memory", {"name": "long_memory", "description": ""})["enabled"] = False
    await db.set_setting("agent_config", json.dumps(cfg, ensure_ascii=False))

    schemas, tool_map, _, _ = await build_toolset(None, None, route="market")
    names = {t["function"]["name"] for t in schemas}
    assert "get_market_view" in names
    assert "get_ledger_view" not in names
    # 执行层必须与工具面同口径：没收窄前 get_ledger_view 会被放回 tool_map 并被执行
    assert "get_market_view" in tool_map
    assert "get_ledger_view" not in tool_map
    assert "get_user_memory" not in tool_map  # 技能关闭依然生效


async def test_pending_confirm_context_accepts_naive_timestamp(temp_db) -> None:
    """旧数据 created_at 没带时区时，「确认」回执识别不能抛 TypeError。"""
    tid = "thread-naive-ts"
    await db.save_run(tid, "咖啡 3000", "需要确认", "待确认", route="nl_pending")
    naive_now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    await db.execute("UPDATE runs SET created_at=? WHERE thread_id=?", (naive_now, tid))

    ctx = await _pending_confirm_context("确认", tid)
    assert ctx is not None
    assert ctx["decision"] == "confirm"

async def test_delegate_read_malformed_args_does_not_crash(patch_model, monkeypatch) -> None:
    """delegate_read 的 arguments 是合法 JSON 但不是对象（"[1,2]"）时不能把整轮打崩。"""
    async def fake_run_task(*_a, **_k):
        return "子代理结果"

    monkeypatch.setattr(agent.agent_subagent, "run_task", fake_run_task)
    tc = SimpleNamespace(
        id="d1", type="function",
        function=SimpleNamespace(name="delegate_read", arguments="[1,2]"),
    )
    fake = patch_model([_assistant(tool_calls=[tc]), _assistant("答")])
    out = await agent.run_agent("深研一下", _noop_emit, [], "zh")
    assert out["answer"].strip() == "答"
    msgs = fake.calls[1]["messages"]
    assert any(m.get("role") == "tool" and m.get("tool_call_id") == "d1" for m in msgs)
