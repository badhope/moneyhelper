"""长任务执行主循环：按阶段顺序执行、产物落盘、检查点与下游过期标记。"""

from __future__ import annotations

import time
from typing import Any

from ..logging_utils import get_logger
from ..longtask_checkpoints import create_checkpoint
from ..longtask_contract import normalize_contract
from ..longtask_store import _artifact_dir, _read, _write
from ..timeutil import now_str as _now
from .stage import _execute_stage
from .state import (
    MAX_TOTAL_SECONDS,
    _artifact_digest,
    _clear_stale,
    _final_status,
    _mark_downstream_stale,
    _safe_stage_file,
    _sha256_text,
    _stale_count,
    _validate_stage_index,
)

log = get_logger(__name__)

async def _run_task_inner(
    task_id: str,
    *,
    max_stages: int | None = None,
    stage_index: int | None = None,
    cascade: bool = False,
    stale_only: bool = False,
) -> dict[str, Any]:
    """执行主体；由 run_task 包一层取消语义。"""
    from .. import llm

    task = _read(task_id)
    if stage_index is not None:
        _validate_stage_index(task, stage_index)
    if task.get("status") == "running":
        # 能走到这里说明当前协程持有 _JOBS 执行权（run_task 已做并发守卫）。
        # 磁盘上的 running 只可能是上次进程中断留下的僵死状态；无条件把
        # running 阶段重置为 pending，不再用“10 分钟”猜是否还活着。
        for stage in task.get("stages") or []:
            if stage.get("status") == "running":
                stage["status"] = "pending"
                stage["error"] = "上次执行中断，已重置待重跑"
    if not await llm.llm_available():
        raise ValueError("尚未配置模型，无法执行长任务")

    target = task["stages"][stage_index] if stage_index is not None else None
    if stale_only:
        stages_to_run = [s for s in task["stages"] if s.get("stale")]
        if not stages_to_run:
            raise ValueError("没有过期阶段")
    elif target is not None:
        stages_to_run = task["stages"][stage_index:] if cascade else [target]
    else:
        limit = len(task["stages"]) if max_stages is None else min(max_stages, len(task["stages"]))
        stages_to_run = [
            s for s in task["stages"][:limit] if s.get("status") != "done" or s.get("stale")
        ]

    task["status"] = "running"
    task["updated_at"] = _now()
    _write(task)

    started = time.time()
    for stage in stages_to_run:
        if stale_only and not stage.get("stale"):
            continue
        if time.time() - started > MAX_TOTAL_SECONDS:
            stage["status"] = "skipped"
            stage["error"] = "超过任务总时长上限，已跳过"
            stage["progress"] = {}
            continue
        previous_status = str(stage.get("status") or "")
        previous_digest = _artifact_digest(task, stage)
        _clear_stale(stage)
        stage["status"] = "running"
        stage["started_at"] = _now()
        stage["finished_at"] = ""
        stage["error"] = ""
        stage["attempts"] = 0
        stage["duration_ms"] = 0
        stage["tools_used"] = []
        stage["tool_steps"] = []
        stage["validation"] = {}
        stage["progress"] = {}
        _write(task)
        stage_started = time.time()
        contract = normalize_contract(stage.get("contract"))
        text, error, tools_used, steps, validation, prompt = await _execute_stage(
            task, stage, contract, stage_started=stage_started
        )
        duration_ms = int((time.time() - stage_started) * 1000)
        if not text:
            stage["status"] = "failed"
            stage["error"] = (error or "模型返回空")[:300]
            stage["validation"] = validation
            stage["duration_ms"] = duration_ms
            stage["finished_at"] = _now()
            stage["progress"] = {}
            task["updated_at"] = _now()
            _write(task)
            # 阶段是顺序依赖：上游失败就停，不能拿残缺上下文继续产出下游“完成品”。
            _mark_downstream_stale(
                task, int(stage["index"]), "上一阶段执行失败，后续产物不可信，已过期"
            )
            break

        name = str(stage.get("file") or "") or _safe_stage_file(stage)
        (_artifact_dir(task_id) / name).write_text(text, encoding="utf-8")
        new_digest = _sha256_text(text)
        content_changed = bool(
            previous_status == "done"
            and new_digest
            and (not previous_digest or previous_digest != new_digest)
        )
        stage["file"] = name
        stage["chars"] = len(text)
        stage["artifact_sha256"] = new_digest
        stage["status"] = "done"
        stage["stale"] = False
        stage["stale_reason"] = ""
        stage["stale_at"] = ""
        stage["duration_ms"] = duration_ms
        stage["finished_at"] = _now()
        stage["validation"] = validation
        stage["tools_used"] = tools_used
        stage["tool_steps"] = steps
        stage["progress"] = {}
        checkpoint = create_checkpoint(
            task,
            stage,
            text,
            prompt=prompt,
            attempt=int(stage.get("attempts") or 0),
            duration_ms=duration_ms,
            tools_used=tools_used,
            steps=steps,
            source="run",
            contract_ok=True,
        )
        stage["checkpoint_id"] = str(checkpoint.get("id") or "")
        task["updated_at"] = _now()
        _write(task)
        if content_changed:
            _mark_downstream_stale(
                task,
                int(stage["index"]),
                f"上游「{stage['name']}」已重算，本段基于旧产物，需重算确认",
            )
            task["updated_at"] = _now()
            _write(task)
        elif previous_status == "done" and previous_digest:
            log.info(
                "longtask.stage_unchanged id=%s stage=%s digest=%s",
                task_id,
                stage["index"],
                new_digest[:8],
            )

    task["status"] = _final_status(task)
    task["updated_at"] = _now()
    _write(task)
    log.info("longtask.done id=%s status=%s stale=%s", task_id, task["status"], _stale_count(task))
    return task
