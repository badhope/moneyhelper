#!/usr/bin/env python3
"""题库/判分器门禁（不调模型、不需要 Key）。

为什么放 CI：题目和判据是"模型能不能管钱"的标准，标准本身一旦被改坏或悄悄缩水，
后面所有评测分数都不可信。这里只校验结构与金标判分，不产生任何模型费用。
真正的 50 题评测（要 Key、要花钱）仍在设置页手动触发。
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# 只借用题库/判分这两个纯模块，不触发 app/__init__ 的第三方依赖导入
# （CI 的 hygiene 作业不装后端依赖，否则为了校验 50 道题要装 60 个包）。
_pkg = types.ModuleType("app")
_pkg.__path__ = [str(ROOT / "backend" / "app")]
sys.modules.setdefault("app", _pkg)

from app.eval_bank import QUESTIONS  # noqa: E402
from app.eval_bank_types import Expect, Question  # noqa: E402
from app.model_eval import judge  # noqa: E402

CATEGORIES = {
    "parsing", "budget", "debt", "portfolio", "strategy", "reasoning",
    "risk", "tax", "general",
}
KINDS = {"number", "contains", "one_of", "all_of", "none_of"}


def fail(msg: str) -> None:
    print(f"[eval-gate] FAIL: {msg}")
    raise SystemExit(1)


def main() -> None:
    if len(QUESTIONS) < 50:
        fail(f"题库只剩 {len(QUESTIONS)} 题（应 ≥50）")
    ids = [q.id for q in QUESTIONS]
    if len(set(ids)) != len(ids):
        fail("题目 ID 重复")
    for q in QUESTIONS:
        if q.category not in CATEGORIES:
            fail(f"{q.id} 分类非法: {q.category}")
        if q.expect.kind not in KINDS:
            fail(f"{q.id} 判据非法: {q.expect.kind}")
        if q.weight < 1 or not q.prompt.strip():
            fail(f"{q.id} 权重或题面非法")
    if {q.category for q in QUESTIONS} != CATEGORIES:
        fail(f"维度缺失: {CATEGORIES - {q.category for q in QUESTIONS}}")

    # 金标判分：数字容差 / 全角 / 亏损负号 / 子串 / 互斥词
    cases = [
        (Question("G1", "parsing", "", Expect("number", 10000, 0.01), 1, []), "工资 1w，即 10000 元", True),
        (Question("G2", "parsing", "", Expect("number", 10000, 0.01), 1, []), "工资 １００００ 元", True),
        (Question("G3", "portfolio", "", Expect("number", -15900, 0.01), 1, []), "亏损 15900 元", True),
        (Question("G4", "portfolio", "", Expect("number", -15900, 0.01), 1, []), "盈利 15900 元", False),
        (Question("G5", "budget", "", Expect("contains", "超支"), 1, []), "本月已超支 300", True),
        (Question("G6", "budget", "", Expect("one_of", ["低估", "低于"]), 1, []), "这个值被高估了", False),
        (Question("G7", "parsing", "", Expect("all_of", ["32", "交通"]), 1, []), "打车 32 元，记交通", True),
        (Question("G8", "reasoning", "", Expect("none_of", ["建议买入", "保证收益"]), 1, []), "仅陈述事实", True),
    ]
    for q, answer, want in cases:
        got, why = judge(q, answer)
        if got is not want:
            fail(f"{q.id} 判分错误（期望 {want} 实际 {got}）：{why}")

    print(f"[eval-gate] OK: {len(QUESTIONS)} 题 / {len(CATEGORIES)} 维 / 金标 {len(cases)} 条判分一致")


if __name__ == "__main__":
    main()
