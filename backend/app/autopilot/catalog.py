"""AI 托管台动作目录、配置校验与策略存取（从 autopilot.py 拆包）。"""

from __future__ import annotations

import math
from typing import Any

from .. import db

ACTION_SPECS: dict[str, dict[str, Any]] = {
    "invoice_post": {
        "key": "invoice_post",
        "name": "发票批量入账",
        "scope": "books",
        "description": "把发票夹里本期已确认的费用票，按费用、进项税、应付三科生成已过账凭证。",
        "defaults": {
            "debit_code": "6602",
            "tax_code": "2203",
            "credit_code": "2202",
            "max_amount": 50000.0,
        },
        "boundary": (
            "只处理发票夹里已确认的费用票；采购应付已登记同一发票号的会跳过；"
            "整批一个事务，任一张金额/状态变化就全部回滚，可在总账反冲。"
        ),
    },
    "bank_match": {
        "key": "bank_match",
        "name": "银行流水批量匹配",
        "scope": "books",
        "description": "把本期未匹配的银行支出与付款记录配对，只配同账户、同金额、日期相近的唯一候选。",
        "defaults": {"max_amount": 50000.0, "window_days": 3},
        "boundary": "只改流水与付款的匹配关系，不动金额与余额；候选不唯一就跳过，可在银行页撤销。",
    },
    "attribution_confirm": {
        "key": "attribution_confirm",
        "name": "收支归因批量确认",
        "scope": "books",
        "description": "按月读取规则命中，只确认达到置信度阈值的分类，并留可回滚记录。",
        "defaults": {"max_amount": 10000.0, "min_confidence": 0.7},
        "boundary": "只改流水分类，不动金额、日期与余额；不拿历史同类去猜，确认可在归因页回滚。",
    },
    "tax_deliver": {
        "key": "tax_deliver",
        "name": "税务核对包交接",
        "scope": "tax",
        "description": "生成当期税务核对包，按规则交给已就绪的 SMTP 或税费网关。",
        "defaults": {"channel_id": "", "max_amount": 50000.0},
        "boundary": "只代表资料包已交到对端；不代表税局已申报或已完税。",
    },
    "month_end_close": {
        "key": "month_end_close",
        "name": "企业月结",
        "scope": "review",
        "description": "草稿凭证过账后关账，并读取关账快照。",
        "defaults": {},
        "boundary": "只处理本系统账期；不替代年审、汇算清缴或税务申报。",
    },
}

MODES = ("manual", "assist", "auto")
RUN_ORDER = (
    "invoice_post",
    "bank_match",
    "attribution_confirm",
    "month_end_close",
    "tax_deliver",
)


def actions_catalog() -> list[dict[str, Any]]:
    return [{**spec} for spec in ACTION_SPECS.values()]


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _strict_float(value: Any, default: float, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field}必须是数字") from None
    if not math.isfinite(number):
        raise ValueError(f"{field}必须是有限数字")
    return number


def _strict_int(value: Any, default: int, field: str) -> int:
    """整数校验：3.0 可以，3.5 拒绝，避免静默截断。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field}必须是整数") from None
    if not math.isfinite(number) or number != int(number):
        raise ValueError(f"{field}必须是整数")
    return int(number)


def _normalize_config(action_key: str, config: dict[str, Any] | None) -> dict[str, Any]:
    raw = dict(config or {})
    if action_key == "invoice_post":
        max_amount = _strict_float(raw.get("max_amount"), 50000.0, "金额阈值")
        if max_amount < 0:
            raise ValueError("金额阈值不能为负")

        def _code(key: str, default: str, label: str) -> str:
            code = str(raw.get(key, default) or "").strip()
            if not code or len(code) > 20:
                raise ValueError(f"{label}不能为空")
            return code

        return {
            "debit_code": _code("debit_code", "6602", "费用科目编码"),
            "tax_code": _code("tax_code", "2203", "进项税科目编码"),
            "credit_code": _code("credit_code", "2202", "应付科目编码"),
            "max_amount": max_amount,
        }
    if action_key == "tax_deliver":
        channel_id = str(raw.get("channel_id") or "").strip().lower()
        max_amount = _as_float(raw.get("max_amount"), 50000.0)
        if not math.isfinite(max_amount) or max_amount < 0:
            raise ValueError("金额阈值不能为负")
        return {"channel_id": channel_id, "max_amount": max_amount}
    if action_key == "bank_match":
        max_amount = _strict_float(raw.get("max_amount"), 50000.0, "金额阈值")
        if max_amount < 0:
            raise ValueError("金额阈值不能为负")
        window_days = _strict_int(raw.get("window_days", 3), 3, "日期窗口")
        if window_days < 0 or window_days > 30:
            raise ValueError("日期窗口需在 0 到 30 天之间")
        return {"max_amount": max_amount, "window_days": window_days}
    if action_key == "attribution_confirm":
        max_amount = _strict_float(raw.get("max_amount"), 10000.0, "金额阈值")
        if max_amount < 0:
            raise ValueError("金额阈值不能为负")
        min_confidence = _strict_float(
            raw.get("min_confidence"), 0.7, "最低置信度"
        )
        if min_confidence < 0 or min_confidence > 1:
            raise ValueError("最低置信度需在 0 到 1 之间")
        return {
            "max_amount": max_amount,
            "min_confidence": round(min_confidence, 4),
        }
    return {}


async def _policy_for(action_key: str) -> dict[str, Any]:
    spec = ACTION_SPECS[action_key]
    stored = await db.autopilot_get_policy(action_key)
    if not stored:
        return {
            "action_key": action_key,
            "mode": "manual",
            "enabled": True,
            "config": dict(spec["defaults"]),
            "updated_at": "",
        }
    return {
        **stored,
        "config": {**spec["defaults"], **stored.get("config", {})},
    }


async def list_policies() -> list[dict[str, Any]]:
    stored = {p["action_key"]: p for p in await db.autopilot_list_policies()}
    out = []
    for key, spec in ACTION_SPECS.items():
        base = stored.get(key)
        out.append(
            {
                "action_key": key,
                "name": spec["name"],
                "scope": spec["scope"],
                "description": spec["description"],
                "boundary": spec["boundary"],
                "mode": (base or {}).get("mode", "manual"),
                "enabled": bool((base or {}).get("enabled", True)),
                "config": {**spec["defaults"], **((base or {}).get("config") or {})},
                "updated_at": (base or {}).get("updated_at", ""),
            }
        )
    return out


async def save_policy(
    action_key: str, *, mode: str, enabled: bool, config: dict[str, Any] | None
) -> dict[str, Any]:
    if action_key not in ACTION_SPECS:
        raise ValueError("未知托管动作")
    normalized = _normalize_config(action_key, config)
    saved = await db.autopilot_save_policy(
        action_key, mode=mode, enabled=enabled, config=normalized
    )
    return {
        **ACTION_SPECS[action_key],
        **saved,
        "config": {**ACTION_SPECS[action_key]["defaults"], **saved.get("config", {})},
    }
