"""总账 ↔ `.beancount` 导入导出（C1-05，与 Fava 互通）。

- 导出：已过账凭证 → `.beancount`（`export_beancount`）；
- 导入：解析 `.beancount` 严格子集 → 校验科目存在 / 期间可用 / 借贷平衡 → 生成**草稿凭证**
  （绝不直接过账；过账仍走 `/api/gl/entries/{id}/post`，保持职责分离）。
入参/格式问题统一 ValueError 或返回 `{ok: False, errors: [...]}`，绝不半截写入。
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from ..calculations.beancount_text import (
    _component,
    export_beancount,
    parse_beancount,
)
from ..tz import now_cn_iso
from ._core import fetch_all
from .gl_accounts import _open_period_for_date, gl_list_accounts
from .gl_entries_write import gl_create_entry


async def gl_export_beancount(tenant_id: int) -> dict[str, Any]:
    accounts = await gl_list_accounts(tenant_id)
    entries = await fetch_all(
        "SELECT id, entry_no, entry_date, description FROM gl_entries"
        " WHERE tenant_id=? AND status='posted' ORDER BY entry_date, id",
        (int(tenant_id),),
    )
    lines = await fetch_all(
        "SELECT entry_id, account_id, debit_cents, credit_cents FROM gl_entry_lines"
        " WHERE tenant_id=? ORDER BY entry_id, line_no",
        (int(tenant_id),),
    )
    by_entry: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for ln in lines:
        by_entry[int(ln["entry_id"])].append(dict(ln))
    out_entries = []
    for e in entries:
        d = dict(e)
        d["lines"] = by_entry.get(int(d["id"]), [])
        out_entries.append(d)
    content = export_beancount(accounts, out_entries, generated_at=now_cn_iso())
    return {
        "ok": True,
        "content": content,
        "accounts": len(accounts),
        "transactions": len(out_entries),
        "posted_entries": len(out_entries),
    }


async def gl_import_beancount(
    tenant_id: int,
    content: str,
    *,
    dry_run: bool = True,
    created_by: int | None = None,
) -> dict[str, Any]:
    parsed = parse_beancount(content)
    errors: list[str] = list(parsed["errors"])
    txns = parsed["transactions"]
    if not errors and not txns:
        errors.append("没有找到任何交易（需形如 `2026-11-15 * \"描述\"` 后跟至少两条 `科目 金额 CNY` 分录）")

    accounts = await gl_list_accounts(tenant_id)
    by_atom: dict[str, dict[str, Any]] = {}
    for a in accounts:
        raw = str(a.get("code") or "")
        by_atom[_component(raw)] = a
        by_atom[raw] = a

    resolved: list[dict[str, Any]] = []
    for t in txns:
        entry_lines: list[dict[str, Any]] = []
        ok = True
        for ln in t["lines"]:
            atom = ln["account"].split(":")[-1]
            acct = by_atom.get(atom) or by_atom.get(_component(atom)) or by_atom.get(atom.upper())
            if acct is None:
                errors.append(
                    f"第 {t['line']} 行交易引用的科目 {ln['account']} 总账里没有"
                    f"（需先建 code={atom} 的科目）"
                )
                ok = False
                continue
            if not acct.get("is_active", 1):
                errors.append(f"第 {t['line']} 行交易引用的科目 {ln['account']} 已停用")
                ok = False
                continue
            entry_lines.append(
                {
                    "account_id": int(acct["id"]),
                    "debit": ln["debit_cents"] / 100,
                    "credit": ln["credit_cents"] / 100,
                    "memo": "beancount import",
                }
            )
        if not ok:
            continue
        # 期间预检（只读）：所有交易日期都必须落在已打开期间，避免导一半失败
        try:
            await _open_period_for_date(tenant_id, t["date"])
        except ValueError as exc:
            errors.append(f"第 {t['line']} 行交易（{t['date']}）：{exc}")
            continue
        resolved.append({"date": t["date"], "description": t["description"], "lines": entry_lines})

    if errors:
        return {"ok": False, "errors": errors[:50], "total_errors": len(errors)}

    preview = [
        {
            "date": r["date"],
            "description": r["description"],
            "lines": [
                {
                    "account_id": ln["account_id"],
                    "debit": ln["debit"],
                    "credit": ln["credit"],
                }
                for ln in r["lines"]
            ],
        }
        for r in resolved
    ]
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "count": len(preview),
            "transactions": preview,
            "ignored_directives": parsed["ignored"],
        }

    created: list[dict[str, Any]] = []
    try:
        for r in resolved:
            entry = await gl_create_entry(
                tenant_id,
                r["date"],
                r["description"] or "beancount 导入",
                r["lines"],
                created_by,
            )
            created.append(
                {"id": entry["id"], "entry_no": entry.get("entry_no"), "entry_date": entry["entry_date"]}
            )
    except ValueError as exc:
        # 预检后仍失败（如期间刚好被关）：如实报告已建草稿数与原因，由用户决定删除重来
        return {
            "ok": False,
            "error": str(exc),
            "created": created,
            "errors": [f"写入第 {len(created) + 1} 笔时失败：{exc}"],
        }
    return {"ok": True, "dry_run": False, "count": len(created), "entries": created}
