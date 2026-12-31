"""销售发票确认收入与作废红冲。"""

from __future__ import annotations

from typing import Any

from ...money import yuan_str as _yuan_str
from ...timeutil import now_str as _now
from ...tz import today_cn
from .._core import _conn
from ..gl import gl_create_entry, gl_delete_draft_entry, gl_post_entry
from .common import (
    _assert_account,
    _claim_status,
    _release_status,
    sales_invoice_get,
)


async def sales_invoice_confirm(
    tenant_id: int, invoice_id: int, confirmed_by: int | None = None
) -> dict[str, Any]:
    """确认收入：生成「借应收 / 贷收入 / 贷应交税费」凭证并立即过账。"""
    inv = await sales_invoice_get(tenant_id, invoice_id)
    if inv is None:
        raise ValueError("销售发票不存在")
    if inv["status"] != "submitted":
        raise ValueError("只有已提交的销售发票可以确认收入")
    await _assert_account(tenant_id, int(inv["receivable_account_id"]), ("asset",), "应收科目")
    await _assert_account(tenant_id, int(inv["income_account_id"]), ("income",), "收入科目")
    if int(inv["tax_cents"] or 0) > 0:
        await _assert_account(
            tenant_id, int(inv["tax_payable_account_id"] or 0), ("liability",), "应交税费科目"
        )
    conn = await _conn()
    if not await _claim_status(conn, tenant_id, invoice_id, "submitted", "confirming"):
        raise ValueError("销售发票已被处理")
    amount = _yuan_str(int(inv["amount_cents"]))
    tax = _yuan_str(int(inv["tax_cents"] or 0))
    net = _yuan_str(int(inv["amount_cents"]) - int(inv["tax_cents"] or 0))
    lines: list[dict[str, Any]] = [
        {
            "account_id": int(inv["receivable_account_id"]),
            "debit": amount,
            "credit": 0,
            "memo": inv["customer_name"],
        },
        {
            "account_id": int(inv["income_account_id"]),
            "debit": 0,
            "credit": net,
            "memo": "销售收入",
        },
    ]
    if int(inv["tax_cents"] or 0) > 0:
        lines.append(
            {
                "account_id": int(inv["tax_payable_account_id"]),
                "debit": 0,
                "credit": tax,
                "memo": "销项税额",
            }
        )
    entry_id = 0
    try:
        entry = await gl_create_entry(
            tenant_id,
            str(inv["invoice_date"]),
            f"销售发票 {inv['invoice_no']} {inv['customer_name']}".strip(),
            lines,
            confirmed_by,
        )
        entry_id = int(entry["id"])
        await gl_post_entry(tenant_id, entry_id)
        await conn.execute(
            "UPDATE sales_invoices SET status='open',gl_entry_id=?,confirmed_by=?,confirmed_at=?,"
            "updated_at=? WHERE tenant_id=? AND id=? AND status='confirming'",
            (entry_id, confirmed_by, _now(), _now(), int(tenant_id), int(invoice_id)),
        )
        await conn.commit()
    except BaseException:
        await _release_status(conn, tenant_id, invoice_id, "confirming", "submitted")
        if entry_id:
            try:
                await gl_delete_draft_entry(tenant_id, entry_id)
            except Exception:  # noqa: BLE001
                pass
        raise
    out = await sales_invoice_get(tenant_id, invoice_id)
    assert out is not None
    return out


async def sales_invoice_void(
    tenant_id: int, invoice_id: int, voided_by: int | None = None
) -> dict[str, Any]:
    """作废：未收款的草稿/已提交直接作废；已确认未收款 → 生成红冲凭证并过账。"""
    inv = await sales_invoice_get(tenant_id, invoice_id)
    if inv is None:
        raise ValueError("销售发票不存在")
    if inv["status"] == "void":
        raise ValueError("销售发票已作废")
    if inv["status"] == "credited":
        raise ValueError("已全额红冲的销售发票不能作废")
    if int(inv["paid_cents"] or 0) > 0:
        raise ValueError("已有收款记录的销售发票不能作废")
    conn = await _conn()
    if inv["status"] in ("draft", "submitted"):
        cur = await conn.execute(
            "UPDATE sales_invoices SET status='void',updated_at=?"
            " WHERE tenant_id=? AND id=? AND status=?",
            (_now(), int(tenant_id), int(invoice_id), inv["status"]),
        )
        await conn.commit()
        if not cur.rowcount:
            raise ValueError("销售发票已被处理")
    elif inv["status"] == "open":
        if not await _claim_status(conn, tenant_id, invoice_id, "open", "voiding"):
            raise ValueError("销售发票已被处理")
        amount = _yuan_str(int(inv["amount_cents"]))
        tax = _yuan_str(int(inv["tax_cents"] or 0))
        net = _yuan_str(int(inv["amount_cents"]) - int(inv["tax_cents"] or 0))
        lines: list[dict[str, Any]] = [
            {
                "account_id": int(inv["income_account_id"]),
                "debit": net,
                "credit": 0,
                "memo": "冲减收入",
            }
        ]
        if int(inv["tax_cents"] or 0) > 0:
            lines.append(
                {
                    "account_id": int(inv["tax_payable_account_id"]),
                    "debit": tax,
                    "credit": 0,
                    "memo": "冲减销项税",
                }
            )
        lines.append(
            {
                "account_id": int(inv["receivable_account_id"]),
                "debit": 0,
                "credit": amount,
                "memo": "冲销应收",
            }
        )
        entry_id = 0
        try:
            entry = await gl_create_entry(
                tenant_id,
                today_cn().isoformat(),
                f"作废冲红 销售发票 {inv['invoice_no']} {inv['customer_name']}".strip(),
                lines,
                voided_by,
            )
            entry_id = int(entry["id"])
            await gl_post_entry(tenant_id, entry_id)
            await conn.execute(
                "UPDATE sales_invoices SET status='void',void_gl_entry_id=?,updated_at=?"
                " WHERE tenant_id=? AND id=? AND status='voiding'",
                (entry_id, _now(), int(tenant_id), int(invoice_id)),
            )
            await conn.commit()
        except BaseException:
            await _release_status(conn, tenant_id, invoice_id, "voiding", "open")
            if entry_id:
                try:
                    await gl_delete_draft_entry(tenant_id, entry_id)
                except Exception:  # noqa: BLE001
                    pass
            raise
    else:
        raise ValueError("只有草稿、已提交或已确认（未收款）的销售发票可以作废")
    out = await sales_invoice_get(tenant_id, invoice_id)
    assert out is not None
    return out
