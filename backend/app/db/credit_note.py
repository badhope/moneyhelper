"""贷项通知单（Credit Note / 红字，ERP 补齐）。

- 只能对已确认且仍有未收余额的销售发票开具（open / partial）；
- 金额不超过未收余额（amount - paid），税额缺省按原发票税率比例折算；
- 过账：借 营业收入（不含税）/ 借 应交税费（税额）/ 贷 应收账款（价税合计）；
- 同时冲减原发票 `amount_cents` 并累计 `credited_cents`：全额红冲且未收款 → 状态 credited，
  部分红冲保持 open/partial，已收款刚好等于剩余金额 → paid。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..calculations.gl import to_cents
from ..money import yuan_str as _yuan_str
from ..timeutil import now_str as _now
from ..tz import today_cn
from ._core import _conn, fetch_all, fetch_one, get_write_lock
from .gl import gl_create_entry, gl_delete_draft_entry, gl_get_account, gl_post_entry
from .procurement_common import _parse_date
from .sales_invoice import sales_invoice_get

_SELECT = (
    "SELECT c.id,c.tenant_id,c.credit_no,c.invoice_id,c.customer_name,c.credit_date,"
    "c.amount_cents,c.tax_cents,c.reason,c.status,c.gl_entry_id,c.created_by,c.created_at,"
    "s.invoice_no"
    " FROM credit_notes c"
    " LEFT JOIN sales_invoices s ON s.id=c.invoice_id AND s.tenant_id=c.tenant_id"
)


def _decorate(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    d["amount"] = round(int(d.get("amount_cents") or 0) / 100, 2)
    d["tax"] = round(int(d.get("tax_cents") or 0) / 100, 2)
    return d


async def credit_note_get(tenant_id: int, credit_id: int) -> dict[str, Any] | None:
    row = await fetch_one(
        _SELECT + " WHERE c.tenant_id=? AND c.id=?",
        (int(tenant_id), int(credit_id)),
    )
    return _decorate(row)


async def credit_note_list(
    tenant_id: int, invoice_id: int | None = None
) -> list[dict[str, Any]]:
    sql = _SELECT + " WHERE c.tenant_id=?"
    params: list[Any] = [int(tenant_id)]
    if invoice_id is not None:
        sql += " AND c.invoice_id=?"
        params.append(int(invoice_id))
    sql += " ORDER BY c.id DESC LIMIT 300"
    return [_decorate(r) for r in await fetch_all(sql, tuple(params))]  # type: ignore[misc]


async def _assert_account(
    tenant_id: int, account_id: int, types: tuple[str, ...], label: str
) -> None:
    acct = await gl_get_account(tenant_id, int(account_id or 0))
    if acct is None or not acct.get("is_active") or acct.get("type") not in types:
        raise ValueError(f"{label}必须是启用的{'/'.join(types)}类科目")


async def credit_note_create(
    tenant_id: int,
    invoice_id: int,
    amount: Any,
    tax: Any = None,
    credit_date: str = "",
    reason: str = "",
    created_by: int | None = None,
) -> dict[str, Any]:
    inv = await sales_invoice_get(tenant_id, invoice_id)
    if inv is None:
        raise ValueError("销售发票不存在")
    if inv["status"] not in ("open", "partial"):
        raise ValueError("只有已确认且仍有未收余额的销售发票可以开具贷项通知单")
    amt_cents = to_cents(amount)
    if amt_cents <= 0:
        raise ValueError("贷项金额必须大于 0")
    outstanding = int(inv["amount_cents"]) - int(inv["paid_cents"])
    if amt_cents > outstanding:
        raise ValueError(f"贷项金额超过未收余额 {_yuan_str(outstanding)}")
    if tax is None or tax == "":
        # 按原发票税率比例折算，避免税额超过贷项金额
        orig = int(inv["amount_cents"])
        tax_cents = round(amt_cents * int(inv["tax_cents"] or 0) / orig) if orig > 0 else 0
        tax_cents = min(tax_cents, amt_cents)
    else:
        tax_cents = to_cents(tax)
    if tax_cents < 0:
        raise ValueError("税额不能为负")
    if tax_cents > amt_cents:
        raise ValueError("税额不能大于贷项金额")
    if tax_cents > 0 and not inv.get("tax_payable_account_id"):
        raise ValueError("原发票未设置应交税费科目，无法开具含税贷项")
    cdate = _parse_date(credit_date, "贷项日期") if credit_date else today_cn().isoformat()
    await _assert_account(tenant_id, int(inv["income_account_id"]), ("income",), "收入科目")
    await _assert_account(tenant_id, int(inv["receivable_account_id"]), ("asset",), "应收科目")
    if tax_cents > 0:
        await _assert_account(
            tenant_id, int(inv["tax_payable_account_id"] or 0), ("liability",), "应交税费科目"
        )
    conn = await _conn()
    async with get_write_lock():
        # 抢占状态，避免与收款/作废并发
        cur = await conn.execute(
            "UPDATE sales_invoices SET status='crediting',updated_at=?"
            " WHERE tenant_id=? AND id=? AND status=?",
            (_now(), int(tenant_id), int(invoice_id), inv["status"]),
        )
        await conn.commit()
        if not cur.rowcount:
            raise ValueError("销售发票已被处理，请刷新后重试")
    entry_id = 0
    try:
        amount_y = _yuan_str(amt_cents)
        tax_y = _yuan_str(tax_cents)
        net_y = _yuan_str(amt_cents - tax_cents)
        month = datetime.now().strftime("%Y%m")
        async with get_write_lock():
            row = await (
                await conn.execute(
                    "SELECT COUNT(*) AS n FROM credit_notes WHERE tenant_id=? AND credit_no LIKE ?",
                    (int(tenant_id), f"CN-{month}-%"),
                )
            ).fetchone()
        seq = int((row or {"n": 0})["n"] if row else 0) + 1
        cno = f"CN-{month}-{seq:04d}"
        lines: list[dict[str, Any]] = [
            {
                "account_id": int(inv["income_account_id"]),
                "debit": net_y,
                "credit": 0,
                "memo": f"贷项冲减收入 {cno}",
            }
        ]
        if tax_cents > 0:
            lines.append(
                {
                    "account_id": int(inv["tax_payable_account_id"]),
                    "debit": tax_y,
                    "credit": 0,
                    "memo": "贷项冲减销项税",
                }
            )
        lines.append(
            {
                "account_id": int(inv["receivable_account_id"]),
                "debit": 0,
                "credit": amount_y,
                "memo": inv["customer_name"],
            }
        )
        entry = await gl_create_entry(
            tenant_id,
            cdate,
            f"贷项通知单 {cno} 冲减 销售发票 {inv['invoice_no']} {inv['customer_name']}".strip(),
            lines,
            created_by,
        )
        entry_id = int(entry["id"])
        await gl_post_entry(tenant_id, entry_id)
        async with get_write_lock():
            await conn.execute("BEGIN IMMEDIATE")
            try:
                fresh = await (
                    await conn.execute(
                        "SELECT amount_cents,paid_cents,credited_cents,orig_amount_cents"
                        " FROM sales_invoices"
                        " WHERE tenant_id=? AND id=?",
                        (int(tenant_id), int(invoice_id)),
                    )
                ).fetchone()
                if fresh is None:
                    raise ValueError("销售发票不存在")
                old_amount = int(fresh["amount_cents"])
                new_amount = old_amount - amt_cents
                old_orig = int(fresh["orig_amount_cents"] or 0)
                if new_amount <= 0:
                    new_orig = 0
                elif old_orig > 0 and old_amount > 0:
                    new_orig = round(old_orig * new_amount / old_amount)
                else:
                    new_orig = old_orig
                paid = int(fresh["paid_cents"])
                if new_amount < paid:
                    raise ValueError("贷项金额超过未收余额")
                if new_amount == 0 and paid == 0:
                    new_status = "credited"
                elif new_amount == paid:
                    new_status = "paid"
                elif paid > 0:
                    new_status = "partial"
                else:
                    new_status = "open"
                await conn.execute(
                    "INSERT INTO credit_notes(tenant_id,credit_no,invoice_id,customer_name,"
                    "credit_date,amount_cents,tax_cents,reason,status,gl_entry_id,created_by,created_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        int(tenant_id),
                        cno,
                        int(invoice_id),
                        str(inv["customer_name"]),
                        cdate,
                        amt_cents,
                        tax_cents,
                        str(reason or "").strip()[:300],
                        "posted",
                        entry_id,
                        created_by,
                        _now(),
                    ),
                )
                await conn.execute(
                    "UPDATE sales_invoices SET amount_cents=?,credited_cents=credited_cents+?,"
                    "orig_amount_cents=?,status=?,updated_at=? WHERE tenant_id=? AND id=?",
                    (
                        new_amount,
                        amt_cents,
                        new_orig,
                        new_status,
                        _now(),
                        int(tenant_id),
                        int(invoice_id),
                    ),
                )
                await conn.execute("COMMIT")
            except BaseException:
                await conn.execute("ROLLBACK")
                raise
    except BaseException:
        # 恢复抢占前的状态；草稿凭证尽量清理
        try:
            await conn.execute(
                "UPDATE sales_invoices SET status=?,updated_at=?"
                " WHERE tenant_id=? AND id=? AND status='crediting'",
                (inv["status"], _now(), int(tenant_id), int(invoice_id)),
            )
            await conn.commit()
        except Exception:  # noqa: BLE001
            pass
        if entry_id:
            try:
                await gl_delete_draft_entry(tenant_id, entry_id)
            except Exception:  # noqa: BLE001
                pass
        raise
    row = await fetch_one(
        "SELECT id FROM credit_notes WHERE tenant_id=? AND invoice_id=? AND gl_entry_id=?",
        (int(tenant_id), int(invoice_id), entry_id),
    )
    assert row is not None
    out = await credit_note_get(tenant_id, int(row["id"]))
    assert out is not None
    return out
