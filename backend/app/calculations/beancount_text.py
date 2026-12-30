"""Beancount 文本互操作（C1-05，对标 Beancount printer / Fava 互通）。

只做**严格子集**，保证「导出 → Fava/bean-check 能读」「Fava 风格的最小账本 → 能导进来」：
- 导出：`option operating_currency` + 每个科目一条 `open` + 每条已过账凭证一条 `transaction`
  （描述在双引号里，每条分录显式写 `金额 CNY`，借为正、贷为负）。
- 导入：只解析 `open` 与 `transaction`（`YYYY-MM-DD *|! "描述"` + 缩进分录行 `科目 金额 币种`）；
  其它指令（option/commodity/close/price/pad/balance/note/event/query/custom）跳过并在 ignored 里计数；
  省略金额的 elision、`{成本}`、`@ 价格` 等高级语法不支持 → 明确报行号；
  币种只接受 `CNY`（当前总账本位币）；每笔交易必须借 = 贷。
"""

from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

_ROOTS = {
    "asset": "Assets",
    "liability": "Liabilities",
    "equity": "Equity",
    "income": "Income",
    "expense": "Expenses",
}

_OPEN_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\s+open\s+([A-Za-z][A-Za-z0-9:-]*)")
_TXN_RE = re.compile(r'^(\d{4}-\d{2}-\d{2})\s+([*!])(?:\s+"(.*)")?\s*$')
_POSTING_RE = re.compile(r"^([A-Za-z][A-Za-z0-9:-]*)\s+(-?[\d,]+(?:\.\d+)?)\s+([A-Z]{2,10})$")


def _component(text: str) -> str:
    """科目代码 → Beancount 科目名片段（只留 [A-Za-z0-9-]，首字母大写）。"""
    s = re.sub(r"[^A-Za-z0-9-]+", "-", str(text or "")).strip("-")
    if not s:
        s = "X"
    if s[0].islower():
        s = s[0].upper() + s[1:]
    return s


def account_name(acc: dict[str, Any]) -> str:
    """我们的科目（type + code）→ Beancount 科目全名，如 asset/1001 → `Assets:1001`。"""
    root = _ROOTS.get(str(acc.get("type") or ""), "Assets")
    return f"{root}:{_component(str(acc.get('code') or acc.get('id') or 'X'))}"


def account_code_atom(name: str) -> str:
    """Beancount 科目全名 → 最后一段（对应我们科目 code 的清洗后形态）。"""
    return str(name or "").split(":")[-1]


def _yuan(cents: int) -> str:
    return f"{cents / 100:.2f}"


def export_beancount(
    accounts: list[dict[str, Any]],
    entries: list[dict[str, Any]],
    *,
    generated_at: str = "",
) -> str:
    """把科目表与已过账凭证导出为 `.beancount` 文本。

    accounts: [{id, code, name, type}]；entries: [{entry_date, description, lines: [{account_id, debit_cents, credit_cents}]}]
    """
    id2name = {int(a["id"]): account_name(a) for a in accounts}
    out: list[str] = ["; MoneyHelper GL export (beancount subset)"]
    if generated_at:
        out.append(f"; generated_at {generated_at}")
    out.append('option "operating_currency" "CNY"')
    out.append("")
    for a in accounts:
        out.append(f"1970-01-01 open {account_name(a)}")
    out.append("")
    for e in entries:
        desc = str(e.get("description") or "").replace('"', "'").replace("\n", " ")[:300]
        out.append(f'{e["entry_date"]} * "{desc}"')
        for ln in e.get("lines") or []:
            acct = id2name.get(int(ln["account_id"]), f"Equity:Unknown-{int(ln['account_id'])}")
            d = int(ln.get("debit_cents") or 0)
            c = int(ln.get("credit_cents") or 0)
            cents = d if d > 0 else -c
            out.append(f"  {acct}  {_yuan(cents)} CNY")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def _to_cents(s: str) -> int:
    try:
        d = Decimal(s.replace(",", ""))
    except (InvalidOperation, ValueError):
        raise ValueError(f"金额不是有效数字：{s!r}") from None
    if not d.is_finite():
        raise ValueError(f"金额不是有效数字：{s!r}")
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_beancount(content: str) -> dict[str, Any]:
    """解析 `.beancount` 严格子集 → {transactions, open_accounts, ignored, errors}。

    transactions[i] = {date, flag, description, line,
                       lines: [{account, debit_cents, credit_cents}], debit_cents, credit_cents}
    """
    lines = str(content or "").splitlines()
    opened: list[str] = []
    txns: list[dict[str, Any]] = []
    errors: list[str] = []
    ignored = 0
    cur: dict[str, Any] | None = None

    def _close() -> None:
        nonlocal cur
        if cur is not None:
            txns.append(cur)
            cur = None

    for no, raw in enumerate(lines, 1):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        # 交易块内的缩进行 = 分录
        if cur is not None and (line.startswith(" ") or line.startswith("\t")):
            code = stripped.split(";", 1)[0].strip()
            if not code:
                continue
            m = _POSTING_RE.match(code)
            if not m:
                errors.append(
                    f"第 {no} 行：不支持的会计分录（需「科目 金额 币种」，不支持省略金额/成本/价格注解）：{stripped[:60]}"
                )
                continue
            acct, amt_s, ccy = m.group(1), m.group(2), m.group(3)
            try:
                cents = _to_cents(amt_s)
            except ValueError as exc:
                errors.append(f"第 {no} 行：{exc}")
                continue
            if ccy != "CNY":
                errors.append(f"第 {no} 行：币种 {ccy} 不支持（当前总账本位币为 CNY）")
                continue
            if cents == 0:
                errors.append(f"第 {no} 行：分录金额不能为 0")
                continue
            cur["postings"].append((acct, cents, no))
            continue

        _close()
        m_open = _OPEN_RE.match(stripped)
        if m_open:
            opened.append(m_open.group(2))
            continue
        m_txn = _TXN_RE.match(stripped)
        if m_txn:
            d_s, flag, desc = m_txn.group(1), m_txn.group(2), m_txn.group(3) or ""
            try:
                date.fromisoformat(d_s)
            except ValueError:
                errors.append(f"第 {no} 行：日期不是有效日历日：{d_s}")
                continue
            cur = {"date": d_s, "flag": flag, "description": desc, "line": no, "postings": []}
            continue
        # option / include / plugin / price / balance / pad / commodity / close / note / event / query / custom …
        ignored += 1
    _close()

    out_txns: list[dict[str, Any]] = []
    for t in txns:
        if len(t["postings"]) < 2:
            errors.append(f"第 {t['line']} 行交易至少需要 2 条分录（实际 {len(t['postings'])} 条）")
            continue
        debit = sum(c for _, c, _ in t["postings"] if c > 0)
        credit = sum(-c for _, c, _ in t["postings"] if c < 0)
        if debit != credit:
            errors.append(
                f"第 {t['line']} 行交易借贷不平衡（{t['date']}）：借 {_yuan(debit)}，贷 {_yuan(credit)}"
            )
            continue
        out_txns.append(
            {
                "date": t["date"],
                "flag": t["flag"],
                "description": t["description"],
                "line": t["line"],
                "lines": [
                    {
                        "account": acct,
                        "debit_cents": c if c > 0 else 0,
                        "credit_cents": -c if c < 0 else 0,
                    }
                    for acct, c, _ in t["postings"]
                ],
                "debit_cents": debit,
                "credit_cents": credit,
            }
        )
    return {
        "transactions": out_txns,
        "open_accounts": opened,
        "ignored": ignored,
        "errors": errors,
    }
