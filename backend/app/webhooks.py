"""Webhook 事件模型（对标 Firefly III Webhook）：事件名、消息体与 HMAC 签名（纯函数）。

- 事件名与 Firefly 对齐：store_transaction / update_transaction / destroy_transaction /
  store_budget / update_budget / destroy_budget，外加 any 表示全部；
- 消息体：{"uuid", "trigger", "version": "v1", "content"}（对齐 Firefly 的 basicMessage）；
- 签名：请求头 X-MoneyHelper-Signature: sha256=hex(hmac_sha256(secret, body))，
  与 Firefly 的 X-Firefly-III-Signature 同思路（密钥自定义）。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from typing import Any

EVENTS: tuple[str, ...] = (
    "store_transaction",
    "update_transaction",
    "destroy_transaction",
    "store_budget",
    "update_budget",
    "destroy_budget",
)
MAX_ATTEMPTS = 3
TIMEOUT_SECONDS = 5.0
MAX_WEBHOOKS = 20
MAX_DELIVERIES_LIST = 50


def event_matches(events: str, event: str) -> bool:
    """订阅的事件串（如 "any" 或 "store_transaction,update_budget"）是否匹配 event。"""
    items = {e.strip().lower() for e in str(events or "").split(",") if e.strip()}
    return "any" in items or str(event or "").lower() in items


def normalize_events(value: Any) -> str:
    """校验并归一化事件串：只允许 any 或 EVENTS 里的名字，至少一个。"""
    if isinstance(value, (list, tuple, set)):
        raw = [str(x) for x in value]
    else:
        raw = str(value or "").replace("，", ",").split(",")
    out: list[str] = []
    for item in raw:
        name = item.strip().lower()
        if not name:
            continue
        if name == "any":
            return "any"
        if name not in EVENTS:
            raise ValueError(f"不支持的事件：{name}")
        if name not in out:
            out.append(name)
    if not out:
        raise ValueError("至少订阅一个事件（或填 any）")
    return ",".join(out)


def build_payload(event: str, content: dict[str, Any], *, uuid_hex: str | None = None) -> dict[str, Any]:
    """构造一条 webhook 消息体。"""
    return {
        "uuid": uuid_hex or uuid.uuid4().hex,
        "trigger": str(event or ""),
        "version": "v1",
        "content": content if isinstance(content, dict) else {},
    }


def sign_payload(secret: str, body: bytes) -> str:
    """HMAC-SHA256 签名（空密钥返回空串 → 调用方不加签名头）。"""
    if not secret:
        return ""
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return "sha256=" + digest


def encode_payload(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")