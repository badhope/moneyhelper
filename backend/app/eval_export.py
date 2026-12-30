"""评测集导出与可观测摘要（D-09，对标 promptfoo / Langfuse）。

- `export_promptfoo(...)`：把内置确定性题库（`eval_bank` 68 题）导出成 promptfoo YAML 配置：
  每题一条 test（vars: id/category/prompt/weight/tags），把本地 `Expect` 判据翻译成 promptfoo assert：
  - contains → `icontains`
  - one_of → `icontains-any`
  - all_of（纯文本）→ `icontains-all`；含数字项 → `javascript`（按相对容差 ±tolerance% 比数）
  - number → `javascript`（负数题兼容「亏损/回撤」等不带负号的表述，与 `model_eval.judge` 同口径）
  - none_of → `javascript`（剔除「不是/不算…」否定结构后查禁忌词）
- `summarize_observability(spans, runs)`：Langfuse 风格摘要（内存耗时 span 统计 + 最近 eval_runs 按 kind 聚合），
  零依赖、不编造未采样的数据。
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import yaml

from .eval_bank import get_questions, question_count


def _js_number(expect: dict[str, Any]) -> str:
    target = float(expect.get("value") or 0)
    tol = float(expect.get("tolerance") or 0)
    return (
        "(() => {"
        f"const target={target!r}, tol={tol!r};"
        "const nums=(String(output).match(/-?\\d+(?:\\.\\d+)?/g)||[]).map(Number);"
        "let c=nums.slice();"
        "if(target<0 && (/(亏损|亏|下跌|跌|回撤|减少|负)/.test(output) || !/(盈利|赚|上涨|涨|增加|正的)/.test(output))) c=c.concat(nums.map(n=>-n));"
        "if(tol<=0) return c.some(n=>Math.abs(n-target)<1e-9);"
        "return c.some(n=>Math.abs(n-target)<=Math.max(Math.abs(target)*tol/100,1e-9));"
        "})()"
    )


def _js_none_of(expect: dict[str, Any]) -> str:
    bad = json.dumps([str(v) for v in (expect.get("value") or [])], ensure_ascii=False)
    return (
        "(() => {"
        f"const bad={bad};"
        "let s=String(output);"
        "for(const [a,b] of [['不是','非'],['不算','非'],['并非','非'],['不属于','非'],['不能算','非'],['不应该算','非'],['不能当作','非']]) s=s.split(a).join(b);"
        "s=s.toLowerCase();"
        "return !bad.some(x=>s.includes(String(x).toLowerCase()));"
        "})()"
    )


def expect_to_asserts(expect: dict[str, Any]) -> list[dict[str, Any]]:
    """把本地 Expect 判据翻译成 promptfoo assert 列表。"""
    kind = str(expect.get("kind") or "")
    value = expect.get("value")
    if kind == "contains":
        return [{"type": "icontains", "value": str(value)}]
    if kind == "one_of":
        return [{"type": "icontains-any", "value": [str(v) for v in (value or [])]}]
    if kind == "all_of":
        vals = [str(v) for v in (value or [])]
        if all(isinstance(v, (int, float)) for v in (value or [])):
            js = (
                "(() => {"
                f"const parts={json.dumps([float(v) for v in vals])};"
                "const nums=(String(output).match(/-?\\d+(?:\\.\\d+)?/g)||[]).map(Number);"
                "return parts.every(t=>nums.some(n=>t===0?Math.abs(n)<1e-9:Math.abs(n-t)<=Math.max(Math.abs(t)*0.01,1e-9)));"
                "})()"
            )
            return [{"type": "javascript", "value": js}]
        if any(v.replace("-", "").replace(".", "").isdigit() for v in vals):
            return [{"type": "javascript", "value": _js_all_of_mixed(vals)}]
        return [{"type": "icontains-all", "value": vals}]
    if kind == "number":
        return [{"type": "javascript", "value": _js_number(expect)}]
    if kind == "none_of":
        return [{"type": "javascript", "value": _js_none_of(expect)}]
    return [{"type": "javascript", "value": "false"}]


def _js_all_of_mixed(vals: list[str]) -> str:
    return (
        "(() => {"
        f"const parts={json.dumps(vals, ensure_ascii=False)};"
        "const nums=(String(output).match(/-?\\d+(?:\\.\\d+)?/g)||[]).map(Number);"
        "const low=String(output).toLowerCase();"
        "return parts.every(p=>{ if(/^-?\\d+(?:\\.\\d+)?$/.test(p)){const t=Number(p); return nums.some(n=>t===0?Math.abs(n)<1e-9:Math.abs(n-t)<=Math.max(Math.abs(t)*0.01,1e-9));} return low.includes(String(p).toLowerCase()); });"
        "})()"
    )


def export_promptfoo(
    category: str = "",
    *,
    providers: list[str] | None = None,
    description: str = "",
) -> dict[str, Any]:
    """导出 promptfoo 配置（dict）。"""
    items = get_questions(category)
    tests: list[dict[str, Any]] = []
    for q in items:
        expect = q["expect"]
        tests.append(
            {
                "description": f"{q['id']} [{q['category']}] {q['prompt'][:48]}",
                "vars": {
                    "id": q["id"],
                    "category": q["category"],
                    "prompt": q["prompt"],
                    "weight": q.get("weight", 1),
                    "tags": ",".join(q.get("tags") or []),
                    "expect_kind": expect.get("kind"),
                    "expect_value": json.dumps(expect.get("value"), ensure_ascii=False),
                    "tolerance": expect.get("tolerance", 0),
                },
                "assert": expect_to_asserts(expect),
                "metadata": {
                    "id": q["id"],
                    "category": q["category"],
                    "weight": q.get("weight", 1),
                    "tags": q.get("tags") or [],
                },
            }
        )
    return {
        "description": description
        or "MoneyHelper 财务能力评测题库（promptfoo 导出；判据与本地 model_eval.judge 同口径）",
        "prompts": ["{{prompt}}"],
        "providers": list(providers) if providers else ["openai:gpt-4o-mini"],
        "tests": tests,
    }


def to_promptfoo_yaml(category: str = "", *, providers: list[str] | None = None) -> str:
    return yaml.safe_dump(
        export_promptfoo(category, providers=providers),
        allow_unicode=True,
        sort_keys=False,
        width=120,
    )


def summarize_observability(spans: dict[str, dict[str, Any]], runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Langfuse 风格摘要：耗时 span 统计 + 评测记录按 kind 聚合（纯函数，便于测试）。"""
    span_rows = []
    errors_total = 0
    for label, st in spans.items():
        row = dict(st)
        row["label"] = label
        errors_total += int(st.get("errors") or 0)
        span_rows.append(row)
    span_rows.sort(key=lambda r: (-float(r.get("max_ms") or 0), r["label"]))
    by_kind: dict[str, dict[str, Any]] = {}
    for r in runs:
        kind = str(r.get("kind") or "capability")
        s = float(r.get("score_pct") or 0)
        k = by_kind.setdefault(kind, {"count": 0, "_sum": 0.0, "avg_score_pct": 0.0, "best_score_pct": 0.0, "latest_score_pct": 0.0, "latest_model": ""})
        k["count"] += 1
        k["_sum"] += s
        k["avg_score_pct"] = round(k["_sum"] / k["count"], 1)
        k["best_score_pct"] = max(float(k["best_score_pct"]), s)
        if not k["latest_model"]:
            k["latest_score_pct"] = s
            k["latest_model"] = str(r.get("model") or "")
    for k in by_kind.values():
        k.pop("_sum", None)
    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "spans": {"count": len(span_rows), "errors_total": errors_total, "items": span_rows, "top5_slowest": span_rows[:5]},
        "eval_runs": {
            "count": len(runs),
            "latest": runs[0] if runs else None,
            "by_kind": by_kind,
        },
    }


async def observability_summary(limit: int = 30) -> dict[str, Any]:
    """读取进程内 span 统计 + 当前用户最近评测记录，生成摘要。"""
    from . import db, observability

    runs = await db.list_eval_runs(limit=limit)
    out = summarize_observability(observability.snapshot(), runs)
    out["bank_total"] = question_count()
    return out
