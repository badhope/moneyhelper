"""账单 CSV 解析与列映射：解析常见平台导出格式（微信/支付宝/银行 CSV、Excel 另存的 UTF-8 CSV）。

流程：parse_csv 拆出表头+行 → detect_mapping 按表头关键词识别列 → classify 用 nlparse
的分类关键词把「商品说明/交易对方」映射到应用内分类。不做重型数据分析，纯标准库。
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date

from . import nlparse

# 列名关键词 → 语义（表头可能带空格/括号，归一化后匹配）。
# 顺序：中文常用表头在前、英文兜底在后（B-02 对标 Firefly III data-importer 的列角色识别）
DATE_KEYS = [
    "交易时间",
    "交易日期",
    "记账日期",
    "记账时间",
    "入账时间",
    "入账日期",
    "交易发生日",
    "交易日期时间",
    "发生日期",
    "交易日",
    "日期",
    "时间",
    "date",
    "postingdate",
    "transactiondate",
    "valuedate",
]
AMOUNT_KEYS = ["交易金额", "金额", "发生额", "交易额", "入账金额", "amount", "value"]
# 借贷分列（银行流水常见：借方=支出、贷方=收入；或单独的「支出」「收入」两列）
DEBIT_KEYS = [
    "借方发生额",
    "借方金额",
    "支出发生额",
    "支出金额",
    "付款金额",
    "转出金额",
    "支出",
    "debit",
    "withdrawal",
    "moneyout",
]
CREDIT_KEYS = [
    "贷方发生额",
    "贷方金额",
    "收入发生额",
    "收入金额",
    "收款金额",
    "转入金额",
    "收入",
    "credit",
    "deposit",
    "moneyin",
]
CURRENCY_KEYS = ["币种", "货币", "币别", "currency"]
TYPE_KEYS = [
    "收/支",
    "收支",
    "交易类型",
    "借贷标志",
    "借贷",
    "资金流向",
    "收支方向",
    "交易方向",
    "收入/支出",
    "类型",
    "收/付",
    "方向",
    "type",
    "direction",
]
DESC_KEYS = [
    "商品说明",
    "商品名称",
    "商品",
    "交易对方",
    "对方户名",
    "对方名称",
    "商户名称",
    "交易摘要",
    "交易说明",
    "交易描述",
    "对方",
    "备注",
    "摘要",
    "项目",
    "用途",
    "说明",
    "商户",
    "描述",
    "description",
    "payee",
    "narrative",
    "memo",
]
INCOME_TYPE = {"收入", "收款", "收", "转入", "入账", "credit", "贷", "贷方"}
EXPENSE_TYPE = {"支出", "付款", "支", "转出", "消费", "debit", "借", "借方"}


def _is_real_date(d: str) -> bool:
    """YYYY-MM-DD 且日历真实（挡掉 2026-13-45 这类永远进不了月度聚合的值）。"""
    try:
        date.fromisoformat(d)
    except ValueError:
        return False
    return True


def _sniff_delimiter(content: str) -> str:
    """自动识别分隔符（逗号 / 分号 / Tab / 竖线）——欧洲银行 CSV 常用分号，Excel 导出常见 Tab。"""
    sample = "\n".join(ln for ln in content.splitlines() if ln.strip())[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        return dialect.delimiter
    except csv.Error:
        return ","


def _read_lines(content: str, delimiter: str) -> list[list[str]]:
    return [
        row
        for row in csv.reader(io.StringIO(content), delimiter=delimiter)
        if any(str(c).strip() for c in row)
    ]


def parse_csv(content: str) -> dict:
    """解析 CSV 文本 → {columns: [...], rows: [[...], ...], delimiter}（跳过空行）。

    开头 BOM（\ufeff，Excel/支付宝导出常见）先剥掉，否则首列表头会带不可见字符
    （前端列名下拉显示成「\ufeff交易时间」）。
    分隔符自动识别（`,` `;` `\t` `|`），识别不出来回落逗号；再兜一次「切出来只有 1 列 → 按逗号重切」。
    """
    content = str(content or "").lstrip("\ufeff")
    delim = _sniff_delimiter(content)
    try:
        lines = _read_lines(content, delim)
        if lines and len(lines[0]) <= 1 and delim != ",":
            lines = _read_lines(content, ",")
            delim = ","
    except Exception as exc:  # noqa: BLE001 — 编码/格式错误统一报告
        raise ValueError(f"CSV 解析失败：{exc}") from exc
    if not lines:
        raise ValueError("内容为空")
    columns = [str(c).strip() for c in lines[0]]
    rows = [[str(c).strip() for c in row] for row in lines[1:]]
    return {"columns": columns, "rows": rows, "delimiter": delim}


def detect_mapping(columns: list[str]) -> dict:
    """表头关键词匹配 → {date, amount, type, desc, debit, credit, currency} 列索引（-1 未识别）。

    借贷分列（借方/贷方、支出/收入两列）与单独金额列二选一：先认类型列，
    再认 debit/credit（避开类型列），最后才在剩余列里找金额——否则「收入/支出」这类
    类型列表头会被误当成金额/收入金额列。
    """
    norm = [re.sub(r"[\s（(）)]", "", c).lower() for c in columns]

    def find(keys: list[str], exclude: tuple[int, ...] = ()) -> int:
        for k in keys:
            kk = re.sub(r"[\s（(）)]", "", k).lower()
            for i, c in enumerate(norm):
                if i in exclude:
                    continue
                if kk in c:
                    return i
        return -1

    t = find(TYPE_KEYS)
    db = find(DEBIT_KEYS, exclude=(t,) if t >= 0 else ())
    cr = find(CREDIT_KEYS, exclude=(t,) if t >= 0 else ())
    used = tuple(x for x in (t, db, cr) if x >= 0)
    amt = find(AMOUNT_KEYS, exclude=used)
    return {
        "date": find(DATE_KEYS),
        "amount": amt,
        "type": t,
        "desc": find(DESC_KEYS),
        "debit": db,
        "credit": cr,
        "currency": find(CURRENCY_KEYS),
    }


def classify(desc: str) -> str:
    """说明文本 → 应用分类（收入优先，其次按 nlparse 关键词）。"""
    for w in nlparse.INCOME_KEYWORDS:
        if w in desc:
            return "收入"
    for cat, words in nlparse.CATEGORY_KEYWORDS:
        if cat == "收入":
            continue
        for w in words:
            if w in desc:
                return cat
    return "其他"


def _parse_amount(v: str) -> float | None:
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", v)
    if not m:
        return None
    return float(m.group(0).replace(",", ""))


def _currency_from_cell(cell: str) -> str:
    """币种单元格 → 三位币种代码（USD / CNY…）；认不出返回 ''。"""
    from .nlparse_lexicon import detect_currency

    v = str(cell or "").strip()
    if not v:
        return ""
    if re.fullmatch(r"[A-Za-z]{3}", v):
        return v.upper()
    return detect_currency(v)


def _parse_date(v: str) -> str | None:
    """常见日期格式 → YYYY-MM-DD；无法解析返回 None（由调用方决定跳过）。"""
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", v)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.search(r"(\d{1,2})[-/.](\d{1,2})", v)
    if m:
        return f"{int(m.group(1)):02d}-{int(m.group(2)):02d}"  # 缺年份，由调用方补今年
    return None


def build_rows(
    mapping: dict,
    columns: list[str],
    rows: list[list[str]],
    year_fill: str = "",
    drop_duplicate_lines: bool = True,
) -> tuple[list[dict], list[str]]:
    """按映射把原始行转成入账候选 + 跳过原因。

    每行 → {date, item, category, amount}（有币种列时带 currency）；amount 正为收入、负为支出。
    - 金额列空/没有金额列时，回退到借贷分列（借方=支出、贷方=收入，B-02）；
    - 缺金额的跳过；缺日期的用 year_fill（YYYY-MM）补当月 1 号或跳过；
    - drop_duplicate_lines=True（默认，对标 data-importer 的 ignore_duplicate_lines）：
      文件内整行关键字段完全相同的重复行只保留第一条，其余记入 skips 提示是第几行。
    """
    out: list[dict] = []
    skips: list[str] = []
    di, ai, ti, si = (
        mapping["date"],
        mapping["amount"],
        mapping["type"],
        mapping["desc"],
    )
    dbi = int(mapping.get("debit", -1))
    cri = int(mapping.get("credit", -1))
    cui = int(mapping.get("currency", -1))
    seen_keys: dict[tuple, int] = {}
    for line_no, row in enumerate(rows, start=2):
        desc = row[si] if 0 <= si < len(row) else ""
        label = desc or "—"
        raw_amt = row[ai] if 0 <= ai < len(row) else ""
        amt = _parse_amount(raw_amt) if str(raw_amt).strip() else None
        if amt is None and (0 <= dbi < len(row) or 0 <= cri < len(row)):
            # 借贷分列：借方发生额=支出（负）、贷方发生额=收入（正）
            dv = _parse_amount(row[dbi]) if 0 <= dbi < len(row) else None
            cv = _parse_amount(row[cri]) if 0 <= cri < len(row) else None
            if dv is not None and dv != 0:
                amt = -abs(dv)
            elif cv is not None and cv != 0:
                amt = abs(cv)
        if amt is None:
            skips.append(f"缺金额：{label}")
            continue
        if amt == 0:
            skips.append(f"金额为 0：{label}")
            continue

        # 收支方向：显式类型列优先，其次金额本身的正负。类型值认不出来就跳过——
        # 猜错方向会把转账/不计收支记成收入，污染储蓄率与趋势，宁可少导一行。
        type_raw = row[ti] if 0 <= ti < len(row) else ""
        type_v = type_raw.strip().lower()
        if type_v:
            if type_v in INCOME_TYPE:
                amt = abs(amt)
            elif type_v in EXPENSE_TYPE:
                amt = -abs(amt)
            else:
                skips.append(f"收支类型未识别（{type_raw.strip()}）：{label}")
                continue

        d = _parse_date(row[di] if 0 <= di < len(row) else "")
        if d is None:
            if not year_fill:
                skips.append(f"缺日期：{label}")
                continue
            d = f"{year_fill}-01"
        elif not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            if not year_fill:
                skips.append(f"日期缺年份：{label}")
                continue
            # 只有月日的格式，补今年
            d = f"{year_fill[:4]}-{d}"
        if not _is_real_date(d):
            skips.append(f"日期非法（{d}）：{label}")
            continue

        item = desc[:40] or "其他"
        cur_code = _currency_from_cell(row[cui]) if 0 <= cui < len(row) else ""
        key = (d, round(amt, 2), item, cur_code)
        if drop_duplicate_lines and key in seen_keys:
            skips.append(f"文件内重复行（同第 {seen_keys[key]} 行）：{label}")
            continue
        seen_keys.setdefault(key, line_no)

        row_out: dict = {
            "date": d,
            "item": item,
            "category": classify(desc),
            "amount": round(amt, 2),
        }
        if cur_code:
            row_out["currency"] = cur_code
        out.append(row_out)
    return out, skips
