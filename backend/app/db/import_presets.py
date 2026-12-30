"""CSV 列映射预设：把「这份账单的列怎么对应」存下来，下次同类账单直接套用。"""

from __future__ import annotations

import json
from typing import Any

from ..tz import now_cn_iso
from . import _core
from .tenant import current_user_id


async def list_presets() -> list[dict[str, Any]]:
    rows = await _core.fetch_all(
        "SELECT id, name, payload, created_at, updated_at FROM import_presets"
        " WHERE user_id=? ORDER BY name",
        (current_user_id(),),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(d.get("payload") or "{}")
        except Exception:  # noqa: BLE001 — 坏数据按空预设处理
            d["payload"] = {}
        out.append(d)
    return out


async def save_preset(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    nm = str(name or "").strip()[:40]
    if not nm:
        raise ValueError("预设名称必填")
    if not isinstance(payload, dict):
        raise ValueError("payload 需为对象")
    now = now_cn_iso()
    conn = await _core._conn()
    await conn.execute(
        "INSERT INTO import_presets(user_id,name,payload,created_at,updated_at) VALUES(?,?,?,?,?)"
        " ON CONFLICT(user_id,name) DO UPDATE SET payload=excluded.payload,"
        " updated_at=excluded.updated_at",
        (current_user_id(), nm, json.dumps(payload, ensure_ascii=False), now, now),
    )
    await conn.commit()
    return {"ok": True, "name": nm}


async def delete_preset(preset_id: int) -> dict[str, Any]:
    conn = await _core._conn()
    cur = await conn.execute(
        "DELETE FROM import_presets WHERE user_id=? AND id=?",
        (current_user_id(), int(preset_id)),
    )
    await conn.commit()
    return {"ok": True, "deleted": cur.rowcount or 0}
