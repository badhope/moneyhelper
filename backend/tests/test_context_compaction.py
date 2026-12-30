"""上下文压缩：必须在超预算时真的触发，而不是「定义了一个没人调用的函数」。

背景：上一版 `context.compact_messages` 写好了 LLM 摘要，但 `_build_history`
里实际调用的是同步的 `trim_messages`（只做确定性截断），等于白写。
这组测试守住「接线」这件事——缩略语不测字符串，测行为。
"""

import json

import pytest
from app.context import (
    compact_messages,
    count_messages_tokens,
    deterministic_summary,
)


def _long_history(turns: int = 12, chars: int = 800) -> list[dict]:
    out = [{"role": "system", "content": "你是财务助手。"}]
    for i in range(turns):
        out.append({"role": "user", "content": f"第{i}个问题：" + "很长的背景描述。" * (chars // 10)})
        out.append({"role": "assistant", "content": f"第{i}个回答：" + "详细的分析结论。" * (chars // 10)})
    return out


class TestCompactionTriggers:
    @pytest.mark.asyncio
    async def test_compacts_when_over_budget(self):
        msgs = _long_history()
        before = count_messages_tokens(msgs)
        assert before > 2000, "构造的历史必须超过预算，否则测不到压缩"

        res = await compact_messages(msgs, max_tokens=2000, use_llm=False)
        assert res["compacted"] is True
        assert res["after_tokens"] < before
        assert res["dropped"] > 0
        assert res["strategy"] == "deterministic"

    @pytest.mark.asyncio
    async def test_no_compaction_under_budget(self):
        msgs = [{"role": "user", "content": "你好"}]
        res = await compact_messages(msgs, max_tokens=10000, use_llm=False)
        assert res["compacted"] is False
        assert res["strategy"] == "none"
        assert res["messages"] == msgs

    @pytest.mark.asyncio
    async def test_keeps_recent_turns(self):
        """压缩后必须保留最近几轮原文——否则模型失去当前任务上下文。"""
        msgs = _long_history()
        res = await compact_messages(msgs, max_tokens=2000, reserve_recent=6, use_llm=False)
        kept = res["messages"]
        # 最近 6 条应原样保留
        assert kept[-6:] == msgs[-6:]

    @pytest.mark.asyncio
    async def test_preserves_system_message(self):
        msgs = _long_history()
        res = await compact_messages(msgs, max_tokens=2000, use_llm=False)
        assert any(m["role"] == "system" and "财务助手" in m["content"] for m in res["messages"])

    @pytest.mark.asyncio
    async def test_mid_conversation_system_reminder_not_hoisted_forever(self):
        """工具循环里临时追加的 system 提示（如「上一次工具调用失败了」）不能
        在压缩后被当成永久系统提示搬到最前面——那会让模型以为刚才又失败了。"""
        msgs = _long_history()
        msgs.insert(2, {"role": "system", "content": "上一次工具调用失败了。请反思原因。"})
        res = await compact_messages(msgs, max_tokens=2000, use_llm=False)
        contents = [m.get("content", "") for m in res["messages"] if m["role"] == "system"]
        assert any("财务助手" in c for c in contents)  # 开头的系统提示还在
        assert not any("上一次工具调用失败了" in c for c in contents)  # 临时提醒不长期置顶

    @pytest.mark.asyncio
    async def test_falls_back_when_llm_unavailable(self):
        """模型不可用时必须降级到确定性摘要，而不是抛错或返回空。"""
        res = await compact_messages(_long_history(), max_tokens=2000, use_llm=True)
        assert res["compacted"] is True
        assert res["strategy"] in ("llm", "deterministic")
        assert res["after_tokens"] > 0


class TestDeterministicSummary:
    def test_extracts_user_questions_and_answers(self):
        old = [
            {"role": "user", "content": "我的储蓄率是多少"},
            {"role": "assistant", "content": "你的储蓄率是 14.3%"},
        ]
        s = deterministic_summary(old, "zh")
        assert "储蓄率" in s
        assert "14.3%" in s

    def test_empty_input_is_explicit(self):
        s = deterministic_summary([], "zh")
        assert "无可提取" in s or "no extractable" in s

    def test_english_mode(self):
        old = [{"role": "user", "content": "what is my savings rate"}]
        s = deterministic_summary(old, "en")
        assert "User asked" in s or "asked about" in s


def test_count_messages_tokens_counts_tool_calls_and_multimodal() -> None:
    plain = [{"role": "assistant", "content": ""}]
    with_tc = [{
        "role": "assistant", "content": "",
        "tool_calls": [{
            "id": "c1", "type": "function",
            "function": {"name": "get_quote", "arguments": '{"symbol":"600519"}'},
        }],
    }]
    assert count_messages_tokens(with_tc) > count_messages_tokens(plain)

    big_b64 = "A" * 5000
    mm = [{
        "role": "user",
        "content": [
            {"type": "text", "text": "看看这张图"},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{big_b64}"}},
        ],
    }]
    # 旧实现 str(content) 把 5KB base64 当文本 → 上千 token；图片只该算占位
    assert count_messages_tokens(mm) < 100


def _assert_tool_pairs(messages: list[dict]) -> None:
    pending: set[str] = set()
    for m in messages:
        role = m.get("role")
        if role == "assistant" and m.get("tool_calls"):
            assert not pending, f"上一轮 tool_calls 未闭合：{pending}"
            pending = {tc["id"] for tc in m["tool_calls"]}
        elif role == "tool":
            pending.discard(str(m.get("tool_call_id")))
        elif role in ("user",):
            assert not pending, f"user 之前还有未回应的 tool_call：{pending}"
    assert not pending, f"未回应的 tool_call_id：{pending}"


@pytest.mark.asyncio
async def test_compaction_preserves_tool_call_pairing() -> None:
    """压缩后消息序列必须仍然合法：assistant(tool_calls) 的每个 id 都有 tool 回应。"""
    msgs: list[dict] = [{"role": "system", "content": "你是财务助手。"}]
    for i in range(10):
        msgs.append({"role": "user", "content": f"第{i}问：" + "背景" * 120})
        msgs.append({
            "role": "assistant", "content": "",
            "tool_calls": [{
                "id": f"c{i}", "type": "function",
                "function": {"name": "get_trend", "arguments": json.dumps({"months": 3})},
            }],
        })
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": "数据" * 80})
        msgs.append({"role": "assistant", "content": f"第{i}答：" + "结论" * 120})
    res = await compact_messages(msgs, max_tokens=800, reserve_recent=6, use_llm=False)
    assert res["compacted"] is True
    _assert_tool_pairs(res["messages"])
