"""销售/应收单据公共小工具：金额装饰与科目校验（贷项、报价/订单、循环发票共用）。"""

from __future__ import annotations

from typing import Any

from .gl import gl_get_account


def decorate_amounts(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """把 amount_cents/tax_cents 转成元并保留分字段。"""
    if row is None:
        return None
    d = dict(row)
    d["amount"] = round(int(d.get("amount_cents") or 0) / 100, 2)
    d["tax"] = round(int(d.get("tax_cents") or 0) / 100, 2)
    return d


async def assert_account(
    tenant_id: int, account_id: int, types: tuple[str, ...], label: str
) -> dict[str, Any]:
    acct = await gl_get_account(tenant_id, int(account_id or 0))
    if acct is None or not acct.get("is_active") or acct.get("type") not in types:
        raise ValueError(f"{label}必须是启用的{'/'.join(types)}类科目")
    return acct
