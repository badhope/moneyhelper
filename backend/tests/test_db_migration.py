"""老库升级：新列必须由迁移补上，索引必须在补列之后建。

回归：`trace_id` 的索引一度写在建表脚本里，老库没有该列时
`CREATE INDEX` 直接失败 → 应用首启即挂（新库/测试库都发现不了）。
"""

import aiosqlite


async def test_old_llm_calls_gets_trace_column_and_index(tmp_path, monkeypatch):
    from app import db
    from app.db import _core

    monkeypatch.setattr(_core, "DB_PATH", tmp_path / "wealth.db")
    await db.close_db()
    # 造一个"升级前"的 llm_calls：没有 trace_id，也没有新索引
    async with aiosqlite.connect(tmp_path / "wealth.db") as conn:
        await conn.execute(
            "CREATE TABLE llm_calls (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " user_id INTEGER NOT NULL DEFAULT 0, thread_id TEXT NOT NULL DEFAULT '',"
            " kind TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '',"
            " provider TEXT NOT NULL DEFAULT '', prompt_tokens INTEGER NOT NULL DEFAULT 0,"
            " completion_tokens INTEGER NOT NULL DEFAULT 0, cost REAL NOT NULL DEFAULT 0,"
            " latency_ms INTEGER NOT NULL DEFAULT 0, fallback_count INTEGER NOT NULL DEFAULT 0,"
            " status TEXT NOT NULL DEFAULT 'ok', error TEXT NOT NULL DEFAULT '',"
            " created_at TEXT NOT NULL)"
        )
        await conn.commit()

    await db.init_db()
    conn = await _core._conn()
    cols = {r["name"] for r in await (await conn.execute("PRAGMA table_info(llm_calls)")).fetchall()}
    assert "trace_id" in cols
    idx = {r["name"] for r in await (await conn.execute("PRAGMA index_list(llm_calls)")).fetchall()}
    assert "idx_llm_calls_trace" in idx
    await db.close_db()
