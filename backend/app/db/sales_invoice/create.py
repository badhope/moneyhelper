"""销售发票创建：客户/币种/汇率/科目校验与草稿落库。"""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime
from typing import Any

from ...calculations.gl import to_cents
from ...timeutil import now_str as _now
from .._core import _conn, get_write_lock
from ..currency import (
    RateNotFound,
    get_base_currency,
    get_currency,
    get_rate,
    normalize_code,
)
from ..customer import customer_credit_check, customer_for_sale
from ..procurement_common import _parse_date
from .common import _assert_account, sales_invoice_get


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
