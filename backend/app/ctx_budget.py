"""上下文预算：发送前把 messages 压进模型的窗口，并按段分配配额。

为什么要有这一层：压缩（`context.compact_messages`）只管"对话历史"，而每次请求
实际还带 system 提示、工具结果、当前问题。它们各自膨胀时没人兜底，只能等端点
返 400 再降级——那是用户已经等了一次失败之后。

三条规则（刻意简单、可预期）：
  1. 窗口 = env `LLM_CONTEXT_LIMIT` 覆盖 > LiteLLM 模型表 > 未知则不管（宁可不拦也不误伤）；
  2. 配额：system ≤ 25%、工具消息 ≤ 50%，其余给对话；先截工具、再丢最旧对话、最后截当前问题；
  3. 永不丢 system 与最后一条 user —— 丢了等于把任务本身丢了。

计数用 `context.count_tokens`（tiktoken），与压缩层同一把尺子。
"""

from __future__ import annotations

import os
from typing import Any

import litellm

from .context import count_messages_tokens, count_tokens
from .logging_utils import get_logger

log = get_logger("ctx_budget")

_SAFETY = 128  # 给 chat 模板与角色前缀留的余量
_SYSTEM_SHARE = 0.25
_TOOL_SHARE = 0.50
# 分段配额：按注入内容的前缀识别，各占窗口一份，避免某一段把其他段挤没
_SECTION_SHARES: tuple[tuple[str, float], ...] = (
    ("用户长期记忆", 0.10),
    ("同一会话历史", 0.20),
    ("以下是从用户知识库", 0.15),
    ("本会话项目卡", 0.10),
    ("上一次会话", 0.06),
    ("历史会话片段", 0.08),
)
_CLIP_TAIL = 800  # 工具结果/超长消息保留尾部：结论通常在末尾


_windows: dict[str, int] = {}


def window_for(model: str) -> int:
    """模型上下文窗口；显式 env 优先，未知返回 0（表示不拦）。"""
    raw = os.getenv("LLM_CONTEXT_LIMIT", "").strip()
    if raw:
        try:
            return max(0, int(float(raw)))
        except ValueError:
            log.warning("LLM_CONTEXT_LIMIT 不是数字，已忽略")
    if model not in _windows:
        try:
            _windows[model] = int(litellm.get_max_tokens(model) or 0)
        except Exception:  # noqa: BLE001 — 模型表没有这款就不拦
            _windows[model] = 0
    return _windows[model]


def _clip(text: str, limit: int) -> str:
    s = str(text or "")
    if len(s) <= limit:
        return s
    return s[:200] + f"…[已按上下文预算截断 {len(s) - limit} 字]…" + s[-_CLIP_TAIL:]


def _shrink(messages: list[dict[str, Any]], quota: int, role: str = "tool") -> tuple[list, int]:
    """按总配额压缩某一类消息，返回 (新列表, 释放的 token 数)。"""
    kept: list[dict[str, Any]] = []
    used = released = 0
    for m in messages:
        if m.get("role") == role:
            size = count_tokens(str(m.get("content", "")))
            if used + size > quota:
                remaining = max(400, quota - used)
                text = _clip(str(m.get("content", "")), remaining)
                new_size = count_tokens(text)
                released += size - new_size
                m = {**m, "content": text}
            used += count_tokens(str(m.get("content", "")))
        kept.append(m)
    return kept, released


def fit(
    messages: list[dict[str, Any]],
    *,
    model: str,
    max_tokens: int | None = None,
    reserve: int = 0,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """把一次请求的 messages 压进窗口。未超预算原样返回（info 为空）。"""
    window = window_for(model)
    if not window or not messages:
        return messages, {}
    budget = window - int(max_tokens or 0) - int(reserve or 0) - _SAFETY
    if budget <= 0:
        return messages, {}

    before = count_messages_tokens(messages)
    if before <= budget:
        return messages, {}

    info = {"before": before, "budget": budget, "dropped": 0, "clipped": 0}

    # 0) 分段配额：记忆/历史/知识库各自封顶，超了只压自己，不挤别人
    for i, m in enumerate(messages):
        if m.get("role") != "system":
            continue
        text = str(m.get("content", ""))
        share = next((s for prefix, s in _SECTION_SHARES if prefix in text), 0.0)
        cap = int(budget * share) if share else 0
        if cap and count_tokens(text) > cap:
            new = _clip(text, cap)
            info["clipped"] += count_tokens(text) - count_tokens(new)
            messages[i] = {**m, "content": new}

    # 1) 工具结果先压：它们最肥、信息密度最低
    messages, released = _shrink(messages, int(budget * _TOOL_SHARE))
    info["clipped"] += released

    # 2) system 过长也压（保留开头，指令通常在前面）
    system = [m for m in messages if m.get("role") == "system"]
    if system:
        cap = int(budget * _SYSTEM_SHARE)
        for i, m in enumerate(messages):
            if m.get("role") == "system":
                text = str(m.get("content", ""))
                if count_tokens(text) > cap:
                    new = _clip(text, cap)
                    info["clipped"] += count_tokens(text) - count_tokens(new)
                    messages[i] = {**m, "content": new}

    # 3) 仍超：从最旧的对话开始丢，绝不碰 system 与最后一条 user
    while count_messages_tokens(messages) > budget:
        drop_idx = next(
            (
                i
                for i, m in enumerate(messages)
                if m.get("role") != "system" and i != len(messages) - 1
            ),
            None,
        )
        if drop_idx is None:
            break
        info["dropped"] += 1
        messages = messages[:drop_idx] + messages[drop_idx + 1:]

    # 3.5) 丢完还超：把最肥的那条非首 system 拦腰砍，最多三轮
    for _ in range(3):
        if count_messages_tokens(messages) <= budget:
            break
        big = max(
            (
                (i, count_tokens(str(m.get("content", ""))))
                for i, m in enumerate(messages)
                if i != 0 and i != len(messages) - 1
            ),
            default=None,
            key=lambda x: x[1],
        )
        if not big or big[1] < 2:
            break
        i, _size = big
        half = max(200, _size // 2)
        new = _clip(str(messages[i].get("content", "")), half)
        info["clipped"] += count_tokens(str(messages[i]["content"])) - count_tokens(new)
        messages[i] = {**messages[i], "content": new}

    # 4) 还超：只能截当前问题，留尾部（用户真正的诉求常在最后）
    if count_messages_tokens(messages) > budget and messages[-1].get("role") == "user":
        text = str(messages[-1].get("content", ""))
        keep = max(400, budget - 64)
        new = _clip(text, keep)
        info["clipped"] += count_tokens(text) - count_tokens(new)
        messages[-1] = {**messages[-1], "content": new}

    info["after"] = count_messages_tokens(messages)
    if info["dropped"] or info["clipped"]:
        log.warning(
            "context.trim %s: before=%s after=%s budget=%s dropped=%s clipped=%s",
            model, info["before"], info["after"], budget, info["dropped"], info["clipped"],
        )
    return messages, info
