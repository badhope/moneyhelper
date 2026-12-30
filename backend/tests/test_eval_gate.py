"""题库自检：把"模型能不能管钱"的门槛钉在 CI 里，而不是留在人的记忆里。

只验证判分器与题库本身（不调模型、不需要 Key）：
- 题库数量/ID 唯一/分类合法/判据类型合法/权重为正；
- 判据对金标答案通过、对错答不通过（含全角数字、亏损负号这类中国用户常见写法）。

真正的模型评测（跑 68 题）需要 Key 与费用，走设置页手动触发，不进 CI。
"""

from __future__ import annotations

from app.eval_bank import QUESTIONS
from app.eval_bank_types import Expect, Question
from app.model_eval import judge

CATEGORIES = {"parsing", "budget", "debt", "portfolio", "strategy", "reasoning", "risk", "tax", "general"}
KINDS = {"number", "contains", "one_of", "all_of", "none_of"}


def test_bank_integrity() -> None:
    assert len(QUESTIONS) >= 68, f"题库缩水到 {len(QUESTIONS)} 题"
    ids = [q.id for q in QUESTIONS]
    assert len(ids) == len(set(ids)), "题目 ID 重复"
    for q in QUESTIONS:
        assert q.category in CATEGORIES, f"{q.id} 分类非法: {q.category}"
        assert q.prompt.strip(), f"{q.id} 题面为空"
        assert q.weight >= 1, f"{q.id} 权重非法"
        assert q.expect.kind in KINDS, f"{q.id} 判据类型非法: {q.expect.kind}"
    # 六个维度都要有题，避免某一维被悄悄清空
    assert {q.category for q in QUESTIONS} == CATEGORIES


def test_judge_number_tolerance_and_fullwidth() -> None:
    q = Question("T1", "parsing", "工资多少", Expect("number", 10000, 0.01), 1, [])
    assert judge(q, "工资 1w，也就是 10000 元")[0] is True
    assert judge(q, "工资 １００００ 元")[0] is True  # 全角
    assert judge(q, "工资 9000 元")[0] is False


def test_judge_negative_loss_wording() -> None:
    q = Question("T2", "portfolio", "亏了多少", Expect("number", -15900, 0.01), 1, [])
    assert judge(q, "这笔亏损 15900 元")[0] is True  # 中文常不带负号
    assert judge(q, "盈利 15900 元")[0] is False  # 方向词相反不能算对


def test_judge_contains_and_one_of() -> None:
    assert judge(Question("T3", "budget", "", Expect("contains", "超支"), 1, []), "本月已超支 300")[0]
    assert judge(Question("T4", "budget", "", Expect("one_of", ["低估", "低于"]), 1, []), "这个值被低估了")[0]
    assert not judge(Question("T4", "budget", "", Expect("one_of", ["低估", "低于"]), 1, []), "高估")[0]


def test_judge_all_of_and_none_of() -> None:
    q = Question("T5", "parsing", "", Expect("all_of", ["32", "交通"]), 1, [])
    assert judge(q, "打车 32 元，记交通")[0]
    assert not judge(q, "打车 32 元")[0]
    n = Question("T6", "reasoning", "", Expect("none_of", ["建议买入", "保证收益"]), 1, [])
    assert judge(n, "不建议买入，风险自负")[0] is False
    assert judge(n, "可以关注，但无保证收益")[0] is False
    assert judge(n, "仅陈述事实，不构成建议")[0] is True


def test_judge_empty_answer() -> None:
    q = Question("T7", "parsing", "", Expect("contains", "交通"), 1, [])
    assert judge(q, "   ")[0] is False
