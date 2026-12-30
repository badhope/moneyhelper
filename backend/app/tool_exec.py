"""工具执行器：一次调用/同批只读并发的唯一实现（agent 与子代理共用）。

分层原则（对齐主流 harness）：
- 只对**瞬时故障**（超时/连接/IO）自动重试一次；业务失败（参数错、数据不存在）
  直接回填给模型，让它反思或换方式——不做语义替换，避免把"没行情"变成"错行情"。
- 并发只用于同一轮的只读工具；写工具、MCP、检索类永远串行。
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import suppress
from typing import Any

from . import mcp_client, tools
from .logging_utils import get_logger
from .observability import timed

log = get_logger(__name__)

# 重试只认"再试一次可能就好了"的异常；RuntimeError/ValueError 是逻辑错误，重试无益
TRANSIENT = (TimeoutError, ConnectionError, OSError)
RETRY_DELAY = 0.2
TOOL_TIMEOUT_DEFAULT = 60.0


class ToolTimeout(Exception):
    """执行器主动中止：单次工具调用超过时间预算仍未返回。"""


def tool_timeout() -> float:
    """单次工具调用超时（秒）：环境变量 TOOL_TIMEOUT，默认 60，夹在 [5, 300]。

    模型调用有 LLM_TIMEOUT，工具调用此前没有任何超时：一个卡死的取数工具
    （行情 / 联网 / OCR / 外部 MCP）会把整轮问答无限挂住，用户只看到转圈。
    """
    raw = os.getenv("TOOL_TIMEOUT", "").strip()
    try:
        return max(5.0, min(float(raw), 300.0)) if raw else TOOL_TIMEOUT_DEFAULT
    except ValueError:
        log.warning("TOOL_TIMEOUT 不是数字，已按默认 60s 处理")
        return TOOL_TIMEOUT_DEFAULT


async def _await_bounded(coro: Any, limit: float) -> Any:
    """等 coro 最多 limit 秒；真的超时抛 ToolTimeout，coro 自己抛的异常原样传播。"""
    task = asyncio.ensure_future(coro)
    _done, _pending = await asyncio.wait({task}, timeout=limit)
    if task.done():
        return task.result()
    task.cancel()
    with suppress(BaseException):
        await task
    raise ToolTimeout(f"超过 {limit:g} 秒未返回")


def _as_text(out: Any) -> str:
    """工具实现不一定返回 str（None / dict / list）：统一成文本再截断，别让 len() 抛 TypeError。"""
    if isinstance(out, str):
        return out
    if out is None:
        return "（工具返回为空）"
    try:
        return json.dumps(out, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(out)


async def exec_tool(
    name: str,
    args: dict[str, Any],
    impl: Any,
    mcp_hit: tuple[str, str] | None = None,
    *,
    retry: bool = False,
    timeout: float | None = None,
) -> tuple[str, str, int, Exception | None]:
    """执行一次工具，返回 (状态, 结果文本, 耗时ms, 异常)。"""
    started = time.monotonic()
    attempts = 2 if retry else 1
    limit = float(timeout) if timeout else tool_timeout()
    for attempt in range(attempts):
        try:
            if mcp_hit is not None:
                with timed(f"mcp.{mcp_hit[1]}", tool=name):
                    out = _as_text(await _await_bounded(
                        mcp_client.call_mcp_tool(mcp_hit[0], mcp_hit[1], args), limit
                    ))
            else:
                with timed(f"tool.{name}", tool=name):
                    out = tools.truncate_tool_result(
                        _as_text(await _await_bounded(impl(args), limit))
                    )
            return "done", out, int((time.monotonic() - started) * 1000), None
        except ToolTimeout as exc:
            # 超时不重试：再等一遍只会把整轮问答拖死，直接把可读错误回填给模型换路
            log.warning("tool.timeout name=%s limit=%s", name, limit)
            return (
                "error",
                f"工具执行超时：{name} 在 {limit:g} 秒内没有返回，已中止。"
                "请换一种方式，或基于已有信息作答。",
                int((time.monotonic() - started) * 1000),
                exc,
            )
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
    *,
    timeout: float | None = None,
) -> dict[str, tuple[str, str, int, Exception | None]]:
    """同批只读并发：cands 为 [(tool_call_id, name, args)]，按 id 回结果。

    每个调用独立超时（exec_tool 内 wait_for），一个卡死不会拖垮同批其他结果。
    """
    outs = await asyncio.gather(
        *[
            exec_tool(name, args, impls[name], retry=True, timeout=timeout)
            for _, name, args in cands
        ]
    )
    return {cid: out for (cid, _, _), out in zip(cands, outs, strict=True)}
