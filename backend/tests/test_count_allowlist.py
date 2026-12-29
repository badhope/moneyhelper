"""db._count 白名单：真实表可数，不存在的表被拒（修 REVIEW-FINDINGS 的错表名配置）。"""

from __future__ import annotations

import pytest
from app import db


@pytest.mark.asyncio
async def test_count_uses_real_table_names(temp_db) -> None:
    assert await db._count("positions") >= 0
    assert await db._count("audit_logs") >= 0
    with pytest.raises(ValueError):
        await db._count("transactions_fts")
    with pytest.raises(ValueError):
        await db._count("audit_log")