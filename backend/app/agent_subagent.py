"""只读取数子代理（对齐 Claude Code subagents，开关式：只给深研任务）。

主对话不背工具原始结果：子代理在自己的消息栈里调 1-2 轮只读工具，
只把要点（含关键数字）交回主对话。写工具、外部 MCP、再委派一律不出现在
子代理工具面里，越权在入口就被挡掉。
"""

from __future__ import annotations

import json
import time
from typing import Any

import litellm

from .agent_tooling import READ_TOOLS
from .llm_stream import _kwargs, _trace
from .tool_exec import exec_tool
from .tool_schemas import validate_tool_args

DELEGATE_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "delegate_read",
        "description": (
            "把一次只读取数/检索交给子代理，只回要点（≤300 字，含关键数字）。"
            "适合需要连查多张小表、或结果很长的调研；一次取数能答完的问题自己调工具即可。"
        ),
        "parameters": {
            "type": "object",
            "properties": {"task": {"type": "string", "description": "要查什么、为什么"}},
            "required": ["task"],
        },
    },
}

_SYS = (
    "你是取数子代理：只做只读查询，不写不改。只回一段要点（300 字内），"
    "必须带关键数字与口径（时间范围/单位）；查不到就说查不到，不要编。"
)
MAX_ROUNDS = 2
_MAX_RESULT = 1500


def schemas_for(tool_schemas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """子代理工具面：主对话里存在、且属于只读清单的那部分。"""
    read_names = {t["function"]["name"] for t in READ_TOOLS}
    return [t for t in tool_schemas if t["function"]["name"] in read_names]


async def run_task(
    cfg: dict[str, Any],
    task: str,
    tool_schemas: list[dict[str, Any]],
    impl_map: dict[str, Any],
    max_rounds: int = MAX_ROUNDS,
) -> str:
    """跑子代理，返回要点文本；任何失败都返回可读的"没查到"，不抛。"""
    if not str(task or "").strip():
        return "子代理未执行：缺少任务描述（task 为空）。请说明要查什么。"
    allowed = schemas_for(tool_schemas)
    impl = {n: impl_map[n] for n in (t["function"]["name"] for t in allowed) if n in impl_map}
    if not allowed or not impl:
        return "子代理没有可用的只读工具，本次未执行。"
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _SYS},
        {"role": "user", "content": str(task)[:500]},
    ]
    for _ in range(max(1, min(int(max_rounds), 4))):
        try:
            kw = _kwargs(
                cfg, messages, temperature=0.2, max_tokens=400, timeout=45
            )
            kw["tools"] = allowed
            kw["tool_choice"] = "auto"
            resp = await litellm.acompletion(**kw)
            await _trace("subagent", cfg, resp, time.monotonic())
        except Exception as e:  # noqa: BLE001 — 子代理失败不打断主对话
            return f"子代理调用失败：{type(e).__name__}。请主对话自己取数。"
        msg = resp.choices[0].message
        calls = list(getattr(msg, "tool_calls", None) or [])
        if not calls:
            text = str(msg.content or "").strip()
            return text[:600] or "子代理没有给出结论。"
        messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.function.name, "arguments": c.function.arguments},
                    }
                    for c in calls
                ],
            }
        )
        for c in calls:
            name = c.function.name
            fn = impl.get(name)
            if fn is None:
                out = f"工具不可用（子代理只读白名单外）：{name}"
            else:
                try:
                    args = json.loads(c.function.arguments or "{}")
                    if not isinstance(args, dict):
                        args = {}
                except json.JSONDecodeError:
                    args = {}
                # 与主循环共用同一个执行器（瞬时重试/截断/耗时一致，不维护第二套）；
                # 入参校验也不能少：子代理旧实现直接跳过 validate_tool_args（extra=forbid）
                clean, verr = validate_tool_args(name, args)
                if clean is None:
                    out = verr or "参数校验失败"
                else:
                    _status, out, _ms, _exc = await exec_tool(name, clean, fn, retry=True)
                    out = str(out)[:_MAX_RESULT]
            messages.append({"role": "tool", "tool_call_id": c.id, "content": out})
    # 轮次用尽：让子代理就已有结果收口一次（不带工具，避免再发散）
    try:
        kw = _kwargs(cfg, messages, temperature=0.2, max_tokens=400, timeout=45)
        resp = await litellm.acompletion(**kw)
        await _trace("subagent", cfg, resp, time.monotonic())
        return str(resp.choices[0].message.content or "").strip()[:600] or "子代理未得出结论。"
    except Exception:  # noqa: BLE001
        return "子代理未得出结论。"


