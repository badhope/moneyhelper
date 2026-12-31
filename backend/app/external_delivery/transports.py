"""外部投递传输层：真实 SMTP 发信与 HMAC 签名 HTTPS 网关请求。"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import smtplib
import ssl
import time
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlparse

import httpx

from .. import db
from ..timeutil import now_iso
from .channels import normalize_config

MAX_ATTACHMENT_BYTES = 6 * 1024 * 1024
_MAX_BODY = 2048


async def _smtp_send(
    config: dict[str, Any],
    secret: dict[str, Any] | None,
    *,
    subject: str,
    text: str,
    attachments: list[tuple[str, str, str]],
    to_addrs: list[str] | None = None,
) -> dict[str, Any]:
    recipients = list(to_addrs or config["to_addrs"])
    msg = EmailMessage()
    msg["From"] = config["from_addr"]
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = subject[:180]
    msg.set_content(text)
    total = 0
    for filename, content, mime in attachments:
        data = content.encode("utf-8")
        total += len(data)
        if total > MAX_ATTACHMENT_BYTES:
            raise ValueError("附件超过 6 MB，拒绝发送")
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)

    host, port, security = config["host"], int(config["port"]), config["security"]
    username = config.get("username") or ""
    password = (secret or {}).get("password") or ""
    context = ssl.create_default_context()

    def _run() -> dict[str, Any]:
        if security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                host, port, timeout=15, context=context
            )
        else:
            server = smtplib.SMTP(host, port, timeout=15)
        try:
            server.ehlo()
            if security == "starttls":
                server.starttls(context=context)
                server.ehlo()
            if username:
                server.login(username, password)
            refused = server.send_message(
                msg, from_addr=config["from_addr"], to_addrs=recipients
            )
            message_id = str(msg.get("Message-ID") or "")
            return {
                "transport": "smtp",
                "host": f"{host}:{port}",
                "accepted": recipients,
                "refused": {str(k): str(v)[:120] for k, v in (refused or {}).items()},
                "message_id": message_id,
                "attachment_bytes": total,
            }
        finally:
            try:
                server.quit()
            except Exception:
                pass

    return await asyncio.to_thread(_run)


async def _http_send(
    config: dict[str, Any],
    secret: dict[str, Any],
    payload: dict[str, Any],
    *,
    idempotency_key: str,
    channel_id: str,
) -> dict[str, Any]:
    endpoint = config["endpoint"]
    timeout = int(config.get("timeout_sec") or 15)
    body = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    timestamp = str(int(time.time()))
    signing = str(secret.get("signing_secret") or "")
    signature = hmac.new(
        signing.encode("utf-8"), f"{timestamp}.".encode() + body, hashlib.sha256
    ).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Moneyhelper-External-Gateway/4.22.0",
        "X-MH-Channel": channel_id,
        "X-MH-Timestamp": timestamp,
        "X-MH-Signature": f"sha256={signature}",
        "Idempotency-Key": idempotency_key,
    }
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        response = await client.post(endpoint, content=body, headers=headers)
    text = response.text[:_MAX_BODY]
    receipt: dict[str, Any] = {}
    try:
        parsed = response.json()
        if isinstance(parsed, dict):
            for key in ("receipt_id", "id", "request_id", "code", "message", "status"):
                if key in parsed:
                    receipt[key] = str(parsed[key])[:180]
    except ValueError:
        pass
    return {
        "transport": "https",
        "host": urlparse(endpoint).hostname or "",
        "status_code": response.status_code,
        "receipt_id": str(
            receipt.get("receipt_id")
            or receipt.get("id")
            or receipt.get("request_id")
            or ""
        ),
        "remote": receipt,
        "body_excerpt": text,
    }


async def test_channel(
    channel_id: str, body: dict[str, Any] | None = None
) -> dict[str, Any]:
    cid = str(channel_id or "").strip().lower()
    stored = await db.external_get_channel(cid)
    if not stored:
        raise ValueError("通道未配置")
    config = stored.get("config") or {}
    if cid != "smtp":
        config = normalize_config(cid, config)
    secret = await db.external_get_secret(cid)
    override = (
        body.get("config")
        if isinstance(body, dict) and isinstance(body.get("config"), dict)
        else None
    )
    if override:
        config = normalize_config(cid, override)
    try:
        if cid == "smtp":
            result = await _smtp_send(
                normalize_config(cid, config),
                secret,
                subject=f"{config.get('subject_prefix', '[Moneyhelper]')} 邮箱通道测试",
                text=(
                    "这是一封通道测试邮件，由 Moneyhelper 本机发起。\n"
                    "收到即说明 SMTP 服务器已受理；不代表任何申报或付款动作。\n"
                    f"时间：{now_iso()}\n"
                ),
                attachments=[],
            )
        else:
            result = await _http_send(
                normalize_config(cid, config),
                secret or {},
                {"event": "probe", "channel_id": cid, "generated_at": now_iso()},
                idempotency_key=f"probe-{cid}-{int(time.time())}",
                channel_id=cid,
            )
        ok = True
        detail = "对端已受理测试请求" if cid != "smtp" else "SMTP 服务器已受理测试邮件"
        if cid != "smtp" and int(result.get("status_code") or 0) >= 300:
            ok = False
            detail = f"网关返回 HTTP {result.get('status_code')}"
        elif cid == "smtp" and result.get("refused"):
            ok = False
            detail = "部分收件人被 SMTP 服务器拒绝"
        await db.external_mark_test(cid, ok, detail)
        return {"ok": ok, "detail": detail, "receipt": result}
    except Exception as exc:  # noqa: BLE001 — 网络异常要落测试状态并回给用户
        detail = f"测试失败：{str(exc)[:180]}"
        await db.external_mark_test(cid, False, detail)
        return {"ok": False, "detail": detail, "receipt": {}}
