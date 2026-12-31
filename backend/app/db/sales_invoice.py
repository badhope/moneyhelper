"""销售发票（应收）流（C2-03，对标 Frappe Books SalesInvoice + PaymentFor）。

状态机：draft →(submit)→ submitted →(confirm 确认收入)→ open →(收款)→ partial → paid
        draft / submitted / open（未收款）→ void
- confirm：生成总账凭证并立即过账：借 应收账款[价税合计]，贷 营业收入[不含税]，贷 应交税费[税额]
- 收款：借 银行存款，贷 应收账款；支持分次部分收款
- void：草稿/已提交直接作废；已确认未收款 → 生成红冲凭证（借 收入 / 借 税 / 贷 应收）并过账
- 写操作在 get_write_lock 内串行；金额全部整数分存储。
"""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime
from typing import Any

from ..calculations.gl import to_cents
from ..money import yuan_str as _yuan_str
from ..timeutil import now_str as _now
from ..tz import today_cn
from ._core import _conn, fetch_all, fetch_one, get_write_lock
from .currency import (
    RateNotFound,
    get_base_currency,
    get_currency,
    get_rate,
    normalize_code,
)
from .customer import customer_credit_check, customer_for_sale
from .gl import gl_create_entry, gl_delete_draft_entry, gl_get_account, gl_post_entry
from .procurement_common import _parse_date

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


async def sales_invoice_create(
    tenant_id: int,
    customer_name: str,
    invoice_date: str,
    due_date: str,
    amount: Any,
    tax: Any,
    receivable_account_id: int,
    income_account_id: int,
    tax_payable_account_id: int | None = None,
    invoice_no: str = "",
    created_by: int | None = None,
    customer_id: int | None = None,
    sales_order_id: int | None = None,
    currency: str = "",
    fx_rate: float | None = None,
) -> dict[str, Any]:
    cust = await customer_for_sale(tenant_id, customer_id)
    customer = str(customer_name or "").strip()[:120] or (str(cust["name"]) if cust else "")
    if not customer:
        raise ValueError("客户名称必填")
    inv_day = _parse_date(invoice_date, "开票日期")
    due = _parse_date(due_date, "到期日") if due_date else ""
    if not due and cust and int(cust.get("payment_terms_days") or 0) > 0:
        from datetime import date, timedelta

        due = (date.fromisoformat(inv_day) + timedelta(days=int(cust["payment_terms_days"]))).isoformat()
    if due and due < inv_day:
        raise ValueError("到期日不能早于开票日期")
    orig_amount_cents = to_cents(amount)
    orig_tax_cents = to_cents(tax or 0)
    if orig_amount_cents <= 0:
        raise ValueError("发票金额必须大于 0")
    if orig_tax_cents < 0 or orig_tax_cents > orig_amount_cents:
        raise ValueError("税额不能大于价税合计")
    base_code = await get_base_currency()
    code = normalize_code(currency) or base_code
    fx = 1.0
    explicit_fx: float | None = None
    if fx_rate is not None and fx_rate != "":
        try:
            explicit_fx = float(fx_rate)
        except (TypeError, ValueError):
            raise ValueError("fx_rate 不合法") from None
        if not math.isfinite(explicit_fx) or explicit_fx <= 0:
            raise ValueError("fx_rate 必须为大于 0 的有限数字")
    if code != base_code:
        cur = await get_currency(code)
        if cur is None or not int(cur.get("enabled") or 1):
            raise ValueError(f"未知或已停用的币种：{code}")
        if explicit_fx is not None:
            fx = explicit_fx
        else:
            try:
                fx = await get_rate(code, base_code, inv_day)
            except RateNotFound:
                raise ValueError(
                    f"缺少 {inv_day} {code}→{base_code} 汇率，请先录入汇率或传入 fx_rate"
                ) from None
    amount_cents = orig_amount_cents if fx == 1.0 else round(orig_amount_cents * fx)
    tax_cents = orig_tax_cents if fx == 1.0 else round(orig_tax_cents * fx)
    if amount_cents <= 0:
        raise ValueError("按汇率换算后发票金额为 0")
    if tax_cents > amount_cents:
        raise ValueError("税额不能大于价税合计")
    if cust is not None:
        await customer_credit_check(tenant_id, int(cust["id"]), amount_cents)
    await _assert_account(tenant_id, receivable_account_id, ("asset",), "应收科目")
    await _assert_account(tenant_id, income_account_id, ("income",), "收入科目")
    tax_acct = int(tax_payable_account_id or 0)
    if tax_cents > 0:
        if not tax_acct:
            raise ValueError("有税额时必须指定应交税费科目")
        await _assert_account(tenant_id, tax_acct, ("liability",), "应交税费科目")
    else:
        tax_acct = None  # 无税额不落税科目（NULL）
    month = datetime.now().strftime("%Y%m")
    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            if str(invoice_no or "").strip():
                no = str(invoice_no).strip()[:40]
            else:
                row = await (
                    await conn.execute(
                        "SELECT COUNT(*) AS n FROM sales_invoices WHERE tenant_id=? AND invoice_no LIKE ?",
                        (int(tenant_id), f"SI-{month}-%"),
                    )
                ).fetchone()
                seq = (int(row["n"]) if row else 0) + 1
                no = f"SI-{month}-{seq:04d}"
            cur = await conn.execute(
                "INSERT INTO sales_invoices(tenant_id,invoice_no,customer_name,customer_id,"
                "invoice_date,due_date,amount_cents,tax_cents,receivable_account_id,"
                "income_account_id,tax_payable_account_id,sales_order_id,status,created_by,"
                "created_at,updated_at,currency,fx_rate,orig_amount_cents,orig_tax_cents)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'draft',?,?,?,?,?,?,?)",
                (
                    int(tenant_id),
                    no,
                    customer,
                    int(cust["id"]) if cust else None,
                    inv_day,
                    due,
                    amount_cents,
                    tax_cents,
                    int(receivable_account_id),
                    int(income_account_id),
                    tax_acct,
                    int(sales_order_id) if sales_order_id else None,
                    created_by,
                    _now(),
                    _now(),
                    code,
                    fx,
                    orig_amount_cents,
                    orig_tax_cents,
                ),
            )
            inv_id = int(cur.lastrowid)
            await conn.execute("COMMIT")
        except sqlite3.IntegrityError as exc:
            await conn.execute("ROLLBACK")
            raise ValueError("发票号已存在") from exc
        except BaseException:
            await conn.execute("ROLLBACK")
            raise
    inv = await sales_invoice_get(tenant_id, inv_id)
    assert inv is not None
    return inv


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


async def ar_ap_summary(tenant_id: int) -> dict[str, Any]:
    """应收应付汇总（元）：未收/未付余额、逾期金额与笔数。"""
    today = today_cn().isoformat()
    ar_rows = await fetch_all(
        "SELECT amount_cents,paid_cents,due_date,status FROM sales_invoices"
        " WHERE tenant_id=? AND status IN ('open','partial')",
        (int(tenant_id),),
    )
    ap_rows = await fetch_all(
        "SELECT amount_cents,due_date FROM payables WHERE tenant_id=? AND status='approved'",
        (int(tenant_id),),
    )
    ar_out = ar_over = 0
    ar_overdue_n = 0
    for r in ar_rows:
        out = int(r["amount_cents"] or 0) - int(r["paid_cents"] or 0)
        ar_out += out
        if r["due_date"] and str(r["due_date"]) < today:
            ar_over += out
            ar_overdue_n += 1
    ap_out = ap_over = 0
    ap_overdue_n = 0
    for r in ap_rows:
        out = int(r["amount_cents"] or 0)
        ap_out += out
        if r["due_date"] and str(r["due_date"]) < today:
            ap_over += out
            ap_overdue_n += 1
    return {
        "ar": {
            "count": len(ar_rows),
            "outstanding": round(ar_out / 100, 2),
            "overdue": round(ar_over / 100, 2),
            "overdue_count": ar_overdue_n,
        },
        "ap": {
            "count": len(ap_rows),
            "outstanding": round(ap_out / 100, 2),
            "overdue": round(ap_over / 100, 2),
            "overdue_count": ap_overdue_n,
        },
    }


async def ar_ap_aging(tenant_id: int, as_of: str | None = None) -> dict[str, Any]:
    """应收/应付账龄表（D-08）：未结清明细 → 分桶 + 往来单位汇总。"""
    from ..calculations.aging import aging_buckets

    day = str(as_of or today_cn().isoformat())[:10]
    ar_rows = await fetch_all(
        "SELECT id, invoice_no, customer_name, due_date, amount_cents - paid_cents AS outstanding_cents"
        " FROM sales_invoices WHERE tenant_id=? AND status IN ('open','partial')",
        (int(tenant_id),),
    )
    ap_rows = await fetch_all(
        "SELECT p.id, p.payable_no, COALESCE(v.name,'') AS vendor_name, p.due_date, p.amount_cents AS outstanding_cents"
        " FROM payables p LEFT JOIN vendors v ON v.id=p.vendor_id AND v.tenant_id=p.tenant_id"
        " WHERE p.tenant_id=? AND p.status='approved'",
        (int(tenant_id),),
    )
    ar_items = [
        {
            "id": r["id"],
            "counterparty": r["customer_name"],
            "doc_no": r["invoice_no"],
            "due_date": r["due_date"],
            "outstanding_cents": int(r["outstanding_cents"] or 0),
        }
        for r in ar_rows
    ]
    ap_items = [
        {
            "id": r["id"],
            "counterparty": r["vendor_name"] or "未指定供应商",
            "doc_no": r["payable_no"],
            "due_date": r["due_date"],
            "outstanding_cents": int(r["outstanding_cents"] or 0),
        }
        for r in ap_rows
    ]
    return {
        "as_of": day,
        "ar": aging_buckets(ar_items, day),
        "ap": aging_buckets(ap_items, day),
    }
