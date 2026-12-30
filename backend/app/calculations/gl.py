"""复式总账纯计算：金额转分、逐行校验、借贷平衡。

不碰数据库/网络，便于单测。金额统一用整数分，避免浮点累计误差；
输入允许字符串/数字，统一按 Decimal(str) + ROUND_HALF_UP 到分。
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

GL_ACCOUNT_TYPES = ("asset", "liability", "equity", "income", "expense")
GL_NORMAL_BALANCE = {
    "asset": "debit",
    "expense": "debit",
    "liability": "credit",
    "equity": "credit",
    "income": "credit",
}


def to_cents(value: Any) -> int:
    """把金额转成整数分；拒绝空值、非数字、NaN/Inf 和负数。"""
    if value is None or value == "":
        raise ValueError("金额不能为空")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"金额不是有效数字：{value!r}") from None
    if not amount.is_finite():
        raise ValueError("金额不能是 NaN 或无穷")
    if amount < 0:
        raise ValueError("借方/贷方金额不能为负")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def line_totals(lines: Any) -> tuple[int, int]:
    """校验分录行并返回 (借方分, 贷方分)。

    每行必须且只能有借方或贷方之一大于 0；行数至少 2；总额不能为 0。
    """
    if not isinstance(lines, list) or len(lines) < 2:
        raise ValueError("凭证至少需要 2 条分录行")
    debit_total = 0
    credit_total = 0
    for idx, line in enumerate(lines, 1):
        if not isinstance(line, dict):
            raise ValueError(f"第 {idx} 行必须是对象")
        debit = to_cents(line.get("debit", 0))
        credit = to_cents(line.get("credit", 0))
        if (debit > 0) == (credit > 0):
            raise ValueError(f"第 {idx} 行必须且只能填写借方或贷方")
        debit_total += debit
        credit_total += credit
    if debit_total == 0 and credit_total == 0:
        raise ValueError("凭证金额不能为 0")
    return debit_total, credit_total


def assert_balanced(lines: Any) -> int:
    """校验借贷平衡，返回平衡后的借方分。"""
    debit, credit = line_totals(lines)
    if debit != credit:
        raise ValueError(
            f"借贷不平衡：借方 {debit / 100:.2f}，贷方 {credit / 100:.2f}"
        )
    return debit


def to_signed_cents(value: Any) -> int:
    """有符号金额 → 整数分（允许负数；空/NaN/Inf/非数字拒绝）。

    余额断言用（贷方余额科目在「借正贷负」口径下是负数）——`to_cents` 只收非负，
    凭证行金额校验仍用 `to_cents`，这里单独给余额断言用。
    """
    if value is None or value == "":
        raise ValueError("金额不能为空")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"金额不是有效数字：{value!r}") from None
    if not amount.is_finite():
        raise ValueError("金额不能是 NaN 或无穷")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def balance_tolerance_cents(expected: Any, override: Any = None) -> int:
    """余额断言容差（分）。学 Beancount：默认按期望金额的小数位推——
    `tolerance = 10^(-小数位)` 元（× tolerance_multiplier 0.5 × 2 = 1），
    即 700.00 → 1 分、700.0 → 10 分、700 → 100 分；显式 override（元，≥0）则用它。
    """
    if override is not None and override != "":
        ov = Decimal(str(override))
        if not ov.is_finite() or ov < 0:
            raise ValueError("容差不能为负或非数字")
        return int((ov * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    text = str(expected).strip()
    # 科学计数法（如 1e3）按 0 位小数处理；普通小数按小数点后位数
    if "e" in text.lower():
        places = 0
    elif "." in text:
        # 按「写出来的小数位」算（700.0 → 1 位 → 0.1 元；700.00 → 2 位 → 0.01 元）
        places = len(text.split(".", 1)[1])
    else:
        places = 0
    if places >= 2:
        return 0 if places > 2 else 1
    return 100 // (10 ** places)
