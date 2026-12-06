"""工具执行器：一次调用/同批只读并发的唯一实现（agent 与子代理共用）。

分层原则（对齐主流 harness）：
- 只对**瞬时故障**（超时/连接/IO）自动重试一次；业务失败（参数错、数据不存在）
  直接回填给模型，让它反思或换方式——不做语义替换，避免把"没行情"变成"错行情"。
- 并发只用于同一轮的只读工具；写工具、MCP、检索类永远串行。
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from . import mcp_client, tools
from .logging_utils import get_logger
from .observability import timed

log = get_logger(__name__)

# 重试只认"再试一次可能就好了"的异常；RuntimeError/ValueError 是逻辑错误，重试无益
TRANSIENT = (TimeoutError, ConnectionError, OSError)
RETRY_DELAY = 0.2


async def exec_tool(
    name: str,
    args: dict[str, Any],
    impl: Any,
    mcp_hit: tuple[str, str] | None = None,
    *,
    retry: bool = False,
) -> tuple[str, str, int, Exception | None]:
    """执行一次工具，返回 (状态, 结果文本, 耗时ms, 异常)。"""
    started = time.monotonic()
    attempts = 2 if retry else 1
    for attempt in range(attempts):
        try:
            if mcp_hit is not None:
                with timed(f"mcp.{mcp_hit[1]}", tool=name):
                    out = await mcp_client.call_mcp_tool(mcp_hit[0], mcp_hit[1], args)
            else:
                with timed(f"tool.{name}", tool=name):
                    out = tools.truncate_tool_result(await impl(args))
            return "done", out, int((time.monotonic() - started) * 1000), None
        except TRANSIENT as exc:
            if attempt + 1 >= attempts:
                return _failed(name, exc, started)
            log.info("tool.retry name=%s err=%s", name, type(exc).__name__)
            await asyncio.sleep(RETRY_DELAY)
        except Exception as exc:  # noqa: BLE001 — 业务失败回填，循环不能崩
            return _failed(name, exc, started)
    return _failed(name, RuntimeError("未知失败"), started)


def _failed(name: str, exc: Exception, started: float) -> tuple[str, str, int, Exception]:
    return (
        "error",
        f"工具执行失败：{type(exc).__name__}: {exc}",
        int((time.monotonic() - started) * 1000),
        exc,
    )


async def exec_many(
    cands: list[tuple[str, str, dict[str, Any]]],
    impls: dict[str, Any],
) -> dict[str, tuple[str, str, int, Exception | None]]:
    """同批只读并发：cands 为 [(tool_call_id, name, args)]，按 id 回结果。"""
    outs = await asyncio.gather(
        *[exec_tool(name, args, impls[name], retry=True) for _, name, args in cands]
    )
    return {cid: out for (cid, _, _), out in zip(cands, outs, strict=True)}
