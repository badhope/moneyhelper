"""AI 托管台各动作的计划生成（只读评估，不写账）。"""

from __future__ import annotations

from datetime import date
from typing import Any

from .. import db
from ..calculations.gl import to_cents
from ..db import attribution as attribution_db
from ..finance_attribution import suggest_attributions
from .catalog import _as_float


def _tax_blockers(packet: dict[str, Any]) -> list[str]:
    return [
        str(c.get("id") or "")
        for c in packet.get("checks") or []
        if c.get("status") == "blocked" and str(c.get("id") or "") != "filing_channel"
    ]


async def _invoice_accounts(
    tenant_id: int, config: dict[str, Any]
) -> dict[str, Any]:
    accounts = await db.gl_list_accounts(tenant_id)
    by_code = {
        str(a["code"]): a
        for a in accounts
        if a.get("is_active")
    }
    wanted = {
        "debit": str(config.get("debit_code") or ""),
        "tax": str(config.get("tax_code") or ""),
        "credit": str(config.get("credit_code") or ""),
    }
    picked: dict[str, Any] = {}
    for role, code in wanted.items():
        account = by_code.get(code)
        if account is None:
            raise ValueError(f"科目编码 {code or '（空）'} 不存在或已停用")
        picked[role] = account
    if picked["debit"]["type"] != "expense":
        raise ValueError(f"费用科目 {wanted['debit']} 必须是费用类")
    if picked["tax"]["type"] not in {"asset", "liability"}:
        raise ValueError(f"进项税科目 {wanted['tax']} 必须是资产或负债类")
    if picked["credit"]["type"] not in {"liability", "asset", "equity"}:
        raise ValueError(f"应付科目 {wanted['credit']} 必须是负债、资产或权益类")
    return picked


async def _invoice_post_plan(
    tenant_id: int, user_id: int, period: str, config: dict[str, Any]
) -> dict[str, Any]:
    try:
        accounts = await _invoice_accounts(tenant_id, config)
    except ValueError as exc:
        return {
            "action_key": "invoice_post",
            "decision": "blocked",
            "reason": str(exc),
            "period": period,
        }
    invoices = await db.list_invoices_for_post(period, limit=101)
    payable_numbers = await db.invoice_numbers_in_payables(
        tenant_id,
        [str(i.get("invoice_number") or "").strip() for i in invoices],
    )
    max_amount = _as_float(config.get("max_amount"), 50000.0)
    items: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for invoice in invoices[:100]:
        invoice_id = str(invoice.get("id") or "")
        invoice_no = str(invoice.get("invoice_number") or "").strip()
        day = str(invoice.get("invoice_date") or "")[:10]
        if invoice_no and invoice_no in payable_numbers:
            skipped.append(
                {
                    "invoice_id": invoice_id,
                    "reason": "采购应付已登记同一发票号，跳过避免重复入账",
                }
            )
            continue
        try:
            total_cents = to_cents(invoice.get("total_amount"))
            tax_cents = to_cents(invoice.get("tax_amount") or 0)
        except ValueError as exc:
            skipped.append({"invoice_id": invoice_id, "reason": str(exc)[:80]})
            continue
        if not day.startswith(period):
            skipped.append({"invoice_id": invoice_id, "reason": "发票日期不在当前账期"})
            continue
        if total_cents <= 0:
            skipped.append({"invoice_id": invoice_id, "reason": "价税合计必须大于 0"})
            continue
        if tax_cents > total_cents:
            skipped.append({"invoice_id": invoice_id, "reason": "税额大于价税合计"})
            continue
        items.append(
            {
                "invoice_id": invoice_id,
                "invoice_number": str(invoice.get("invoice_number") or ""),
                "invoice_date": day,
                "seller": str(invoice.get("seller") or "")[:80],
                "item": str(invoice.get("item") or "")[:120],
                "total_amount": round(total_cents / 100, 2),
                "tax_amount": round(tax_cents / 100, 2),
                "base_amount": round((total_cents - tax_cents) / 100, 2),
                "debit_account_id": int(accounts["debit"]["id"]),
                "tax_account_id": int(accounts["tax"]["id"]),
                "credit_account_id": int(accounts["credit"]["id"]),
                "debit_code": str(accounts["debit"]["code"]),
                "tax_code": str(accounts["tax"]["code"]),
                "credit_code": str(accounts["credit"]["code"]),
            }
        )

    if not items:
        reason = "当期没有待入账的已确认费用发票（可能已入账，或采购应付已登记）"
        if skipped:
            reason = "当期已确认发票的金额/日期不完整，全部跳过：" + skipped[0]["reason"]
        return {
            "action_key": "invoice_post",
            "decision": "blocked",
            "reason": reason,
            "period": period,
            "skipped": len(skipped),
            "skip_reasons": skipped[:5],
        }

    total_amount = round(
        sum(_as_float(item.get("total_amount"), 0.0) for item in items), 2
    )
    above = max_amount > 0 and total_amount > max_amount
    return {
        "action_key": "invoice_post",
        "decision": "ready",
        "period": period,
        "count": len(items),
        "amount": total_amount,
        "tax": round(sum(_as_float(i.get("tax_amount"), 0.0) for i in items), 2),
        "max_amount": max_amount,
        "pending": max(0, len(invoices) - 100),
        "skipped": len(skipped),
        "skip_reasons": skipped[:5],
        "accounts": {
            "debit": {
                "id": accounts["debit"]["id"],
                "code": accounts["debit"]["code"],
                "name": accounts["debit"]["name"],
            },
            "tax": {
                "id": accounts["tax"]["id"],
                "code": accounts["tax"]["code"],
                "name": accounts["tax"]["name"],
            },
            "credit": {
                "id": accounts["credit"]["id"],
                "code": accounts["credit"]["code"],
                "name": accounts["credit"]["name"],
            },
        },
        "items": items,
        "preview": items[:6],
        "requires_confirmation": above,
        "confirm_reason": (
            f"本批发票价税合计 ¥{total_amount:,.2f} 超过预设阈值 "
            f"¥{max_amount:,.2f}"
            if above
            else ""
        ),
    }


async def _bank_match_plan(
    tenant_id: int, period: str, config: dict[str, Any]
) -> dict[str, Any]:
    try:
        start = date.fromisoformat(f"{period}-01")
    except ValueError:
        raise ValueError("账期需为 YYYY-MM") from None
    if start.month == 12:
        end = date(start.year + 1, 1, 1)
    else:
        end = date(start.year, start.month + 1, 1)
    window_days = int(config.get("window_days", 3))
    max_amount = _as_float(config.get("max_amount"), 50000.0)
    candidates = await db.bank_match_candidates(
        tenant_id,
        start.isoformat(),
        end.isoformat(),
        window_days=window_days,
        limit=100,
    )
    items = candidates.get("items") or []
    if not items:
        return {
            "action_key": "bank_match",
            "decision": "blocked",
            "reason": (
                f"当期没有可唯一匹配的银行支出；金额/账户不符、"
                f"日期超过 {window_days} 天或候选不唯一都会跳过"
            ),
            "period": period,
            "skipped": int(candidates.get("skipped") or 0),
            "ambiguous": int(candidates.get("ambiguous") or 0),
            "window_days": window_days,
        }
    total_amount = round(
        sum(abs(_as_float(item.get("amount"), 0.0)) for item in items), 2
    )
    above = max_amount > 0 and total_amount > max_amount
    return {
        "action_key": "bank_match",
        "decision": "ready",
        "period": period,
        "count": len(items),
        "amount": total_amount,
        "max_amount": max_amount,
        "window_days": window_days,
        "pending": int(candidates.get("pending") or 0),
        "skipped": int(candidates.get("skipped") or 0),
        "ambiguous": int(candidates.get("ambiguous") or 0),
        "items": items,
        "preview": items[:6],
        "requires_confirmation": above,
        "confirm_reason": (
            f"本批待匹配金额合计 ¥{total_amount:,.2f} 超过预设阈值 "
            f"¥{max_amount:,.2f}"
            if above
            else ""
        ),
    }


async def _attribution_plan(
    tenant_id: int, user_id: int, period: str, config: dict[str, Any]
) -> dict[str, Any]:
    rows = await db.list_transactions_by_month(period)
    confirmations = await attribution_db.list_confirmations(tenant_id, user_id)
    rules = await attribution_db.list_rules(
        tenant_id, user_id, enabled_only=True
    )
    suggested = suggest_attributions(
        rows, confirmations, limit=100, custom_rules=rules
    )
    min_confidence = _as_float(config.get("min_confidence"), 0.7)
    max_amount = _as_float(config.get("max_amount"), 10000.0)

    items: list[dict[str, Any]] = []
    for row in suggested.get("transactions") or []:
        candidate = row.get("candidate") or {}
        source = str(candidate.get("source") or "")
        category = str(candidate.get("category") or "")
        confidence = _as_float(candidate.get("confidence"), 0.0)
        # 只自动确认规则命中。历史同类最多 0.78，仍可能是“同一商户、不同用途”，
        # 不能因为出现过两次就替用户改账。
        if source not in {"custom_rule", "rule"}:
            continue
        if not category or confidence + 1e-9 < min_confidence:
            continue
        items.append(
            {
                "transaction_id": int(row["transaction_id"]),
                "date": str(row.get("date") or ""),
                "item": str(row.get("item") or "")[:80],
                "amount": round(_as_float(row.get("amount"), 0.0), 2),
                "current_category": str(row.get("current_category") or ""),
                "category": category,
                "source": source,
                "confidence": round(confidence, 4),
                "rule_id": str(candidate.get("rule_id") or ""),
                "matched": [
                    str(x)[:24] for x in (candidate.get("matched") or []) if str(x)
                ][:5],
                "reason": str(candidate.get("reason") or "")[:160],
            }
        )

    if not items:
        return {
            "action_key": "attribution_confirm",
            "decision": "blocked",
            "reason": (
                f"当期没有达到置信度 {min_confidence:.2f} 的规则候选；"
                "历史同类不会自动确认"
            ),
            "period": period,
            "pending": int(suggested.get("pending") or 0),
            "min_confidence": min_confidence,
        }

    total_amount = round(
        sum(abs(_as_float(item.get("amount"), 0.0)) for item in items), 2
    )
    above = max_amount > 0 and total_amount > max_amount
    source_counts: dict[str, int] = {}
    for item in items:
        source_counts[item["source"]] = source_counts.get(item["source"], 0) + 1

    return {
        "action_key": "attribution_confirm",
        "decision": "ready",
        "period": period,
        "count": len(items),
        "pending": int(suggested.get("pending") or 0),
        "skipped": max(0, int(suggested.get("pending") or 0) - len(items)),
        "amount": total_amount,
        "max_amount": max_amount,
        "min_confidence": min_confidence,
        "source_counts": source_counts,
        "items": items,
        "preview": items[:6],
        "requires_confirmation": above,
        "confirm_reason": (
            f"本批待确认金额合计 ¥{total_amount:,.2f} 超过预设阈值 "
            f"¥{max_amount:,.2f}"
            if above
            else ""
        ),
    }


async def _month_end_plan(period: str) -> dict[str, Any]:
    return {
        "action_key": "month_end_close",
        "decision": "ready",
        "period": period,
        "steps": ["月度自动结账", "关账状态快照"],
        "requires_confirmation": False,
        "confirm_reason": "",
    }
