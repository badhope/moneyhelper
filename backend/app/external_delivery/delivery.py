"""外部投递编排：幂等去重、发送、回执落库、交接台账与审计留痕。"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import urlparse

from .. import db
from .channels import CHANNEL_SPECS, normalize_config, readiness
from .packets import _build_packet, _packet_files
from .transports import _http_send, _smtp_send


async def deliver(
    channel_id: str,
    kind: str,
    tenant_id: int,
    user_id: int,
    *,
    period: str = "",
    group_id: str = "",
    note: str = "",
) -> dict[str, Any]:
    cid = str(channel_id or "").strip().lower()
    spec = CHANNEL_SPECS.get(cid)
    if spec is None:
        raise ValueError("未知通道")
    if kind not in spec["kinds"]:
        raise ValueError("该通道不接受这类资料包")
    stored = await db.external_get_channel(cid)
    if not stored:
        raise ValueError("通道未配置")
    ready, missing = readiness({**stored, **spec})
    if not ready:
        raise ValueError("通道未就绪：" + "、".join(missing))
    config = normalize_config(cid, stored.get("config") or {})
    secret = await db.external_get_secret(cid)
    if cid == "smtp" and config.get("username") and not secret:
        raise ValueError("SMTP 用户名已配置但缺少密码")
    if cid != "smtp" and not secret:
        raise ValueError("网关缺少签名密钥")

    packet = await _build_packet(kind, tenant_id, user_id, period, group_id)
    status = str(packet.get("status") or "")
    if status == "missing":
        raise ValueError("资料包没有数据，不能向外投递")
    # “无税局直连 / 无持牌支付通道 / 非审计口径”本身就是这份包要交给外部的原因，
    # 不能让它们反过来阻断投递；其余 blocked 仍是数据质量问题，必须拦住。
    channel_limits = {
        "tax": {"filing_channel"},
        "payment": {"execution_channel"},
        "consolidation": {"audit_basis"},
    }.get(kind, set())
    blockers = [
        c
        for c in packet.get("checks") or []
        if c.get("status") == "blocked" and str(c.get("id") or "") not in channel_limits
    ]
    if blockers:
        raise ValueError(
            "资料包存在数据阻断项：" + "、".join(str(c.get("id")) for c in blockers[:3])
        )
    packet_id = str(packet["packet_id"])
    source_hash = str(packet.get("source_hash") or "")
    if not source_hash:
        raise ValueError("资料包缺少来源摘要，拒绝投递")
    idem = hashlib.sha256(
        f"{user_id}:{cid}:{kind}:{packet_id}:{source_hash}".encode()
    ).hexdigest()[:40]

    existing = await db.external_get_delivery_by_key(cid, idem)
    if existing and existing["status"] == "accepted":
        return {"duplicate": True, "delivery": existing}
    if existing and existing["status"] == "pending":
        return {"duplicate": True, "delivery": existing, "in_progress": True}

    recipient = (
        ", ".join(config.get("to_addrs") or [])[:400]
        if cid == "smtp"
        else f"{config.get('provider_name') or spec['label']} {urlparse(config['endpoint']).hostname or ''}"
    )
    files = _packet_files(kind, packet) if cid == "smtp" else []
    summary = {
        "packet_status": status,
        "checks": len(packet.get("checks") or []),
        "source_hash": source_hash,
        "note": str(note or "")[:120],
        "attachments": len(files) if cid == "smtp" else 1,
    }
    delivery = await db.external_create_delivery(
        cid,
        kind,
        packet_id,
        source_hash,
        idem,
        recipient=recipient,
        request_summary=summary,
    )
    try:
        if cid == "smtp":
            subject = f"{config['subject_prefix']} {spec['label']} {packet_id}"
            result = await _smtp_send(
                config,
                secret,
                subject=subject,
                text=(
                    f"{spec['label']}已生成，附底稿与摘要。\n"
                    f"期间：{packet.get('period') or period}\n"
                    f"摘要：{source_hash}\n"
                    f"备注：{str(note or '')[:120]}\n"
                    "本邮件只代表资料交接，不代表税局申报、银行付款或审计意见已完成。\n"
                ),
                attachments=files,
            )
            if result.get("refused"):
                raise RuntimeError(
                    "部分收件人被 SMTP 服务器拒绝："
                    + json.dumps(result["refused"], ensure_ascii=False)[:180]
                )
            receipt = result
        else:
            result = await _http_send(
                config,
                secret,
                {
                    "version": "moneyhelper-external-v1",
                    "channel": cid,
                    "kind": kind,
                    "packet_id": packet_id,
                    "source_hash": source_hash,
                    "period": packet.get("period") or period,
                    "note": str(note or "")[:120],
                    "packet": packet,
                },
                idempotency_key=idem,
                channel_id=cid,
            )
            if int(result.get("status_code") or 0) >= 300:
                raise RuntimeError(
                    f"网关返回 HTTP {result.get('status_code')}：{result.get('body_excerpt', '')[:120]}"
                )
            receipt = result
        finished = await db.external_finish_delivery(
            delivery["id"], status="accepted", receipt=receipt
        )
        # 投递成功即进入交接台账，避免“发出去了但台账没有”的断点。
        from ..external_handoffs import archive_handoff

        await archive_handoff(
            tenant_id,
            user_id,
            kind,
            period,
            group_id=group_id,
            note=f"外部投递 {cid}",
        )
        await db.add_audit_log(
            "HANDOFF_SEND",
            "POST",
            f"/api/external/channels/{cid}/deliver",
            200,
            actor=f"user:{int(user_id)}",
            detail=json.dumps(
                {
                    "channel_id": cid,
                    "kind": kind,
                    "packet_id": packet_id,
                    "source_hash": source_hash,
                    "delivery_id": delivery["id"],
                    "recipient": recipient[:200],
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
        )
        return {"duplicate": False, "delivery": finished}
    except Exception as exc:  # noqa: BLE001 — 失败要留痕，但不能伪装成功
        finished = await db.external_finish_delivery(
            delivery["id"], status="failed", receipt={}, error=str(exc)
        )
        await db.add_audit_log(
            "HANDOFF_SEND_FAIL",
            "POST",
            f"/api/external/channels/{cid}/deliver",
            502,
            actor=f"user:{int(user_id)}",
            detail=json.dumps(
                {
                    "channel_id": cid,
                    "kind": kind,
                    "packet_id": packet_id,
                    "source_hash": source_hash,
                    "delivery_id": delivery["id"],
                    "error": str(exc)[:240],
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
        )
        raise ValueError(f"投递失败：{str(exc)[:180]}") from None
