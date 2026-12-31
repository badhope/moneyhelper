"""销售发票收款：本币/外币结算、汇兑损益入账与失败冲销。"""

from __future__ import annotations

import math
import sqlite3
from typing import Any

from ...calculations.gl import to_cents
from ...money import yuan_str as _yuan_str
from ...timeutil import now_str as _now
from ...tz import today_cn
from .._core import _conn, fetch_one, get_write_lock
from ..currency import get_base_currency, normalize_code
from ..gl import gl_create_entry, gl_delete_draft_entry, gl_get_account, gl_post_entry
from ..procurement_common import _parse_date
from .common import _assert_account, sales_invoice_get


async def sales_invoice_record_payment(
    tenant_id: int,
    invoice_id: int,
    amount: Any,
    bank_account_id: int,
    paid_date: str = "",
    note: str = "",
    created_by: int | None = None,
    fx_rate: float | None = None,
    fx_gain_loss_account_id: int | None = None,
) -> dict[str, Any]:
    """登记收款：借 银行存款 / 贷 应收账款；支持分次部分收款与多币种汇兑损益。

    本位币发票：`amount` 为本位币金额（元），与原行为一致。
    外币发票：`amount` 为发票币种金额（元）；按发票入账汇率冲减应收，
    按结算汇率 `fx_rate`（缺省=入账汇率）折算银行入账本位币金额，差额计入
    `fx_gain_loss_account_id`（借损失/贷收益）。
    """
    inv = await sales_invoice_get(tenant_id, invoice_id)
    if inv is None:
        raise ValueError("销售发票不存在")
    if inv["status"] not in ("open", "partial"):
        raise ValueError("只有已确认且未收清的销售发票可以登记收款")
    await _assert_account(tenant_id, bank_account_id, ("asset",), "收款账户")
    pdate = _parse_date(paid_date, "收款日期") if paid_date else today_cn().isoformat()
    base_code = await get_base_currency()
    inv_code = normalize_code(inv.get("currency")) or base_code
    inv_fx = float(inv.get("fx_rate") or 1)
    is_foreign = inv_code != base_code
    outstanding = int(inv["amount_cents"]) - int(inv["paid_cents"])
    fx_acct: int | None = None
    fx_gain_cents = 0
    settle_fx = 1.0
    if not is_foreign:
        base_reduction = to_cents(amount)
        if base_reduction <= 0:
            raise ValueError("收款金额必须大于 0")
        if base_reduction > outstanding:
            raise ValueError(f"收款金额超过未收余额 {_yuan_str(outstanding)}")
        bank_cents = base_reduction
        orig_pay_cents = base_reduction
    else:
        orig_pay_cents = to_cents(amount)
        if orig_pay_cents <= 0:
            raise ValueError("收款金额必须大于 0")
        paid_row = await fetch_one(
            "SELECT COALESCE(SUM(orig_amount_cents),0) AS p FROM sales_invoice_payments"
            " WHERE tenant_id=? AND invoice_id=?",
            (int(tenant_id), int(invoice_id)),
        )
        paid_orig = int((paid_row or {"p": 0})["p"] if paid_row else 0)
        outstanding_orig = int(inv["orig_amount_cents"]) - paid_orig
        if orig_pay_cents > outstanding_orig:
            raise ValueError(
                f"收款金额超过未收余额 {_yuan_str(outstanding_orig)} {inv_code}"
            )
        if orig_pay_cents == outstanding_orig:
            base_reduction = outstanding
        else:
            base_reduction = round(orig_pay_cents * inv_fx)
            if base_reduction > outstanding:
                raise ValueError(f"收款金额超过未收余额 {_yuan_str(outstanding)}")
        if fx_rate is not None and fx_rate != "":
            try:
                settle_fx = float(fx_rate)
            except (TypeError, ValueError):
                raise ValueError("fx_rate 不合法") from None
            if not math.isfinite(settle_fx) or settle_fx <= 0:
                raise ValueError("fx_rate 必须为大于 0 的有限数字")
        else:
            settle_fx = inv_fx
        bank_cents = round(orig_pay_cents * settle_fx)
        fx_gain_cents = bank_cents - base_reduction
        if fx_gain_cents != 0:
            if not fx_gain_loss_account_id:
                raise ValueError("外币收款产生汇兑损益时必须指定 fx_gain_loss_account_id")
            acct = await gl_get_account(tenant_id, int(fx_gain_loss_account_id))
            if (
                acct is None
                or not acct.get("is_active")
                or acct.get("type") not in ("income", "expense")
            ):
                raise ValueError("汇兑损益科目必须是启用的收入或费用类科目")
            fx_acct = int(fx_gain_loss_account_id)
    lines: list[dict[str, Any]] = [
        {
            "account_id": int(bank_account_id),
            "debit": _yuan_str(bank_cents),
            "credit": 0,
            "memo": inv["invoice_no"],
        },
        {
            "account_id": int(inv["receivable_account_id"]),
            "debit": 0,
            "credit": _yuan_str(base_reduction),
            "memo": inv["customer_name"],
        },
    ]
    if fx_gain_cents > 0 and fx_acct is not None:
        lines.append(
            {
                "account_id": fx_acct,
                "debit": 0,
                "credit": _yuan_str(fx_gain_cents),
                "memo": "汇兑收益",
            }
        )
    elif fx_gain_cents < 0 and fx_acct is not None:
        lines.append(
            {
                "account_id": fx_acct,
                "debit": _yuan_str(-fx_gain_cents),
                "credit": 0,
                "memo": "汇兑损失",
            }
        )
    entry_id = 0
    try:
        entry = await gl_create_entry(
            tenant_id,
            pdate,
            f"销售收款 {inv['invoice_no']} {inv['customer_name']}".strip(),
            lines,
            created_by,
        )
        entry_id = int(entry["id"])
        await gl_post_entry(tenant_id, entry_id)
    except BaseException:
        if entry_id:
            try:
                await gl_delete_draft_entry(tenant_id, entry_id)
            except Exception:  # noqa: BLE001
                pass
        raise

    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            row = await (
                await conn.execute(
                    "SELECT amount_cents,paid_cents,status FROM sales_invoices"
                    " WHERE tenant_id=? AND id=?",
                    (int(tenant_id), int(invoice_id)),
                )
            ).fetchone()
            if row is None or row["status"] not in ("open", "partial"):
                raise ValueError("销售发票状态已变化，请刷新后重试")
            new_paid = int(row["paid_cents"]) + base_reduction
            if new_paid > int(row["amount_cents"]):
                raise ValueError("收款金额超过未收余额")
            new_status = "paid" if new_paid == int(row["amount_cents"]) else "partial"
            await conn.execute(
                "INSERT INTO sales_invoice_payments(tenant_id,invoice_id,amount_cents,"
                "bank_account_id,paid_date,gl_entry_id,note,created_by,created_at,"
                "orig_amount_cents,fx_rate,fx_gain_cents,fx_gain_loss_account_id)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    int(tenant_id),
                    int(invoice_id),
                    base_reduction,
                    int(bank_account_id),
                    pdate,
                    entry_id,
                    str(note or "")[:300],
                    created_by,
                    _now(),
                    orig_pay_cents,
                    settle_fx,
                    fx_gain_cents,
                    fx_acct,
                ),
            )
            await conn.execute(
                "UPDATE sales_invoices SET paid_cents=?,status=?,updated_at=?"
                " WHERE tenant_id=? AND id=?",
                (new_paid, new_status, _now(), int(tenant_id), int(invoice_id)),
            )
            await conn.execute("COMMIT")
        except BaseException as exc:
            await conn.execute("ROLLBACK")
            # 收款单没落库：把刚过账的收款凭证按原分录反向冲掉，避免账实不符
            try:
                rev_lines = [
                    {
                        "account_id": int(ln["account_id"]),
                        "debit": ln["credit"],
                        "credit": ln["debit"],
                        "memo": "冲销",
                    }
                    for ln in lines
                ]
                rev = await gl_create_entry(
                    tenant_id,
                    pdate,
                    f"冲销收款 {inv['invoice_no']}",
                    rev_lines,
                    created_by,
                )
                await gl_post_entry(tenant_id, int(rev["id"]))
            except Exception:  # noqa: BLE001
                pass
            if isinstance(exc, sqlite3.Error):
                raise ValueError("收款登记失败，请重试") from exc
            raise
    out = await sales_invoice_get(tenant_id, invoice_id)
    assert out is not None
    return out
