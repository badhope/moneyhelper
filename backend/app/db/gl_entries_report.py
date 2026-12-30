"""试算平衡（C1-02：期初/本期/期末）与全量凭证平衡校验（对标 Beancount balance/validation）。"""

from __future__ import annotations

from typing import Any

from ..calculations.gl import GL_NORMAL_BALANCE
from ..money import yuan as _money
from ._core import fetch_all
from .gl_accounts import gl_get_period


async def gl_trial_balance(tenant_id: int, period_id: int) -> dict[str, Any]:
    """试算平衡表（对标 Fava trial balance 的「期初 + 本期发生 = 期末」口径）。

    - opening_balance：该期间开始日**之前**全部已过账凭证的累计余额（借正贷负）；
    - 本期 debit/credit/balance：本期间已过账发生额（与旧版字段完全兼容）；
    - closing_balance = opening_balance + balance（借正贷负）。
    期初合计 / 期末合计都应 = 0（借贷平衡的必然结果），不平说明账里混进了脏凭证。
    """
    period = await gl_get_period(tenant_id, period_id)
    if period is None:
        raise ValueError("会计期间不存在")
    start_date = str(period.get("start_date") or "")
    # 期初：period 开始日之前所有已过账凭证的累计余额
    open_rows = await fetch_all(
        "SELECT l.account_id,"
        "COALESCE(SUM(l.debit_cents),0) AS debit_cents,"
        "COALESCE(SUM(l.credit_cents),0) AS credit_cents"
        " FROM gl_entry_lines l"
        " JOIN gl_entries e ON e.id=l.entry_id AND e.tenant_id=l.tenant_id"
        " WHERE l.tenant_id=? AND e.status='posted' AND e.entry_date < ?"
        " GROUP BY l.account_id",
        (int(tenant_id), start_date),
    )
    opening_by_acc: dict[int, tuple[int, int]] = {
        int(r["account_id"]): (
            int(r["debit_cents"] or 0),
            int(r["credit_cents"] or 0),
        )
        for r in open_rows
    }
    rows = await fetch_all(
        "SELECT a.id,a.code,a.name,a.type,"
        "COALESCE(SUM(l.debit_cents),0) AS debit_cents,"
        "COALESCE(SUM(l.credit_cents),0) AS credit_cents"
        " FROM gl_entry_lines l"
        " JOIN gl_entries e ON e.id=l.entry_id AND e.tenant_id=l.tenant_id"
        " JOIN gl_accounts a ON a.id=l.account_id AND a.tenant_id=l.tenant_id"
        " WHERE l.tenant_id=? AND e.period_id=? AND e.status='posted'"
        " GROUP BY a.id,a.code,a.name,a.type ORDER BY a.code",
        (int(tenant_id), int(period_id)),
    )
    meta: dict[int, dict[str, Any]] = {
        int(r["id"]): r for r in rows
    }
    # 本期无发生额但有期初余额的科目也要列出来（否则期末余额凭空消失）
    missing_ids = [aid for aid in opening_by_acc if aid not in meta]
    if missing_ids:
        ph = ",".join("?" for _ in missing_ids)
        extra = await fetch_all(
            f"SELECT id, code, name, type FROM gl_accounts WHERE tenant_id=? AND id IN ({ph})",
            (int(tenant_id), *missing_ids),
        )
        for r in extra:
            meta[int(r["id"])] = {
                "id": r["id"],
                "code": r["code"],
                "name": r["name"],
                "type": r["type"],
                "debit_cents": 0,
                "credit_cents": 0,
            }
    items = []
    total_debit = 0
    total_credit = 0
    opening_total = 0
    closing_total = 0
    for aid in sorted(meta, key=lambda i: (str(meta[i]["code"]), i)):
        r = meta[aid]
        debit = int(r.get("debit_cents") or 0)
        credit = int(r.get("credit_cents") or 0)
        od, oc = opening_by_acc.get(aid, (0, 0))
        opening = od - oc
        closing = opening + debit - credit
        total_debit += debit
        total_credit += credit
        opening_total += opening
        closing_total += closing
        items.append(
            {
                "account_id": r["id"],
                "code": r["code"],
                "name": r["name"],
                "type": r["type"],
                "normal_balance": GL_NORMAL_BALANCE.get(str(r["type"]), ""),
                "opening_balance": _money(opening),
                "debit": _money(debit),
                "credit": _money(credit),
                "balance": _money(debit - credit),
                "closing_balance": _money(closing),
                "opening_balance_cents": opening,
                "debit_cents": debit,
                "credit_cents": credit,
                "closing_balance_cents": closing,
            }
        )
    return {
        "period": period,
        "items": items,
        "opening_total": _money(opening_total),
        "opening_total_cents": opening_total,
        "total_debit": _money(total_debit),
        "total_credit": _money(total_credit),
        "total_debit_cents": total_debit,
        "total_credit_cents": total_credit,
        "closing_total": _money(closing_total),
        "closing_total_cents": closing_total,
        "balanced": total_debit == total_credit,
        "opening_balanced": opening_total == 0,
        "closing_balanced": closing_total == 0,
    }


async def gl_integrity_check(tenant_id: int) -> dict[str, Any]:
    """全量凭证平衡校验（对标 Beancount `bean-check` 的 validate_check_transaction_balances）。

    逐张已过账凭证检查「借方合计 == 贷方合计」，不平的列进 unbalanced_entries；
    再核对全部已过账发生额总借 == 总贷。草稿凭证不参与校验（仅计数展示）。
    """
    rows = await fetch_all(
        "SELECT e.id, e.entry_no, e.entry_date, e.description,"
        " COALESCE(SUM(l.debit_cents),0) AS debit_cents,"
        " COALESCE(SUM(l.credit_cents),0) AS credit_cents"
        " FROM gl_entries e LEFT JOIN gl_entry_lines l"
        " ON l.entry_id=e.id AND l.tenant_id=e.tenant_id"
        " WHERE e.tenant_id=? AND e.status='posted'"
        " GROUP BY e.id ORDER BY e.entry_date, e.id",
        (int(tenant_id),),
    )
    unbalanced: list[dict[str, Any]] = []
    total_debit = 0
    total_credit = 0
    for r in rows:
        d = int(r.get("debit_cents") or 0)
        c = int(r.get("credit_cents") or 0)
        total_debit += d
        total_credit += c
        if d != c:
            unbalanced.append(
                {
                    "entry_id": r["id"],
                    "entry_no": r["entry_no"],
                    "entry_date": r["entry_date"],
                    "description": r["description"],
                    "debit": _money(d),
                    "credit": _money(c),
                    "diff": _money(d - c),
                }
            )
    draft_rows = await fetch_all(
        "SELECT COUNT(*) AS n FROM gl_entries WHERE tenant_id=? AND status='draft'",
        (int(tenant_id),),
    )
    draft_count = int(draft_rows[0]["n"]) if draft_rows else 0
    return {
        "ok": not unbalanced and total_debit == total_credit,
        "posted_entries": len(rows),
        "draft_entries": draft_count,
        "unbalanced_count": len(unbalanced),
        "unbalanced_entries": unbalanced[:50],
        "total_debit": _money(total_debit),
        "total_credit": _money(total_credit),
        "total_debit_cents": total_debit,
        "total_credit_cents": total_credit,
        "balanced": total_debit == total_credit,
    }
