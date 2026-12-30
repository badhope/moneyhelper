"""A-15 记忆召回质量：虚词单字不产生噪声、score 随结果返回、中英混合。

修复前实测（5 条记忆）：
- 「我是谁」→ 召回全部 5 条（每条都含「我」→ 单字虚词重合，BM25 分数恒正）
- 「我周末喜欢干嘛」→ 召回 5 条噪声，只有 1 条相关
- mem.recall 返回的 score 恒为 0（memory_retrieve 没把分数带在行上）
"""

from __future__ import annotations

from app.db.memory import memory_retrieve

ROWS = [
    {"id": 1, "content": "我每个月10号要还房贷 5000 元"},
    {"id": 2, "content": "我在 2027 年准备买房，首付还差 30 万"},
    {"id": 3, "content": "我喜欢喝拿铁，不太吃辣"},
    {"id": 4, "content": "我的工资是每月 15000 元，年终奖另算"},
    {"id": 5, "content": "我有一张信用卡，额度 2 万元"},
]


def test_pronoun_query_recalls_nothing() -> None:
    assert memory_retrieve("我是谁", ROWS) == []


def test_filler_question_only_hits_relevant() -> None:
    hits = memory_retrieve("我周末喜欢干嘛", ROWS)
    assert [h["id"] for h in hits] == [3]


def test_relevant_query_keeps_ranking_and_score() -> None:
    hits = memory_retrieve("还房贷是几号", ROWS)
    assert hits and hits[0]["id"] == 1
    assert hits[0]["score"] > 0
    by_buy = memory_retrieve("买房 首付", ROWS)
    assert by_buy[0]["id"] == 2 and by_buy[0]["score"] > 0


def test_mixed_english_query() -> None:
    rows = [
        {"id": 1, "content": "我买的是 ETF 定投，每月 3000"},
        {"id": 2, "content": "喜欢喝拿铁"},
    ]
    hits = memory_retrieve("etf 定投", rows)
    assert hits and hits[0]["id"] == 1
    assert memory_retrieve("coffee", rows) == []