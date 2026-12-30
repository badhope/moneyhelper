"""A-17 计划 / 子代理 / Studio Hook 边界。

- `todo_write` 收到畸形 items（缺 title / 不是对象）：不能把已有计划清空，要提示重试；
- `delegate_read` 传空 task：子代理直接回指引，不发模型请求；
- Studio pre_tool Hook 抛异常：不阻断工具循环（Hook 故障按放行处理）。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from app import agent, agent_plan, agent_subagent
from app.agent_tooling import ALLOWED_IMPL, READ_TOOLS


def test_todo_write_invalid_items_keeps_previous_plan() -> None:
    st = agent_plan.PlanState()
    st.apply({"items": [{"title": "查持仓"}, {"title": "写结论"}]})
    before = list(st.steps)

    msg = st.apply({"items": [{"foo": "bar"}, "not-a-dict", {"title": "   "}]})
    assert "未收到有效计划项" in msg
    assert st.steps == before, "畸形 items 不得清空已有计划"

    # 非 list 的 items 同样保持旧计划
    assert "未收到计划项" in st.apply({"items": "oops"})
    assert st.steps == before


async def test_delegate_read_empty_task_returns_guidance() -> None:
    cfg = {"model": "m", "litellm_model": "openai/m", "provider": "openai", "base": ""}
    out = await agent_subagent.run_task(cfg, "   ", READ_TOOLS, ALLOWED_IMPL)
    assert "task 为空" in out or "缺少任务描述" in out


class _FakeLLM:
    def __init__(self, script):
        self.script = script
        self.calls = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        idx = min(len(self.calls) - 1, len(self.script) - 1)
        return self.script[idx]


def _tc(name: str, args: dict):
    return SimpleNamespace(
        id=f"call_{name}",
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(args)),
    )


def _assistant(content: str = "", tool_calls=None):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls))]
    )


async def test_pre_tool_hook_exception_does_not_block_loop(monkeypatch, temp_db) -> None:  # noqa: ARG001
    async def boom(*_a, **_k):
        raise RuntimeError("hook broken")

    monkeypatch.setattr(agent, "studio_pre_tool", boom)

    fake = _FakeLLM([
        _assistant(tool_calls=[_tc("get_trend", {"months": 3})]),
        _assistant("答案"),
    ])

    async def _create(**kwargs):
        return await fake(**kwargs)

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))
    monkeypatch.setattr(agent.llm, "_get_client", lambda *a, **kw: client)

    async def _cfg():
        return {"key": "test", "base": "http://fake", "model": "test-model",
                "litellm_model": "openai/test-model"}

    monkeypatch.setattr(agent.llm, "_config", _cfg)

    async def _noop(_ev):
        return None

    out = await agent.run_agent("看看趋势", _noop, [], "zh")
    assert out["answer"].strip() == "答案"
    assert out["tools_used"] == ["get_trend"], "Hook 抛异常后工具仍应执行"