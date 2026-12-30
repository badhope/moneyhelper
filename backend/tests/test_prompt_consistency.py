"""A-19 系统提示词与工具面口径一致：不提及模型调不到的工具。

审查发现（2026-12-30）：`agents/supervisor/instructions.md`（AGENT_SYSTEM）还写着
`save_user_memory` / `record_position` / `record_transaction` / `add_to_watchlist`——
这四个都是写工具，已被 agent 工具面排除（WRITE_EXCLUDED），模型照做只会得到
「工具不可用：xxx」。已改写措辞；本测试钉住：提示词里出现的工具名必须是模型真正
能调到的只读工具（或被允许的 todo_write/delegate_read）。
"""

from __future__ import annotations

import re

from app import tools  # noqa: F401 — 先导入，保证 agent 系模块按正确顺序加载
from app.agent_prompts import AGENT_SYSTEM, GENERAL_SYSTEM
from app.agent_tooling import GENERAL_TOOLS


def _all_tool_names() -> set[str]:
    return set(tools.TOOL_IMPL)


def _mentioned_tools(text: str) -> set[str]:
    words = set(re.findall(r"[a-z][a-z0-9_]{3,}", text))
    return words & _all_tool_names()


def _read_names() -> set[str]:
    from app.agent_tooling import READ_TOOLS

    return {t["function"]["name"] for t in READ_TOOLS}


def test_agent_prompt_only_names_callable_read_tools() -> None:
    mentioned = _mentioned_tools(AGENT_SYSTEM)
    assert mentioned, "AGENT_SYSTEM 应该引用只读工具（例如 get_health_check）"
    allowed = _read_names() | {"todo_write", "delegate_read", "web_search"}
    illegal = mentioned - allowed
    assert not illegal, f"AGENT_SYSTEM 提到了模型调不到的工具：{sorted(illegal)}"


def test_general_prompt_only_names_general_tools() -> None:
    mentioned = _mentioned_tools(GENERAL_SYSTEM)
    allowed = {t["function"]["name"] for t in GENERAL_TOOLS} | {"todo_write"}
    assert mentioned <= allowed, f"GENERAL_SYSTEM 提到了通用分支没有的工具：{sorted(mentioned - allowed)}"


def test_no_write_tool_full_names_in_agent_prompt() -> None:
    """写工具名（含 record_transaction 等）不得作为可调用工具出现在财务提示词里。"""
    for banned in ("save_user_memory", "record_position", "record_transaction", "add_to_watchlist"):
        assert banned not in AGENT_SYSTEM, f"AGENT_SYSTEM 仍提到写工具 {banned}"