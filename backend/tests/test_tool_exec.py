"""工具执行器：瞬时故障重试一次、业务失败不重试、批量并发按 id 回结果。"""

from __future__ import annotations

import asyncio
import json

from app import tool_exec


async def test_retry_transient_once() -> None:
    calls = {"n": 0}

    async def impl(_args):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("slow")
        return "ok"

    status, out, _ms, exc = await tool_exec.exec_tool("get_quote", {}, impl, retry=True)
    assert (status, out, exc) == ("done", "ok", None)
    assert calls["n"] == 2


async def test_business_error_not_retried() -> None:
    calls = {"n": 0}

    async def impl(_args):
        calls["n"] += 1
        raise ValueError("bad args")

    status, _out, _ms, exc = await tool_exec.exec_tool("get_quote", {}, impl, retry=True)
    assert status == "error" and isinstance(exc, ValueError)
    assert calls["n"] == 1, "逻辑错误重试只会白烧一次"


async def test_no_retry_when_off() -> None:
    async def impl(_args):
        raise TimeoutError("slow")

    status, _out, _ms, exc = await tool_exec.exec_tool("get_quote", {}, impl)
    assert status == "error" and isinstance(exc, TimeoutError)


async def test_exec_many_by_id() -> None:
    async def ok(_args):
        return "v"

    got = await tool_exec.exec_many(
        [("c1", "a", {}), ("c2", "b", {})], {"a": ok, "b": ok}
    )
    assert got["c1"][0] == "done" and got["c2"][1] == "v"


async def test_hanging_tool_times_out_without_retry() -> None:
    calls = {"n": 0}

    async def slow(_args):
        calls["n"] += 1
        await asyncio.sleep(1)
        return "late"

    status, out, _ms, exc = await tool_exec.exec_tool(
        "get_quote", {}, slow, retry=True, timeout=0.05
    )
    assert status == "error"
    assert isinstance(exc, tool_exec.ToolTimeout)
    assert "超时" in out and "get_quote" in out
    assert calls["n"] == 1, "超时不应重试，否则再把整轮问答拖一遍"


async def test_exec_many_timeout_isolated() -> None:
    async def slow(_args):
        await asyncio.sleep(1)
        return "late"

    async def fast(_args):
        return "v"

    got = await tool_exec.exec_many(
        [("c1", "a", {}), ("c2", "b", {})], {"a": slow, "b": fast}, timeout=0.05
    )
    assert got["c2"][0] == "done" and got["c2"][1] == "v"
    assert got["c1"][0] == "error" and "超时" in got["c1"][1]


async def test_non_str_tool_result_is_normalized() -> None:
    async def none_impl(_args):
        return None

    async def dict_impl(_args):
        return {"a": 1}

    s1, out1, _, _ = await tool_exec.exec_tool("t", {}, none_impl)
    assert s1 == "done" and isinstance(out1, str) and out1
    s2, out2, _, _ = await tool_exec.exec_tool("t", {}, dict_impl)
    assert s2 == "done" and json.loads(out2) == {"a": 1}


def test_tool_timeout_env(monkeypatch) -> None:
    monkeypatch.delenv("TOOL_TIMEOUT", raising=False)
    assert tool_exec.tool_timeout() == 60.0
    monkeypatch.setenv("TOOL_TIMEOUT", "0.5")
    assert tool_exec.tool_timeout() == 5.0  # 下限保护
    monkeypatch.setenv("TOOL_TIMEOUT", "abc")
    assert tool_exec.tool_timeout() == 60.0
    monkeypatch.setenv("TOOL_TIMEOUT", "120")
    assert tool_exec.tool_timeout() == 120.0
