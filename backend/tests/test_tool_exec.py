"""工具执行器：瞬时故障重试一次、业务失败不重试、批量并发按 id 回结果。"""

from __future__ import annotations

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
