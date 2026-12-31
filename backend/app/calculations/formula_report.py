"""同比/环比公式报表设计器（ERP #4）：安全公式求值、报表行派生、期间对比。

纯函数模块，不直接读写库：
- `parse_formula(expr)`：只允许数字、标识符（含中文）、+ - * / ( )；
  不使用 eval，非法字符/括号不配对/语法错误一律 ValueError；
- `evaluate_formula(expr, variables)`：Decimal 精度求值，变量缺失/除零报可读错误；
- `evaluate_report(rows, variables)`：逐行求值，前一行结果可按 key 作为后续变量引用；
- `compare_rows(current, previous)`：按 key 合并，给出 delta / pct（上期为 0 时 pct=None）；
- `statement_variables(statement)`：把三表 JSON 一期字段拍平成 revenue/assets/... 变量。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

_TOKEN_CHARS = set("+-*/()")


def _tokenize(expr: str) -> list[str]:
    s = str(expr or "").strip()
    if not s:
        raise ValueError("公式不能为空")
    tokens: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch.isspace():
            i += 1
            continue
        if ch in _TOKEN_CHARS:
            tokens.append(ch)
            i += 1
            continue
        if ch.isdigit() or ch == ".":
            j = i
            dot = False
            while j < n and (s[j].isdigit() or (s[j] == "." and not dot)):
                if s[j] == ".":
                    dot = True
                j += 1
            part = s[i:j]
            if part == ".":
                raise ValueError(f"公式数字格式错误：{part}")
            tokens.append(part)
            i = j
            continue
        if ch.isalpha() or ch == "_" or ord(ch) > 127:
            j = i
            while j < n and (
                s[j].isalnum() or s[j] in "_." or (ord(s[j]) > 127 and s[j] not in "（）＋－＊／")
            ):
                j += 1
            tokens.append(s[i:j])
            i = j
            continue
        if ch in "（":
            tokens.append("(")
            i += 1
            continue
        if ch in "）":
            tokens.append(")")
            i += 1
            continue
        raise ValueError(f"公式包含非法字符：{ch}")
    return tokens


class _Parser:
    def __init__(self, tokens: list[str], variables: dict[str, Any]) -> None:
        self.toks = tokens
        self.i = 0
        self.vars = {str(k): v for k, v in (variables or {}).items()}

    def _peek(self) -> str | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def _take(self) -> str:
        tok = self.toks[self.i]
        self.i += 1
        return tok

    def parse(self) -> Decimal:
        val = self._expr()
        if self._peek() is not None:
            raise ValueError(f"公式末尾有多余内容：{self._peek()}")
        return val

    def _expr(self) -> Decimal:
        val = self._term()
        while self._peek() in ("+", "-"):
            op = self._take()
            rhs = self._term()
            val = val + rhs if op == "+" else val - rhs
        return val

    def _term(self) -> Decimal:
        val = self._unary()
        while self._peek() in ("*", "/"):
            op = self._take()
            rhs = self._unary()
            if op == "*":
                val = val * rhs
            else:
                if rhs == 0:
                    raise ValueError("公式除数为 0")
                val = val / rhs
        return val

    def _unary(self) -> Decimal:
        if self._peek() in ("+", "-"):
            op = self._take()
            val = self._unary()
            return val if op == "+" else -val
        return self._primary()

    def _primary(self) -> Decimal:
        tok = self._peek()
        if tok is None:
            raise ValueError("公式不完整")
        if tok == "(":
            self._take()
            val = self._expr()
            if self._peek() != ")":
                raise ValueError("公式括号不配对")
            self._take()
            return val
        if tok == ")":
            raise ValueError("公式括号不配对")
        self._take()
        try:
            return Decimal(tok)
        except InvalidOperation:
            if tok in self.vars:
                v = self.vars[tok]
                if v is None or v == "":
                    raise ValueError(f"变量 {tok} 没有数值") from None
                try:
                    return Decimal(str(v))
                except InvalidOperation:
                    raise ValueError(f"变量 {tok} 不是数字") from None
            raise ValueError(f"未知变量：{tok}") from None


def validate_formula(expr: str) -> None:
    """只做语法/字符校验（不要求变量存在）。"""
    toks = _tokenize(expr)
    depth = 0
    prev: str | None = None
    expect_operand = True
    for tok in toks:
        if tok == "(":
            if not expect_operand:
                raise ValueError("公式括号前缺少运算符")
            depth += 1
            expect_operand = True
        elif tok == ")":
            if expect_operand:
                raise ValueError("公式括号内缺少内容")
            depth -= 1
            if depth < 0:
                raise ValueError("公式括号不配对")
            expect_operand = False
        elif tok in "+-*/":
            if tok in "+-" and expect_operand:
                prev = tok
                continue
            if expect_operand:
                raise ValueError("公式运算符位置错误")
            expect_operand = True
        else:
            if not expect_operand:
                raise ValueError("公式缺少运算符")
            expect_operand = False
        prev = tok
    if depth != 0:
        raise ValueError("公式括号不配对")
    if expect_operand:
        raise ValueError("公式不完整")
    _ = prev


def evaluate_formula(expr: str, variables: dict[str, Any] | None = None) -> float:
    toks = _tokenize(expr)
    val = _Parser(toks, variables or {}).parse()
    return float(round(val, 6))


def evaluate_report(
    rows: list[dict[str, Any]], variables: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    if not isinstance(rows, list) or not rows:
        raise ValueError("公式报表至少需要一行")
    base_vars: dict[str, Any] = {str(k): v for k, v in (variables or {}).items()}
    seen_keys: set[str] = set()
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"第 {idx + 1} 行格式错误")
        label = str(row.get("label") or "").strip()
        if not label:
            raise ValueError(f"第 {idx + 1} 行缺少 label")
        key = str(row.get("key") or label).strip()
        if key in seen_keys:
            raise ValueError(f"行 key 重复：{key}")
        seen_keys.add(key)
        formula = str(row.get("formula") or "")
        try:
            value = evaluate_formula(formula, base_vars)
        except ValueError as exc:
            raise ValueError(f"「{label}」公式错误：{exc}") from None
        base_vars[key] = value
        out.append(
            {
                "key": key,
                "label": label,
                "formula": formula,
                "unit": str(row.get("unit") or ""),
                "value": value,
            }
        )
    return out


def compare_rows(
    current: list[dict[str, Any]], previous: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    prev_map = {str(r.get("key")): r for r in (previous or [])}
    out: list[dict[str, Any]] = []
    for r in current:
        key = str(r.get("key"))
        cur = float(r.get("value") or 0)
        prev_row = prev_map.get(key)
        if prev_row is None:
            out.append({**r, "previous": None, "delta": None, "pct": None})
            continue
        prev = float(prev_row.get("value") or 0)
        delta = round(cur - prev, 6)
        pct = round(delta / prev * 100, 4) if prev != 0 else None
        out.append({**r, "previous": prev, "delta": delta, "pct": pct})
    return out


def statement_variables(statement: dict[str, Any] | None) -> dict[str, float]:
    """把 `statements_from_trial_balance` 的一期数据拍平成公式变量（全是 float）。"""
    st = statement or {}
    bs = st.get("balance_sheet") or {}
    inc = st.get("income_statement") or {}
    out: dict[str, float] = {}
    for k, v in {**bs, **inc}.items():
        try:
            out[str(k)] = float(v or 0)
        except (TypeError, ValueError):
            continue
    out.setdefault("revenue", 0.0)
    out.setdefault("expenses", 0.0)
    out.setdefault("net_profit", 0.0)
    out.setdefault("total_assets", 0.0)
    out.setdefault("total_liabilities", 0.0)
    out.setdefault("total_equity", 0.0)
    return out


def period_offset_label(year: int, month: int, compare: str) -> tuple[int, int]:
    """按对比口径返回上一期 (year, month)：yoy -12 月，mom -1 月，qoq -3 月。"""
    if compare == "yoy":
        months = 12
    elif compare == "qoq":
        months = 3
    elif compare == "mom":
        months = 1
    else:
        raise ValueError("compare 只能是 yoy / mom / qoq")
    total = year * 12 + (month - 1) - months
    return total // 12, total % 12 + 1
