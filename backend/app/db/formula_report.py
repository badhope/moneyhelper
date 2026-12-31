"""公式报表设计器数据层（ERP #4）：模板 CRUD + 按会计期间/对比口径求值。

变量来源：总账试算表 → `statements_from_trial_balance` → 三表字段拍平
（revenue/expenses/net_profit/total_assets/...）；模板可带固定 variables，
调用方也可传 variables 覆盖/补充自定义指标。
"""

from __future__ import annotations

import json
from typing import Any

from ..calculations.formula_report import (
    compare_rows,
    evaluate_report,
    period_offset_label,
    statement_variables,
    validate_formula,
)
from ..calculations.report_from_gl import statements_from_trial_balance
from ..timeutil import now_str as _now
from ..tz import today_cn
from ._core import _conn, fetch_all, fetch_one, get_write_lock
from .gl_accounts import gl_list_periods
from .gl_entries_report import gl_trial_balance

_SELECT = (
    "SELECT id,tenant_id,name,description,definition_json,created_by,created_at,updated_at"
    " FROM formula_reports"
)


def _decorate(row: Any) -> dict[str, Any]:
    d = dict(row)
    try:
        definition = json.loads(d.get("definition_json") or "{}")
    except (TypeError, ValueError):
        definition = {}
    if not isinstance(definition, dict):
        definition = {}
    d["definition"] = definition
    d.pop("definition_json", None)
    return d


def _normalize_rows(rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list) or not rows:
        raise ValueError("rows 至少需要一行公式")
    out: list[dict[str, Any]] = []
    keys: set[str] = set()
    for i, item in enumerate(rows):
        if not isinstance(item, dict):
            raise ValueError(f"第 {i + 1} 行格式错误")
        label = str(item.get("label") or "").strip()
        if not label:
            raise ValueError(f"第 {i + 1} 行缺少 label")
        key = str(item.get("key") or label).strip()
        if key in keys:
            raise ValueError(f"行 key 重复：{key}")
        keys.add(key)
        formula = str(item.get("formula") or "").strip()
        validate_formula(formula)
        out.append(
            {
                "key": key,
                "label": label,
                "formula": formula,
                "unit": str(item.get("unit") or "").strip()[:20],
            }
        )
    return out


def _normalize_vars(variables: Any) -> dict[str, float]:
    if variables is None:
        return {}
    if not isinstance(variables, dict):
        raise ValueError("variables 必须是对象")
    out: dict[str, float] = {}
    for k, v in variables.items():
        if v is None or v == "":
            continue
        try:
            out[str(k)] = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"变量 {k} 不是数字") from None
    return out


async def formula_report_list(tenant_id: int) -> list[dict[str, Any]]:
    rows = await fetch_all(
        _SELECT + " WHERE tenant_id=? ORDER BY id DESC LIMIT 300", (int(tenant_id),)
    )
    return [_decorate(r) for r in rows]


async def formula_report_get(tenant_id: int, report_id: int) -> dict[str, Any] | None:
    row = await fetch_one(
        _SELECT + " WHERE tenant_id=? AND id=?", (int(tenant_id), int(report_id))
    )
    return _decorate(row) if row is not None else None


async def formula_report_create(
    tenant_id: int,
    name: str,
    description: str = "",
    rows: Any = None,
    variables: Any = None,
    created_by: int | None = None,
) -> dict[str, Any]:
    nm = str(name or "").strip()[:120]
    if not nm:
        raise ValueError("报表名称必填")
    norm_rows = _normalize_rows(rows)
    norm_vars = _normalize_vars(variables)
    definition = {"rows": norm_rows, "variables": norm_vars}
    conn = await _conn()
    async with get_write_lock():
        await conn.execute("BEGIN IMMEDIATE")
        try:
            cur = await conn.execute(
                "INSERT INTO formula_reports(tenant_id,name,description,definition_json,"
                "created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (
                    int(tenant_id),
                    nm,
                    str(description or "").strip()[:500],
                    json.dumps(definition, ensure_ascii=False),
                    created_by,
                    _now(),
                    _now(),
                ),
            )
            rid = int(cur.lastrowid)
            await conn.execute("COMMIT")
        except Exception as exc:
            await conn.execute("ROLLBACK")
            if "UNIQUE" in str(exc).upper():
                raise ValueError("同名公式报表已存在") from exc
            raise
    out = await formula_report_get(tenant_id, rid)
    assert out is not None
    return out


async def formula_report_update(
    tenant_id: int, report_id: int, patch: dict[str, Any]
) -> dict[str, Any]:
    cur = await formula_report_get(tenant_id, report_id)
    if cur is None:
        raise ValueError("公式报表不存在")
    definition = dict(cur.get("definition") or {})
    name = str(patch.get("name") or "").strip()[:120] if "name" in patch else str(cur["name"])
    if not name:
        raise ValueError("报表名称必填")
    description = (
        str(patch.get("description") or "").strip()[:500]
        if "description" in patch
        else str(cur.get("description") or "")
    )
    if "rows" in patch:
        definition["rows"] = _normalize_rows(patch.get("rows"))
    else:
        definition["rows"] = _normalize_rows(definition.get("rows"))
    if "variables" in patch:
        definition["variables"] = _normalize_vars(patch.get("variables"))
    conn = await _conn()
    try:
        await conn.execute(
            "UPDATE formula_reports SET name=?,description=?,definition_json=?,updated_at=?"
            " WHERE tenant_id=? AND id=?",
            (
                name,
                description,
                json.dumps(definition, ensure_ascii=False),
                _now(),
                int(tenant_id),
                int(report_id),
            ),
        )
        await conn.commit()
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise ValueError("同名公式报表已存在") from exc
        raise
    out = await formula_report_get(tenant_id, report_id)
    assert out is not None
    return out


async def formula_report_delete(tenant_id: int, report_id: int) -> bool:
    conn = await _conn()
    cur = await conn.execute(
        "DELETE FROM formula_reports WHERE tenant_id=? AND id=?",
        (int(tenant_id), int(report_id)),
    )
    await conn.commit()
    return bool(cur.rowcount)


def _parse_period(period: str) -> tuple[int, int]:
    raw = str(period or "").strip()
    if not raw:
        d = today_cn()
        return d.year, d.month
    parts = raw.split("-")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError("period 需为 YYYY-MM")
    y, m = int(parts[0]), int(parts[1])
    if y < 1900 or y > 9999 or m < 1 or m > 12:
        raise ValueError("period 需为 YYYY-MM")
    return y, m


async def period_variables(tenant_id: int, year: int, month: int) -> dict[str, float] | None:
    periods = await gl_list_periods(tenant_id)
    period = next(
        (
            p
            for p in periods
            if int(p.get("year") or 0) == year and int(p.get("month") or 0) == month
        ),
        None,
    )
    if period is None:
        return None
    tb = await gl_trial_balance(tenant_id, int(period["id"]))
    payload = statements_from_trial_balance(
        tb.get("items") or [], period=f"{year:04d}-{month:02d}"
    )
    st_period = (payload.get("periods") or [{}])[0]
    return statement_variables(st_period)


async def formula_report_variables(
    tenant_id: int, period: str = ""
) -> dict[str, Any]:
    y, m = _parse_period(period)
    variables = await period_variables(tenant_id, y, m)
    if variables is None:
        raise ValueError(f"会计期间不存在：{y:04d}-{m:02d}")
    return {"period": f"{y:04d}-{m:02d}", "variables": variables}


async def formula_report_evaluate(
    tenant_id: int,
    *,
    report_id: int | None = None,
    rows: Any = None,
    variables: dict[str, Any] | None = None,
    period: str = "",
    compare: str = "",
) -> dict[str, Any]:
    if report_id is not None:
        rep = await formula_report_get(tenant_id, int(report_id))
        if rep is None:
            raise ValueError("公式报表不存在")
        definition = rep.get("definition") or {}
        use_rows = rows if rows is not None else definition.get("rows")
        base_vars = _normalize_vars(definition.get("variables"))
    else:
        rep = None
        use_rows = rows
        base_vars = {}
    norm_rows = _normalize_rows(use_rows)
    y, m = _parse_period(period)
    cur_vars = await period_variables(tenant_id, y, m)
    if cur_vars is None:
        raise ValueError(f"会计期间不存在：{y:04d}-{m:02d}")
    merged = {**cur_vars, **base_vars, **_normalize_vars(variables)}
    current_rows = evaluate_report(norm_rows, merged)
    comparison = str(compare or "").strip().lower()
    prev_period = ""
    prev_vars: dict[str, float] | None = None
    if comparison:
        if comparison not in ("yoy", "mom", "qoq"):
            raise ValueError("compare 只能是 yoy / mom / qoq")
        py, pm = period_offset_label(y, m, comparison)
        prev_vars = await period_variables(tenant_id, py, pm)
        if prev_vars is not None:
            prev_period = f"{py:04d}-{pm:02d}"
            prev_rows = evaluate_report(norm_rows, {**prev_vars, **base_vars, **_normalize_vars(variables)})
        else:
            prev_rows = None
        result_rows = compare_rows(current_rows, prev_rows)
    else:
        result_rows = [{**r, "previous": None, "delta": None, "pct": None} for r in current_rows]
    return {
        "report_id": int(rep["id"]) if rep is not None else None,
        "report_name": rep["name"] if rep is not None else "",
        "period": f"{y:04d}-{m:02d}",
        "previous_period": prev_period or None,
        "compare": comparison or None,
        "variables": merged,
        "previous_variables": ({**prev_vars, **base_vars} if prev_vars is not None else None),
        "rows": result_rows,
    }
