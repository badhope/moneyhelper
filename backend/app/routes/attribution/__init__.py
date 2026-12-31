"""收支归因路由（4.17.1）：规则/历史候选 + 用户确认/回滚/统计，确认前不改账。

从原 `finance_tax.py` 巨石拆分而来；接口路径与行为不变。
本轮再把 423 行入口拆为 `rules.py`（候选/规则 CRUD/规则试算）与
`confirm.py`（确认/批量确认/回滚/统计），本文件只做路由聚合。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...auth import get_current_user
from . import confirm, rules

router = APIRouter(dependencies=[Depends(get_current_user)])
router.include_router(rules.router)
router.include_router(confirm.router)

__all__ = ["router"]
