"""总账只读 SQL 查询（C1-06，对标 Fava 的 BQL 查询壳 / beanquery 的 SQL 式报表查询）。

把当前租户的总账四张表装进**内存 SQLite**（同步 sqlite3，放到线程里跑），再用 SQLite
authorizer 只放行「读」操作（SELECT / READ / FUNCTION / RECURSIVE）：
- 写操作（INSERT/UPDATE/DELETE/CREATE/DROP/ALTER）、PRAGMA、ATTACH/DETACH、事务控制全部拒绝；
- 拒绝读 sqlite_master / sqlite_schema 等系统表；
- 拒绝 load_extension / readfile / writefile 等危险函数；
- 外层再校验：单条语句、必须以 SELECT 或 WITH 开头、无分号多语句；
- 行数上限（默认 200，最多 1000）+ 5 秒执行超时（progress handler 打断）。
表（把账本摆平成可查询的表，思路同 Fava/beanquery）：
  accounts(id, code, name, type, parent_id, is_active)
  periods(id, year, month, start_date, end_date, status)
  entries(id, entry_no, entry_date, period_id, description, status, source)
  entry_lines(id, entry_id, line_no, account_id, debit_cents, credit_cents, memo)
"""

from __future__ import annotations

import asyncio
import sqlite3
import time
from typing import Any

from ._core import fetch_all

_ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
}
_BLOCKED_FUNCS = {"load_extension", "readfile", "writefile", "edit"}

_DDL = (
    "CREATE TABLE accounts(id INTEGER, code TEXT, name TEXT, type TEXT, parent_id INTEGER, is_active INTEGER)",
    "CREATE TABLE periods(id INTEGER, year INTEGER, month INTEGER, start_date TEXT, end_date TEXT, status TEXT)",
    "CREATE TABLE entries(id INTEGER, entry_no TEXT, entry_date TEXT, period_id INTEGER,"
    " description TEXT, status TEXT, source TEXT)",
    "CREATE TABLE entry_lines(id INTEGER, entry_id INTEGER, line_no INTEGER, account_id INTEGER,"
    " debit_cents INTEGER, credit_cents INTEGER, memo TEXT)",
)

# 预设对照报表（前端/Agent 可直接跑）
QUERY_PRESETS: list[dict[str, str]] = [
    {
        "id": "trial_balance",
        "name": "试算平衡（按科目）",
        "description": "全部已过账凭证按科目汇总 借/贷/余额（元）",
        "sql": (
            "SELECT a.code AS code, a.name AS name, a.type AS type,"
            " ROUND(SUM(l.debit_cents) / 100.0, 2) AS debit,"
            " ROUND(SUM(l.credit_cents) / 100.0, 2) AS credit,"
            " ROUND((SUM(l.debit_cents) - SUM(l.credit_cents)) / 100.0, 2) AS balance"
            " FROM entry_lines l"
            " JOIN entries e ON e.id = l.entry_id"
            " JOIN accounts a ON a.id = l.account_id"
            " WHERE e.status = 'posted'"
            " GROUP BY a.id, a.code, a.name, a.type"
            " ORDER BY a.code"
        ),
    },
    {
        "id": "monthly",
        "name": "月度发生额",
        "description": "按 YYYY-MM 汇总已过账凭证的借贷发生额（元）",
        "sql": (
            "SELECT substr(e.entry_date, 1, 7) AS month,"
            " ROUND(SUM(l.debit_cents) / 100.0, 2) AS debit,"
            " ROUND(SUM(l.credit_cents) / 100.0, 2) AS credit"
            " FROM entry_lines l JOIN entries e ON e.id = l.entry_id"
            " WHERE e.status = 'posted'"
            " GROUP BY month ORDER BY month"
        ),
    },
    {
        "id": "unbalanced",
        "name": "凭证借贷不平清单",
        "description": "借贷合计不相等的已过账凭证（正常应为空）",
        "sql": (
            "SELECT e.entry_no AS entry_no, e.entry_date AS entry_date, e.description AS description,"
            " ROUND(SUM(l.debit_cents) / 100.0, 2) AS debit,"
            " ROUND(SUM(l.credit_cents) / 100.0, 2) AS credit"
            " FROM entries e JOIN entry_lines l ON l.entry_id = e.id"
            " WHERE e.status = 'posted'"
            " GROUP BY e.id"
            " HAVING SUM(l.debit_cents) <> SUM(l.credit_cents)"
        ),
    },
]


def validate_readonly_sql(sql: Any) -> str:
    """只允许单条 SELECT / WITH 查询（authorizer 之外的语法层第一道闸）。"""
    text = str(sql or "").strip()
    if not text:
        raise ValueError("sql 不能为空")
    text = text.rstrip(";").strip()
    if ";" in text:
        raise ValueError("只允许单条 SELECT 查询（不能含分号多语句）")
    low = text.lower()
    if not (low.startswith("select") or low.startswith("with")):
        raise ValueError("只允许只读 SELECT / WITH 查询")
    return text


def _make_authorizer(deadline: float, max_ops: int = 200_000):
    state = {"ops": 0}

    def _auth(action: int, arg1: Any, arg2: Any, dbname: Any, source: Any) -> int:
        if action not in _ALLOWED_ACTIONS:
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_READ:
            tbl = str(arg1 or "")
            if tbl.startswith("sqlite_"):
                return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION and str(arg1 or "").lower() in _BLOCKED_FUNCS:
            return sqlite3.SQLITE_DENY
        state["ops"] += 1
        if state["ops"] > max_ops or time.monotonic() > deadline:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    return _auth


def _run_query(data: dict[str, list[dict[str, Any]]], sql: str, limit: int, timeout_s: float) -> dict[str, Any]:
    conn = sqlite3.connect(":memory:")
    try:
        # 建表与灌数据发生在启用 authorizer 之前（authorizer 只约束用户 SQL）
        conn.execute("PRAGMA trusted_schema=OFF")
        for ddl in _DDL:
            conn.execute(ddl)
        for table, cols in (
            ("accounts", ("id", "code", "name", "type", "parent_id", "is_active")),
            ("periods", ("id", "year", "month", "start_date", "end_date", "status")),
            ("entries", ("id", "entry_no", "entry_date", "period_id", "description", "status", "source")),
            ("entry_lines", ("id", "entry_id", "line_no", "account_id", "debit_cents", "credit_cents", "memo")),
        ):
            ph = ",".join("?" for _ in cols)
            conn.executemany(
                f"INSERT INTO {table} VALUES({ph})",
                [[r.get(c) for c in cols] for r in data.get(table, [])],
            )
        conn.commit()
        deadline = time.monotonic() + timeout_s
        conn.set_authorizer(_make_authorizer(deadline))
        cur = conn.execute(sql)
        columns = [d[0] for d in (cur.description or [])]
        rows = cur.fetchmany(limit + 1)
        truncated = len(rows) > limit
        rows = rows[:limit]
        return {
            "columns": columns,
            "rows": [list(r) for r in rows],
            "row_count": len(rows),
            "truncated": truncated,
        }
    except sqlite3.DatabaseError as exc:
        msg = str(exc)
        if "not authorized" in msg:
            raise ValueError("不允许的操作：/api/gl/query 只支持只读 SELECT 查询") from None
        raise ValueError(f"查询失败：{msg}") from None
    finally:
        conn.close()


async def gl_query(
    tenant_id: int, sql: Any, limit: int = 200, timeout_s: float = 5.0
) -> dict[str, Any]:
    text = validate_readonly_sql(sql)
    try:
        lim = max(1, min(int(limit or 200), 1000))
    except (TypeError, ValueError):
        lim = 200
    accounts = await fetch_all(
        "SELECT id, code, name, type, parent_id, is_active FROM gl_accounts"
        " WHERE tenant_id=? ORDER BY id",
        (int(tenant_id),),
    )
    periods = await fetch_all(
        "SELECT id, year, month, start_date, end_date, status FROM gl_periods"
        " WHERE tenant_id=? ORDER BY year, month",
        (int(tenant_id),),
    )
    entries = await fetch_all(
        "SELECT id, entry_no, entry_date, period_id, description, status, source FROM gl_entries"
        " WHERE tenant_id=? ORDER BY id",
        (int(tenant_id),),
    )
    lines = await fetch_all(
        "SELECT id, entry_id, line_no, account_id, debit_cents, credit_cents, memo"
        " FROM gl_entry_lines WHERE tenant_id=? ORDER BY id",
        (int(tenant_id),),
    )
    data = {"accounts": accounts, "periods": periods, "entries": entries, "entry_lines": lines}
    t0 = time.perf_counter()
    try:
        out = await asyncio.to_thread(_run_query, data, text, lim, float(timeout_s))
    except sqlite3.ProgrammingError as exc:  # 例如 authorizer 拒了某些语句触发
        raise ValueError(f"查询失败：{exc}") from None
    out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    return out
