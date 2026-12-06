"""一次问答的串联标记（trace_id）。

为什么需要：`llm_calls` 只有 thread_id，同一会话问十次，十次调用的成本混在一起，
回答不了"这一问花了多少钱、慢在哪"。这里给每次问答发一个 uuid，模型调用与
`runs` 记同一个值，才可能把"一个问题 → 若干次模型调用 → 一次落库"接成一条链。

和 agent_stop 分开：stop 是控制信号（按 thread 置位），traces 是观测标记（按轮次生成），
生命周期与语义都不同，合在一起会互相污染。
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar

_trace: ContextVar[str] = ContextVar("run_trace_id", default="")


def new() -> str:
    """开一轮新问答：生成并绑定 trace_id，返回它供落库使用。"""
    tid = uuid.uuid4().hex[:16]
    _trace.set(tid)
    return tid


def current() -> str:
    return _trace.get() or ""


def clear() -> None:
    _trace.set("")
