"""版式文本解析（D-07，对标 Docling / MinerU / PaddleOCR 的表格与中文票据后处理）：

不引入 OCR 引擎，只做「已有文本层 / OCR 文本」的版式后处理：
- `parse_fixed_width_table`：固定宽（≥2 个空格分列）表格，自动取首行作表头或显式列名；
- `parse_markdown_table`：Markdown 管道表格（含对齐行）；
- `parse_receipt_text`：中文票据/小票文本（商户、日期、明细行、合计）并核对明细合计；
- `parse_tables_auto`：按文本特征自动判断 markdown / fixed_width 并批量抽表。
所有解析结果带 warnings，识别不出来就留空，不编造。
"""

from __future__ import annotations

import re
from typing import Any

_SEP_LINE = re.compile(r"^[\s\-=+|:_]+$")
_MD_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_SPLIT = re.compile(r"\s{2,}")


def parse_fixed_width_table(text: str, columns: list[str] | None = None) -> dict[str, Any]:
    """解析固定宽表格。columns 为空时把首个有效行当表头。"""
    if not isinstance(text, str):
        raise ValueError("text 必须是非空字符串")
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    lines = [ln for ln in lines if not _SEP_LINE.match(ln.strip())]
    if not lines:
        return {"columns": [], "rows": [], "count": 0, "warnings": ["空表格"]}
    warnings: list[str] = []
    if columns:
        cols = [str(c).strip() for c in columns]
        data_lines = lines
    else:
        cols = [c for c in _SPLIT.split(lines[0].strip()) if c]
        data_lines = lines[1:]
        if len(cols) < 2:
            warnings.append("首行未识别出多列表头")
    if not cols:
        return {"columns": [], "rows": [], "count": 0, "warnings": warnings or ["无列名"]}
    rows: list[dict[str, str]] = []
    for ln in data_lines:
        cells = [c.strip() for c in _SPLIT.split(ln.strip())]
        if len(cells) == 1 and len(cols) > 1:
            # 单列文本：试着按单个空格兜底拆
            cells = [c.strip() for c in ln.strip().split(" ") if c.strip()]
        if len(cells) > len(cols):
            cells = [*cells[: len(cols) - 1], " ".join(cells[len(cols) - 1 :])]
            warnings.append(f"列数超出，多余单元格已并入最后一列：{ln[:30]}")
        elif len(cells) < len(cols):
            cells = cells + [""] * (len(cols) - len(cells))
        rows.append({cols[i]: cells[i] for i in range(len(cols))})
    return {"columns": cols, "rows": rows, "count": len(rows), "warnings": warnings}


def parse_markdown_table(text: str) -> dict[str, Any]:
    """解析 Markdown 管道表格（可选前后竖线），返回首张表。"""
    if not isinstance(text, str):
        raise ValueError("text 必须是非空字符串")
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if _MD_SEP.match(ln) and i > 0 and "|" in lines[i - 1]:
            header = [c.strip() for c in lines[i - 1].strip().strip("|").split("|")]
            rows: list[dict[str, str]] = []
            warnings: list[str] = []
            for raw in lines[i + 1 :]:
                if "|" not in raw or not raw.strip():
                    break
                cells = [c.strip() for c in raw.strip().strip("|").split("|")]
                if len(cells) != len(header):
                    warnings.append(f"列数与表头不符：{raw.strip()[:30]}")
                cells = (cells + [""] * len(header))[: len(header)]
                rows.append({header[j]: cells[j] for j in range(len(header))})
            return {"columns": header, "rows": rows, "count": len(rows), "warnings": warnings}
    return {"columns": [], "rows": [], "count": 0, "warnings": ["未找到 Markdown 表格"]}


def parse_tables_auto(text: str) -> dict[str, Any]:
    """自动判定版式：含 Markdown 分隔行 → markdown；否则含多空格分列 → fixed_width。"""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text 必须是非空字符串")
    md = parse_markdown_table(text) if any(_MD_SEP.match(ln) for ln in text.splitlines()) else None
    if md and md["columns"]:
        return {"format": "markdown", "tables": [md], "count": md["count"]}
    split_lines = sum(1 for ln in text.splitlines() if len(_SPLIT.split(ln.strip())) >= 2)
    if split_lines >= 2:
        fw = parse_fixed_width_table(text)
        if fw["columns"]:
            return {"format": "fixed_width", "tables": [fw], "count": fw["count"]}
    return {"format": "none", "tables": [], "count": 0}


_DATE_RE = re.compile(
    r"(\d{4})\s*[年/-]\s*(\d{1,2})\s*[月/-]\s*(\d{1,2})\s*日?|(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日"
)
_TOTAL_RE = re.compile(r"(?:合计|总计|应收|实收|应付|总金额|金额合计)\s*[:：]?\s*[¥￥]?\s*(\d+(?:\.\d{1,2})?)\s*元?")
_ITEM_RE = re.compile(
    r"^(?P<name>[^\d\s].*?)\s+(?:(?:x|X|×)\s*(?P<qty>\d+(?:\.\d+)?)\s*)?(?P<amount>\d+(?:\.\d{1,2})?)\s*元?$"
)


def parse_receipt_text(text: str) -> dict[str, Any]:
    """解析中文票据/小票文本：商户、日期、明细行、合计，并核对明细合计。"""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text 必须是非空字符串")
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]
    warnings: list[str] = []
    merchant = ""
    date = ""
    total: float | None = None
    items: list[dict[str, Any]] = []
    for idx, ln in enumerate(lines):
        if not date:
            dm = _DATE_RE.search(ln)
            if dm:
                if dm.group(1):
                    date = f"{dm.group(1)}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}"
                else:
                    date = f"{int(dm.group(4)):02d}-{int(dm.group(5)):02d}"
                continue
        tm = _TOTAL_RE.search(ln)
        if tm:
            total = round(float(tm.group(1)), 2)
            continue
        if not merchant and idx == 0 and not _ITEM_RE.match(ln):
            merchant = ln[:40]
            continue
        im = _ITEM_RE.match(ln)
        if im:
            name = re.sub(r"\s+", " ", im.group("name")).strip()
            if any(k in name for k in ("合计", "总计", "应收", "实收", "日期", "时间")):
                continue
            item: dict[str, Any] = {"name": name[:40], "amount": round(float(im.group("amount")), 2)}
            if im.group("qty"):
                q = float(im.group("qty"))
                item["qty"] = int(q) if q.is_integer() else q
                if item["qty"] > 0:
                    item["unit_price"] = round(item["amount"] / item["qty"], 2)
            items.append(item)
    if not merchant and lines:
        merchant = lines[0][:40]
    if not date:
        warnings.append("未识别到日期")
    if total is None:
        warnings.append("未识别到合计金额")
    if not items:
        warnings.append("未识别到明细行")
    conf = "low"
    if total is not None and items:
        diff = round(sum(it["amount"] for it in items) - total, 2)
        if abs(diff) < 0.01:
            conf = "high"
        else:
            conf = "medium"
            warnings.append(f"明细合计与票面合计相差 {abs(diff):.2f}")
    elif total is not None or items:
        conf = "medium"
    return {
        "merchant": merchant,
        "date": date,
        "currency": "CNY",
        "total": total,
        "items": items,
        "items_total": round(sum(it["amount"] for it in items), 2),
        "confidence": conf,
        "warnings": warnings,
    }
