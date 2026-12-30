"""能力评测路由（M6.3）：题库 / 判分 / 排行榜。

定位：把"这个模型能不能管钱"从主观印象变成可复现的分数。
- 题库与判据都是确定性的，任何人可以用同一套题复跑。
- 未配置模型时明确返回未评分，不生成假成绩。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from .. import db, model_eval
from ..eval_bank import get_questions, question_count
from ..logging_utils import get_logger as _get_logger

log = _get_logger(__name__)

router = APIRouter()



@router.get("/api/eval/questions")
async def eval_questions(category: str = Query(default="")) -> dict[str, Any]:
    """题库（含判据），供前端展示与他人复现。"""
    items = get_questions(category)
    return {
        "count": len(items),
        "total": question_count(),
        "categories": sorted({q["category"] for q in get_questions()}),
        "questions": items,
    }


@router.post("/api/eval/run")
async def eval_run(payload: dict | None = None) -> dict[str, Any]:
    """用当前配置模型跑一遍题库。payload: {model?, category?, max_questions?}"""
    payload = payload or {}
    model = str(payload.get("model") or "")
    category = str(payload.get("category") or "")
    try:
        max_q = int(payload.get("max_questions") or 0)
    except (TypeError, ValueError):
        max_q = 0
    result = await model_eval.evaluate_model(model, category, max_questions=max_q)
    if result.get("scored"):
        # 与夜间工具评测共用 eval_runs：一次评测一条记录，趋势/排行榜都从库里读
        await db.record_eval(
            kind="capability",
            model=str(result.get("model") or ""),
            total=int(result.get("question_count") or 0),
            passed=int(result.get("passed") or 0),
            score_pct=result.get("score_pct"),
            details=result.get("details") or [],
        )
    return result


@router.post("/api/eval/score")
async def eval_score(payload: dict) -> dict[str, Any]:
    """对已有回答判分（离线评测 / 对比不同模型输出用）。payload: {answers, category?}"""
    answers = payload.get("answers")
    if not isinstance(answers, dict):
        raise HTTPException(400, "answers 必须是 {题目ID: 回答} 的对象")
    category = str(payload.get("category") or "")
    return model_eval.score_answers({str(k): str(v) for k, v in answers.items()}, category)


@router.post("/api/eval/ledger")
async def eval_ledger(payload: dict | None = None) -> dict[str, Any]:
    """把评测错题沉淀到经验库（reflections），供后续问答引用。

    payload: {details?: [...], model?: str}；不传 details 时使用最近一次评测结果。
    只写判错的题，且同一题同一模型不重复写（add_reflection 自带去重）。
    """
    payload = payload or {}
    details = payload.get("details")
    model = str(payload.get("model") or "default")
    if not isinstance(details, list) or not details:
        latest = await db.latest_eval()
        if not latest:
            return {"ok": False, "error": "还没有可沉淀的评测结果，先跑一次 /api/eval/run"}
        details = latest.get("details") or []
        model = str(latest.get("model") or "default")
    wrong = [d for d in details if isinstance(d, dict) and not d.get("passed")]
    written = 0
    for d in wrong:
        qid = str(d.get("id") or "")
        question = str(d.get("prompt") or "")
        if not question:
            question = next((q["prompt"] for q in get_questions() if q["id"] == qid), "")
        expected = d.get("expect") or d.get("reason") or ""
        answer = str(d.get("answer_preview") or d.get("answer") or "")[:200]
        lesson = f"[{qid}] {question[:120]} → 判据 {expected}；实际回答 {answer}"
        try:
            await db.add_reflection(
                tool=f"eval:{model}",
                args={"question_id": qid, "expected": expected, "answer": answer},
                error=str(d.get("reason") or "判分未通过")[:300],
                lesson=lesson,
            )
            written += 1
        except Exception:  # noqa: BLE001 — 单题写入失败不阻断
            continue
    return {"ok": True, "wrong": len(wrong), "written": written, "model": model}


@router.get("/api/eval/ledger")
async def eval_ledger_list(limit: int = 50) -> dict[str, Any]:
    return {"reflections": await db.list_reflections(limit)}


@router.get("/api/eval/leaderboard")
async def eval_leaderboard(kind: str = Query(default="capability")) -> dict[str, Any]:
    """排行榜：库里每个模型最近一次成绩，按分数降序。默认只排能力评测（同一口径可比）。"""
    rows = await db.eval_leaderboard(kind=kind)
    return {"count": len(rows), "leaderboard": rows}


@router.get("/api/eval/history")
async def eval_history(limit: int = 30, kind: str = Query(default="")) -> dict[str, Any]:
    """评测趋势：能力/工具两种口径同一张表，前端按 kind 区分展示。"""
    rows = await db.list_eval_runs(limit=limit, kind=kind)
    return {"count": len(rows), "runs": rows}


# ---------------------------------------------------------------------------
# 候选评测题：点踩样本 → 人工确认 → 导出 CASES
# ---------------------------------------------------------------------------


@router.get("/api/eval/candidates")
async def eval_candidates(status: str = Query(default="pending")) -> dict[str, Any]:
    items = await db.list_candidates(status)
    return {"items": items, "count": len(items)}


@router.get("/api/eval/candidates/export")
async def eval_candidates_export() -> dict[str, Any]:
    """已采纳候选 → ai_finance_eval.py 的 CASES 片段（前端复制进脚本）。"""
    return {"cases": await db.export_cases()}


@router.post("/api/eval/candidates/{cid}")
async def eval_candidate_decide(cid: int, payload: dict | None = None) -> dict[str, Any]:
    status = str((payload or {}).get("status") or "").strip()
    try:
        ok = await db.set_candidate_status(cid, status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail="候选不存在")
    return {"ok": True, "status": status}


@router.get("/api/eval/promptfoo-export")
async def eval_promptfoo_export(
    category: str = Query(default=""),
    format: str = Query(default="yaml"),
    providers: str = Query(default=""),
) -> Any:
    """把内置题库导出为 promptfoo 配置（D-09）：format=yaml（默认）或 json。"""
    from fastapi.responses import Response

    from ..eval_export import export_promptfoo, to_promptfoo_yaml

    fmt = (format or "yaml").lower()
    if fmt not in ("yaml", "json"):
        raise HTTPException(400, "format 仅支持 yaml 或 json")
    prov = [p.strip() for p in providers.split(",") if p.strip()] or None
    if fmt == "yaml":
        return Response(content=to_promptfoo_yaml(category, providers=prov), media_type="application/x-yaml")
    cfg = export_promptfoo(category, providers=prov)
    return {"ok": True, "count": len(cfg["tests"]), "format": "json", "config": cfg}


@router.get("/api/eval/observability-summary")
async def eval_observability_summary(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
    """观测摘要（D-09，对标 Langfuse）：内存 span 统计 + 最近评测记录按 kind 聚合。"""
    from ..eval_export import observability_summary

    return await observability_summary(limit=limit)
