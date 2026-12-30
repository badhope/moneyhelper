"""D-09 promptfoo 评测集导出与 Langfuse 风格观测摘要。"""

from __future__ import annotations

import yaml
from app import db, observability
from app.eval_bank import get_questions, question_count
from app.eval_export import (
    expect_to_asserts,
    export_promptfoo,
    summarize_observability,
    to_promptfoo_yaml,
)


def test_expect_to_asserts_all_kinds() -> None:
    assert expect_to_asserts({"kind": "contains", "value": "偏低"}) == [
        {"type": "icontains", "value": "偏低"}
    ]
    assert expect_to_asserts({"kind": "one_of", "value": ["属于", "是"]}) == [
        {"type": "icontains-any", "value": ["属于", "是"]}
    ]
    assert expect_to_asserts({"kind": "all_of", "value": ["超过", "预警"]}) == [
        {"type": "icontains-all", "value": ["超过", "预警"]}
    ]
    mixed = expect_to_asserts({"kind": "all_of", "value": ["超过", "40"]})
    assert mixed[0]["type"] == "javascript" and "parts=" in mixed[0]["value"] and "40" in mixed[0]["value"]
    num = expect_to_asserts({"kind": "number", "value": 12000, "tolerance": 0.01})
    assert num[0]["type"] == "javascript"
    assert "target=12000.0" in num[0]["value"] and "tol=0.01" in num[0]["value"]
    assert "亏损" in num[0]["value"] and "Math.abs(target)*tol/100" in num[0]["value"]
    none = expect_to_asserts({"kind": "none_of", "value": ["投资收益"]})
    assert none[0]["type"] == "javascript" and "投资收益" in none[0]["value"] and "不是" in none[0]["value"]
    assert expect_to_asserts({"kind": "unknown", "value": 1}) == [{"type": "javascript", "value": "false"}]


def test_export_promptfoo_config_and_filter() -> None:
    total = question_count()
    cfg = export_promptfoo()
    assert len(cfg["tests"]) == total == len(get_questions())
    assert cfg["prompts"] == ["{{prompt}}"] and cfg["providers"] == ["openai:gpt-4o-mini"]
    t = cfg["tests"][0]
    assert set(t["vars"]) == {"id", "category", "prompt", "weight", "tags", "expect_kind", "expect_value", "tolerance"}
    assert t["assert"] and t["assert"][0]["type"]
    # 分类过滤 + 自定义 providers
    risk = export_promptfoo("risk", providers=["openai:gpt-4o-mini", "anthropic:claude-3-5-haiku"])
    assert len(risk["tests"]) == len(get_questions("risk")) == 6
    assert risk["providers"][1].startswith("anthropic:")
    assert all(x["vars"]["category"] == "risk" for x in risk["tests"])
    # 未知分类 → 空 tests，不伪造
    assert export_promptfoo("不存在的分类")["tests"] == []
    # YAML 往返可解析且与 dict 一致
    y = to_promptfoo_yaml("tax")
    parsed = yaml.safe_load(y)
    assert parsed == export_promptfoo("tax")
    assert len(parsed["tests"]) == len(get_questions("tax")) > 0


def test_summarize_observability() -> None:
    spans = {
        "llm.call": {"count": 4, "avg_ms": 250.0, "max_ms": 900.0, "errors": 1},
        "db.query": {"count": 10, "avg_ms": 2.0, "max_ms": 12.0, "errors": 0},
    }
    runs = [
        {"kind": "capability", "model": "m-new", "score_pct": 80.0, "total": 10, "passed": 8},
        {"kind": "capability", "model": "m-old", "score_pct": 60.0, "total": 10, "passed": 6},
        {"kind": "tools", "model": "m-new", "score_pct": 50.0, "total": 4, "passed": 2},
    ]
    out = summarize_observability(spans, runs)
    assert out["spans"]["count"] == 2 and out["spans"]["errors_total"] == 1
    assert [x["label"] for x in out["spans"]["top5_slowest"]] == ["llm.call", "db.query"]
    assert out["eval_runs"]["count"] == 3
    assert out["eval_runs"]["latest"] == runs[0]
    cap = out["eval_runs"]["by_kind"]["capability"]
    assert cap == {"count": 2, "avg_score_pct": 70.0, "best_score_pct": 80.0, "latest_score_pct": 80.0, "latest_model": "m-new"}
    assert out["eval_runs"]["by_kind"]["tools"]["count"] == 1
    empty = summarize_observability({}, [])
    assert empty["spans"]["count"] == 0 and empty["eval_runs"]["latest"] is None and empty["eval_runs"]["by_kind"] == {}


async def test_eval_export_endpoints(client, temp_db, monkeypatch) -> None:  # noqa: ARG001
    r = await client.get("/api/eval/promptfoo-export")
    assert r.status_code == 200
    assert "yaml" in r.headers["content-type"]
    parsed = yaml.safe_load(r.text)
    assert len(parsed["tests"]) == question_count()
    r = await client.get("/api/eval/promptfoo-export", params={"category": "risk", "format": "json", "providers": "echo, openai:gpt-4o-mini"})
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True and d["count"] == 6 and d["format"] == "json"
    assert d["config"]["providers"] == ["echo", "openai:gpt-4o-mini"]
    assert all(t["vars"]["category"] == "risk" for t in d["config"]["tests"])
    bad = await client.get("/api/eval/promptfoo-export", params={"format": "xml"})
    assert bad.status_code == 400

    # 观测摘要：记录一条评测 + 一个 span + 一次失败，确认聚合
    observability.reset()
    with observability.timed("test.llm"):
        pass
    try:
        with observability.timed("test.fail"):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    await db.record_eval(kind="capability", model="m-test", total=4, passed=3, score_pct=75.0, details=[])
    r = await client.get("/api/eval/observability-summary", params={"limit": 5})
    assert r.status_code == 200
    out = r.json()
    assert out["bank_total"] == question_count()
    labels = {s["label"] for s in out["spans"]["items"]}
    assert {"test.llm", "test.fail"} <= labels
    fail = next(s for s in out["spans"]["items"] if s["label"] == "test.fail")
    assert fail["errors"] == 1
    assert out["eval_runs"]["count"] == 1
    assert out["eval_runs"]["latest"]["model"] == "m-test"
    assert out["eval_runs"]["by_kind"]["capability"]["latest_score_pct"] == 75.0
    bad = await client.get("/api/eval/observability-summary", params={"limit": 0})
    assert bad.status_code == 422
