"""调用级追踪与 JSON 结构化输出（response_format 降级链）。"""

from __future__ import annotations

import json
from types import SimpleNamespace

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
