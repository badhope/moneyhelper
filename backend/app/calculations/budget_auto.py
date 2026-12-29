"""自动预算（对标 Firefly III AutoBudget 的 reset / rollover / adjusted 三种模式）。

Firefly III：预算上挂 `auto_budget_type` + `auto_budget_amount` + 周期，周期开始日自动
生成该周期的 BudgetLimit：
- reset    → 直接按设定金额重建；
- rollover → 把上周期没花完的钱结转到本周期（上限就是结转，不惩罚，也不补）；
- adjusted → 按「上周期限额 + 设定金额 + 上周期实际支出（负数）」算可用额：
             可用额 ≥ 设定金额 → 用可用额；0 ≤ 可用额 < 设定金额 → 用可用额；
             可用额 < 0 → 回落（Firefly 会写成 1，我们回落到设定金额，更直观）。

我们的预算按自然月（budgets.month = YYYY-MM）存，因此这里只做 monthly 周期：
上述公式作用在「上一月 → 本月」。
"""

from __future__ import annotations

AUTO_MODES = ("reset", "rollover", "adjusted")


def compute_next_budget(
    mode: str,
    amount: float,
    prev_budget: float | None = None,
    prev_spent: float = 0.0,
) -> float:
    """计算本月应生成的预算金额（元，>=0）。

    prev_budget 为 None 表示上月没有该分类的预算（新规则首月）；此时直接按 amount。
    prev_spent 为上个月该分类的实际支出（正数，元）。
    """
    try:
        amt = float(amount or 0)
    except (TypeError, ValueError):
        return 0.0
    if amt <= 0:
        return 0.0
    if mode not in AUTO_MODES or prev_budget is None:
        return round(amt, 2)
    try:
        prev = float(prev_budget)
        spent = float(prev_spent or 0)
    except (TypeError, ValueError):
        prev, spent = 0.0, 0.0
    left = prev - spent  # 上月结余（可为负）
    if mode == "reset":
        return round(amt, 2)
    if mode == "rollover":
        return round(amt + left, 2) if left > 0 else round(amt, 2)
    # adjusted：上周期限额 + 设定金额 − 上周期支出
    available = prev + amt - spent
    if available < 0:
        return round(amt, 2)
    return round(available, 2)