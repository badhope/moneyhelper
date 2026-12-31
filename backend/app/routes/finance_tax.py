"""财务核心路由：现金流预测 / 订阅识别 / 异常扣款 / 财税时序。

税算与月结清单在 `routes/tax.py`，票据文档解析在 `routes/document_ai.py`，
收支归因在 `routes/attribution.py`，自动化台账在 `routes/automation.py`。
所有计算都在 calculations 包（纯函数），本层只做参数清洗与落库组装。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends

from .. import db
from ..auth import get_current_user
from ..calculations import (
    cashflow_forecast,
    detect_anomalies,
    detect_subscriptions,
)
from ..db.tenant import current_tenant_id
from ._finance_common import _f  # noqa: F401 — 兼容既有测试从本模块导入 _f
from ._responses import bad as _bad

router = APIRouter(dependencies=[Depends(get_current_user)])


# ---------------------------------------------------------------------------
# 现金流 / 订阅 / 异常（用真实账本数据）
# ---------------------------------------------------------------------------


async def _all_transactions() -> list[dict[str, Any]]:
    return await db.list_transactions()


@router.get("/api/finance/cashflow/forecast")
async def forecast(months_ahead: int = 3, opening_balance: float | None = None) -> dict[str, Any]:
    """现金流三档预测。opening_balance 缺省时用账本现金类资产估算。"""
    positions = await db.list_positions()
    cash = sum(
        float(p.get("shares", 0)) * float(p.get("last", 0))
        for p in positions
        if p.get("kind") == "现金"
    )
    return cashflow_forecast(
        await _all_transactions(),
        months_ahead=max(1, min(months_ahead, 12)),
        opening_balance=cash if opening_balance is None else float(opening_balance),
    )


@router.get("/api/finance/subscriptions/detect")
async def subscriptions_detect() -> dict[str, Any]:
    """从流水里识别订阅：含涨价标记与下次扣款日。"""
    return detect_subscriptions(await _all_transactions(), as_of=date.today())


@router.get("/api/finance/anomalies")
async def anomalies(lookback_days: int = 180) -> dict[str, Any]:
    return detect_anomalies(
        await _all_transactions(),
        as_of=date.today(),
        lookback_days=max(30, min(lookback_days, 730)),
    )


# ---------------------------------------------------------------------------
# 财税时序（4.17.1）：只读总账已过账凭证，按月压成一条时间轴
# ---------------------------------------------------------------------------


@router.get("/api/finance/timeline")
async def finance_timeline_view(months: int = 12) -> Any:
    return await db.finance_timeline(current_tenant_id(), months=months)


@router.get("/api/finance/timeline/{month}")
async def finance_timeline_month_view(month: str) -> Any:
    try:
        return await db.finance_timeline_month(current_tenant_id(), month)
    except ValueError as exc:
        return _bad(str(exc))
