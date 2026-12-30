"""余额断言（C1-03，对标 Beancount `balance` 指令）：建断言、算实际余额、出差异报告。

口径：余额走「借正贷负」（与试算平衡 `balance` 字段一致）；断言日是**含当日**——
`entry_date <= as_of_date` 的全部已过账凭证累计；草稿不计。
和 Beancount 不同：我们**不做 `pad` 自动补账**（自动生成调整凭证会改账，只出差异报告，由人决定是否补凭证）。
"""

from __future__ import annotations

from typing import Any

from ..calculations.gl import balance_tolerance_cents, to_signed_cents
from ..money import yuan as _money
from ..timeutil import now_str as _now
from ._core import _conn, fetch_all, fetch_one
from .gl_accounts import _parse_date, gl_get_account


def _assertion_row(r: dict[str, Any], actual_cents: int) -> dict[str, Any]:
    amount_cents = int(r["amount_cents"] or 0)
    tol = int(r["tolerance_cents"] or 0)
    diff = actual_cents - amount_cents
    return {
        "id": r["id"],
        "account_id": r["account_id"],
        "code": r.get("code") or "",
        "name": r.get("name") or "",
        "as_of_date": r["as_of_date"],
        "expected": _money(amount_cents),
        "expected_cents": amount_cents,
        "tolerance": _money(tol),
        "tolerance_cents": tol,
        "actual": _money(actual_cents),
        "actual_cents": actual_cents,
        "diff": _money(diff),
        "diff_cents": diff,
        "ok": abs(diff) <= tol,
        "note": r.get("note") or "",
        "created_at": r.get("created_at") or "",
    }


async def _actual_balance_cents(tenant_id: int, account_id: int, as_of_date: str) -> int:
    row = await fetch_one(
        "SELECT COALESCE(SUM(l.debit_cents),0) AS d, COALESCE(SUM(l.credit_cents),0) AS c"
        " FROM gl_entry_lines l"
        " JOIN gl_entries e ON e.id=l.entry_id AND e.tenant_id=l.tenant_id"
        " WHERE l.tenant_id=? AND l.account_id=? AND e.status='posted' AND e.entry_date <= ?",
        (int(tenant_id), int(account_id), as_of_date),
    )
    if row is None:
        return 0
    return int(row["d"] or 0) - int(row["c"] or 0)


async def gl_create_assertion(
    tenant_id: int,
    account_id: int,
    as_of_date: str,
    amount: Any,
    tolerance: Any = None,
    note: str = "",
) -> dict[str, Any]:
    if await gl_get_account(tenant_id, int(account_id)) is None:
        raise ValueError("科目不存在或不属于当前租户")
    _, d = _parse_date(as_of_date)
    amt_cents = to_signed_cents(amount)
    tol_cents = balance_tolerance_cents(amount, tolerance)
    conn = await _conn()
    cur = await conn.execute(
        "INSERT INTO gl_balance_assertions(tenant_id,account_id,as_of_date,amount_cents,"
        "tolerance_cents,note,created_at) VALUES(?,?,?,?,?,?,?)",
        (int(tenant_id), int(account_id), d.isoformat(), amt_cents, tol_cents, str(note or "")[:200], _now()),
    )
    await conn.commit()
    aid = int(cur.lastrowid)
    row = await fetch_one(
        "SELECT a.*, c.code, c.name FROM gl_balance_assertions a"
        " LEFT JOIN gl_accounts c ON c.id=a.account_id AND c.tenant_id=a.tenant_id"
        " WHERE a.tenant_id=? AND a.id=?",
        (int(tenant_id), aid),
    )
    assert row is not None
    actual = await _actual_balance_cents(tenant_id, int(account_id), d.isoformat())
    return _assertion_row(dict(row), actual)


async def gl_list_assertions(tenant_id: int, only_failed: bool = False) -> dict[str, Any]:
    rows = await fetch_all(
        "SELECT a.*, c.code, c.name FROM gl_balance_assertions a"
        " LEFT JOIN gl_accounts c ON c.id=a.account_id AND c.tenant_id=a.tenant_id"
        " WHERE a.tenant_id=? ORDER BY a.as_of_date DESC, a.id DESC",
        (int(tenant_id),),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        actual = await _actual_balance_cents(tenant_id, int(d["account_id"]), d["as_of_date"])
        item = _assertion_row(d, actual)
        if only_failed and item["ok"]:
            continue
        out.append(item)
    passed = sum(1 for x in out if x["ok"])
    return {
        "assertions": out,
        "summary": {
            "total": len(out),
            "passed": passed,
            "failed": len(out) - passed,
            "all_ok": passed == len(out),
        },
    }


async def gl_delete_assertion(tenant_id: int, assertion_id: int) -> dict[str, Any]:
    conn = await _conn()
    cur = await conn.execute(
        "DELETE FROM gl_balance_assertions WHERE tenant_id=? AND id=?",
        (int(tenant_id), int(assertion_id)),
    )
    await conn.commit()
    return {"ok": True, "deleted": cur.rowcount or 0}
