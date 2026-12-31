"""长任务执行器公共状态、常量与阶段状态小工具（从 longtask_runner.py 拆包）。"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from typing import Any

from ..longtask_store import _artifact_dir
from ..timeutil import now_str as _now

MAX_STAGE_CHARS = 12000
MAX_TOTAL_SECONDS = 3600

# 进程内后台任务登记：取消必须真正 cancel 掉正在跑的协程，而不是只改一个
# JSON 状态。否则用户点了「取消」，模型还在继续生成并消耗额度，跑完又把
# cancelled 覆盖成 done——按钮看起来存在，实际没有任何作用。
_JOBS: dict[str, asyncio.Task[Any]] = {}

TOOL_STAGE_SYSTEM = (
    "你是长任务里的阶段执行者。只能调用只读工具核实数据，绝不调用写操作；"
    "工具结果必须落进正文，数字要有出处，查不到就写查不到。"
    "只交付当前阶段成果，不要复述前文，不要寒暄，不要输出工具调用说明。"
)


def _stage_elapsed_ms(stage: dict[str, Any]) -> int:
    """按阶段开始时间算已耗时；解析失败返回 0，宁可不显示也不编造耗时。"""
    started = str(stage.get("started_at") or "")
    if not started:
        return 0
    try:
        return max(0, int((time.time() - time.mktime(time.strptime(started, "%Y-%m-%dT%H:%M:%S"))) * 1000))
    except ValueError:
        return 0


def _validate_stage_index(task: dict[str, Any], stage_index: int) -> None:
    stages = task.get("stages") or []
    if stage_index < 0 or stage_index >= len(stages):
        raise ValueError("阶段不存在")
    if stages[stage_index].get("status") == "running":
        raise ValueError("该阶段正在执行")


def _mark_active_stages_cancelled(task: dict[str, Any], message: str) -> None:
    """取消时把正在跑的阶段也落成 cancelled。

    只改任务顶层状态会让界面出现「任务已取消 / 阶段执行中」的自相矛盾状态，
    用户无法判断后台是否真的停了。
    """
    for stage in task.get("stages") or []:
        if stage.get("status") == "running":
            stage["status"] = "cancelled"
            stage["error"] = message
            stage["duration_ms"] = _stage_elapsed_ms(stage)
            stage["finished_at"] = _now()


def _mark_downstream_stale(task: dict[str, Any], from_index: int, reason: str) -> int:
    """上游产物变了：把下游已完成阶段标过期，保留旧产物供对比。"""
    marked = 0
    for stage in (task.get("stages") or [])[from_index + 1 :]:
        if stage.get("status") != "done":
            continue
        if not stage.get("stale"):
            marked += 1
        stage["stale"] = True
        stage["stale_reason"] = reason[:160]
        stage["stale_at"] = _now()
    return marked


def _clear_stale(stage: dict[str, Any]) -> None:
    stage["stale"] = False
    stage["stale_reason"] = ""
    stage["stale_at"] = ""


def _sha256_text(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def _artifact_digest(task: dict[str, Any], stage: dict[str, Any]) -> str:
    """取阶段当前已落盘产物的摘要；没有产物返回空串。"""
    saved = str(stage.get("artifact_sha256") or "")
    if saved:
        return saved
    name = str(stage.get("file") or "")
    if not name:
        return ""
    path = _artifact_dir(str(task["id"])) / name
    if not path.exists():
        return ""
    return _sha256_text(path.read_text(encoding="utf-8"))


def _stale_count(task: dict[str, Any]) -> int:
    return sum(1 for s in task.get("stages") or [] if s.get("stale"))


def _final_status(task: dict[str, Any]) -> str:
    stages = task.get("stages") or []
    if any(s.get("status") == "failed" for s in stages):
        return "failed"
    if any(s.get("status") in ("pending", "running") or s.get("stale") for s in stages):
        return "pending"
    return "done"


def _safe_stage_file(stage: dict[str, Any]) -> str:
    # 文件名保留中文阶段名（便于用户直接看懂产物）；只替换文件系统非法字符。
    # 注意不能用 r'[^A-Za-z0-9\\u4e00-\\u9fff]' 这种写法：正则里 \\u 是字面量，
    # 中文会被整段替换掉，产物名变成 "01--.md"（实测缺陷）。
    safe_name = re.sub(r'[\\/:*?"<>|\s]+', "-", str(stage.get("name") or "stage")).strip("-")[:40] or "stage"
    return f"{int(stage.get('index') or 0):02d}-{safe_name}.md"


def _compact_steps(steps: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for step in (steps or [])[:20]:
        args = step.get("args")
        out.append(
            {
                "name": str(step.get("name") or ""),
                "args": args if isinstance(args, dict) else {},
                "summary": str(step.get("summary") or "")[:200],
                "status": str(step.get("status") or ""),
                "duration_ms": int(step.get("duration_ms") or 0),
            }
        )
    return out
