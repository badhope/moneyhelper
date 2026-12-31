"""客户主数据（ERP 补齐）：客户档案、信用额度、默认账期，挂接销售发票。

- `credit_limit_cents = 0` 表示不限额；大于 0 时新建销售发票会校验
  「已占用应收（open/partial 未收余额）+ 新发票金额 ≤ 信用额度」。
- `payment_terms_days` 用于发票未传到期日时自动推算（invoice_date + N 天）。
"""

from __future__ import annotations

from typing import Any

from ..calculations.gl import to_cents
from ..money import yuan_str as _yuan_str
from ..timeutil import now_str as _now
from ..tz import today_cn
from ._core import _conn, fetch_all, fetch_one, get_write_lock

_COLS = (
    "id,tenant_id,code,name,tax_no,contact,phone,email,address,"
    "credit_limit_cents,payment_terms_days,status,note,created_at,updated_at"
)


def _decorate(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    limit = int(d.get("credit_limit_cents") or 0)
    d["credit_limit"] = round(limit / 100, 2)
    d["payment_terms_days"] = int(d.get("payment_terms_days") or 0)
    return d


async def _stats(tenant_id: int, customer_id: int) -> dict[str, Any]:
    row = await fetch_one(
        "SELECT COALESCE(SUM(MAX(0, amount_cents - paid_cents)),0) AS outstanding,"
        " COALESCE(SUM(CASE WHEN status IN ('open','partial') AND due_date != ''"
        "   AND due_date < ? THEN MAX(0, amount_cents - paid_cents) ELSE 0 END),0) AS overdue"
        " FROM sales_invoices WHERE tenant_id=? AND customer_id=?"
        " AND status IN ('open','partial')",
        (today_cn().isoformat(), int(tenant_id), int(customer_id)),
    )
    d = dict(row) if row is not None else {}
    return {
        "outstanding_cents": int(d.get("outstanding") or 0),
        "overdue_cents": int(d.get("overdue") or 0),
    }


async def customer_get(tenant_id: int, customer_id: int) -> dict[str, Any] | None:
    row = await fetch_one(
        f"SELECT {_COLS} FROM customers WHERE tenant_id=? AND id=?",
        (int(tenant_id), int(customer_id)),
    )
    out = _decorate(row)
    if out is None:
        return None
    stats = await _stats(tenant_id, customer_id)
    out.update(stats)
    out["outstanding"] = round(stats["outstanding_cents"] / 100, 2)
    out["overdue"] = round(stats["overdue_cents"] / 100, 2)
    limit = int(out.get("credit_limit_cents") or 0)
    out["available_credit_cents"] = None if limit <= 0 else max(0, limit - stats["outstanding_cents"])
    out["available_credit"] = (
        None if limit <= 0 else round(out["available_credit_cents"] / 100, 2)
    )
    return out


async def customer_list(
    tenant_id: int, q: str = "", status: str | None = None
) -> list[dict[str, Any]]:
    sql = f"SELECT {_COLS} FROM customers WHERE tenant_id=?"
    params: list[Any] = [int(tenant_id)]
    if status in ("active", "inactive"):
        sql += " AND status=?"
        params.append(status)
    if q.strip():
        sql += " AND (name LIKE ? OR code LIKE ? OR tax_no LIKE ? OR contact LIKE ?)"
        kw = f"%{q.strip()}%"
        params.extend([kw, kw, kw, kw])
    sql += " ORDER BY status='active' DESC, id DESC LIMIT 300"
    rows = await fetch_all(sql, tuple(params))
    out: list[dict[str, Any]] = []
    for r in rows:
        d = _decorate(r)
        assert d is not None
        stats = await _stats(tenant_id, int(d["id"]))
        d.update(stats)
        limit = int(d.get("credit_limit_cents") or 0)
        d["available_credit_cents"] = None if limit <= 0 else max(0, limit - stats["outstanding_cents"])
        out.append(d)
    return out


async def _next_customer_code(conn: Any, tenant_id: int) -> str:
    row = await (
        await conn.execute(
            "SELECT COUNT(*) AS n FROM customers WHERE tenant_id=? AND code LIKE 'C%'",
            (int(tenant_id),),
        )
    ).fetchone()
    seq = int((row or {})["n"] if row else 0) + 1
    return f"C{seq:04d}"


async def customer_create(
    tenant_id: int,
    name: str,
    code: str = "",
    tax_no: str = "",
    contact: str = "",
    phone: str = "",
    email: str = "",
    address: str = "",
    credit_limit: Any = 0,
    payment_terms_days: int = 0,
    note: str = "",
) -> dict[str, Any]:
    nm = str(name or "").strip()[:120]
    if not nm:
        raise ValueError("客户名称必填")
    limit_cents = to_cents(credit_limit or 0)
    if limit_cents < 0:
        raise ValueError("信用额度不能为负")
    terms = int(payment_terms_days or 0)
    if terms < 0 or terms > 365:
        raise ValueError("账期天数需在 0–365 之间")
    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            cd = str(code or "").strip()[:40] or await _next_customer_code(conn, tenant_id)
            cur = await conn.execute(
                "INSERT INTO customers(tenant_id,code,name,tax_no,contact,phone,email,address,"
                "credit_limit_cents,payment_terms_days,status,note,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,'active',?,?,?)",
                (
                    int(tenant_id),
                    cd,
                    nm,
                    str(tax_no or "").strip()[:40],
                    str(contact or "").strip()[:80],
                    str(phone or "").strip()[:40],
                    str(email or "").strip()[:120],
                    str(address or "").strip()[:300],
                    limit_cents,
                    terms,
                    str(note or "").strip()[:500],
                    _now(),
                    _now(),
                ),
            )
            cid = int(cur.lastrowid)
            await conn.execute("COMMIT")
        except Exception as exc:
            await conn.execute("ROLLBACK")
            if "UNIQUE" in str(exc).upper():
                raise ValueError("客户编码已存在") from exc
            raise
    out = await customer_get(tenant_id, cid)
    assert out is not None
    return out


async def customer_update(
    tenant_id: int, customer_id: int, patch: dict[str, Any]
) -> dict[str, Any]:
    cur = await customer_get(tenant_id, customer_id)
    if cur is None:
        raise ValueError("客户不存在")
    allowed_text = ("name", "code", "tax_no", "contact", "phone", "email", "address", "note")
    fields: dict[str, Any] = {}
    for k in allowed_text:
        if k in patch and patch[k] is not None:
            url = str(patch[k]).strip()[: (500 if k == "note" else 300)]
            if k == "name":
                if not url:
                    raise ValueError("客户名称必填")
                url = url[:120]
            fields[k] = url
    if "credit_limit" in patch and patch["credit_limit"] is not None:
        cents = to_cents(patch["credit_limit"])
        if cents < 0:
            raise ValueError("信用额度不能为负")
        fields["credit_limit_cents"] = cents
    if "payment_terms_days" in patch and patch["payment_terms_days"] is not None:
        terms = int(patch["payment_terms_days"])
        if terms < 0 or terms > 365:
            raise ValueError("账期天数需在 0–365 之间")
        fields["payment_terms_days"] = terms
    if "status" in patch and patch["status"] is not None:
        st = str(patch["status"])
        if st not in ("active", "inactive"):
            raise ValueError("状态只能是 active 或 inactive")
        fields["status"] = st
    if not fields:
        return cur
    sets = ",".join(f"{k}=?" for k in fields)
    vals = [*fields.values(), _now(), int(tenant_id), int(customer_id)]
    conn = await _conn()
    try:
        await conn.execute(
            f"UPDATE customers SET {sets},updated_at=? WHERE tenant_id=? AND id=?", vals
        )
        await conn.commit()
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise ValueError("客户编码已存在") from exc
        raise
    out = await customer_get(tenant_id, customer_id)
    assert out is not None
    return out


async def customer_deactivate(tenant_id: int, customer_id: int) -> dict[str, Any]:
    return await customer_update(tenant_id, customer_id, {"status": "inactive"})


async def customer_for_sale(
    tenant_id: int, customer_id: int | None
) -> dict[str, Any] | None:
    """发票/报价/订单引用客户时的校验：必须存在且启用。"""
    if customer_id in (None, 0, ""):
        return None
    row = await fetch_one(
        f"SELECT {_COLS} FROM customers WHERE tenant_id=? AND id=?",
        (int(tenant_id), int(customer_id)),
    )
    if row is None:
        raise ValueError("客户不存在")
    d = dict(row)
    if str(d.get("status")) != "active":
        raise ValueError("客户已停用")
    return d


async def customer_credit_check(tenant_id: int, customer_id: int, add_cents: int) -> None:
    """信用额度校验：不限额（0）跳过；超出则拒绝并提示可用额度。"""
    cust = await customer_for_sale(tenant_id, customer_id)
    if cust is None:
        return
    limit = int(cust.get("credit_limit_cents") or 0)
    if limit <= 0:
        return
    stats = await _stats(tenant_id, int(cust["id"]))
    occupied = int(stats["outstanding_cents"])
    if occupied + int(add_cents) > limit:
        raise ValueError(
            f"超过客户信用额度：额度 {_yuan_str(limit)}，已占用 {_yuan_str(occupied)}，"
            f"可用 {_yuan_str(max(0, limit - occupied))}"
        )
