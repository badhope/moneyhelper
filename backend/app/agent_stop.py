"""用户主动停止：per-thread 停止信号 + 当前轮绑定（ContextVar）。

为什么不直接断 SSE：硬断连会让任务被取消，部分回答随之丢失、不落库。
优雅停止让 agent 在最近的检查点（每轮开头 / 每个流式 token）收口，
部分回答照常走 final/save_run 路径，历史里能看到"停在哪"。

绑定用 ContextVar 而不是层层传参：run_agent 绑定一次，流式收尾、子代理
等同上下文内的代码都能读到；后台任务（晨报/长任务）不绑定，永远不受影响。
"""

from __future__ import annotations

import asyncio
from contextvars import ContextVar

_current: ContextVar[str] = ContextVar("agent_stop_thread", default="")
_stops: dict[str, asyncio.Event] = {}
_MAX = 128  # 防泄漏：停止信号只增不清时的上限，超出按先进先出淘汰


def bind(thread_id: str | None) -> None:
    """把当前执行上下文绑到某个会话（run_agent 入口调用）。"""
    _current.set(thread_id or "")


def request(thread_id: str) -> None:
    """置位停止信号；同一会话重复点击幂等。"""
    tid = (thread_id or "").strip()
    if not tid:
        return
    if tid not in _stops and len(_stops) >= _MAX:
        _stops.pop(next(iter(_stops)))
    _stops.setdefault(tid, asyncio.Event()).set()


def clear(thread_id: str) -> None:
    """新一轮开始时清掉旧信号，避免上一轮的停止误伤本轮。"""
    _stops.pop(thread_id or "", None)


def stopped() -> bool:
    """当前上下文所属会话是否被要求停止（未绑定/无信号一律 False）。"""
    ev = _stops.get(_current.get())
    return bool(ev is not None and ev.is_set())