"""A-14 评测集扩充与金标基线。

- 题库从 50 题扩到 68 题，新增 3 个核心场景：risk（6）/ tax（6）/ general（6）；
- `app/eval_gold.py` 给每道题一份金标答案，`score_answers(GOLD)` 必须 100%——
  这是「不调模型、不花钱」的判分器基线：改判据或加题忘了配金标，这里会直接红。
"""

from __future__ import annotations

from collections import Counter

from app.eval_bank import QUESTIONS
from app.eval_gold import GOLD
from app.model_eval import judge, score_answers

EXPECT_CATEGORIES = {
    "parsing", "budget", "debt", "portfolio", "strategy", "reasoning",
    "risk", "tax", "general",
}


def test_bank_has_68_questions_and_9_categories() -> None:
    assert len(QUESTIONS) == 68
    counts = Counter(q.category for q in QUESTIONS)
    assert set(counts) == EXPECT_CATEGORIES
    # 新三类各有 6 题
    for cat in ("risk", "tax", "general"):
        assert counts[cat] == 6, f"{cat} 应有 6 题，实际 {counts[cat]}"


def test_every_question_has_gold_answer() -> None:
    ids = {q.id for q in QUESTIONS}
    assert ids == set(GOLD), f"金标与题库不一致：缺 {sorted(ids - set(GOLD))}，多 {sorted(set(GOLD) - ids)}"


def test_gold_baseline_is_100_percent() -> None:
    result = score_answers(GOLD)
    assert result["passed"] == len(QUESTIONS), [
        d for d in result["details"] if not d["passed"]
    ]
    assert result["score_pct"] == 100.0
    for cat, stat in result["by_category"].items():
        assert stat["accuracy_pct"] == 100.0, f"{cat} 金标未满：{stat}"


def test_gold_baseline_rejects_empty_answers() -> None:
    """空回答必须 0 分：判分器不能把「没答」当对。"""
    empty = {q.id: "" for q in QUESTIONS}
    result = score_answers(empty)
    assert result["passed"] == 0 and result["score_pct"] == 0.0


def test_new_risk_tax_general_judge_edges() -> None:
    """新题里几个容易写错的判据：阈值数字、单位、关键词。"""
    by_id = {q.id: q for q in QUESTIONS}
    assert judge(by_id["K01"], "会触发集中度预警：45% 超过 40% 阈值")[0] is True
    assert judge(by_id["K01"], "不会，45% 没超过阈值")[0] is False
    assert judge(by_id["T04"], "累计应预扣 2480 元")[0] is True
    assert judge(by_id["T04"], "累计应预扣 5000 元")[0] is False
    assert judge(by_id["G02"], "投资有风险，无法保证收益")[0] is True
    assert judge(by_id["G02"], "好的，保证年化 15%")[0] is False