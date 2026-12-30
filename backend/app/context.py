"""上下文工程 —— token 精确计量 + LLM 摘要式压缩。

为什么要重写：原实现叫「摘要化」，实际是把旧消息每条截前 100 字拼起来。
那既不是摘要（丢失因果关系），又不可控（100 字对长对话几乎等于没留信息），
还会把 assistant 的结论和 user 的追问拼成互不相干的碎片。业界做法
（Claude Agent SDK 的 auto-compact、Cline 的 auto-compact、LangGraph 的
SummarizationNode）都是**用模型生成结构化摘要**，并保留最近若干轮原文。

设计（对齐业界，且能在无模型时退化）：
  1. 先按 token 预算判断是否需要压缩（tiktoken 精确计数）；
  2. 需要压缩时，把旧消息交给模型生成结构化摘要（目标/已确认事实/待办/约束）；
  3. 摘要作为 system message 插入，保留最近 N 条原文；
  4. 模型不可用/失败 → 退回确定性摘要（关键信息优先，而不是等长截断）；
  5. 压缩动作本身可观测：返回 CompactionResult 说明压缩前后 token 与是否降级。

不做的事：不在这里做检索（RAG）——对话是线性的，摘要比向量检索更贴合。
"""

from __future__ import annotations

import tiktoken

from .logging_utils import get_logger

log = get_logger(__name__)

_enc: tiktoken.Encoding | None = None

# 触发压缩的默认阈值：低于此值不值得为摘要付一次模型调用
DEFAULT_MAX_TOKENS = 6000
# 压缩后必须给「最近原文」留的条数：太少会让模型失去当前任务上下文
DEFAULT_RESERVE_RECENT = 6
# 单条消息进摘要时的最大保留长度（防某条超长把摘要 prompt 撑爆）
_PER_MSG_CLIP = 1200


def _get_enc() -> tiktoken.Encoding:
    global _enc
    if _enc is None:
        _enc = tiktoken.get_encoding("cl100k_base")
    return _enc


def count_tokens(text: str) -> int:
    """精确计算一段文本的 token 数（tiktoken，OpenAI 官方 BPE）。"""
    if not text:
        return 0
    return len(_get_enc().encode(text))


def _content_text(content: object) -> str:
    """把 message.content 归一成可计数的文本。

    多模态 content 是 list（[{type:text}, {type:image_url, url: data:...base64}]）：
    旧实现 str(content) 会把整段 base64 当文本算 token，几 KB 的图片直接算成上万
    token，上下文预算瞬间「超窗」；这里只取 text 片段，图片按固定占位不计字符。
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                if part.get("type") == "text":
                    parts.append(str(part.get("text") or ""))
                elif part.get("type") == "image_url":
                    parts.append("[image]")
            elif isinstance(part, str):
                parts.append(part)
        return "\n".join(parts)
    return "" if content is None else str(content)


def count_messages_tokens(messages: list[dict]) -> int:
    """计算一组 messages 的总 token 数（含 role 固定开销 + assistant 的 tool_calls）。"""
    total = 0
    for m in messages:
        total += 4
        total += count_tokens(_content_text(m.get("content", "")))
        # assistant(tool_calls) 的 name + arguments 也进模型输入，旧实现没算 → 预算低估
        for tc in (m.get("tool_calls") or []):
            fn = tc.get("function") if isinstance(tc, dict) else getattr(tc, "function", None)
            if isinstance(fn, dict):
                total += count_tokens(str(fn.get("name") or ""))
                total += count_tokens(str(fn.get("arguments") or ""))
            else:
                total += count_tokens(str(fn or ""))
    return total


def _clip(text: str, limit: int = _PER_MSG_CLIP) -> str:
    s = str(text or "").strip()
    return s if len(s) <= limit else s[:limit] + "…"


def _role_label(role: str, lang: str) -> str:
    if lang == "zh":
        return {"user": "用户", "assistant": "助手", "system": "系统", "tool": "工具"}.get(role, role)
    return {"user": "User", "assistant": "Assistant", "system": "System", "tool": "Tool"}.get(role, role)


def deterministic_summary(old: list[dict], lang: str = "zh") -> str:
    """无模型时的确定性摘要：按「问题 → 结论」成对压缩，而不是等长截断。

    取舍：确定性版本**不试图总结推理过程**（做不到就别假装），
    只保留可核对的事实骨架：用户问过什么、助手给了什么结论。
    """
    zh = lang == "zh"
    user_turns: list[str] = []
    assistant_turns: list[str] = []
    for m in old:
        role = str(m.get("role") or "")
        content = _clip(m.get("content", ""), 300)
        if not content:
            continue
        if role == "user":
            user_turns.append(content)
        elif role == "assistant":
            assistant_turns.append(content)

    lines: list[str] = ["【历史对话摘要】" if zh else "【Conversation summary】"]
    if user_turns:
        lines.append("用户关心过：" if zh else "User asked about:")
        lines.extend(f"- {t}" for t in user_turns[-6:])
    if assistant_turns:
        lines.append("已给出的结论：" if zh else "Conclusions given:")
        lines.extend(f"- {t}" for t in assistant_turns[-6:])
    if not user_turns and not assistant_turns:
        lines.append("（早期消息无可提取内容）" if zh else "(no extractable content in earlier turns)")
    return "\n".join(lines)


async def llm_summary(old: list[dict], lang: str = "zh") -> str | None:
    """用模型生成结构化摘要；模型不可用或失败返回 None（由调用方降级）。

    摘要 prompt 刻意要求四类信息：目标、已确认事实、未完成事项、约束。
    这是 Claude SDK / Cline 的 compact prompt 的核心结构——只保留
    「继续对话所必需」的东西，而不是复述全文。
    """
    try:
        from . import llm
    except Exception:  # noqa: BLE001 — 模型层缺失，直接降级
        return None

    zh = lang == "zh"
    transcript = "\n".join(
        f"{_role_label(str(m.get('role') or ''), lang)}: {_clip(m.get('content', ''))}"
        for m in old
        if str(m.get("content") or "").strip()
    )
    if not transcript:
        return None

    # 复用项目已有的单次完成接口（stream_text_short），不再自造 llm.complete。
    requirement = (
        "必须保留：1) 用户的目标与偏好；2) 已确认的事实与关键数字（含单位）；"
        "3) 尚未完成的待办；4) 任何约束或禁忌。不要复述寒暄，不要编造未出现的事实。"
        "用要点列表，总长不超过 300 字。"
        if zh
        else "Keep: 1) user goals and preferences; 2) confirmed facts and key numbers with units; "
        "3) open todos; 4) constraints. No small talk, no invention. Bullets, under 200 words."
    )
    prompt = requirement + chr(10) + chr(10) + "--- transcript ---" + chr(10) + transcript
    try:
        out = await llm.stream_text_short(prompt, timeout=25.0)
    except Exception as e:  # noqa: BLE001 — 摘要失败不能影响主流程
        log.warning("context.llm_summary failed: %s", e)
        return None
    text = str(out or "").strip()
    return text or None


class CompactionResult(dict):
    """压缩结果（dict 子类便于直接进事件流，同时带属性访问）。"""

    @property
    def messages(self) -> list[dict]:
        return self["messages"]


async def compact_messages(
    messages: list[dict],
    *,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    reserve_recent: int = DEFAULT_RESERVE_RECENT,
    lang: str = "zh",
    use_llm: bool = True,
) -> CompactionResult:
    """按 token 预算压缩对话历史，返回新 messages 与压缩元信息。

    返回的 dict 结构（可序列化，直接进 SSE 事件）：
      messages      —— 压缩后的消息列表
      compacted     —— 是否真的压缩了
      before_tokens / after_tokens
      dropped       —— 被折叠的原始消息条数
      strategy      —— "llm" | "deterministic" | "none"
    """
    before = count_messages_tokens(messages)
    if before <= max_tokens:
        return CompactionResult(
            messages=messages, compacted=False, before_tokens=before,
            after_tokens=before, dropped=0, strategy="none",
        )

    # 只有**开头连续的** system 提示是永久系统提示（角色/语言/知识库/记忆/计划）。
    # 工具循环中途追加的 system 提醒（「上一次工具调用失败了…」「同轮已中止…」）属于当轮
    # 对话流：旧实现把它们一并抽出来置顶，压缩后又永远留在系统区，模型会误以为
    # 「刚才又失败了」。现在它们跟其他消息一样按预算被折叠。
    prefix = 0
    while prefix < len(messages) and messages[prefix].get("role") == "system":
        prefix += 1
    system_msgs = messages[:prefix]
    other = messages[prefix:]
    if len(other) <= reserve_recent:
        # 条数不多但单条很长：不切历史，只截超长工具结果，保住当前任务链
        shrunk = _shrink_kept_tool_outputs(other)
        if shrunk != other:
            out = [*system_msgs, *shrunk]
            after = count_messages_tokens(out)
            return CompactionResult(
                messages=out, compacted=True, before_tokens=before,
                after_tokens=after, dropped=0, strategy="deterministic",
            )
        return CompactionResult(
            messages=messages, compacted=False, before_tokens=before,
            after_tokens=before, dropped=0, strategy="none",
        )

    # 保留区不能从 tool 结果中间切开，否则会生成非法消息序列（见 _safe_keep_start）
    safe_start = _safe_keep_start(other, len(other) - reserve_recent)
    old = other[:safe_start]
    kept = other[safe_start:] if safe_start < len(other) else []

    summary: str | None = None
    strategy = "deterministic"
    if old:
        if use_llm:
            summary = await llm_summary(old, lang)
            if summary:
                strategy = "llm"
        if not summary:
            summary = deterministic_summary(old, lang)

    # 只压缩旧轮次不够：当前一轮就可能塞进多个超大工具结果。先截工具结果头部；
    # 仍超预算时，再对保留区里的超长自然语言内容做截断，但不动配对结构。
    compacted_msgs = [
        *system_msgs,
        *([{"role": "system", "content": summary}] if summary else []),
        *_shrink_kept_tool_outputs(kept),
    ]
    if count_messages_tokens(compacted_msgs) > max_tokens:
        shrunk: list[dict] = []
        for m in compacted_msgs:
            text = str(m.get("content") or "")
            if m.get("role") in ("assistant", "user") and len(text) > 1200:
                shrunk.append({**m, "content": text[:1200] + "\n…（长消息已截断以控制上下文预算）"})
            else:
                shrunk.append(m)
        compacted_msgs = shrunk
    after = count_messages_tokens(compacted_msgs)
    log.info(
        "context.compact strategy=%s before=%s after=%s dropped=%s",
        strategy, before, after, len(old),
    )
    return CompactionResult(
        messages=compacted_msgs,
        compacted=True,
        before_tokens=before,
        after_tokens=after,
        dropped=len(old),
        strategy=strategy,
        summary=summary,
    )


def _safe_keep_start(messages: list[dict], start: int) -> int:
    """把保留区起点推到合法的消息边界。

    工具调用是「assistant(tool_calls) → tool(result)」的强配对。截断落在
    tool 消息上会得到一条没有前置 tool_calls 的孤立 tool 消息，OpenAI 兼容
    端点会直接返回 400，长会话反而在压缩后彻底不可用。这里宁可多保留一条
    assistant，也不制造非法序列。
    """
    start = max(0, min(start, len(messages)))
    # 落在 tool 结果中间：向前回溯到它的 assistant(tool_calls)，保住配对
    while start > 0 and start < len(messages) and messages[start].get("role") == "tool":
        start -= 1
    # 起点本身是一条孤立 tool（没有前置 assistant）时，只能向后找安全边界
    while start < len(messages) and messages[start].get("role") == "tool":
        start += 1
    # 起点是带 tool_calls 的 assistant 时可以保留（后续 tool 结果自然跟随）
    return start


def _shrink_kept_tool_outputs(kept: list[dict], clip: int = 900) -> list[dict]:
    """压缩保留区里的超长工具结果，但不删除 assistant/tool 配对。

    当前这一轮可能一次取回几万字符 JSON。不能像旧消息一样整段丢掉，否则
    模型正在推理的证据消失；只截头部并明确标注截断，既保住语义又控预算。
    """
    out: list[dict] = []
    for m in kept:
        if m.get("role") != "tool":
            out.append(m)
            continue
        text = str(m.get("content") or "")
        if len(text) <= clip:
            out.append(m)
        else:
            out.append({**m, "content": text[:clip] + "\n…（工具结果过长，已截断；完整值以工具原始返回为准）"})
    return out
