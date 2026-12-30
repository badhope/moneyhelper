"""文档自动标签 + OCR 队列（D-05，对标 paperless-ngx 的自动标签规则与 OCR 消费队列）。

- `auto_tag(text, filename)`：确定性关键词/正则规则打分，命中即打标签并返回命中的关键词；
- `build_ocr_queue(documents)`：从附件元数据挑出「需要 OCR」的文档并排优先级
  （无文本层 PDF > 图片 > 文本层过稀的 PDF），跳过文本/CSV 等无需 OCR 的文档。
纯函数，不读写数据库，不调用 OCR 引擎。
"""

from __future__ import annotations

import re
from typing import Any

# (标签, 正则列表)；中文/英文关键词按不区分大小写匹配
TAG_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("发票", (r"发票", r"增值税", r"价税合计", r"发票代码", r"发票号码", r"\binvoice\b")),
    ("收据", (r"收据", r"小票", r"\breceipt\b")),
    ("合同", (r"合同", r"协议", r"甲方", r"乙方", r"\bcontract\b")),
    ("银行流水", (r"银行流水", r"交易明细", r"对账单", r"开户行", r"银行账号", r"\bbank statement\b")),
    ("报销", (r"报销", r"差旅", r"费用报销", r"\breimburse")),
    ("税务", (r"个人所得税", r"企业所得税", r"完税凭证", r"纳税申报", r"税单", r"\btax\b")),
    ("工资", (r"工资条", r"工资单", r"实发工资", r"代扣代缴", r"薪资", r"\bpayslip\b")),
    ("保险", (r"保险单", r"保单", r"保费", r"投保", r"\binsurance\b")),
    ("身份证明", (r"身份证", r"护照", r"居住证", r"\bpassport\b")),
    ("行程票据", (r"机票", r"火车票", r"登机牌", r"行程单", r"车票")),
    ("投资", (r"证券", r"基金", r"持仓", r"股票", r"分红", r"\bportfolio\b")),
    ("租赁", (r"租赁合同", r"租房合同", r"房租", r"租约")),
)

_COMPILED: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = tuple(
    (tag, tuple(re.compile(pat, re.IGNORECASE) for pat in pats)) for tag, pats in TAG_RULES
)

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff")
_WHITESPACE = re.compile(r"\s+")


def auto_tag(text: str | None, filename: str = "") -> dict[str, Any]:
    """从正文与文件名推断标签。

    返回 {tags: [按规则表顺序], hits: {tag: [命中词]}, primary: 第一个标签或 None}。
    """
    body = text or ""
    name = filename or ""
    if not isinstance(body, str) or not isinstance(name, str):
        raise ValueError("text 与 filename 必须是字符串")
    haystack = f"{name}\n{body}"
    tags: list[str] = []
    hits: dict[str, list[str]] = {}
    for tag, pats in _COMPILED:
        found: list[str] = []
        for pat in pats:
            if pat.search(haystack):
                found.append(pat.pattern)
        if found:
            tags.append(tag)
            hits[tag] = found
    return {"tags": tags, "hits": hits, "primary": tags[0] if tags else None}


def _is_image(doc: dict[str, Any]) -> bool:
    mime = str(doc.get("mime") or "").lower()
    name = str(doc.get("filename") or doc.get("name") or "").lower()
    return mime.startswith("image/") or name.endswith(IMAGE_EXTS)


def _is_pdf(doc: dict[str, Any]) -> bool:
    mime = str(doc.get("mime") or "").lower()
    name = str(doc.get("filename") or doc.get("name") or "").lower()
    return mime == "application/pdf" or name.endswith(".pdf") or str(doc.get("kind") or "").lower() == "pdf"


def needs_ocr(doc: dict[str, Any], min_text_chars: int = 20) -> tuple[bool, str, int]:
    """判断文档是否需要 OCR，返回 (需要?, 原因, 优先级分)。"""
    if not isinstance(doc, dict):
        raise ValueError("document 必须是对象")
    has_data = doc.get("has_data")
    has_data = True if has_data is None else bool(has_data)
    if not has_data:
        return False, "无二进制内容（纯文本附件或已丢失）", 0
    if _is_image(doc):
        return True, "图片附件需 OCR 识别文字", 80
    if _is_pdf(doc):
        text = _WHITESPACE.sub("", str(doc.get("content") or ""))
        if len(text) == 0:
            return True, "PDF 无文本层（扫描件），需 OCR", 100
        if len(text) < min_text_chars:
            return True, f"PDF 文本层过稀（{len(text)} 字 < {min_text_chars}），疑扫描件", 60
        return False, "PDF 已有足够文本层", 0
    return False, "文本/CSV 类附件无需 OCR", 0


def build_ocr_queue(documents: Any, min_text_chars: int = 20, limit: int = 200) -> dict[str, Any]:
    """构建 OCR 队列：需要 OCR 的文档按优先级降序、体积升序、id 升序排队。

    返回 {items: [{id, filename, priority, reason}], skipped: n, count, total, by_reason: {...}}。
    """
    if not isinstance(documents, list):
        raise ValueError("documents 必须是数组")
    if min_text_chars < 0:
        raise ValueError("min_text_chars 不能为负")
    items: list[dict[str, Any]] = []
    skipped = 0
    by_reason: dict[str, int] = {}
    for doc in documents:
        need, reason, prio = needs_ocr(doc, min_text_chars)
        if not need:
            skipped += 1
            by_reason[reason] = by_reason.get(reason, 0) + 1
            continue
        try:
            size = float(doc.get("size") or 0)
        except (TypeError, ValueError):
            size = 0.0
        items.append(
            {
                "id": doc.get("id"),
                "filename": str(doc.get("filename") or doc.get("name") or ""),
                "priority": prio,
                "reason": reason,
                "_size": size,
            }
        )
        by_reason[reason] = by_reason.get(reason, 0) + 1
    items.sort(key=lambda x: (-x["priority"], x["_size"], str(x["id"])))
    for x in items:
        x.pop("_size", None)
    total = len(items)
    capped = items[: max(1, min(int(limit), 1000))]
    return {
        "items": capped,
        "count": len(capped),
        "total": total,
        "skipped": skipped,
        "by_reason": by_reason,
    }
