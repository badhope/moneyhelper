"""上下文预算：窗口查询、分段配额与超窗压缩。

不触网：窗口用 env 固定，计数用 tiktoken。
"""

from __future__ import annotations

from app import ctx_budget


def test_window_env_override(monkeypatch) -> None:
    monkeypatch.setenv("LLM_CONTEXT_LIMIT", "4096")
    assert ctx_budget.window_for("whatever") == 4096
    monkeypatch.setenv("LLM_CONTEXT_LIMIT", "abc")
    assert ctx_budget.window_for("openai/gpt-4o-mini") > 0  # 非法值忽略，回落模型表


def test_fit_keeps_short_messages(monkeypatch) -> None:
    monkeypatch.setenv("LLM_CONTEXT_LIMIT", "4096")
    msgs = [{"role": "system", "content": "你是财务助手"}, {"role": "user", "content": "现在多少钱"}]
    out, info = ctx_budget.fit(msgs, model="m", max_tokens=512)
    assert out == msgs and info == {}


def test_fit_clips_tools_first(monkeypatch) -> None:
    monkeypatch.setenv("LLM_CONTEXT_LIMIT", "2000")
    big = "工具结果" * 3000  # 远超窗口
    msgs = [
        {"role": "system", "content": "系统提示"},
        {"role": "assistant", "content": "先取数"},
        {"role": "tool", "content": big},
        {"role": "user", "content": "总结一下"},
    ]
    out, info = ctx_budget.fit(msgs, model="m", max_tokens=256)
    assert info["clipped"] > 0
    # 最后一条 user 的诉求与 system 必须还在
    assert out[-1]["content"] == "总结一下"
    assert out[0]["content"] == "系统提示"
    assert len(out[-2]["content"]) < len(big)


def test_fit_never_drops_last_user_or_system(monkeypatch) -> None:
    monkeypatch.setenv("LLM_CONTEXT_LIMIT", "600")
    msgs = [{"role": "system", "content": "sys"}]
    for i in range(20):
        msgs.append({"role": "user" if i % 2 == 0 else "assistant", "content": f"第{i}轮" * 200})
    msgs.append({"role": "user", "content": "最后的问题"})
    out, info = ctx_budget.fit(msgs, model="m", max_tokens=100)
    assert info["dropped"] > 0
    assert out[0]["content"] == "sys"
    assert out[-1]["content"] == "最后的问题"
    assert ctx_budget.count_messages_tokens(out) <= info["budget"]  # 压进预算


def test_section_quota_clips_memory_only(monkeypatch) -> None:
    """记忆超自己那份配额时只压记忆，不动系统提示与问题。"""
    monkeypatch.setenv("LLM_CONTEXT_LIMIT", "1200")
    mem_block = "用户长期记忆（按与本问的相关度检索）：\n" + "- 事实" * 2000
    msgs = [
        {"role": "system", "content": "你是财务助手，先查数据再回答"},
        {"role": "system", "content": mem_block},
        {"role": "user", "content": "我房贷多少"},
    ]
    out, info = ctx_budget.fit(msgs, model="m", max_tokens=256)
    assert info["clipped"] > 0
    assert out[0]["content"] == "你是财务助手，先查数据再回答"
    assert out[-1]["content"] == "我房贷多少"
    assert len(out[1]["content"]) < len(mem_block)
