"""票据/文档文本解析路由（D-06/D-07）：模板化发票抽取、固定宽表格、中文小票。

从原 `finance_tax.py` 巨石拆分而来；接口路径与行为不变。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from ..auth import get_current_user
from ._responses import bad as _bad

router = APIRouter(dependencies=[Depends(get_current_user)])


@router.post("/api/finance/document-tables")
async def document_tables(payload: dict[str, Any] | None = None) -> Any:
    """版式文本表格解析（D-07）：body {text}，自动识别 Markdown / 固定宽表。"""
    from ..calculations.text_tables import parse_tables_auto

    data = payload or {}
    try:
        return {"ok": True, **parse_tables_auto(data.get("text"))}
    except ValueError as exc:
        return _bad(str(exc))


@router.post("/api/finance/receipt-parse")
async def receipt_parse(payload: dict[str, Any] | None = None) -> Any:
    """中文票据/小票文本解析（D-07）：body {text}。"""
    from ..calculations.text_tables import parse_receipt_text

    data = payload or {}
    try:
        return {"ok": True, **parse_receipt_text(data.get("text"))}
    except ValueError as exc:
        return _bad(str(exc))


@router.get("/api/finance/invoice-templates")
async def invoice_templates_view() -> dict[str, Any]:
    """发票文本抽取模板列表（D-06，对标 invoice2data）。"""
    from ..calculations.invoice_templates import list_templates

    items = list_templates()
    return {"templates": items, "count": len(items)}


@router.post("/api/finance/invoice-extract")
async def invoice_extract(payload: dict[str, Any] | None = None) -> Any:
    """模板化发票文本抽取（D-06）：body {text, template?}。"""
    from ..calculations.invoice_templates import extract_invoice

    data = payload or {}
    try:
        out = extract_invoice(data.get("text"), data.get("template") or None)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, **out}
