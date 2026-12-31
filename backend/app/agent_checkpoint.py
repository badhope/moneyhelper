"""LangGraph 磁盘 checkpoint：按事件循环惰性构建 AsyncSqliteSaver 与执行图。

路径、缓存与图定义一律经门面动态取（`_facade._CHECKPOINT_DB` / `_facade._build_graph`）：
测试夹具会把 checkpoint 库指到临时目录，import 时快照会让它写回真实库。
"""

from __future__ import annotations

import asyncio
import weakref
from typing import Any

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from . import agent_graph as _facade

_facade._savers: weakref.WeakKeyDictionary[Any, AsyncSqliteSaver] = (
    weakref.WeakKeyDictionary()
)
_facade._exec_graphs: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()
_saver_locks: weakref.WeakKeyDictionary[Any, asyncio.Lock] = weakref.WeakKeyDictionary()
_graph_locks: weakref.WeakKeyDictionary[Any, asyncio.Lock] = weakref.WeakKeyDictionary()


def _loop_lock(
    table: weakref.WeakKeyDictionary[Any, asyncio.Lock], loop: Any
) -> asyncio.Lock:
    """取当前 loop 专属的初始化锁；单线程事件循环里 check-then-set 无 await，不会竞态。"""
    lock = table.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        table[loop] = lock
    return lock


async def _acquire_saver() -> AsyncSqliteSaver:
    """按当前 event loop 惰性构建磁盘 AsyncSqliteSaver（WAL + setup）。

    并发首问时多协程同时到达这里：初始化全过程用 loop 级锁串行化，避免两个连接
    同时 `PRAGMA journal_mode=WAL` / `setup()` 触发 `database is locked`，也避免
    落败连接被覆盖后泄漏线程。
    """
    loop = asyncio.get_running_loop()
    saver = _facade._savers.get(loop)
    if saver is not None:
        return saver
    async with _loop_lock(_saver_locks, loop):
        saver = _facade._savers.get(loop)
        if saver is not None:
            return saver
        _facade._CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(str(_facade._CHECKPOINT_DB), timeout=30)
        try:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA busy_timeout=30000")
            await conn.execute("PRAGMA journal_mode=WAL")
            saver = AsyncSqliteSaver(conn)
            await saver.setup()
        except BaseException:
            await conn.close()
            raise
        _facade._savers[loop] = saver
        return saver


async def _acquire_exec_graph() -> Any:
    """按当前 event loop 惰性编译「带磁盘 checkpoint 的执行图」（供 run_graph / resume 使用）。"""
    loop = asyncio.get_running_loop()
    graph = _facade._exec_graphs.get(loop)
    if graph is not None:
        return graph
    async with _loop_lock(_graph_locks, loop):
        graph = _facade._exec_graphs.get(loop)
        if graph is not None:
            return graph
        saver = await _acquire_saver()
        graph = _facade._build_graph().compile(checkpointer=saver)
        _facade._exec_graphs[loop] = graph
        return graph


async def close_checkpoints() -> None:
    """关闭并清空当前进程持有的磁盘 checkpoint 连接（供测试 teardown / 优雅停机复用）。

    生产端单 worker 单 loop 常驻连接无需调用；测试端每个 loop 各开一个连接，
    测试结束前由 conftest 调用本函数释放 aiosqlite worker 线程，避免 loop 关闭后挂住进程。
    """
    _facade._exec_graphs.clear()
    for saver in list(_facade._savers.values()):
        try:
            await saver.conn.close()
        except Exception:
            pass
    _facade._savers.clear()
    _facade._close_pending_conn()
