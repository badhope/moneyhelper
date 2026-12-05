"""长记忆层：完全本地，零外部服务、零网络外发。

设计取舍：
- 记忆内容属于个人隐私，任何 embedding / 抽取请求都不能离开本机；
- 因此不做向量检索，直接用本地 BM25（rank-bm25）对 `user_memory` 表打分；
- 记忆的写入由对话内的「记住…」规则与工具触发，落库即生效，无后台管线。

与旧实现的区别：旧版用 mem0 + chromadb，且 embedder 配置为 OpenAI，
记忆内容会被发到外部端点，与「数据 100% 本地」的承诺冲突。

用法：
    from .mem import remember, recall
    await remember("下个月房租 5000")
    hits = await recall("有什么固定支出")
"""

from __future__ import annotations

from typing import Any

from .logging_utils import get_logger

log = get_logger(__name__)


async def remember(text: str) -> bool:
    """存一条长期记忆。落库成功返回 True。"""
    content = (text or "").strip()
    if not content:
        return False
    from . import db

    try:
        await db.add_memory(content, kind="fact")
        return True
    except Exception as e:  # noqa: BLE001 — 记忆写入失败不影响主回答
        log.warning("mem.remember_failed: %s", e)
        return False


# 只记"用户关于自己的稳定事实"：确定性规则，不花模型调用。
# 覆盖三类真正会影响后续回答的东西：固定收支、资产负债、明确偏好。
_FACT_PATTERNS = (
    r"每月|每年|每个?月\d+号",
    r"房贷|房租|车贷|负债|信用卡|保费|工资|年薪|收入|存款|公积金",
    r"我(?:的)?(?:目标|计划)|准备(?:买|存|还)\d?",
    r"我(?:更|比较|有点)?(?:喜欢|偏好|习惯|讨厌|不吃|不喝|不接受)",
)


def extract_facts(question: str) -> list[str]:
    """从用户话里抽可长期复用的事实句（最多两条，按规则，不问不抽）。"""
    import re

    q = str(question or "").strip()
    if not q or "记住" in q or q.endswith(("?", "？")):
        return []
    facts: list[str] = []
    for sent in re.split(r"[。；;！!\n]", q):
        sent = sent.strip(" ，,、")
        if not 6 <= len(sent) <= 60:
            continue
        if any(re.search(p, sent) for p in _FACT_PATTERNS):
            facts.append(sent)
        if len(facts) >= 2:
            break
    return facts


async def remember_from_turn(question: str) -> int:
    """问答结束后自动记忆：命中规则才写，去重交给 add_memory。返回写入条数。"""
    from . import agent_config

    try:
        if not await agent_config.is_skill_enabled("long_memory"):
            return 0
        n = 0
        for fact in extract_facts(question):
            if await remember(fact):
                n += 1
        return n
    except Exception as e:  # noqa: BLE001 — 记忆失败绝不影响问答
        log.warning("mem.auto_remember_failed: %s", e)
        return 0


async def recall(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """按 query 检索相关记忆，返回 [{memory, score}]。

    统一返回形状，调用方（agent 注入、设置页列表）无需关心底层检索方式。
    """
    from . import db

    q = (query or "").strip()
    try:
        rows = await db.list_memory()
        if q:
            rows = db.memory_retrieve(q, rows, top_k=limit)
    except Exception as e:  # noqa: BLE001 — 检索失败降级为空，不阻断问答
        log.warning("mem.recall_failed: %s", e)
        return []
    out: list[dict[str, Any]] = []
    for r in rows[:limit]:
        content = str(r.get("content") or "")
        if content:
            out.append({"memory": content, "score": float(r.get("score") or 0.0)})
    return out


async def forget(memory_id: int | str) -> bool:
    """主动遗忘一条记忆。"""
    from . import db

    try:
        await db.delete_memory(int(memory_id))
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("mem.forget_failed: %s", e)
        return False


async def _legacy_recall(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """历史名称，等价于 recall（保留给既有调用点与测试）。"""
    return await recall(query, limit=limit)


__all__ = ["forget", "recall", "remember"]
