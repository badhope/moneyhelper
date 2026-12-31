"""自动化运行台账路由（4.17.0 + D-10）：工作流、运行记录、告警、死信重放。

从原 `finance_tax.py` 巨石拆分而来；接口路径与行为不变。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from ..auth import get_current_user
from ..automation_runner import list_workflows, replay_run, run_workflow
from ..db import automation as automation_db
from ._responses import bad as _bad

router = APIRouter(dependencies=[Depends(get_current_user)])


# ---------------------------------------------------------------------------
# 自动化运行台账（4.17.0）：真实后台任务的可审计入口
# ---------------------------------------------------------------------------


@router.get("/api/automation/workflows")
async def automation_workflows() -> Any:
    return {"workflows": list_workflows()}


@router.get("/api/automation/runs")
async def automation_runs(limit: int = 20) -> Any:
    runs = await automation_db.list_runs(max(1, min(limit, 200)))
    return {"runs": runs, "count": len(runs)}


@router.post("/api/automation/workflows/{key}/run")
async def automation_run(key: str, payload: dict[str, Any] | None = None) -> Any:
    """手动补跑：与定时任务走同一条实现；同工作流串行。"""
    body = payload or {}
    idem = str(body.get("idempotency_key") or "").strip()[:120]
    try:
        return await run_workflow(key, trigger="manual", idempotency_key=idem)
    except ValueError as exc:
        return _bad(str(exc))


@router.get("/api/automation/alerts")
async def automation_alerts(limit: int = 20, unread_only: bool = False) -> Any:
    alerts = await automation_db.list_alerts(
        max(1, min(limit, 100)), unread_only=unread_only
    )
    return {"alerts": alerts, "unread": await automation_db.unread_alert_count()}


@router.post("/api/automation/alerts/{alert_id}/ack")
async def automation_alert_ack(alert_id: str) -> Any:
    alert = await automation_db.acknowledge_alert(alert_id)
    if alert is None:
        return _bad("告警不存在")
    return {"ok": True, "alert": alert}


@router.get("/api/automation/dead-letters")
async def automation_dead_letters(limit: int = 50, include_acked: bool = True) -> Any:
    """死信队列（D-10）：失败/部分失败运行 + 告警 + 重放次数，含汇总。"""
    items = await automation_db.list_dead_letters(max(1, min(limit, 200)), include_acked=include_acked)
    return {
        "dead_letters": items,
        "count": len(items),
        "summary": await automation_db.dead_letter_summary(),
    }


@router.post("/api/automation/dead-letters/replay")
async def automation_dead_letters_replay(payload: dict[str, Any] | None = None) -> Any:
    """批量重放死信（D-10）：body {run_ids?: [], limit?, acknowledge?}。"""
    from ..automation_runner import replay_dead_letters

    body = payload or {}
    run_ids = body.get("run_ids")
    if run_ids is not None and not isinstance(run_ids, list):
        return _bad("run_ids 必须是数组")
    try:
        limit = int(body.get("limit") or 10)
    except (TypeError, ValueError):
        return _bad("limit 必须是整数")
    return await replay_dead_letters(
        [str(x) for x in (run_ids or [])],
        limit=limit,
        acknowledge=bool(body.get("acknowledge", True)),
    )


@router.post("/api/automation/runs/{run_id}/replay")
async def automation_run_replay(run_id: str) -> Any:
    """人工重放失败/部分失败运行；原运行证据保留，新运行单独记账。"""
    try:
        return await replay_run(run_id)
    except ValueError as exc:
        return _bad(str(exc))


__all__ = ["router"]
