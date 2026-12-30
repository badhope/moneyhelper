"""模板化发票文本抽取（D-06，对标 invoice2data）：

用 YAML 描述的模板（关键词 + 字段正则）从发票文本层里抽结构化字段：
内置 `vat_electronic`（增值税电子普通发票）、`vat_special`（增值税专用发票）、`receipt`（收据/小票）。
`extract_invoice(text, template=None)` 不指定模板时按关键词命中数自动选模板，抽完统一
归一化（日期 YYYY-MM-DD、金额两位小数浮点、代码/号码去非数字），并给出缺失字段与置信度；
全部模板都不命中时回落到既有 `parse_invoice_text` 的通用解析。
"""

from __future__ import annotations

import re
from typing import Any

import yaml

TEMPLATES_YAML = """
- name: vat_electronic
  description: 增值税电子普通发票 / 增值税普通发票（文本层）
  keywords: [增值税电子普通发票, 增值税普通发票, 电子普通发票, 价税合计]
  fields:
    invoice_code: '发票代码\\s*[:：]?\\s*(\\d{10,12})'
    invoice_number: '发票号码\\s*[:：]?\\s*(\\d{8,20})'
    invoice_date: '开票日期\\s*[:：]?\\s*(\\d{4}\\s*年\\s*\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日|\\d{4}[-/]\\d{1,2}[-/]\\d{1,2})'
    buyer: '(?:购买方|购货单位)\\s*(?:名称)?\\s*[:：]\\s*([^\\n]+)'
    seller: '(?:销售方|销货单位)\\s*(?:名称)?\\s*[:：]\\s*([^\\n]+)'
    total_amount: '价税合计.*?[（(]\\s*小写\\s*[)）]\\s*[:：]?\\s*[¥￥]?\\s*([0-9][0-9,]*(?:\\.[0-9]{1,2})?)'
    tax_amount: '税额\\s*[:：]?\\s*[¥￥]?\\s*([0-9][0-9,]*(?:\\.[0-9]{1,2})?)'
    tax_rate: '税率\\s*[:：]?\\s*(\\d+(?:\\.\\d+)?\\s*%)'
    item: '(?:项目名称|货物或应税劳务、服务名称)\\s*[:：]?\\s*([^\\n]+)'
- name: vat_special
  description: 增值税专用发票（文本层）
  keywords: [增值税专用发票, 专用发票, 价税合计]
  fields:
    invoice_code: '发票代码\\s*[:：]?\\s*(\\d{10,12})'
    invoice_number: '发票号码\\s*[:：]?\\s*(\\d{8,20})'
    invoice_date: '开票日期\\s*[:：]?\\s*(\\d{4}\\s*年\\s*\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日|\\d{4}[-/]\\d{1,2}[-/]\\d{1,2})'
    buyer: '(?:购买方|购货单位)\\s*(?:名称)?\\s*[:：]\\s*([^\\n]+)'
    seller: '(?:销售方|销货单位)\\s*(?:名称)?\\s*[:：]\\s*([^\\n]+)'
    total_amount: '价税合计.*?[（(]\\s*小写\\s*[)）]\\s*[:：]?\\s*[¥￥]?\\s*([0-9][0-9,]*(?:\\.[0-9]{1,2})?)'
    tax_amount: '税额\\s*[:：]?\\s*[¥￥]?\\s*([0-9][0-9,]*(?:\\.[0-9]{1,2})?)'
    tax_rate: '税率\\s*[:：]?\\s*(\\d+(?:\\.\\d+)?\\s*%)'
    item: '(?:项目名称|货物或应税劳务、服务名称)\\s*[:：]?\\s*([^\\n]+)'
- name: receipt
  description: 收据 / 小票（总额 + 日期 + 商户）
  keywords: [收据, 小票, 收款凭证, 消费小票]
  fields:
    invoice_number: '(?:收据号|单号|小票号|编号)\\s*[:：]?\\s*([A-Za-z0-9\\-]{4,24})'
    invoice_date: '(?:日期|时间|开票日期)\\s*[:：]?\\s*(\\d{4}\\s*年\\s*\\d{1,2}\\s*月\\s*\\d{1,2}\\s*日|\\d{4}[-/]\\d{1,2}[-/]\\d{1,2})'
    seller: '(?:商户|收款单位|收款方|门店)\\s*[:：]?\\s*([^\\n]+)'
    total_amount: '(?:合计|总计|实收|总金额|金额)\\s*[:：]?\\s*[¥￥]?\\s*([0-9][0-9,]*(?:\\.[0-9]{1,2})?)'
"""

_TEMPLATES: list[dict[str, Any]] | None = None


def _compiled() -> list[dict[str, Any]]:
    """解析 YAML 并预编译正则（模块级缓存，不改模板内容）。"""
    global _TEMPLATES
    if _TEMPLATES is None:
        raw = yaml.safe_load(TEMPLATES_YAML)
        out: list[dict[str, Any]] = []
        for t in raw or []:
            fields = {}
            for k, pat in (t.get("fields") or {}).items():
                fields[k] = re.compile(str(pat), re.MULTILINE)
            out.append(
                {
                    "name": str(t["name"]),
                    "description": str(t.get("description") or ""),
                    "keywords": [str(k) for k in (t.get("keywords") or [])],
                    "fields": fields,
                }
            )
        _TEMPLATES = out
    return _TEMPLATES


def list_templates() -> list[dict[str, Any]]:
    """列出内置模板：{name, description, keywords, fields}。"""
    return [
        {
            "name": t["name"],
            "description": t["description"],
            "keywords": list(t["keywords"]),
            "fields": list(t["fields"].keys()),
        }
        for t in _compiled()
    ]


def _norm_date(s: str) -> str:
    m = re.search(r"(\d{4})\s*[年/-]\s*(\d{1,2})\s*[月/-]\s*(\d{1,2})", s)
    if not m:
        return s.strip()
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def _norm_amount(s: str) -> float | None:
    try:
        return round(float(s.replace(",", "").strip()), 2)
    except ValueError:
        return None


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _apply_template(text: str, tpl: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for name, pat in tpl["fields"].items():
        m = pat.search(text)
        if not m:
            continue
        raw = m.group(1).strip()
        if name in ("total_amount", "tax_amount"):
            v = _norm_amount(raw)
            if v is not None:
                fields[name] = v
        elif name == "invoice_date":
            v = _norm_date(raw)
            if v:
                fields[name] = v
        elif name in ("invoice_code", "invoice_number"):
            digits = re.sub(r"[^A-Za-z0-9]", "", raw)
            if digits:
                fields[name] = digits[:24]
        elif name == "tax_rate":
            fields[name] = re.sub(r"\s+", "", raw)
        else:
            v = _norm_text(raw)
            if v:
                fields[name] = v[:80]
    required = ("invoice_number", "invoice_date", "total_amount")
    have = sum(1 for k in required if fields.get(k) not in (None, ""))
    conf = "high" if have == 3 else "medium" if have >= 1 else "low"
    missing = [k for k in tpl["fields"] if k not in fields]
    return {
        "template": tpl["name"],
        "fields": fields,
        "matched": len(fields),
        "missing": missing,
        "confidence": conf,
    }


def extract_invoice(text: str, template: str | None = None, *, custom_templates: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """从发票文本抽取字段。

    - template 指定模板名时只用该模板（不存在报 ValueError）；
    - 否则按关键词命中数排序尝试所有模板，取匹配字段最多者；
    - 都不命中时回落通用解析（parse_invoice_text），template=None。
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text 必须是非空字符串")
    templates = _compiled()
    if custom_templates:
        raise ValueError("custom_templates 暂不支持；请用内置模板")
    if template:
        tpl = next((t for t in templates if t["name"] == template), None)
        if tpl is None:
            raise ValueError(f"未知模板：{template}（可选：{', '.join(t['name'] for t in templates)}）")
        return _apply_template(text, tpl)

    scored: list[tuple[int, dict[str, Any]]] = []
    for t in templates:
        score = sum(1 for kw in t["keywords"] if kw in text)
        if score > 0:
            scored.append((score, t))
    scored.sort(key=lambda x: -x[0])
    best: dict[str, Any] | None = None
    for _score, t in scored:
        res = _apply_template(text, t)
        if best is None or (res["matched"], res["confidence"] == "high") > (best["matched"], best["confidence"] == "high"):
            best = res
        if best["confidence"] == "high" and best["matched"] >= 5:
            break
    if best is not None and best["matched"] > 0:
        return best

    from ..import_parsers.invoice import parse_invoice_text

    inv = parse_invoice_text(text, source_format="template-fallback")
    fields = {k: v for k, v in inv.to_dict().items() if k not in ("warnings", "confidence", "kind", "source_format") and v not in ("", None, 0)}
    return {
        "template": None,
        "fields": fields,
        "matched": len(fields),
        "missing": [],
        "confidence": inv._confidence(),
        "fallback": "parse_invoice_text",
        "warnings": inv.warnings,
    }
