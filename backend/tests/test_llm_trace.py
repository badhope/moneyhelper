"""调用级追踪与 JSON 结构化输出（response_format 降级链）。"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from app import llm, llm_stream


async def test_trace_record_and_list(temp_db) -> None:  # noqa: ARG001 — 需要库
    from app import db

    await db.record_llm_call(
        kind="json",
        model="deepseek-chat",
        provider="deepseek",
        prompt_tokens=10,
        completion_tokens=5,
        cost=0.001,
        latency_ms=120,
        fallback_count=1,
        status="ok",
    )
    rows = await db.recent_llm_calls(10)
    assert rows[0]["model"] == "deepseek-chat"
    assert rows[0]["prompt_tokens"] == 10
    assert rows[0]["status"] == "ok"
    assert rows[0]["fallback_count"] == 1
    assert rows[0]["created_at"]


def _resp(payload: dict) -> SimpleNamespace:
    msg = SimpleNamespace(content=json.dumps(payload, ensure_ascii=False))
    return SimpleNamespace(
        choices=[SimpleNamespace(message=msg)],
        usage=SimpleNamespace(prompt_tokens=11, completion_tokens=6),
        _hidden_params={"response_cost": 0.002},
    )


async def test_json_complete_falls_back_when_response_format_rejected(temp_db, monkeypatch) -> None:  # noqa: ARG001
    calls: list[dict] = []

    async def fake_completion(**kwargs):
        calls.append(kwargs)
        if "response_format" in kwargs:
            raise RuntimeError("response_format unsupported")  # 模拟国产端点的 400
        return _resp({"route": "market"})

    monkeypatch.setattr(llm, "_cfg", {"key": "k", "model": "glm-5.3-flash",
                                      "provider": "qsai", "base": "https://api.qs.al/v1",
                                      "litellm_model": "openai/glm-5.3-flash"})
    monkeypatch.setattr(llm_stream.litellm, "acompletion", fake_completion)

    out = await llm.json_complete("sys", "user", schema={"type": "object"})
    assert out == {"route": "market"}
    # 第一次带 response_format 失败，第二次不带才成功
    assert len(calls) == 2
    assert calls[0].get("response_format") == {"type": "json_object"}
    assert "response_format" not in calls[1]

    # 失败一次 + 成功一次都要留下事实
    from app import db

    rows = await db.recent_llm_calls(10)
    statuses = sorted(r["status"] for r in rows)
    assert statuses == ["failed", "ok"]


async def test_json_complete_strict_schema_for_supported_provider(temp_db, monkeypatch) -> None:  # noqa: ARG001
    seen: list[dict] = []

    async def fake_completion(**kwargs):
        seen.append(kwargs)
        return _resp({"route": "ledger"})

    monkeypatch.setattr(llm, "_cfg", {"key": "k", "model": "qwen-plus",
                                      "provider": "qwen", "base": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                                      "litellm_model": "openai/qwen-plus"})
    monkeypatch.setattr(llm_stream.litellm, "acompletion", fake_completion)

    out = await llm.json_complete("sys", "user", schema={"type": "object"})
    assert out == {"route": "ledger"}
    rf = seen[0]["response_format"]
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["strict"] is True


async def test_json_complete_without_schema_uses_json_object(temp_db, monkeypatch) -> None:  # noqa: ARG001
    seen: list[dict] = []

    async def fake_completion(**kwargs):
        seen.append(kwargs)
        return _resp({"ok": True})

    monkeypatch.setattr(llm, "_cfg", {"key": "k", "model": "deepseek-chat",
                                      "provider": "deepseek", "base": "https://api.deepseek.com/v1",
                                      "litellm_model": "deepseek/deepseek-chat"})
    monkeypatch.setattr(llm_stream.litellm, "acompletion", fake_completion)

    assert await llm.json_complete("sys", "user") == {"ok": True}
    assert seen[0]["response_format"] == {"type": "json_object"}


async def test_trace_failure_does_not_break_call(temp_db, monkeypatch) -> None:  # noqa: ARG001
    async def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr("app.db.llm_trace.record_llm_call", boom)
    # 追踪写失败不应让调用本身失败
    assert await llm_stream._trace("json", {"model": "x"}, None, 0.0) is None


async def test_trace_keeps_trim_facts(temp_db) -> None:  # noqa: ARG001 — 需要库
    """裁剪事实落库：回答变短时能分辨是历史太长还是工具太肥。"""
    from app import db

    await db.record_llm_call(
        kind="tool", model="gpt-4o-mini", trim_clipped=1200, trim_dropped=3
    )
    row = (await db.recent_llm_calls(5))[0]
    assert row["trim_clipped"] == 1200
    assert row["trim_dropped"] == 3


async def test_prune_llm_calls_days_and_rows(temp_db) -> None:  # noqa: ARG001 — 需要库
    """生命周期：超龄与超量都被清掉，最近的不动。"""
    from app import db

    await db.record_llm_call(kind="json", model="old", trim_clipped=0)
    # 把刚才那条改成 200 天前
    from app.db import _core

    conn = await _core._conn()
    await conn.execute("UPDATE llm_calls SET created_at='2026-01-01T00:00:00+08:00'")
    await conn.commit()
    for _ in range(3):
        await db.record_llm_call(kind="json", model="new")

    assert await db.prune_llm_calls(days=90, keep_rows=2_000) == 1
    models = [r["model"] for r in await db.recent_llm_calls(10)]
    assert "old" not in models and models.count("new") == 3

    # 只靠行数兜底：留 2 条最新的
    assert await db.prune_llm_calls(days=90, keep_rows=2) == 1
    assert len(await db.recent_llm_calls(10)) == 2


def test_kwargs_reports_trim(monkeypatch) -> None:
    """参数组装把裁剪事实回传给追踪，而不是静默丢掉。"""
    monkeypatch.setenv("LLM_CONTEXT_LIMIT", "2000")
    trim: dict[str, int] = {}
    cfg = {"model": "m", "litellm_model": "openai/gpt-4o-mini", "api_key": "k"}
    msgs = [
        {"role": "system", "content": "系统提示"},
        {"role": "tool", "content": "工具结果" * 3000},
        {"role": "user", "content": "结论是什么"},
    ]
    kw = llm_stream._kwargs(
        cfg, msgs, temperature=0.2, max_tokens=256, timeout=30, trim_out=trim
    )
    assert kw["messages"] and trim.get("clipped", 0) > 0


async def test_traces_expose_tool_latency(client) -> None:  # noqa: ARG001 — 需要 ASGI
    """追踪接口把 tool.* 埋点按工具名汇总，前端据此回答"时间花在哪"。"""
    from app import observability

    observability.reset()
    with observability.timed("tool.get_kline"):
        pass
    with pytest.raises(RuntimeError), observability.timed("tool.get_quote"):
        raise RuntimeError("boom")
    try:
        res = await client.get("/api/llm/traces?limit=5")
        body = res.json()
    finally:
        observability.reset()
    assert res.status_code == 200
    assert body["tool_ms"]["get_kline"]["count"] == 1
    assert body["tool_ms"]["get_quote"]["errors"] == 1


async def test_trace_id_links_turn_to_calls(temp_db):  # noqa: ARG001 — 需要库
    """一次问答的多次调用挂在同一个 trace_id 上，按轮次能算出一问的总成本/耗时。"""
    from app import db

    await db.save_run(
        thread_id="t1", question="这个月花了多少", answer="a", level="ok", trace_id="tr-1"
    )
    for kind, cost, ms in (("narrate", 0.001, 900), ("tool", 0.002, 1500)):
        await db.record_llm_call(
            kind=kind, model="m", cost=cost, latency_ms=ms, prompt_tokens=10,
            completion_tokens=5, thread_id="t1", trace_id="tr-1",
        )
    # 另一个问题不该被混进来
    await db.record_llm_call(kind="chat", model="m", cost=0.5, trace_id="tr-2")
    turns = await db.recent_turns(5)
    assert len(turns) == 1
    t = turns[0]
    assert t["trace_id"] == "tr-1" and t["calls"] == 2
    assert round(t["cost"], 4) == 0.003 and t["latency_ms"] == 2400
    assert t["question"].startswith("这个月")


async def test_turns_skip_legacy_rows_without_trace(temp_db):  # noqa: ARG001 — 需要库
    """老数据没有 trace_id，不能硬算成一问（会给出错误归属）。"""
    from app import db

    await db.save_run(thread_id="old", question="旧问题", answer="a", level="ok")
    await db.record_llm_call(kind="chat", model="m", cost=0.1, thread_id="old")
    assert await db.recent_turns(5) == []


async def test_stream_completion_is_traced(temp_db, monkeypatch) -> None:  # noqa: ARG001
    """流式成文（_CompatCompletions.create(stream=True)）必须补记 llm_calls，含 usage。"""
    from app import db
    from app.llm_client import _CompatCompletions

    async def fake_acompletion(**_kw):
        async def gen():
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="你"))], usage=None)
            yield SimpleNamespace(
                choices=[SimpleNamespace(delta=SimpleNamespace(content="好"))],
                usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7),
            )

        return gen()

    monkeypatch.setattr("app.llm_client.litellm.acompletion", fake_acompletion)
    cfg = {"key": "k", "model": "m", "provider": "openai", "base": "", "litellm_model": "openai/m"}
    comp = _CompatCompletions(cfg, 30.0)
    stream = await comp.create(model="m", messages=[{"role": "user", "content": "hi"}], stream=True)
    chunks = [c async for c in stream]
    assert len(chunks) == 2
    rows = await db.fetch_all("SELECT kind, prompt_tokens, completion_tokens, status FROM llm_calls")
    assert rows, "流式调用没有记入 llm_calls"
    assert rows[-1]["prompt_tokens"] == 11 and rows[-1]["completion_tokens"] == 7
    assert rows[-1]["status"] == "ok"


async def test_stream_completion_traced_on_early_close(temp_db, monkeypatch) -> None:  # noqa: ARG001
    """用户点停止 → agent_stream 调 stream.close()：也要落一条追踪。"""
    from app import db
    from app.llm_client import _CompatCompletions

    async def fake_acompletion(**_kw):
        async def gen():
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="半"))], usage=None)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="句"))], usage=None)

        return gen()

    monkeypatch.setattr("app.llm_client.litellm.acompletion", fake_acompletion)
    cfg = {"key": "k", "model": "m", "provider": "openai", "base": "", "litellm_model": "openai/m"}
    stream = await _CompatCompletions(cfg, 30.0).create(
        model="m", messages=[{"role": "user", "content": "hi"}], stream=True
    )
    first = await stream.__anext__()
    assert first is not None
    await stream.close()
    rows = await db.fetch_all("SELECT status FROM llm_calls")
    assert len(rows) == 1 and rows[0]["status"] == "ok"
