"""XLSX 账单表格转 CSV 文本（openpyxl 成熟库，不手写 OOXML/ZIP 解析）。

只做「把第一张（或指定）工作表转成 CSV 行」这一件事；列映射/日期补年/去重
全部复用现有通用导入链路（csvimport + /api/import/generic），保证 XLSX 与 CSV
的行识别、预览与入账行为完全一致。

安全限制：文件上限 10MB、压缩包条目 ≤ 2000、解压总量 ≤ 100MB、行数 ≤ 50000、
列数 ≤ 200；公式单元格只取缓存值（data_only=True），不执行宏（仅 .xlsx）。
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, datetime, time
from typing import Any

MAX_XLSX_BYTES = 10 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000
MAX_UNZIPPED_BYTES = 100 * 1024 * 1024
MAX_ROWS = 50_000
MAX_COLS = 200


class XlsxError(ValueError):
    """XLSX 无法读取或超出安全限制（可读中文提示）。"""


def _check_zip_safety(raw: bytes) -> None:
    if len(raw) > MAX_XLSX_BYTES:
        raise XlsxError(f"XLSX 文件超过 {MAX_XLSX_BYTES // 1024 // 1024}MB 上限")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise XlsxError(
            "不是有效的 XLSX 文件（仅支持 .xlsx，不支持旧版 .xls）"
        ) from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise XlsxError("XLSX 压缩包条目过多，已拒绝")
        if sum(i.file_size for i in infos) > MAX_UNZIPPED_BYTES:
            raise XlsxError("XLSX 解压后体积过大，已拒绝")


def _cell_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        # 含时间的时间戳保留到秒；纯日期只输出日期
        if v.time() == time(0, 0):
            return v.date().isoformat()
        return v.isoformat(sep=" ", timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return format(v, ".15g")
    return str(v).strip()


def xlsx_to_csv(raw: bytes, sheet: str | None = None) -> tuple[str, str]:
    """把 XLSX 的目标工作表转成 CSV 文本，返回 (csv_text, sheet_name)。"""
    _check_zip_safety(raw)
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover — 依赖缺失时的可读降级
        raise XlsxError("服务端未安装 openpyxl，无法解析 XLSX") from exc

    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 — openpyxl 对损坏文件抛多种异常
        raise XlsxError(f"无法读取 XLSX：{exc}") from exc

    try:
        if sheet:
            if sheet not in wb.sheetnames:
                raise XlsxError(f"找不到工作表「{sheet}」")
            ws = wb[sheet]
        else:
            ws = wb.active or wb[wb.sheetnames[0]]

        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        wrote = 0
        for row in ws.iter_rows(values_only=True):
            if wrote >= MAX_ROWS:
                raise XlsxError(f"工作表超过 {MAX_ROWS} 行上限，请先拆分后再导入")
            cells = [_cell_text(v) for v in (row or ())[:MAX_COLS]]
            # 整行为空（尾部格式化空行很常见）不写入，避免 csvimport 误判 skipped
            if not any(c != "" for c in cells):
                continue
            while cells and cells[-1] == "":
                cells.pop()
            writer.writerow(cells)
            wrote += 1
        if wrote == 0:
            raise XlsxError("工作表没有可读取的数据")
        return out.getvalue(), str(ws.title)
    finally:
        wb.close()
