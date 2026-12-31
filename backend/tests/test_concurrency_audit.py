"""A-13 并发安全审计：HITL 淘汰序、pending 库并发写、同进程并发两问事件不串。

审查对象（2026-12-30）：
1. `_HITL_THREADS` 超容量淘汰——dict 插入序淘汰最老；重复登记同一 token 不应误淘汰别人。
2. `agent_pending` 的共享 sqlite 连接（check_same_thread=False）会被 `asyncio.to_thread`
   派到不同线程并发执行 → 加 `threading.Lock` 串行化每次读写。
3. 同进程并发两条问答：`_emit_ctx` ContextVar 按任务隔离，各自事件不能串；runs 落库
   走 `get_write_lock`。
"""

from __future__ import annotations

import asyncio


def test_register_hitl_evicts_oldest(monkeypatch) -> None:
    from app import agent_graph
    from app.agent_graph_run import _register_hitl

    monkeypatch.setattr(agent_graph, "_HITL_THREADS", {})
    hitl = agent_graph._HITL_THREADS
    cap = agent_graph._CONCURRENT_HITS_MAX
    for i in range(cap):
        hitl[f"t{i}"] = {"configurable": {"thread_id": f"th{i}"}}

    _register_hitl("t-new", {"configurable": {"thread_id": "th-new"}})
    assert len(hitl) == cap
    assert "t0" not in hitl, "最老的 token 应被淘汰"
    assert "t-new" in hitl

    # 重复登记同一 token：刷新值、不占新位、不淘汰别人
    _register_hitl("t-new", {"configurable": {"thread_id": "th-new2"}})
    assert len(hitl) == cap
    assert "t1" in hitl
    assert hitl["t-new"]["configurable"]["thread_id"] == "th-new2"


async def test_pending_db_concurrent_writes(temp_db) -> None:  # noqa: ARG001
    from app import agent_pending

    agent_pending._close_pending_conn()
    await asyncio.gather(
        *(agent_pending._save_pending(f"tok{i}", f"th{i}") for i in range(40))
    )
    assert await agent_pending._load_pending("tok7") == "th7"
    await asyncio.gather(
        *(agent_pending._delete_pending(f"tok{i}") for i in range(0, 40, 2))
    )
    assert await agent_pending._load_pending("tok6") is None  # 偶数 token 已删
    assert await agent_pending._load_pending("tok7") == "th7"  # 奇数 token 保留


async def test_concurrent_questions_events_do_not_cross_talk(temp_db) -> None:  # noqa: ARG001
    from app import service

    async def run_one(q: str, tid: str):
        events: list[dict] = []

        async def emit(ev: dict) -> None:
            events.append(ev)

        out = await service.run_question(q, emit, thread_id=tid, lang="zh")
        return events, out

    (ev1, out1), (ev2, out2) = await asyncio.gather(
        run_one("你好", "th-a"), run_one("帮我写一首诗", "th-b")
    )
    assert ev1[0]["type"] == "start" and ev1[0]["question"] == "你好"
    assert ev2[0]["type"] == "start" and ev2[0]["question"] == "帮我写一首诗"
    # 各自只收到自己那条问题的 start 事件（ContextVar 按任务隔离）
    assert all(
        e.get("question") != "帮我写一首诗" for e in ev1 if e.get("type") == "start"
    )
    assert all(e.get("question") != "你好" for e in ev2 if e.get("type") == "start")
    assert out1["route"] == "general" and out2["route"] == "general"
    assert out1["answer"].strip() and out2["answer"].strip()


async def test_concurrent_checkpoint_init_single_instance(temp_db) -> None:  # noqa: ARG001
    """并发首问同时初始化 checkpoint 只能建一个 saver/一张执行图，且不抛 database is locked。"""
    from app import agent_checkpoint, agent_graph

    await agent_checkpoint.close_checkpoints()
    savers = await asyncio.gather(
        *(agent_checkpoint._acquire_saver() for _ in range(8))
    )
    graphs = await asyncio.gather(
        *(agent_checkpoint._acquire_exec_graph() for _ in range(8))
    )
    assert len({id(s) for s in savers}) == 1
    assert len({id(g) for g in graphs}) == 1
    assert list(agent_graph._savers.keys()) == [asyncio.get_running_loop()]
    await agent_checkpoint.close_checkpoints()
