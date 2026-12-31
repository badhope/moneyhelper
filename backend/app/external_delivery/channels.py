"""外部投递通道目录、配置/密钥校验、就绪判定与通道存取（从 external_delivery.py 拆包）。"""

from __future__ import annotations

import ipaddress
import os
import re
from email.utils import parseaddr
from typing import Any
from urllib.parse import urlparse

from .. import db

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_HOST_RE = re.compile(r"^[A-Za-z0-9_.:\-\[\]]{1,253}$")

CHANNEL_SPECS: dict[str, dict[str, Any]] = {
    "smtp": {
        "id": "smtp",
        "transport": "smtp",
        "kinds": ["tax", "payment", "consolidation"],
        "secret_fields": ["password"],
        "config_fields": [
            "host",
            "port",
            "security",
            "username",
            "from_addr",
            "to_addrs",
            "subject_prefix",
        ],
        "label": "邮箱投递",
    },
    "tax_gateway": {
        "id": "tax_gateway",
        "transport": "https",
        "kinds": ["tax"],
        "secret_fields": ["signing_secret"],
        "config_fields": ["endpoint", "provider_name", "timeout_sec"],
        "label": "税费申报网关",
    },
    "bank_gateway": {
        "id": "bank_gateway",
        "transport": "https",
        "kinds": ["payment"],
        "secret_fields": ["signing_secret"],
        "config_fields": ["endpoint", "provider_name", "timeout_sec"],
        "label": "付款指令网关",
    },
    "audit_gateway": {
        "id": "audit_gateway",
        "transport": "https",
        "kinds": ["consolidation"],
        "secret_fields": ["signing_secret"],
        "config_fields": ["endpoint", "provider_name", "timeout_sec"],
        "label": "审计交接网关",
    },
}


def _local_allowed() -> bool:
    return os.getenv("MH_ALLOW_LOCAL_CHANNELS", "").strip() in ("1", "true", "yes")


def _is_local_host(host: str) -> bool:
    value = host.strip("[]").lower()
    if value in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return ip.is_loopback


def _host_private(host: str) -> bool:
    value = host.strip("[]").lower()
    if value == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved


def _valid_email(value: str) -> str:
    addr = str(value or "").strip()
    if "\r" in addr or "\n" in addr:
        raise ValueError("邮箱地址不能包含换行")
    name, parsed = parseaddr(addr)
    if not parsed or not _EMAIL_RE.match(parsed):
        raise ValueError(f"邮箱地址无效：{addr[:60]}")
    if len(parsed) > 254:
        raise ValueError("邮箱地址过长")
    return f"{name} <{parsed}>" if name else parsed


def _emails(value: Any) -> list[str]:
    raw: list[Any]
    if isinstance(value, str):
        raw = [item for item in re.split(r"[,;，；\n]", value)]
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = []
    items = [_valid_email(str(item)) for item in raw if str(item).strip()]
    if len(items) > 5:
        raise ValueError("收件人最多 5 个")
    return items


def _int(value: Any, default: int, low: int, high: int, field: str) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    if parsed < low or parsed > high:
        raise ValueError(f"{field} 必须在 {low}–{high} 之间")
    return parsed


def _host(value: Any) -> str:
    host = str(value or "").strip()
    if not host or not _HOST_RE.match(host) or "://" in host or "/" in host:
        raise ValueError("主机名无效")
    if host.startswith("-") or host.endswith("-"):
        raise ValueError("主机名无效")
    return host


def _endpoint(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) > 500 or "\r" in raw or "\n" in raw:
        raise ValueError("网关地址无效")
    parsed = urlparse(raw)
    if parsed.username or parsed.password:
        raise ValueError("网关地址不能内嵌账号密码")
    if parsed.scheme == "https":
        if not parsed.hostname:
            raise ValueError("网关地址缺少主机")
    elif parsed.scheme == "http":
        if not (_local_allowed() and _is_local_host(parsed.hostname or "")):
            raise ValueError(
                "外部网关必须使用 HTTPS；本机测试需显式开启 MH_ALLOW_LOCAL_CHANNELS"
            )
    else:
        raise ValueError("网关地址只支持 HTTPS")
    if _host_private(parsed.hostname or "") and not (
        _local_allowed() and _is_local_host(parsed.hostname or "")
    ):
        raise ValueError("网关地址不能指向内网/保留地址")
    return raw


def normalize_config(channel_id: str, config: dict[str, Any] | None) -> dict[str, Any]:
    """只接受白名单字段，拒绝把任意 JSON 塞进通道配置。"""
    spec = CHANNEL_SPECS.get(channel_id)
    if spec is None:
        raise ValueError(f"不支持的通道：{channel_id}")
    raw = dict(config or {})
    if channel_id == "smtp":
        host = _host(raw.get("host"))
        port = _int(raw.get("port"), 587, 1, 65535, "端口")
        security = str(raw.get("security") or "starttls").strip().lower()
        if security not in ("starttls", "ssl", "none"):
            raise ValueError("加密方式必须是 starttls / ssl / none")
        if security == "none" and not (_local_allowed() and _is_local_host(host)):
            raise ValueError("明文 SMTP 只允许本机测试；外部邮箱必须启用 TLS")
        username = str(raw.get("username") or "").strip()
        if "\r" in username or "\n" in username or len(username) > 120:
            raise ValueError("用户名无效")
        from_addr = _valid_email(str(raw.get("from_addr") or username))
        to_addrs = _emails(raw.get("to_addrs"))
        if not to_addrs:
            raise ValueError("至少一个收件人")
        prefix = str(raw.get("subject_prefix") or "[Moneyhelper]").strip()
        if "\r" in prefix or "\n" in prefix or len(prefix) > 40:
            raise ValueError("邮件主题前缀无效")
        return {
            "host": host,
            "port": port,
            "security": security,
            "username": username,
            "from_addr": from_addr,
            "to_addrs": to_addrs,
            "subject_prefix": prefix,
        }

    endpoint = _endpoint(raw.get("endpoint"))
    provider = str(raw.get("provider_name") or "").strip()
    if len(provider) > 60 or "\r" in provider or "\n" in provider:
        raise ValueError("服务商名称无效")
    timeout = _int(raw.get("timeout_sec"), 15, 5, 30, "超时")
    return {"endpoint": endpoint, "provider_name": provider, "timeout_sec": timeout}


def normalize_secret(
    channel_id: str, secret: dict[str, Any] | None
) -> dict[str, Any] | None:
    if secret is None:
        return None
    if channel_id == "smtp":
        password = str((secret or {}).get("password") or "")
        if "\r" in password or "\n" in password or len(password) > 256:
            raise ValueError("邮箱密码无效")
        return {"password": password} if password else None
    signing = str((secret or {}).get("signing_secret") or "")
    if len(signing) < 16 or len(signing) > 128:
        raise ValueError("签名密钥长度需在 16–128 字符")
    if "\r" in signing or "\n" in signing:
        raise ValueError("签名密钥不能包含换行")
    return {"signing_secret": signing}


def readiness(channel: dict[str, Any]) -> tuple[bool, list[str]]:
    cid = str(channel.get("channel_id") or "")
    spec = CHANNEL_SPECS.get(cid)
    if spec is None:
        return False, ["unknown"]
    missing: list[str] = []
    if not channel.get("enabled"):
        missing.append("disabled")
    cfg = channel.get("config") or {}
    if cid == "smtp":
        for key in ("host", "port", "from_addr", "to_addrs"):
            if not cfg.get(key):
                missing.append(str(key))
        if cfg.get("security") == "none" and not _local_allowed():
            missing.append("smtp_tls")
        if cfg.get("username") and not channel.get("configured"):
            missing.append("password")
    else:
        if not cfg.get("endpoint"):
            missing.append("endpoint")
        if not channel.get("configured"):
            missing.append("signing_secret")
    return (not missing), missing


def channel_list() -> list[dict[str, Any]]:
    """同步返回目录；路由负责补数据库状态。"""
    return [dict(spec) for spec in CHANNEL_SPECS.values()]


async def list_channels() -> dict[str, Any]:
    rows = {row["channel_id"]: row for row in await db.external_list_channels()}
    items: list[dict[str, Any]] = []
    for spec in CHANNEL_SPECS.values():
        stored = rows.get(spec["id"], {})
        item = {
            **spec,
            "channel_id": spec["id"],
            "config": stored.get("config") or {},
            "enabled": bool(stored.get("enabled")),
            "configured": bool(stored.get("configured")),
            "last_test_at": stored.get("last_test_at") or "",
            "last_test_ok": stored.get("last_test_ok"),
            "last_test_detail": stored.get("last_test_detail") or "",
            "updated_at": stored.get("updated_at") or "",
        }
        ready, missing = readiness(item)
        item["ready"] = ready
        item["missing"] = missing
        items.append(item)
    stats = await db.external_delivery_stats()
    return {
        "channels": items,
        "deliveries": await db.external_list_deliveries(30),
        "stats": stats,
        "boundary": "通道只证明对端受理；税局申报成功、银行支付成功仍以持牌通道官方回执为准。",
    }


async def save_channel(
    channel_id: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    cid = str(channel_id or "").strip().lower()
    config = normalize_config(
        cid, body.get("config") if isinstance(body.get("config"), dict) else {}
    )
    secret = normalize_secret(
        cid, body.get("secret") if isinstance(body.get("secret"), dict) else None
    )
    if cid == "smtp" and config.get("username") and secret is None:
        existing = await db.external_get_secret(cid)
        if not existing or not existing.get("password"):
            raise ValueError("填了 SMTP 用户名就必须提供密码")
    if cid != "smtp" and secret is None:
        existing = await db.external_get_secret(cid)
        if not existing or not existing.get("signing_secret"):
            raise ValueError("网关通道必须提供签名密钥")
    saved = await db.external_save_channel(
        cid,
        label=str(body.get("label") or CHANNEL_SPECS[cid]["label"])[:60],
        config=config,
        secret=secret,
        enabled=bool(body.get("enabled")),
    )
    ready, missing = readiness({**saved, **CHANNEL_SPECS[cid]})
    return {
        "channel": {**saved, **CHANNEL_SPECS[cid], "ready": ready, "missing": missing}
    }


async def delete_channel(channel_id: str) -> dict[str, Any]:
    deleted = await db.external_delete_channel(channel_id)
    return {"deleted": deleted, "channel_id": channel_id}
