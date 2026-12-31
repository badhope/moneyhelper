"""月结清单进度：按租户共享的已完成项集合（R9-03）。

旧实现把勾选放在浏览器 localStorage，换设备/换人看不到，也没有审计记录。
现在落 `month_end_progress` 表，`set_progress` 同时写审计哈希链（action=WRITE），
可回答“谁在什么时候勾了哪一项”。
"""

from __future__ import annotations

from typing import Any

from ..tz import now_cn_iso
from . import _core


async def get_completed(tenant_id: int, month: str) -> list[str]:
    rows = await _core.fetch_all(
        "SELECT item_id FROM month_end_progress WHERE tenant_id=? AND month=? AND done=1 ORDER BY item_id",
        (int(tenant_id), str(month)),
    )
    return [str(r["item_id"]) for r in rows]


async def get_progress_rows(tenant_id: int, month: str) -> list[dict[str, Any]]:
    return await _core.fetch_all(
        "SELECT item_id, done, updated_by, updated_at FROM month_end_progress"
        " WHERE tenant_id=? AND month=? ORDER BY item_id",
        (int(tenant_id), str(month)),
    )


async def set_item(
    tenant_id: int,
    month: str,
    item_id: str,
    done: bool,
    user_id: int,
) -> None:
    now = now_cn_iso()
    conn = await _core._conn()
    await conn.execute(
        "INSERT INTO month_end_progress(tenant_id,month,item_id,done,updated_by,updated_at)"
        " VALUES(?,?,?,?,?,?)"
        " ON CONFLICT(tenant_id,month,item_id) DO UPDATE SET done=excluded.done,"
        " updated_by=excluded.updated_by, updated_at=excluded.updated_at",
        (int(tenant_id), str(month), str(item_id), 1 if done else 0, int(user_id), now),
    )
    await conn.commit()
