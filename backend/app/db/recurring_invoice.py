"""循环发票（Recurring Invoice，ERP 补齐）：按周/月/季/年自动生成销售发票。

- 模板存客户、金额、税额、三个科目、周期与下次执行日；
- `recurring_invoice_run` 生成草稿发票（可选 auto_confirm 自动提交并确认收入）；
- 成功后才推进 next_run_date（月末日期自动收敛到目标月最后一天，如 1/31 + 1 月 = 2/28）；
- `run_due_recurring_invoices` 供定时任务/手动批量补跑到指定日期，单条失败不影响其它模板。
"""

from __future__ import annotations

import calendar
import logging
from datetime import date, timedelta
from typing import Any

from ..calculations.gl import to_cents
from ..timeutil import now_str as _now
from ..tz import today_cn
from ._core import _conn, fetch_all, fetch_one, get_write_lock
from .customer import customer_for_sale
from .gl import gl_get_account
from .procurement_common import _parse_date
from .sales_invoice import (
    sales_invoice_confirm,
    sales_invoice_create,
    sales_invoice_submit,
)

log = logging.getLogger(__name__)

FREQUENCIES = ("weekly", "monthly", "quarterly", "yearly")
_SELECT = (
    "SELECT id,tenant_id,name,customer_id,customer_name,frequency,interval_count,"
    "start_date,next_run_date,end_date,due_days,amount_cents,tax_cents,"
    "receivable_account_id,income_account_id,tax_payable_account_id,auto_confirm,"
    "status,last_run_date,runs_count,created_by,created_at,updated_at"
    " FROM recurring_invoices"
)


def _decorate(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    d["amount"] = round(int(d.get("amount_cents") or 0) / 100, 2)
    d["tax"] = round(int(d.get("tax_cents") or 0) / 100, 2)
    d["auto_confirm"] = bool(d.get("auto_confirm"))
    return d


def _add_months(d: date, months: int) -> date:
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def next_run_date(current: str, frequency: str, interval: int = 1) -> str:
    d = date.fromisoformat(current)
    n = max(1, int(interval or 1))
    if frequency == "weekly":
        nxt = d + timedelta(weeks=n)
    elif frequency == "monthly":
        nxt = _add_months(d, n)
    elif frequency == "quarterly":
        nxt = _add_months(d, 3 * n)
    elif frequency == "yearly":
        nxt = _add_months(d, 12 * n)
    else:
        raise ValueError("不支持的循环周期")
    return nxt.isoformat()


async def _assert_account(
    tenant_id: int, account_id: int, types: tuple[str, ...], label: str
) -> None:
    acct = await gl_get_account(tenant_id, int(account_id or 0))
    if acct is None or not acct.get("is_active") or acct.get("type") not in types:
        raise ValueError(f"{label}必须是启用的{'/'.join(types)}类科目")


async def recurring_invoice_get(tenant_id: int, rec_id: int) -> dict[str, Any] | None:
    row = await fetch_one(
        _SELECT + " WHERE tenant_id=? AND id=?", (int(tenant_id), int(rec_id))
    )
    return _decorate(row)


async def recurring_invoice_list(
    tenant_id: int, status: str | None = None
) -> list[dict[str, Any]]:
    sql = _SELECT + " WHERE tenant_id=?"
    params: list[Any] = [int(tenant_id)]
    if status in ("active", "paused", "ended"):
        sql += " AND status=?"
        params.append(status)
    sql += " ORDER BY status='active' DESC, next_run_date, id DESC LIMIT 300"
    return [_decorate(r) for r in await fetch_all(sql, tuple(params))]  # type: ignore[misc]


async def recurring_invoice_create(
    tenant_id: int,
    name: str = "",
    customer_name: str = "",
    customer_id: int | None = None,
    frequency: str = "monthly",
    interval_count: int = 1,
    start_date: str = "",
    end_date: str = "",
    due_days: int | None = None,
    amount: Any = 0,
    tax: Any = 0,
    receivable_account_id: int = 0,
    income_account_id: int = 0,
    tax_payable_account_id: int | None = None,
    auto_confirm: bool = False,
    created_by: int | None = None,
) -> dict[str, Any]:
    freq = str(frequency or "monthly")
    if freq not in FREQUENCIES:
        raise ValueError("循环周期只能是 weekly/monthly/quarterly/yearly")
    interval = int(interval_count or 1)
    if interval < 1 or interval > 12:
        raise ValueError("间隔次数需在 1–12 之间")
    cust = await customer_for_sale(tenant_id, customer_id)
    cname = str(customer_name or "").strip()[:120] or (str(cust["name"]) if cust else "")
    if not cname:
        raise ValueError("客户名称必填")
    start = _parse_date(start_date, "开始日期") if start_date else today_cn().isoformat()
    end = _parse_date(end_date, "结束日期") if end_date else ""
    if end and end < start:
        raise ValueError("结束日期不能早于开始日期")
    if due_days is None and cust is not None:
        due_days = int(cust.get("payment_terms_days") or 0)
    days = int(due_days or 0)
    if days < 0 or days > 365:
        raise ValueError("账期天数需在 0–365 之间")
    amount_cents = to_cents(amount)
    tax_cents = to_cents(tax or 0)
    if amount_cents <= 0:
        raise ValueError("发票金额必须大于 0")
    if tax_cents < 0 or tax_cents > amount_cents:
        raise ValueError("税额需在 0 与价税合计之间")
    await _assert_account(tenant_id, int(receivable_account_id), ("asset",), "应收科目")
    await _assert_account(tenant_id, int(income_account_id), ("income",), "收入科目")
    tax_acct = int(tax_payable_account_id or 0)
    if tax_cents > 0:
        if not tax_acct:
            raise ValueError("有税额时必须指定应交税费科目")
        await _assert_account(tenant_id, tax_acct, ("liability",), "应交税费科目")
    else:
        tax_acct = None  # 无税额不落税科目
    nm = str(name or "").strip()[:120] or f"循环发票-{cname}"
    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            cur = await conn.execute(
                "INSERT INTO recurring_invoices(tenant_id,name,customer_id,customer_name,"
                "frequency,interval_count,start_date,next_run_date,end_date,due_days,"
                "amount_cents,tax_cents,receivable_account_id,income_account_id,"
                "tax_payable_account_id,auto_confirm,status,created_by,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active',?,?,?)",
                (
                    int(tenant_id),
                    nm,
                    int(cust["id"]) if cust else None,
                    cname,
                    freq,
                    interval,
                    start,
                    start,
                    end,
                    days,
                    amount_cents,
                    tax_cents,
                    int(receivable_account_id),
                    int(income_account_id),
                    tax_acct,
                    1 if auto_confirm else 0,
                    created_by,
                    _now(),
                    _now(),
                ),
            )
            rid = int(cur.lastrowid)
            await conn.execute("COMMIT")
        except BaseException:
            await conn.execute("ROLLBACK")
            raise
    out = await recurring_invoice_get(tenant_id, rid)
    assert out is not None
    return out


async def _set_status(tenant_id: int, rec_id: int, froms: tuple[str, ...], to: str) -> None:
    marks = ",".join("?" for _ in froms)
    conn = await _conn()
    cur = await conn.execute(
        f"UPDATE recurring_invoices SET status=?,updated_at=? WHERE tenant_id=? AND id=?"
        f" AND status IN ({marks})",
        (to, _now(), int(tenant_id), int(rec_id), *froms),
    )
    await conn.commit()
    if not cur.rowcount:
        raise ValueError("循环发票状态已变化，请刷新后重试")


async def recurring_invoice_pause(tenant_id: int, rec_id: int) -> dict[str, Any]:
    rec = await recurring_invoice_get(tenant_id, rec_id)
    if rec is None:
        raise ValueError("循环发票不存在")
    if rec["status"] != "active":
        raise ValueError("只有启用中的循环发票可以暂停")
    await _set_status(tenant_id, rec_id, ("active",), "paused")
    out = await recurring_invoice_get(tenant_id, rec_id)
    assert out is not None
    return out


async def recurring_invoice_resume(tenant_id: int, rec_id: int) -> dict[str, Any]:
    rec = await recurring_invoice_get(tenant_id, rec_id)
    if rec is None:
        raise ValueError("循环发票不存在")
    if rec["status"] != "paused":
        raise ValueError("只有已暂停的循环发票可以恢复")
    await _set_status(tenant_id, rec_id, ("paused",), "active")
    out = await recurring_invoice_get(tenant_id, rec_id)
    assert out is not None
    return out


async def recurring_invoice_end(tenant_id: int, rec_id: int) -> dict[str, Any]:
    rec = await recurring_invoice_get(tenant_id, rec_id)
    if rec is None:
        raise ValueError("循环发票不存在")
    if rec["status"] not in ("active", "paused"):
        raise ValueError("循环发票已结束")
    await _set_status(tenant_id, rec_id, ("active", "paused"), "ended")
    out = await recurring_invoice_get(tenant_id, rec_id)
    assert out is not None
    return out


async def recurring_invoice_run(
    tenant_id: int, rec_id: int, created_by: int | None = None
) -> dict[str, Any]:
    """按 next_run_date 生成一张销售发票并推进到下一周期。"""
    rec = await recurring_invoice_get(tenant_id, rec_id)
    if rec is None:
        raise ValueError("循环发票不存在")
    if rec["status"] != "active":
        raise ValueError("只有启用中的循环发票可以生成")
    run_date = str(rec["next_run_date"])
    prev_run = str(rec.get("last_run_date") or "")
    conn = await _conn()
    # 先抢占本周期执行权，防并发重跑生成两张发票
    cur = await conn.execute(
        "UPDATE recurring_invoices SET last_run_date=?,updated_at=?"
        " WHERE tenant_id=? AND id=? AND status='active' AND last_run_date != ?",
        (run_date, _now(), int(tenant_id), int(rec_id), run_date),
    )
    await conn.commit()
    if not cur.rowcount:
        raise ValueError("该周期已生成过发票，请刷新后重试")
    due_days = int(rec.get("due_days") or 0)
    inv_date = date.fromisoformat(run_date)
    due_date = (inv_date + timedelta(days=due_days)).isoformat() if due_days else ""
    try:
        inv = await sales_invoice_create(
            tenant_id,
            str(rec["customer_name"]),
            run_date,
            due_date,
            f"{int(rec['amount_cents']) / 100:.2f}",
            f"{int(rec['tax_cents'] or 0) / 100:.2f}",
            int(rec["receivable_account_id"]),
            int(rec["income_account_id"]),
            int(rec["tax_payable_account_id"]) if rec.get("tax_payable_account_id") else None,
            created_by=created_by,
            customer_id=int(rec["customer_id"]) if rec.get("customer_id") else None,
        )
    except BaseException:
        # 生成失败：释放抢占，保持 next_run_date 不变，待修复后重试
        await conn.execute(
            "UPDATE recurring_invoices SET last_run_date=?,updated_at=?"
            " WHERE tenant_id=? AND id=?",
            (prev_run, _now(), int(tenant_id), int(rec_id)),
        )
        await conn.commit()
        raise
    confirm_error = ""
    if rec.get("auto_confirm"):
        try:
            await sales_invoice_submit(tenant_id, int(inv["id"]))
            inv = await sales_invoice_confirm(tenant_id, int(inv["id"]), created_by)
        except Exception as exc:  # noqa: BLE001 — 发票已生成，保留并报告确认失败
            confirm_error = str(exc)
            log.warning("循环发票 %s 自动确认失败：%s", rec_id, exc)
    nxt = next_run_date(run_date, str(rec["frequency"]), int(rec["interval_count"] or 1))
    end = str(rec.get("end_date") or "")
    new_status = "ended" if end and nxt > end else "active"
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            await conn.execute(
                "UPDATE recurring_invoices SET next_run_date=?,runs_count=runs_count+1,"
                "status=?,updated_at=? WHERE tenant_id=? AND id=?",
                (nxt, new_status, _now(), int(tenant_id), int(rec_id)),
            )
            await conn.execute("COMMIT")
        except BaseException:
            await conn.execute("ROLLBACK")
            raise
    out = await recurring_invoice_get(tenant_id, rec_id)
    assert out is not None
    result: dict[str, Any] = {"recurring": out, "invoice": inv}
    if confirm_error:
        result["confirm_error"] = confirm_error
    return result


async def run_due_recurring_invoices(
    tenant_id: int, as_of: str | None = None, max_per_item: int = 12
) -> dict[str, Any]:
    """把所有 active 且 next_run_date ≤ as_of 的模板补跑到 as_of。"""
    day = _parse_date(as_of, "日期") if as_of else today_cn().isoformat()
    rows = await fetch_all(
        "SELECT id FROM recurring_invoices WHERE tenant_id=? AND status='active'"
        " AND next_run_date <= ? ORDER BY next_run_date, id",
        (int(tenant_id), day),
    )
    invoices: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for r in rows:
        rid = int(r["id"])
        for _ in range(max(1, int(max_per_item))):
            rec = await recurring_invoice_get(tenant_id, rid)
            if rec is None or rec["status"] != "active" or str(rec["next_run_date"]) > day:
                break
            try:
                out = await recurring_invoice_run(tenant_id, rid)
                invoices.append(out["invoice"])
            except Exception as exc:  # noqa: BLE001 — 单条失败不阻断其它模板
                errors.append({"recurring_id": rid, "error": str(exc)})
                break
    return {"as_of": day, "generated": len(invoices), "invoices": invoices, "errors": errors}


async def recurring_due_tenants(as_of: str | None = None) -> list[int]:
    """后台定时任务用：有到期循环发票的租户 id 列表。"""
    day = _parse_date(as_of, "日期") if as_of else today_cn().isoformat()
    rows = await fetch_all(
        "SELECT DISTINCT tenant_id FROM recurring_invoices"
        " WHERE status='active' AND next_run_date <= ?",
        (day,),
    )
    return [int(r["tenant_id"]) for r in rows]
