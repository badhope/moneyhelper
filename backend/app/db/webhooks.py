"""Webhook 订阅与投递队列（对标 Firefly III Webhook / WebhookDelivery）。

- 事件触发只「入队」（写 webhook_deliveries，status=pending），不阻塞记账主流程；
- 调度任务 / 手动 flush 调 process_pending_webhooks 逐条 POST，失败最多重试 MAX_ATTEMPTS 次；
- 签名头 X-MoneyHelper-Signature: sha256=<hmac(secret, body)>（配了 secret 才带）。
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from ..timeutil import now_iso
from ..webhooks import (
    MAX_ATTEMPTS,
    MAX_WEBHOOKS,
    TIMEOUT_SECONDS,
    build_payload,
    encode_payload,
    event_matches,
    normalize_events,
    sign_payload,
)
from ._core import fetch_all, fetch_one, write_txn
from .tenant import current_tenant_id, current_user_id


def _clean_url(value: Any) -> str:
    url = str(value or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("webhook 地址需以 http:// 或 https:// 开头")
    if len(url) > 500:
        raise ValueError("webhook 地址过长")
    return url


def _as_active(value: Any, default: bool = True) -> int:
    if value is None:
        return 1 if default else 0
    if isinstance(value, str):
        return 1 if value.strip().lower() in {"1", "true", "yes", "on"} else 0
    return 1 if value else 0


async def list_webhooks() -> list[dict[str, Any]]:
    """当前租户的 webhook 订阅。"""
    rows = await fetch_all(
        "SELECT * FROM webhooks WHERE tenant_id=? AND user_id=? ORDER BY id DESC",
        (current_tenant_id(), current_user_id()),
    )
    return [{**dict(r), "active": bool(r.get("active"))} for r in rows]


async def get_webhook(webhook_id: int) -> dict[str, Any] | None:
    row = await fetch_one(
        "SELECT * FROM webhooks WHERE id=? AND tenant_id=? AND user_id=?",
        (int(webhook_id), current_tenant_id(), current_user_id()),
    )
    if row is None:
        return None
    data = dict(row)
    data["active"] = bool(data.get("active"))
    return data


async def create_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    tid, uid = current_tenant_id(), current_user_id()
    existing = await list_webhooks()
    if len(existing) >= MAX_WEBHOOKS:
        raise ValueError(f"webhook 最多 {MAX_WEBHOOKS} 个")
    url = _clean_url(payload.get("url"))
    events = normalize_events(payload.get("events") if payload.get("events") is not None else "any")
    title = str(payload.get("title") or "").strip()[:60]
    secret = str(payload.get("secret") or "").strip()[:120]
    active = _as_active(payload.get("active"), True)
    now = now_iso()
    async with write_txn() as conn:
        cur = await conn.execute(
            "INSERT INTO webhooks(tenant_id,user_id,title,url,events,secret,active,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (tid, uid, title, url, events, secret, active, now, now),
        )
        new_id = cur.lastrowid
    return {
        "id": new_id,
        "title": title,
        "url": url,
        "events": events,
        "secret": secret,
        "active": bool(active),
        "created_at": now,
        "updated_at": now,
    }


async def update_webhook(webhook_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    current = await get_webhook(webhook_id)
    if current is None:
        return None
    url = _clean_url(payload.get("url")) if "url" in payload else current["url"]
    events = (
        normalize_events(payload.get("events"))
        if payload.get("events") is not None
        else current["events"]
    )
    title = str(payload.get("title") or "").strip()[:60] if "title" in payload else current["title"]
    secret = str(payload.get("secret") or "").strip()[:120] if "secret" in payload else current["secret"]
    active = _as_active(payload.get("active"), bool(current["active"])) if "active" in payload else int(bool(current["active"]))
    now = now_iso()
    async with write_txn() as conn:
        await conn.execute(
            "UPDATE webhooks SET title=?,url=?,events=?,secret=?,active=?,updated_at=?"
            " WHERE id=? AND tenant_id=? AND user_id=?",
            (title, url, events, secret, active, now, int(webhook_id), current_tenant_id(), current_user_id()),
        )
    return {**current, "title": title, "url": url, "events": events, "secret": secret, "active": bool(active), "updated_at": now}


async def delete_webhook(webhook_id: int) -> bool:
    async with write_txn() as conn:
        cur = await conn.execute(
            "DELETE FROM webhooks WHERE id=? AND tenant_id=? AND user_id=?",
            (int(webhook_id), current_tenant_id(), current_user_id()),
        )
        return cur.rowcount > 0


async def enqueue_event(event: str, content: dict[str, Any]) -> int:
    """把事件写进投递队列（只入队不触网）；没有订阅该事件的活动 webhook 时零开销返回 0。"""
    tid, uid = current_tenant_id(), current_user_id()
    rows = await fetch_all(
        "SELECT * FROM webhooks WHERE tenant_id=? AND user_id=? AND active=1", (tid, uid)
    )
    targets = [r for r in rows if event_matches(str(r.get("events") or ""), event)]
    if not targets:
        return 0
    now = now_iso()
    async with write_txn() as conn:
        for w in targets:
            payload = build_payload(event, content)
            await conn.execute(
                "INSERT INTO webhook_deliveries(tenant_id,user_id,webhook_id,event,payload_json,status,created_at)"
                " VALUES(?,?,?,?,?,?,?)",
                (
                    tid,
                    uid,
                    int(w["id"]),
                    str(event),
                    json.dumps(payload, ensure_ascii=False),
                    "pending",
                    now,
                ),
            )
    return len(targets)


async def enqueue_for_webhook(webhook_id: int, event: str, content: dict[str, Any]) -> int | None:
    """给指定 webhook 入队一条消息（测试端点用，不受 events 过滤）。返回 delivery id 或 None。"""
    w = await get_webhook(webhook_id)
    if w is None:
        return None
    now = now_iso()
    payload = build_payload(event, content)
    async with write_txn() as conn:
        cur = await conn.execute(
            "INSERT INTO webhook_deliveries(tenant_id,user_id,webhook_id,event,payload_json,status,created_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (
                current_tenant_id(),
                current_user_id(),
                int(webhook_id),
                str(event),
                json.dumps(payload, ensure_ascii=False),
                "pending",
                now,
            ),
        )
        return int(cur.lastrowid)


async def _finish_delivery(delivery_id: int, status: str, attempts: int, http_status: int, error: str) -> None:
    async with write_txn() as conn:
        await conn.execute(
            "UPDATE webhook_deliveries SET status=?,attempts=?,http_status=?,last_error=?,delivered_at=?"
            " WHERE id=?",
            (status, int(attempts), int(http_status), str(error or "")[:300], now_iso(), int(delivery_id)),
        )


async def _retry_delivery(delivery_id: int, attempts: int, http_status: int, error: str) -> None:
    async with write_txn() as conn:
        await conn.execute(
            "UPDATE webhook_deliveries SET attempts=?,http_status=?,last_error=? WHERE id=?",
            (int(attempts), int(http_status), str(error or "")[:300], int(delivery_id)),
        )


async def process_pending_webhooks(
    limit: int = 20, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, int]:
    """投递待发送的 webhook 消息（每次最多 limit 条；失败可重试，最多 MAX_ATTEMPTS 次）。"""
    rows = await fetch_all(
        "SELECT d.*, w.url AS w_url, w.secret AS w_secret, w.active AS w_active"
        " FROM webhook_deliveries d LEFT JOIN webhooks w ON w.id = d.webhook_id"
        " WHERE d.status='pending' ORDER BY d.id LIMIT ?",
        (max(1, int(limit)),),
    )
    summary = {"processed": 0, "success": 0, "retry": 0, "failed": 0}
    for row in rows:
        summary["processed"] += 1
        attempts = int(row.get("attempts") or 0) + 1
        url = str(row.get("w_url") or "")
        secret = str(row.get("w_secret") or "")
        if not url or not int(row.get("w_active") or 0):
            await _finish_delivery(row["id"], "failed", attempts, 0, "webhook 已删除或停用")
            summary["failed"] += 1
            continue
        try:
            payload = json.loads(row.get("payload_json") or "{}")
        except ValueError:
            payload = {}
        body = encode_payload(payload)
        headers = {
            "Content-Type": "application/json",
            "X-MoneyHelper-Event": str(row.get("event") or ""),
        }
        sig = sign_payload(secret, body)
        if sig:
            headers["X-MoneyHelper-Signature"] = sig
        ok, status, err = False, 0, ""
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=transport) as client:
                resp = await client.post(url, content=body, headers=headers)
            status = int(resp.status_code)
            ok = 200 <= status < 300
            if not ok:
                err = f"HTTP {status}"
        except Exception as exc:  # noqa: BLE001 — 投递失败只记原因，不外抛
            err = str(exc)[:200]
        if ok:
            await _finish_delivery(row["id"], "success", attempts, status, "")
            summary["success"] += 1
        elif attempts < MAX_ATTEMPTS:
            await _retry_delivery(row["id"], attempts, status, err)
            summary["retry"] += 1
        else:
            await _finish_delivery(row["id"], "failed", attempts, status, err)
            summary["failed"] += 1
    return summary


async def list_deliveries(limit: int = 20) -> list[dict[str, Any]]:
    """最近的 webhook 投递记录（含解析后的 payload 与状态）。"""
    rows = await fetch_all(
        "SELECT d.*, w.title AS w_title, w.url AS w_url"
        " FROM webhook_deliveries d LEFT JOIN webhooks w ON w.id = d.webhook_id"
        " WHERE d.tenant_id=? AND d.user_id=? ORDER BY d.id DESC LIMIT ?",
        (current_tenant_id(), current_user_id(), max(1, min(50, int(limit)))),
    )
    out = []
    for r in rows:
        item = dict(r)
        try:
            item["payload"] = json.loads(item.get("payload_json") or "{}")
        except ValueError:
            item["payload"] = {}
        item.pop("payload_json", None)
        out.append(item)
    return out