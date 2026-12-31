"""账单导入与预算体检路由：通用 CSV 预览/确认入账、确定性规则体检。"""

from __future__ import annotations

import base64
import binascii
import math
import re
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from .. import db, evaluate
from ..tz import now_cn

router = APIRouter()

_MAPPING_KEYS = ("date", "amount", "type", "desc", "debit", "credit", "currency")


def _mapping_override(raw: Any, n_cols: int) -> dict[str, int]:
    """校验前端/预设传来的列映射覆盖：只收合法列序号（-1 表示不用该列）。"""
    out: dict[str, int] = {}
    if not isinstance(raw, dict):
        return out
    for k in _MAPPING_KEYS:
        if k not in raw:
            continue
        try:
            v = int(raw[k])
        except (TypeError, ValueError):
            continue
        if -1 <= v < n_cols:
            out[k] = v
    return out


@router.post("/api/import/generic")
async def import_csv_parse(payload: dict) -> dict:
    """解析通用 CSV → 识别列映射 + 预览（前 15 条）+ 可导入条数统计 + 疑似重复标记。

    可选入参：
    - `mapping`: {date,amount,type,desc,debit,credit,currency} 列序号，覆盖自动识别（套用预设）；
    - `drop_duplicate_lines`: 是否丢弃文件内完全相同的重复行（默认 true）。

    历史说明：该实现原挂在 /api/import/csv，后被 routes/import_routes.py 的
    源感知解析（微信/支付宝/银行）以同名路径先注册遮蔽，导致通用导入实际不可用。
    M1.4 收尾时迁移到显式路径 /api/import/generic（前端 EntryView 调用）。
    """
    from .. import csvimport

    p = payload or {}
    content = str(p.get("content") or "").strip()
    if not content:
        return JSONResponse({"error": "请粘贴账单 CSV 内容"}, status_code=400)
    try:
        parsed = csvimport.parse_csv(content)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    mapping = csvimport.detect_mapping(parsed["columns"])
    override = _mapping_override(p.get("mapping"), len(parsed["columns"]))
    if override:
        mapping.update(override)
    has_amount = (
        mapping["amount"] >= 0 or mapping.get("debit", -1) >= 0 or mapping.get("credit", -1) >= 0
    )
    if not has_amount or mapping["date"] < 0:
        return JSONResponse(
            {
                "error": "没能识别出日期/金额列，请确认表头包含「日期」「金额」等关键词"
                "（或在 mapping 里手动指定列序号）"
            },
            status_code=422,
        )
    year = now_cn().strftime("%Y-%m")
    drop_dup = p.get("drop_duplicate_lines", True)
    if not isinstance(drop_dup, bool):
        drop_dup = str(drop_dup).strip().lower() not in ("0", "false", "no", "off")
    rows, skips = csvimport.build_rows(
        mapping, parsed["columns"], parsed["rows"], year_fill=year, drop_duplicate_lines=drop_dup
    )
    # 疑似重复（B-02，对标 data-importer 的 ignore_duplicate_transactions）：
    # 与库里已有流水「日期 + 金额 + 名称」相同，或同批后面又出现相同行 → 标 duplicate=true，
    # 提交导入时默认跳过、on_duplicate=error 可直接拒绝。
    existing = await db.list_transactions()
    seen = {(t["date"], round(float(t["amount"]), 2), t["item"]) for t in existing}
    dups = 0
    for r in rows:
        key = (r["date"], round(r["amount"], 2), r["item"])
        if key in seen:
            r["duplicate"] = True
            dups += 1
        else:
            r["duplicate"] = False
            seen.add(key)
    return {
        "ok": True,
        "columns": parsed["columns"],
        "delimiter": parsed.get("delimiter", ","),
        "mapping": mapping,
        "preview": rows[:15],
        "rows": rows,
        "total": len(rows),
        "skipped": len(skips),
        "skip_reasons": skips[:20],
        "duplicates": dups,
        "source_format": "xlsx" if p.get("source_format") == "xlsx" else "csv",
        "sheet": p.get("sheet") if p.get("source_format") == "xlsx" else None,
    }


@router.post("/api/import/xlsx")
async def import_xlsx_parse(payload: dict) -> dict:
    """解析 XLSX 账单（base64）→ 复用通用导入的列识别/预览/去重。

    入参：{content_base64, sheet?: string, mapping?, drop_duplicate_lines?}。
    只支持 .xlsx（openpyxl 读取），不执行宏；限制见 import_parsers/xlsx.py。
    """
    from ..import_parsers.xlsx import XlsxError, xlsx_to_csv

    p = payload or {}
    b64 = str(p.get("content_base64") or "").strip()
    if not b64:
        return JSONResponse({"error": "请上传 XLSX 文件内容"}, status_code=400)
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        return JSONResponse({"error": "XLSX 内容不是有效的 base64"}, status_code=400)
    try:
        csv_text, sheet_name = xlsx_to_csv(raw, str(p.get("sheet") or "") or None)
    except XlsxError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return await import_csv_parse(
        {
            **p,
            "content": csv_text,
            "source_format": "xlsx",
            "sheet": sheet_name,
            "content_base64": None,
        }
    )


@router.post("/api/import/commit")
async def import_csv_commit(payload: dict) -> dict:
    """按前端确认的 rows 批量入账：**先全量校验，再单事务写入**。

    原实现边校验边写：第 37 行日期非法时，前 36 笔已经 commit 了，
    用户看到 200 + imported=36，以为导入成功一半是"部分失败"，实际是半截账本；
    再导一次就重复记账。现在任何一行不合法 → 整批拒绝并返回具体行号，
    全部合法 → 一个事务落库（失败整批回滚）。
    """
    rows = (payload or {}).get("rows")
    if not isinstance(rows, list) or not rows:
        return JSONResponse({"error": "没有可导入的数据"}, status_code=400)

    cleaned: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for idx, r in enumerate(rows, start=1):
        if not isinstance(r, dict):
            errors.append({"row": idx, "reason": "不是对象"})
            continue
        date = str(r.get("date") or "").strip()
        item = str(r.get("item") or "其他").strip()[:40] or "其他"
        category = str(r.get("category") or "其他").strip() or "其他"
        try:
            amount = float(r.get("amount", 0) or 0)
        except (TypeError, ValueError):
            errors.append({"row": idx, "item": item, "reason": "金额不是数字"})
            continue
        # 格式对不等于日期真实：2026-13-45 过了正则但在 DB 层才炸成 500。
        # 用户传错日期属参数错误，必须在这里拦成 400 并带行号。
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            errors.append({"row": idx, "item": item, "reason": "日期不是有效日历日"})
            continue
        if not math.isfinite(amount) or amount == 0:
            errors.append({"row": idx, "item": item, "reason": "金额必须是有限非零数字"})
            continue
        cleaned.append(
            {
                "date": date,
                "item": item,
                "category": category,
                "amount": amount,
                # 多币种（B-01b）：行里带 currency/fx_rate 则按原币入账并折算基准币
                "currency": str(r.get("currency") or "").strip(),
                "fx_rate": r.get("fx_rate"),
            }
        )

    if errors:
        return JSONResponse(
            {
                "ok": False,
                "error": f"{len(errors)} 行数据不合法，已整批取消（未写入任何数据）",
                "errors": errors[:50],
                "total_errors": len(errors),
            },
            status_code=400,
        )

    # 重复检测（B-02，对标 data-importer 的 ignore_duplicate_transactions /
    # error_if_duplicate_hash）：与库里已有流水或同批前面行「日期+金额+名称+币种」相同。
    on_dup = str((payload or {}).get("on_duplicate") or "skip").strip().lower()
    if on_dup not in ("skip", "error"):
        return JSONResponse({"error": "on_duplicate 只能是 skip 或 error"}, status_code=400)
    base_code = await db.currency.get_base_currency()
    existing_rows = await db.list_transactions()
    dup_keys: set[tuple] = {
        (
            t["date"],
            round(float(t["amount"]), 2),
            t["item"],
            (t.get("currency") or base_code),
        )
        for t in existing_rows
    }
    dup_rows = 0
    kept: list[dict[str, Any]] = []
    for c in cleaned:
        if c.get("currency") and c["currency"].upper() != base_code:
            # 外币行：和库里比的是换算后的基准币金额；缺汇率则留给批量入账报 400
            try:
                _, _, cmp_amt, _ = await db.currency.resolve_entry(
                    c["amount"], c["currency"], c["date"], c.get("fx_rate")
                )
            except ValueError:
                cmp_amt = c["amount"]
        else:
            cmp_amt = c["amount"]
        key = (c["date"], round(float(cmp_amt), 2), c["item"], (c.get("currency") or base_code))
        if key in dup_keys:
            dup_rows += 1
            continue
        dup_keys.add(key)
        kept.append(c)
    if dup_rows and on_dup == "error":
        return JSONResponse(
            {
                "ok": False,
                "error": f"发现 {dup_rows} 条疑似重复流水（与已有记录 日期+金额+名称+币种 相同）；"
                "确认仍要导入请传 on_duplicate=skip（跳过重复）",
                "duplicates": dup_rows,
            },
            status_code=409,
        )
    skipped_duplicates = dup_rows
    if on_dup == "skip":
        cleaned = kept

    try:
        out = await db.add_transactions_batch(cleaned)
    except ValueError as e:
        # 缺汇率 / 金额不合法等入参问题：400 可读文案，不报 500
        return JSONResponse({"ok": False, "error": f"导入失败，已整批取消：{e}"}, status_code=400)
    except Exception as e:  # noqa: BLE001 — 批量写入失败整批回滚
        return JSONResponse({"ok": False, "error": f"写入失败，已回滚：{e}"}, status_code=500)
    return {"ok": True, "imported": out, "failed": [], "skipped_duplicates": skipped_duplicates}


@router.get("/api/import/presets")
async def list_import_presets() -> dict:
    """CSV 列映射预设列表（B-02）。"""
    return {"presets": await db.import_presets.list_presets()}


@router.post("/api/import/presets")
async def save_import_preset(payload: dict) -> dict:
    """保存/覆盖列映射预设：{name, payload:{mapping, delimiter}} 或 {name, mapping, delimiter}。"""
    p = payload or {}
    body = p.get("payload")
    if not isinstance(body, dict):
        body = {"mapping": p.get("mapping") or {}, "delimiter": p.get("delimiter") or ""}
    try:
        return await db.import_presets.save_preset(str(p.get("name") or ""), body)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@router.delete("/api/import/presets/{preset_id}")
async def remove_import_preset(preset_id: int) -> dict:
    return await db.import_presets.delete_preset(preset_id)


@router.get("/api/evaluate")
async def get_evaluate(month: str | None = None) -> dict:
    """运行确定性规则引擎，返回行动项列表（按优先级排序）。

    可选 ?month=YYYY-MM，默认本月。结果为纯本地计算，不调用 LLM。
    """
    m = (month or "").strip()
    if m and not re.fullmatch(r"(20\d{2}|19\d{2})-(0[1-9]|1[0-2])", m):
        return JSONResponse({"error": "月份需为 YYYY-MM（01–12）"}, status_code=400)
    return await evaluate.evaluate_all(month=m)
