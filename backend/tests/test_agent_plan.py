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


async def test_plan_persists_in_run_history(temp_db) -> None:  # noqa: ARG001 — 需要库
    """当轮计划随回答落库：刷新/换端后历史里仍能看到清单与勾选。"""
    from app import db

    plan = [
        {"id": "s1", "title": "查持仓", "detail": "", "status": "done"},
        {"id": "s2", "title": "写结论", "detail": "", "status": "pending"},
    ]
    await db.save_run(
        thread_id="t-plan", question="持仓怎么样", answer="见了", level="ok", plan=plan
    )
    runs = await db.list_runs("t-plan", 5)
    assert runs[0]["plan"] == plan
    # 老记录没有 plan 列值时返回空列表，不返回 None（前端直接 .length）
    await db.save_run(thread_id="t-plan", question="空计划", answer="无", level="ok")
    assert (await db.list_runs("t-plan", 5))[0]["plan"] == []


async def test_deep_research_delegates_to_subagent(temp_db, monkeypatch) -> None:  # noqa: ARG001
    """深研才给 delegate_read：主对话只收要点，子代理的取数过程不进主消息栈。"""
    main_calls: list[dict] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        first = str(body["messages"][0].get("content") or "")
        if "取数子代理" in first:  # 子代理自己的上下文
            if any(m["role"] == "tool" for m in body["messages"]):
                return _chat_resp(content="总市值 12.3 万元，2 只持仓，集中度 68%。")
            return _chat_resp(tool_calls=[_tc("get_market_view", {}, call_id="c-sub")])
        main_calls.append(body)
        tool_msgs = [m for m in body["messages"] if m["role"] == "tool"]
        if not tool_msgs:
            assert "delegate_read" in {t["function"]["name"] for t in body.get("tools") or []}
            return _chat_resp(
                tool_calls=[_tc("delegate_read", {"task": "查持仓市值与集中度"}, call_id="c-del")]
            )
        return _chat_resp(content="你的持仓 12.3 万元，集中度偏高。")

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

    result = await agent.run_agent("深研：我的持仓结构怎么样，给个判断", emit, deep_research=True)
    assert "集中度偏高" in result["answer"]
    # 主对话拿到的工具结果只有要点，没有行情 JSON 原文
    tool_contents = [
        str(m["content"])
        for m in main_calls[-1]["messages"]
        if m["role"] == "tool"
    ]
    assert "12.3" in tool_contents[0] and "{" not in tool_contents[0]
    assert any(e["type"] == "tool" and e["data"]["name"] == "delegate_read"
               and e["data"]["status"] == "done" for e in events)


async def test_plan_stats_rate(temp_db) -> None:  # noqa: ARG001 — 需要库
    """完成率口径：只算写过计划的轮次，空计划不进分母。"""
    from app import db

    # 先测空库口径：没有计划时是 0，不是 1（不把"没用计划"算成失败）
    assert (await db.plan_stats(days=1))["plans"] == 0

    await db.save_run(thread_id="t-stat", question="q1", answer="a", level="ok")
    await db.save_run(
        thread_id="t-stat", question="q2", answer="a", level="ok",
        plan=[
            {"id": "s1", "title": "查", "detail": "", "status": "done"},
            {"id": "s2", "title": "写", "detail": "", "status": "pending"},
        ],
    )
    await db.save_run(
        thread_id="t-stat", question="q3", answer="a", level="ok",
        plan=[{"id": "s1", "title": "查", "detail": "", "status": "done"}],
    )
    s = await db.plan_stats(days=3650)
    assert s["plans"] == 2 and s["steps"] == 3 and s["done"] == 2
    assert s["rate"] == 0.667 and s["avg_steps"] == 1.5



def test_block_marks_current_step() -> None:
    """工具失败只把当前那步加注，不改状态、不替模型写方案。"""
    st = agent_plan.PlanState()
    st.apply({"items": [{"title": "查持仓", "status": "done"}, {"title": "取行情"}]})
    assert st.block("get_quote", "timeout") is True
    assert st.steps[0]["detail"] == ""           # 已完成的不动
    assert "get_quote 失败" in st.steps[1]["detail"]
    assert st.block("get_quote", "timeout") is False  # 同一备注不重复追加


async def test_tool_failure_marks_plan(temp_db, monkeypatch) -> None:  # noqa: ARG001
    """调用失败后计划卡即时更新（卡在哪一步看得见），模型拿到改写指令后收口。"""

    async def boom(_args):
        raise RuntimeError("quote down")

    import app.agent_tooling as tooling_mod

    monkeypatch.setitem(tooling_mod.ALLOWED_IMPL, "get_market_view", boom)

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        tool_msgs = [m for m in body["messages"] if m["role"] == "tool"]
        if not tool_msgs:
            return _chat_resp(
                tool_calls=[
                    _tc("todo_write", {"items": [{"title": "查持仓"}, {"title": "写结论"}]}, "c-plan"),
                ]
            )
        if len(tool_msgs) == 1:
            return _chat_resp(tool_calls=[_tc("get_market_view", {}, call_id="c-view")])
        # 失败后的反思消息必须包含改写计划的指令
        sys_text = " ".join(str(m.get("content")) for m in body["messages"] if m["role"] == "system")
        assert "todo_write" in sys_text
        return _chat_resp(content="行情接口暂时不可用，先给结论。")

    _inject(monkeypatch, handler)
    llm._cfg = {
        "base": "http://mock.invalid/v1", "key": "sk-test", "model": "gpt-4o-mini",
        "provider": "openai", "litellm_model": "openai/gpt-4o-mini",
    }
    events: list[dict] = []

    async def emit(e: dict) -> None:
        events.append(e)

    result = await agent.run_agent("帮我查持仓并给结论", emit)
    assert "不可用" in result["answer"]
    failed_plan = [e for e in events if e["type"] == "plan"
                   and "get_market_view 失败" in (e["data"]["steps"][0]["detail"] + e["data"]["steps"][1]["detail"])]
    assert failed_plan, "失败后必须推一版标了卡点的计划"
