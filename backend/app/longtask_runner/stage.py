"""长任务阶段执行：只读工具循环、契约重试与单阶段产物校验。"""

from __future__ import annotations

import asyncio
from typing import Any

from ..logging_utils import get_logger
from ..longtask_contract import (
    contract_errors_text,
    describe_contract,
    validate_artifact,
)
from ..longtask_store import _write
from ..longtask_tasks import _context
from ..timeutil import now_str as _now
from .state import MAX_STAGE_CHARS, TOOL_STAGE_SYSTEM, _compact_steps

log = get_logger(__name__)

async def _run_tool_stage(
    prompt: str,
    contract: dict[str, Any],
    on_tool: Any = None,
) -> tuple[str, list[str], list[dict[str, Any]]]:
    """阶段级只读工具循环：复用主 Agent 的 function calling 内核。

    工具面由 build_toolset 按 route 收窄，且只包含 READ 档；写操作不会进入
    无人值守长任务。返回成文、工具名与真实步骤，便于界面和检查点审计。
    on_tool 在每次工具完成后被调用，用于把运行中进度落盘；回调失败不能打断
    主循环，否则一次写盘抖动会让整个阶段白跑。
    """
    from .. import agent

    async def _emit(event: dict[str, Any]) -> None:
        if on_tool is None or not isinstance(event, dict):
            return
        if str(event.get("type") or "") != "tool":
            return
        try:
            await on_tool(event)
        except Exception as exc:  # noqa: BLE001 — 进度只观测，不影响执行
            log.warning("longtask.progress_failed %s", exc)

    result = await asyncio.wait_for(
        agent.run_agent(
            prompt,
            _emit,
            lang="zh",
            system=TOOL_STAGE_SYSTEM,
            inject_memories=False,
            route=contract.get("route") or None,
        ),
        timeout=600.0,
    )
    answer = str(result.get("answer") or "")
    steps = result.get("steps") if isinstance(result.get("steps"), list) else []
    used = result.get("tools_used") if isinstance(result.get("tools_used"), list) else []
    return answer, [str(x) for x in used][:20], _compact_steps(steps)


def _prompt_for_attempt(
    task: dict[str, Any],
    stage: dict[str, Any],
    contract: dict[str, Any],
    attempt: int,
    contract_errors: list[str],
    timed_out: bool,
) -> tuple[str, int]:
    limit_chars = max(100, min(int(contract["max_chars"]), MAX_STAGE_CHARS))
    if attempt == 0:
        suffix = (
            f"只输出本阶段成果，不要复述前文，不要寒暄。交付契约：{describe_contract(contract)}。"
        )
    elif contract_errors:
        suffix = (
            "上一次交付未通过契约："
            + contract_errors_text(contract_errors)
            + "。请重写完整阶段成果，不是补一段；保留正确内容并补齐缺失部分。"
            f"交付契约：{describe_contract(contract)}。"
        )
    elif timed_out:
        limit_chars = min(MAX_STAGE_CHARS // 3, max(500, contract["min_chars"]))
        suffix = (
            "上一次生成超时。请大幅压缩：只保留最核心的内容，控制在 "
            f"{limit_chars} 字以内，但必须满足：{describe_contract(contract)}。"
        )
    else:
        suffix = (
            "上一次没有产出可用内容。请直接交付完整阶段成果，不要解释过程。"
            f"交付契约：{describe_contract(contract)}。"
        )
    criteria = str(task.get("success_criteria") or "").strip()
    prompt = (
        f"任务：{task['title']}\n目标：{task['brief']}\n"
        + (f"验收标准：{criteria}\n" if criteria else "")
        + f"\n{_context(task, stage['index'])}\n\n"
        f"当前阶段：{stage['name']}\n要求：{stage['instruction']}\n\n{suffix}"
    )
    return prompt, limit_chars


async def _execute_stage(
    task: dict[str, Any],
    stage: dict[str, Any],
    contract: dict[str, Any],
    *,
    stage_started: float,
) -> tuple[str, str, list[str], list[dict[str, Any]], dict[str, Any], str]:
    """跑一个阶段，返回 (text, error, tools, steps, validation, prompt)。

    text 非空且 error 为空才算成功；失败时 text 不落盘，避免把不合格内容
    当成正式产物。
    """
    from .. import llm

    text = ""
    error = ""
    tools_used: list[str] = []
    steps: list[dict[str, Any]] = []
    validation: dict[str, Any] = {"ok": False, "errors": [], "checked_at": ""}
    prompt = ""
    contract_errors: list[str] = []
    timed_out = False

    async def _on_tool(event: dict[str, Any]) -> None:
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        name = str(data.get("name") or "").strip()[:40]
        if not name:
            return
        prev = stage.get("progress") if isinstance(stage.get("progress"), dict) else {}
        n = int(prev.get("steps") or 0) + 1
        stage["progress"] = {
            "phase": "tool",
            "steps": n,
            "last_tool": name,
            "label": f"已调用 {name}（第 {n} 步）",
            "updated_at": _now(),
        }
        task["updated_at"] = _now()
        _write(task)

    # 最多两次：第二次带上一次具体违反项，要求重写完整版本；超时才压短。
    for attempt in range(2):
        stage["attempts"] = attempt + 1
        stage["progress"] = {
            "phase": "tool" if contract["use_tools"] else "generate",
            "steps": 0,
            "last_tool": "",
            "label": (
                f"工具核实中（第 {attempt + 1} 次）"
                if contract["use_tools"]
                else f"模型生成中（第 {attempt + 1} 次）"
            ),
            "updated_at": _now(),
        }
        # 尝试次数必须在调用前落盘：取消读取的是磁盘上的任务快照，
        # 只改内存会让界面在取消后显示“重试 0 次”。
        _write(task)
        prompt, limit_chars = _prompt_for_attempt(
            task, stage, contract, attempt, contract_errors, timed_out
        )
        try:
            if contract["use_tools"]:
                reply, used, tool_steps = await _run_tool_stage(prompt, contract, _on_tool)
                if used:
                    tools_used = used
                if tool_steps:
                    steps = tool_steps
            else:
                reply = await asyncio.wait_for(
                    llm.litellm_chat(
                        [
                            {
                                "role": "system",
                                "content": "你是严谨的内容生产者。只交付当前阶段成果，不编造数据与引用。",
                            },
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0.4,
                        timeout=540.0,
                    ),
                    # 推理型模型（reasoning tokens 可上千）单阶段实测最长 6 分钟；
                    # 420s 仍会误杀（分卷大纲阶段连续超时）。给到 9 分钟，
                    # 与任务总时长上限 1 小时配合，不会无限挂。
                    timeout=600.0,
                )
            timed_out = False
        except asyncio.TimeoutError:
            reply = None
            timed_out = True
            error = "阶段执行超时（600s）"
        except Exception as exc:  # noqa: BLE001 — 单阶段失败记录后重试
            reply = None
            timed_out = False
            error = f"{type(exc).__name__}: {exc}".strip()[:300]

        if not reply:
            contract_errors = []
            if not error:
                error = "模型返回空"
            continue

        candidate = str(reply).strip()[:limit_chars]
        errors = validate_artifact(candidate, contract)
        if errors:
            contract_errors = errors
            error = "产物未通过契约：" + contract_errors_text(errors)
            continue
        text = candidate
        error = ""
        contract_errors = []
        validation = {"ok": True, "errors": [], "checked_at": _now()}
        break

    if not text:
        validation = {"ok": False, "errors": contract_errors, "checked_at": _now()}
    return text, error, tools_used, steps, validation, prompt
