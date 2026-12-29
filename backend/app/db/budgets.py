"""预算域：月度预算设置与用量统计。"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from ._core import (
    NON_CONSUMPTION_CATEGORIES,
    fetch_all,
    write_txn,
)
from .tenant import current_user_id

# --------------------------------------------------------------------------
# 预算（budgets：month + category → amount；__total 为总预算）
# --------------------------------------------------------------------------


async def list_budgets(month: str) -> list[dict[str, Any]]:
    """当前租户在指定月份的预算。"""
    from .tenant import current_user_id

    return await fetch_all(
        "SELECT month, category, amount FROM budgets WHERE user_id=? AND month=? ORDER BY category",
        (current_user_id(), month),
    )


async def budget_usage(month: str) -> dict[str, Any]:
    """当月预算使用情况：与 /api/budgets 返回的 usage 字段同源。

    返回：
    - total_budget / total_spent / total_pct / over / left / left_daily / days_left
    - categories: [{category, budget, spent, pct, over}]
    """

    rows = await list_budgets(month)
    spent_by_cat = await month_expense_by_category(month)
    for cat in NON_CONSUMPTION_CATEGORIES:
        spent_by_cat.pop(cat, None)
    total_spent = round(sum(spent_by_cat.values()), 2)
    total_budget = next((r["amount"] for r in rows if r["category"] == "__total"), 0.0)

    cat_usage = []
    for r in rows:
        key = r["category"]
        if key == "__total":
            continue
        budget = float(r["amount"] or 0)
        spent = round(spent_by_cat.get(key, 0.0), 2)
        cat_usage.append(
            {
                "category": "总预算" if key == "__total" else key,
                "budget": budget,
                "spent": spent,
                "pct": round(spent / budget * 100, 1) if budget else 0,
                "over": spent > budget,
            }
        )

    total_pct = round(total_spent / total_budget * 100, 1) if total_budget else 0
    now = datetime.now().astimezone()
    next_month = datetime(
        now.year + (now.month == 12), (now.month % 12) + 1, 1, tzinfo=now.tzinfo
    )
    days_left = max(
        1, (next_month - now.replace(hour=0, minute=0, second=0, microsecond=0)).days
    )
    left_daily = (
        round((total_budget - total_spent) / days_left, 2) if total_budget else 0.0
    )

    return {
        "total_budget": total_budget,
        "total_spent": total_spent,
        "total_pct": total_pct,
        "over": total_budget > 0 and total_spent > total_budget,
        "left": round(total_budget - total_spent, 2),
        "left_daily": left_daily,
        "days_left": days_left,
        "categories": cat_usage,
    }


async def total_cash() -> float:
    """活期现金总额：position 中 kind='现金' 的行 shares*last 求和（无现金行返回 0）。

    注意：这只是活期头寸，不含投资/股票/基金市值。
    """
    rows = await fetch_all(
        "SELECT SUM(shares * last) AS cash FROM positions"
        " WHERE user_id=? AND kind = '现金'",
        (current_user_id(),),
    )
    return float((rows[0].get("cash") or 0) if rows else 0.0)


async def save_budgets(month: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    """整月替换式保存：先删该月旧预算，再写入新列表。

    同月重复分类取最后一项（主键 (month,category) 不允许重复）；
    任一语句失败整体回滚，避免 DELETE 已执行而 INSERT 未完成的半截状态。
    """
    if not isinstance(month, str) or not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ValueError(f"budget month 格式非法: {month!r}，应为 YYYY-MM")
    from .tenant import current_user_id

    seen: dict[str, float] = {}
    for it in items:
        cat = str(it.get("category", "")).strip() or "__total"
        amt = float(it.get("amount", 0) or 0)
        if amt <= 0:
            continue
        seen[cat[:40]] = amt
    uid = current_user_id()
    # 连接是 autocommit，裸 commit/rollback 是空操作：DELETE 会先落地，
    # 后续 INSERT 失败就留下"旧预算已删、新预算没写"的半截状态。
    async with write_txn() as conn:
        await conn.execute("DELETE FROM budgets WHERE user_id=? AND month=?", (uid, month))
        for cat, amt in seen.items():
            await conn.execute(
                "INSERT INTO budgets(user_id,month,category,amount) VALUES(?,?,?,?)",
                (uid, month, cat, amt),
            )
    return {"ok": True, "month": month, "count": len(seen)}


async def month_expense_by_category(month: str) -> dict[str, float]:
    """当月支出按分类汇总（amount<0 视为支出，取绝对值）。"""
    rows = await fetch_all(
        "SELECT category, SUM(-amount) AS spent FROM transactions"
        " WHERE user_id=? AND date LIKE ? AND amount < 0 GROUP BY category",
        (current_user_id(), f"{month}%"),
    )
    return {r["category"]: float(r["spent"] or 0) for r in rows}


# --------------------------------------------------------------------------
# 自动预算（budget_autobudgets，对标 Firefly III AutoBudget）：每月打开预算时自动补缺
# --------------------------------------------------------------------------

AUTO_BUDGET_MODES = ("reset", "rollover", "adjusted")
MAX_AUTOBUDGETS = 30


async def list_autobudgets() -> list[dict[str, Any]]:
    """当前用户的自动预算规则。"""
    rows = await fetch_all(
        "SELECT category, mode, amount, enabled, created_at, updated_at FROM budget_autobudgets"
        " WHERE user_id=? ORDER BY category",
        (current_user_id(),),
    )
    return [{**dict(r), "enabled": bool(r.get("enabled"))} for r in rows]


async def save_autobudgets(items: list[dict[str, Any]]) -> dict[str, Any]:
    """整表替换式保存自动预算规则（校验失败抛 ValueError；同一事务内删旧写新）。"""
    from ..calculations.budget_auto import AUTO_MODES
    from ..timeutil import now_iso

    seen: dict[str, dict[str, Any]] = {}
    for it in items:
        if not isinstance(it, dict):
            raise ValueError("规则需为对象")
        cat = str(it.get("category") or "").strip()[:40]
        if not cat:
            raise ValueError("规则缺少分类（总预算用 __total）")
        mode = str(it.get("mode") or "reset").strip().lower()
        if mode not in AUTO_MODES:
            raise ValueError(f"不支持的自动预算模式：{mode}")
        try:
            amt = float(it.get("amount") or 0)
        except (TypeError, ValueError):
            raise ValueError("金额必须是数字") from None
        if not (amt > 0):
            raise ValueError("金额必须大于 0")
        enabled = it.get("enabled", True)
        if isinstance(enabled, str):
            enabled = enabled.strip().lower() in {"1", "true", "yes", "on"}
        seen[cat] = {
            "category": cat,
            "mode": mode,
            "amount": round(amt, 2),
            "enabled": 1 if enabled else 0,
        }
    if len(seen) > MAX_AUTOBUDGETS:
        raise ValueError(f"自动预算规则最多 {MAX_AUTOBUDGETS} 条")
    uid = current_user_id()
    now = now_iso()
    async with write_txn() as conn:
        await conn.execute("DELETE FROM budget_autobudgets WHERE user_id=?", (uid,))
        for r in seen.values():
            await conn.execute(
                "INSERT INTO budget_autobudgets(user_id,category,mode,amount,enabled,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?)",
                (uid, r["category"], r["mode"], r["amount"], r["enabled"], now, now),
            )
    return {"ok": True, "count": len(seen)}


async def generate_autobudgets(month: str) -> dict[str, Any]:
    """按自动预算规则为 month 生成「还没设置过」的预算行（对标 Firefly AutoBudget）。

    - 只补缺口：某分类在该月已有预算（手工或之前生成）就不动；
    - reset → 设定金额；rollover → 上月结余带入；adjusted → 按上月限额 + 设定金额 − 上月支出；
    - 上月没有该分类预算时，直接按设定金额（新规则首月）。
    返回 {"created": n, "items": [{category, amount, mode}]}。
    """
    from ..calculations.baseline import shift_month
    from ..calculations.budget_auto import compute_next_budget

    rules = [r for r in await list_autobudgets() if r["enabled"] and float(r["amount"] or 0) > 0]
    if not rules:
        return {"created": 0, "items": []}
    existing = {r["category"] for r in await list_budgets(month)}
    prev_month = shift_month(month, -1)
    prev_budgets = {r["category"]: float(r["amount"] or 0) for r in await list_budgets(prev_month)}
    spent_by_cat = await month_expense_by_category(prev_month)
    for cat in NON_CONSUMPTION_CATEGORIES:
        spent_by_cat.pop(cat, None)
    prev_total_spent = round(sum(spent_by_cat.values()), 2)

    uid = current_user_id()
    created: list[dict[str, Any]] = []
    async with write_txn() as conn:
        for rule in rules:
            cat = rule["category"]
            if cat in existing:
                continue
            prev_budget = prev_budgets.get(cat)
            prev_spent = prev_total_spent if cat == "__total" else spent_by_cat.get(cat, 0.0)
            amt = compute_next_budget(rule["mode"], rule["amount"], prev_budget, prev_spent)
            if amt <= 0:
                continue
            await conn.execute(
                "INSERT INTO budgets(user_id,month,category,amount) VALUES(?,?,?,?)"
                " ON CONFLICT(user_id,month,category) DO NOTHING",
                (uid, month, cat, amt),
            )
            created.append({"category": cat, "amount": amt, "mode": rule["mode"]})
    return {"created": len(created), "items": created}


async def month_cashflow(month: str, essential_categories: list[str] | None = None) -> dict[str, Any]:
    """当月现金流聚合（SQL GROUP BY，不把明细拉到 Python 侧再算）。

    这是 M5.3「后端预聚合」的落点：账本超过十万行时，原先
    `list_transactions()` + Python 过滤会把整库搬进内存，单次 /api/dashboard
    要几百毫秒并且随行数线性增长。现在只返回几个聚合数字。

    返回 income / expense / net / savings_rate / by_category（前 6 大）/ essential。
    """
    uid = current_user_id()
    prefix = f"{month}%"
    totals = await fetch_all(
        "SELECT"
        " SUM(CASE WHEN amount > 0 THEN amount ELSE 0 END) AS income,"
        " SUM(CASE WHEN amount < 0 THEN -amount ELSE 0 END) AS expense"
        " FROM transactions WHERE user_id=? AND date LIKE ?",
        (uid, prefix),
    )
    row = totals[0] if totals else {}
    income = float(row.get("income") or 0)
    expense = float(row.get("expense") or 0)

    cat_rows = await fetch_all(
        "SELECT category, SUM(-amount) AS spent FROM transactions"
        " WHERE user_id=? AND date LIKE ? AND amount < 0"
        " GROUP BY category ORDER BY spent DESC LIMIT 6",
        (uid, prefix),
    )
    by_category = [
        {"category": str(r["category"]), "amount": round(float(r["spent"] or 0), 2)}
        for r in cat_rows
    ]

    essential = 0.0
    cats = [c.strip() for c in (essential_categories or []) if c.strip()]
    if cats:
        marks = ",".join("?" for _ in cats)
        ess_rows = await fetch_all(
            f"SELECT SUM(-amount) AS spent FROM transactions"
            f" WHERE user_id=? AND date LIKE ? AND amount < 0 AND category IN ({marks})",
            (uid, prefix, *cats),
        )
        essential = float((ess_rows[0] if ess_rows else {}).get("spent") or 0)

    return {
        "month": month,
        "income": round(income, 2),
        "expense": round(expense, 2),
        "net": round(income - expense, 2),
        "savings_rate": round((income - expense) / income * 100, 1) if income else 0.0,
        "by_category": by_category,
        "essential": round(essential, 2),
    }


async def income_baseline(month: str, months: int = 12) -> dict[str, Any]:
    """近 N 个自然月（含当月）有流水月份的月均收入（SQL 聚合一次，不拉明细）。

    口径与纯函数 `calculations.baseline.income_baseline` 一致；返回值里
    source="ledger" 时调用方用它作统一「月收入」，否则回退 settings.monthly_income。
    """
    from ..calculations.baseline import income_baseline as _income_baseline
    from ..calculations.baseline import shift_month

    safe = max(1, int(months))
    start = shift_month(month, -(safe - 1))
    rows = await fetch_all(
        "SELECT substr(date,1,7) AS month,"
        " SUM(CASE WHEN amount > 0 THEN amount ELSE 0 END) AS income,"
        " COUNT(*) AS count"
        " FROM transactions WHERE user_id=? AND substr(date,1,7)>=? AND substr(date,1,7)<=?"
        " GROUP BY month",
        (current_user_id(), start, month),
    )
    return _income_baseline([dict(r) for r in rows], month, safe)


async def essential_baseline(
    month: str, essential_categories: list[str] | None = None, months: int = 3
) -> dict[str, Any]:
    """近 N 个自然月（含当月）有流水月份的必要支出月均（SQL 聚合一次）。

    应急金月数的分母用这个月均值，不再用「当月必要支出」（月初数据不全时月数虚高）。
    """
    from ..calculations.baseline import essential_baseline as _essential_baseline
    from ..calculations.baseline import shift_month

    safe = max(1, int(months))
    cats = [str(c).strip() for c in (essential_categories or []) if str(c).strip()]
    if not cats:
        return _essential_baseline([], month, safe)
    start = shift_month(month, -(safe - 1))
    marks = ",".join("?" for _ in cats)
    rows = await fetch_all(
        "SELECT substr(date,1,7) AS month,"
        f" SUM(CASE WHEN amount < 0 AND category IN ({marks}) THEN -amount ELSE 0 END) AS essential,"
        " COUNT(*) AS count"
        " FROM transactions WHERE user_id=? AND substr(date,1,7)>=? AND substr(date,1,7)<=?"
        " GROUP BY month",
        (*cats, current_user_id(), start, month),
    )
    return _essential_baseline([dict(r) for r in rows], month, safe)


async def count_transactions() -> int:
    """当前租户流水总条数（分页展示用，避免为了显示总数而拉全表）。"""
    rows = await fetch_all("SELECT COUNT(*) AS n FROM transactions WHERE user_id=?", (current_user_id(),))
    return int((rows[0] if rows else {}).get("n") or 0)
