"""长任务执行器：顺序跑未完成阶段，单段失败重试一次，全程有硬上限。

4.16.48 起阶段不是“模型回什么都算完成”：落盘前按契约校验，不合格重写一次；
成功产物写检查点；重跑上游后下游标过期，可选择只跑本段、级联重算或重算过期段。

拆包：state（状态/小工具）、stage（单阶段执行与重试）、flow（多阶段主循环）；
本文件保留对外入口 start_task/run_task/is_active/rollback_task/cancel_task 与兼容导出。
"""

from __future__ import annotations

import asyncio
from typing import Any

from ..logging_utils import get_logger
from ..longtask_checkpoints import create_checkpoint, restore_checkpoint
from ..longtask_store import _artifact_dir, _read, _write
from ..timeutil import now_str as _now
from .flow import _run_task_inner
from .stage import _execute_stage, _prompt_for_attempt, _run_tool_stage
from .state import (
    _JOBS,
    MAX_STAGE_CHARS,
    MAX_TOTAL_SECONDS,
    TOOL_STAGE_SYSTEM,
    _artifact_digest,
    _clear_stale,
    _compact_steps,
    _final_status,
    _mark_active_stages_cancelled,
    _mark_downstream_stale,
    _safe_stage_file,
    _sha256_text,
    _stage_elapsed_ms,
    _stale_count,
    _validate_stage_index,
)

log = get_logger(__name__)

__all__ = [
    "MAX_STAGE_CHARS",
    "MAX_TOTAL_SECONDS",
    "TOOL_STAGE_SYSTEM",
    "_JOBS",
    "_artifact_digest",
    "_clear_stale",
    "_compact_steps",
    "_execute_stage",
    "_final_status",
    "_mark_active_stages_cancelled",
    "_mark_downstream_stale",
    "_prompt_for_attempt",
    "_run_task_inner",
    "_run_tool_stage",
    "_safe_stage_file",
    "_sha256_text",
    "_stage_elapsed_ms",
    "_stale_count",
    "_validate_stage_index",
    "cancel_task",
    "is_active",
    "rollback_task",
    "run_task",
    "start_task",
]


async def start_task(
    task_id: str,
    *,
    max_stages: int | None = None,
    stage_index: int | None = None,
    cascade: bool = False,
    stale_only: bool = False,
) -> dict[str, Any]:
    """启动后台执行并立即返回当前快照，前端轮询进度。"""
    existing = _JOBS.get(task_id)
    if existing is not None and not existing.done():
        raise ValueError("任务正在执行")
    task = _read(task_id)
    if task.get("status") == "done" and stage_index is None and not stale_only:
        raise ValueError("任务已完成")
    if stage_index is not None:
        _validate_stage_index(task, stage_index)
    if stale_only and not any(s.get("stale") for s in task.get("stages") or []):
        raise ValueError("没有过期阶段")
    # 后台启动必须在这里做前置校验：否则接口返回 200，错误只出现在后台日志，
    # 任务停在 pending/running，前端永远等不到失败原因。
    from .. import llm
    if not await llm.llm_available():
        raise ValueError("尚未配置模型，无法执行长任务")
    job = asyncio.create_task(
        run_task(
            task_id,
            max_stages=max_stages,
            stage_index=stage_index,
            cascade=cascade,
            stale_only=stale_only,
        )
    )
    _JOBS[task_id] = job

    def _cleanup(done: asyncio.Task[Any]) -> None:
        if _JOBS.get(task_id) is done:
            _JOBS.pop(task_id, None)
        # 后台异常必须落到日志，不能因为没人 await 就无声消失
        if not done.cancelled() and done.exception() is not None:
            err = done.exception()
            log.error("longtask.background failed id=%s err=%s", task_id, err)
            latest = _read(task_id)
            if latest.get("status") not in ("done", "cancelled"):
                latest["status"] = "failed"
                latest["error"] = str(err)[:300]
                latest["updated_at"] = _now()
                _write(latest)

    job.add_done_callback(_cleanup)
    return _read(task_id)


async def run_task(
    task_id: str,
    *,
    max_stages: int | None = None,
    stage_index: int | None = None,
    cascade: bool = False,
    stale_only: bool = False,
) -> dict[str, Any]:
    """顺序执行未完成阶段；任一段失败即停，下游保持待执行或已过期。"""
    current = asyncio.current_task()
    existing = _JOBS.get(task_id)
    if existing is not None and not existing.done() and existing is not current:
        raise ValueError("任务正在执行")
    if cascade and stale_only:
        raise ValueError("cascade 与 stale_only 不能同时使用")
    if current is not None:
        _JOBS[task_id] = current
    try:
        return await _run_task_inner(
            task_id,
            max_stages=max_stages,
            stage_index=stage_index,
            cascade=cascade,
            stale_only=stale_only,
        )
    except asyncio.CancelledError:
        latest = _read(task_id)
        if latest.get("status") != "done":
            latest["status"] = "cancelled"
            _mark_active_stages_cancelled(latest, "用户取消，当前阶段已中断")
            latest["updated_at"] = _now()
            _write(latest)
        raise
    finally:
        if _JOBS.get(task_id) is current:
            _JOBS.pop(task_id, None)


def is_active(task_id: str) -> bool:
    """该任务当前是否有后台协程在跑；供 API 区分“状态机 running”与“真在跑”。"""
    job = _JOBS.get(task_id)
    return job is not None and not job.done()


def rollback_task(task_id: str, stage_index: int, checkpoint_id: str) -> dict[str, Any]:
    """把阶段恢复到指定检查点，下游标过期；回滚前当前版本也留检查点。"""
    if is_active(task_id):
        raise ValueError("任务正在执行，不能回滚")
    task = _read(task_id)
    _validate_stage_index(task, stage_index)
    stage = task["stages"][stage_index]
    current_digest = _artifact_digest(task, stage)
    # 回滚是覆盖写：先把当前版本留一份，避免“回滚完才发现想反悔”。
    current_file = str(stage.get("file") or "")
    if stage.get("status") == "done" and current_file:
        path = _artifact_dir(task_id) / current_file
        if path.exists():
            current_text = path.read_text(encoding="utf-8")
            create_checkpoint(
                task,
                stage,
                current_text,
                prompt="回滚前自动备份",
                attempt=int(stage.get("attempts") or 0),
                duration_ms=int(stage.get("duration_ms") or 0),
                tools_used=stage.get("tools_used") if isinstance(stage.get("tools_used"), list) else [],
                steps=stage.get("tool_steps") if isinstance(stage.get("tool_steps"), list) else [],
                source="pre-rollback",
                contract_ok=bool((stage.get("validation") or {}).get("ok")),
            )
    meta, name = restore_checkpoint(task_id, stage_index, checkpoint_id)
    restored_path = _artifact_dir(task_id) / name
    restored_digest = (
        _sha256_text(restored_path.read_text(encoding="utf-8"))
        if restored_path.exists()
        else ""
    )
    stage["file"] = name
    stage["chars"] = int(meta.get("chars") or 0)
    stage["artifact_sha256"] = restored_digest
    stage["status"] = "done"
    stage["error"] = ""
    stage["stale"] = False
    stage["stale_reason"] = ""
    stage["stale_at"] = ""
    stage["progress"] = {}
    stage["attempts"] = int(meta.get("attempt") or 0)
    stage["duration_ms"] = int(meta.get("duration_ms") or 0)
    stage["finished_at"] = str(meta.get("created_at") or _now())
    stage["checkpoint_id"] = checkpoint_id
    stage["tools_used"] = meta.get("tools_used") if isinstance(meta.get("tools_used"), list) else []
    stage["tool_steps"] = meta.get("steps") if isinstance(meta.get("steps"), list) else []
    stage["validation"] = {
        "ok": True,
        "errors": [],
        "checked_at": _now(),
        "restored_from": checkpoint_id,
    }
    if current_digest != restored_digest:
        _mark_downstream_stale(
            task, stage_index, f"已回滚到检查点 {checkpoint_id}，下游需重算确认"
        )
    task["status"] = _final_status(task)
    task["updated_at"] = _now()
    _write(task)
    return task


def cancel_task(task_id: str) -> dict[str, Any]:
    task = _read(task_id)
    if task.get("status") == "done":
        raise ValueError("已完成的任务不能取消")
    task["status"] = "cancelled"
    _mark_active_stages_cancelled(task, "用户取消，当前阶段已中断")
    task["updated_at"] = _now()
    _write(task)
    job = _JOBS.get(task_id)
    if job is not None and not job.done():
        job.cancel()
    return task
