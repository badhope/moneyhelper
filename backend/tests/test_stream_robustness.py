"""A-18 流式输出健壮性：空 choices / delta None / 流中断（已吐字 vs 未吐字）。

修复的 bug：流式输出到一半断流（网络抖动/端点断开）时，旧实现直接退回非流式兜底，
非流式又 emit 一次「token=完整回答」→ 前端已经显示了半截，又被追加全文 → 答案重复。
现在：已经吐过字就保留已输出部分作为答文；一个字都没吐才退回非流式。
"""

from __future__ import annotations

from types import SimpleNamespace

from app import agent_stream


async def _noop(_ev: dict) -> None:
    return None


def _chunk(content: str | None, choices: bool = True) -> SimpleNamespace:
    if not choices:
        return SimpleNamespace(choices=[], usage=None)
    delta = SimpleNamespace(content=content)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)], usage=None)


async def test_stream_ignores_empty_choices_and_none_delta() -> None:
    async def create(**_kw):
        async def gen():
            yield _chunk(None, choices=False)  # 空 choices（usage 尾块）
            yield _chunk(None)                 # delta.content 为 None
            yield _chunk("你好")
            yield _chunk("，世界")

        return gen()

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    text = await agent_stream._stream_final_answer(
        client, {"model": "m"}, [{"role": "user", "content": "hi"}], None, _noop
    )
    assert text == "你好，世界"


async def test_stream_midway_failure_keeps_partial_not_duplicated() -> None:
    """流中断且已经吐字：保留半截，不再走非流式把全文再推一遍。"""
    calls: list[bool] = []

    async def create(**kw):
        calls.append(bool(kw.get("stream")))
        if kw.get("stream"):
            async def gen():
                yield _chunk("半截答案")
                raise ConnectionError("stream dropped")

            return gen()
        # 非流式兜底（若被调用会返回全文，导致重复）
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="完整答案"))]
        )

    events: list[dict] = []

    async def emit(ev: dict) -> None:
        events.append(ev)

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    text = await agent_stream._stream_final_answer(
        client, {"model": "m"}, [{"role": "user", "content": "hi"}], None, emit
    )
    assert text == "半截答案"
    assert calls == [True], "已吐字后不应再调非流式（会重复推全文）"
    token_text = "".join(e["data"]["content"] for e in events if e.get("type") == "token")
    assert token_text == "半截答案"


async def test_stream_fails_before_output_falls_back_non_stream() -> None:
    """还没吐过字就断流：退回非流式兜底拿完整答案。"""
    calls: list[bool] = []

    async def create(**kw):
        calls.append(bool(kw.get("stream")))
        if kw.get("stream"):
            async def gen():
                raise ConnectionError("connect dropped")
                yield  # pragma: no cover

            return gen()
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="完整答案"))]
        )

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    text = await agent_stream._stream_final_answer(
        client, {"model": "m"}, [{"role": "user", "content": "hi"}], None, _noop
    )
    assert text == "完整答案"
    assert calls == [True, False]