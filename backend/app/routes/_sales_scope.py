"""销售域权限依赖：按 sales:read / sales:write / sales:confirm / sales:pay 校验租户权限。"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, Query

from .. import auth
from ._scope import tenant_permission_scope


async def read_scope(
    tenant_id: int | None = Query(default=None),
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await tenant_permission_scope(tenant_id, user, "sales:read")


async def write_scope(
    tenant_id: int | None = Query(default=None),
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await tenant_permission_scope(tenant_id, user, "sales:write")


async def confirm_scope(
    tenant_id: int | None = Query(default=None),
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await tenant_permission_scope(
        tenant_id, user, "sales:confirm", denied_detail="需要该租户的销售确认权限"
    )


async def pay_scope(
    tenant_id: int | None = Query(default=None),
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await tenant_permission_scope(
        tenant_id, user, "sales:pay", denied_detail="需要该租户的销售收款权限"
    )
