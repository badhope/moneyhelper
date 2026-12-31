"""销售发票公共查询/装饰/账户校验/状态机小工具（从 db/sales_invoice.py 拆包）。"""

from __future__ import annotations

from typing import Any

from ...timeutil import now_str as _now
from ...tz import today_cn
from .._core import _conn, fetch_all, fetch_one
from ..gl import gl_get_account

_SELECT = (
    "SELECT s.id,s.tenant_id,s.invoice_no,s.customer_name,s.customer_id,s.invoice_date,s.due_date,"
    "s.amount_cents,s.tax_cents,s.paid_cents,s.credited_cents,s.receivable_account_id,s.income_account_id,"
    "s.currency,s.fx_rate,s.orig_amount_cents,s.orig_tax_cents,"
    "s.tax_payable_account_id,s.sales_order_id,s.status,s.gl_entry_id,s.void_gl_entry_id,s.confirmed_by,"
    "s.confirmed_at,s.created_by,s.created_at,s.updated_at,"
    "ge.entry_no AS gl_entry_no,ge.status AS gl_status"
    " FROM sales_invoices s"
    " LEFT JOIN gl_entries ge ON ge.id=s.gl_entry_id AND ge.tenant_id=s.tenant_id"
)


def _decorate(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    amount = int(d.get("amount_cents") or 0)
    paid = int(d.get("paid_cents") or 0)
    tax = int(d.get("tax_cents") or 0)
    d["amount"] = round(amount / 100, 2)
    d["tax"] = round(tax / 100, 2)
    d["paid"] = round(paid / 100, 2)
    orig_amount = int(d.get("orig_amount_cents") or 0) or amount
    orig_tax = int(d.get("orig_tax_cents") or 0) or tax
    d["orig_amount_cents"] = orig_amount
    d["orig_tax_cents"] = orig_tax
    d["orig_amount"] = round(orig_amount / 100, 2)
    d["orig_tax"] = round(orig_tax / 100, 2)
    d["fx_rate"] = float(d.get("fx_rate") or 1)
    d["currency"] = str(d.get("currency") or "")
    credited = int(d.get("credited_cents") or 0)
    d["credited"] = round(credited / 100, 2)
    d["outstanding_cents"] = max(0, amount - paid)
    d["outstanding"] = round(max(0, amount - paid) / 100, 2)
    due = str(d.get("due_date") or "")
    d["overdue"] = bool(
        due and due < today_cn().isoformat() and d.get("status") in ("open", "partial")
    )
    return d


async def _assert_account(
    tenant_id: int, account_id: int, types: tuple[str, ...], label: str
) -> dict[str, Any]:
    acct = await gl_get_account(tenant_id, int(account_id or 0))
    if acct is None or not acct.get("is_active") or acct.get("type") not in types:
        raise ValueError(f"{label}必须是启用的{'/'.join(types)}类科目")
    return acct


async def sales_invoice_get(tenant_id: int, invoice_id: int) -> dict[str, Any] | None:
    row = await fetch_one(
        _SELECT + " WHERE s.tenant_id=? AND s.id=?",
        (int(tenant_id), int(invoice_id)),
    )
    inv = _decorate(row)
    if inv is None:
        return None
    inv["payments"] = [
        dict(r)
        for r in await fetch_all(
            "SELECT id, invoice_id, amount_cents, bank_account_id, paid_date, gl_entry_id,"
            " orig_amount_cents, fx_rate, fx_gain_cents, fx_gain_loss_account_id,"
            " note, created_by, created_at FROM sales_invoice_payments"
            " WHERE tenant_id=? AND invoice_id=? ORDER BY id",
            (int(tenant_id), int(invoice_id)),
        )
    ]
    inv["credit_notes"] = [
        dict(r)
        for r in await fetch_all(
            "SELECT id, credit_no, credit_date, amount_cents, tax_cents, reason, gl_entry_id,"
            " created_at FROM credit_notes WHERE tenant_id=? AND invoice_id=? ORDER BY id",
            (int(tenant_id), int(invoice_id)),
        )
    ]
    return inv


async def sales_invoice_list(
    tenant_id: int, status: str | None = None
) -> list[dict[str, Any]]:
    sql = _SELECT + " WHERE s.tenant_id=?"
    params: list[Any] = [int(tenant_id)]
    if status in ("draft", "submitted", "open", "partial", "paid", "void", "credited"):
        sql += " AND s.status=?"
        params.append(status)
    sql += " ORDER BY s.id DESC LIMIT 300"
    return [_decorate(r) for r in await fetch_all(sql, tuple(params))]


async def sales_invoice_submit(tenant_id: int, invoice_id: int) -> dict[str, Any]:
    conn = await _conn()
    cur = await conn.execute(
        "UPDATE sales_invoices SET status='submitted',updated_at=?"
        " WHERE tenant_id=? AND id=? AND status='draft'",
        (_now(), int(tenant_id), int(invoice_id)),
    )
    await conn.commit()
    if not cur.rowcount:
        raise ValueError("只有草稿销售发票可以提交")
    inv = await sales_invoice_get(tenant_id, invoice_id)
    assert inv is not None
    return inv


async def _claim_status(
    conn: Any, tenant_id: int, invoice_id: int, from_status: str, to_status: str
) -> bool:
    cur = await conn.execute(
        "UPDATE sales_invoices SET status=?,updated_at=? WHERE tenant_id=? AND id=? AND status=?",
        (to_status, _now(), int(tenant_id), int(invoice_id), from_status),
    )
    await conn.commit()
    return bool(cur.rowcount)


async def _release_status(
    conn: Any, tenant_id: int, invoice_id: int, from_status: str, to_status: str
) -> None:
    await conn.execute(
        "UPDATE sales_invoices SET status=?,updated_at=? WHERE tenant_id=? AND id=? AND status=?",
        (to_status, _now(), int(tenant_id), int(invoice_id), from_status),
    )
    await conn.commit()
