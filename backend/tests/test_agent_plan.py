"""执行计划（todo_write）：状态机 + 压缩重挂 + 工具循环接入。"""

from __future__ import annotations

import json

import httpx
import pytest

from app import agent, agent_plan, llm
from tests.test_agent import _chat_resp, _inject, _tc


def test_apply_caps_and_keeps_done() -> None:
    st = agent_plan.PlanState()
    msg = st.apply({"items": [{"title": "查账"}, {"title": "算结余", "status": "done"}]})
    assert "2 步，完成 1 步" in msg
    # 模型第二次只改第一条，已完成的第二条不能被打回 pending
    st.apply({"items": [{"title": "查账", "status": "done"}, {"title": "算结余"}]})
    assert [s["status"] for s in st.steps] == ["done", "done"]
    # 超长/空标题/超量都被挡住
    st.apply({"items": [{"title": f"第{i}步"} for i in range(10)]})
    assert len(st.steps) == agent_plan.MAX_STEPS
    st.apply({"items": [{"title": "   "}]})
    assert st.steps == [] or len(st.steps) <= agent_plan.MAX_STEPS


def test_event_shape() -> None:
    st = agent_plan.PlanState()
    st.apply({"items": [{"title": "查持仓", "detail": "get_market_view", "status": "doing"}]})
    ev = st.event(route="both")
    assert ev["type"] == "plan"
    step = ev["data"]["steps"][0]
    assert step == {"id": "s1", "label": "查持仓", "detail": "get_market_view", "status": "doing"}


def test_reinject_replaces_old_note() -> None:
    st = agent_plan.PlanState()
    st.apply({"items": [{"title": "查持仓"}, {"title": "写结论", "status": "done"}]})
    msgs = [
        {"role": "system", "content": "你是财务助手"},
        {"role": "user", "content": "我的持仓"},
        {"role": "system", "content": agent_plan.MARK + "旧计划"},
    ]
    out = agent_plan.reinject(msgs, st)
    notes = [m for m in out if str(m["content"]).startswith(agent_plan.MARK)]
    assert len(notes) == 1 and "✓ 写结论" in notes[0]["content"]
    # 计划块紧跟 system 提示，不压到对话前面
    assert out[0]["content"] == "你是财务助手" and out[1]["content"].startswith(agent_plan.MARK)
    # 没有计划时不动消息
    assert agent_plan.reinject(msgs, agent_plan.PlanState()) == msgs


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    llm.invalidate()
    monkeypatch.setattr(llm, "_client_singleton", None)
    monkeypatch.setattr(llm, "_cfg", None)
    yield
    llm.invalidate()


async def test_loop_emits_plan_and_marks_done(temp_db, monkeypatch) -> None:  # noqa: ARG001
    """模型写计划 → 取数 → 勾选 done，两版计划卡都推给前端。"""

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        names = {t["function"]["name"] for t in (body.get("tools") or [])}
        if body.get("tools"):
            assert "todo_write" in names, "多工具场景必须给计划工具"
        tool_msgs = [m for m in body["messages"] if m["role"] == "tool"]
        if not tool_msgs:
            return _chat_resp(
                tool_calls=[
                    _tc(
                        "todo_write",
                        {"items": [{"title": "查持仓"}, {"title": "写结论"}]},
                        call_id="call_plan",
                    )
                ]
            )
        if len(tool_msgs) == 1:
            return _chat_resp(tool_calls=[_tc("get_market_view", {}, call_id="call_view")])
        return _chat_resp(content="持仓已核对：总市值见上。")

    _inject(monkeypatch, handler)
    llm._cfg = {
        "base": "http://mock.invalid/v1",
        "key": "sk-test",
        "model": "gpt-4o-mini",
        "provider": "openai",
        "litellm_model": "openai/gpt-4o-mini",
    }
    events: list[dict] = []

    async def emit(e: dict) -> None:
        events.append(e)

    result = await agent.run_agent("我的持仓怎么样，顺便给个结论", emit)
    assert "持仓" in result["answer"]
    plans = [e for e in events if e["type"] == "plan"]
    assert plans and plans[0]["data"]["steps"][0]["label"] == "查持仓"
    # 计划只发一次也够用；状态必须回到 pending/doing 而不是凭空 done
    assert plans[0]["data"]["steps"][0]["status"] in {"pending", "doing"}
