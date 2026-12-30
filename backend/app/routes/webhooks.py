"""Webhook 路由（对标 Firefly III Webhook）：订阅 CRUD + 投递记录 + 手动投递/测试。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from .. import db
from ..webhooks import EVENTS

router = APIRouter()


@router.get("/api/webhooks")
async def get_webhooks() -> dict:
    items = await db.list_webhooks()
    return {"webhooks": items, "count": len(items), "events": list(EVENTS)}


@router.post("/api/webhooks")
async def post_webhook(payload: dict) -> Any:
    try:
        wh = await db.create_webhook(payload or {})
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return {"ok": True, "webhook": wh}


@router.put("/api/webhooks/{webhook_id}")
async def put_webhook(webhook_id: int, payload: dict) -> Any:
    try:
        wh = await db.update_webhook(webhook_id, payload or {})
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if wh is None:
        return JSONResponse({"error": "webhook 不存在"}, status_code=404)
    return {"ok": True, "webhook": wh}


@router.delete("/api/webhooks/{webhook_id}")
async def delete_webhook_route(webhook_id: int) -> Any:
    ok = await db.delete_webhook(webhook_id)
    if not ok:
        return JSONResponse({"error": "webhook 不存在"}, status_code=404)
    return {"ok": True, "id": webhook_id}


@router.get("/api/webhooks/deliveries")
async def get_webhook_deliveries(limit: int = 20) -> dict:
    items = await db.list_deliveries(limit)
    return {"deliveries": items, "count": len(items)}


@router.post("/api/webhooks/process")
async def process_webhooks_route() -> dict:
    """手动触发一次待投递处理（调度任务每分钟也会跑）。"""
    return {"ok": True, **(await db.process_pending_webhooks())}


@router.post("/api/webhooks/{webhook_id}/test")
async def test_webhook(webhook_id: int) -> Any:
    """给指定 webhook 入队一条 test 消息并立刻尝试投递一次。"""
    did = await db.enqueue_for_webhook(webhook_id, "test", {"message": "MoneyHelper webhook test"})
    if did is None:
        return JSONResponse({"error": "webhook 不存在"}, status_code=404)
    summary = await db.process_pending_webhooks(limit=5)
    rows = await db.list_deliveries(limit=20)
    current = next((r for r in rows if int(r["id"]) == int(did)), None)
    return {"ok": True, "delivery": current, "summary": summary}