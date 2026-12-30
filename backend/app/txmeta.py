"""交易扩展字段（note / tags / reconciled）的纯函数归一化与标签操作。

- note：交易备注（对标 Firefly III 交易 notes），单行空白折叠，最多 300 字；
- tags：标签（对标 Firefly III Tag），存成逗号分隔的小写去重串（"咖啡, 报销"），最多 10 个；
- reconciled：对账标记（0/1），对应 Firefly 的 reconciled。

规则引擎动作 add_tag / remove_tag / remove_all_tags / set_note / clear_note 复用这里的函数。
"""

from __future__ import annotations

import re
from typing import Any

NOTE_LIMIT = 300
TAG_LIMIT = 24
MAX_TAGS = 10
TAGS_TEXT_LIMIT = 120


def normalize_note(value: Any) -> str:
    """备注归一化：折叠空白、去首尾、截断到 NOTE_LIMIT。"""
    text = " ".join(str(value or "").split()).strip()
    return text[:NOTE_LIMIT]


def split_tags(value: Any) -> list[str]:
    """把标签入参（列表或「, / ， / ; / 空格」分隔的字符串）拆成去重标签列表（保序）。"""
    if isinstance(value, (list, tuple, set)):
        raw = [str(x) for x in value]
    else:
        raw = re.split(r"[,，;；\s]+", str(value or ""))
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        tag = " ".join(item.split()).strip().strip("#").lower()[:TAG_LIMIT]
        if not tag or tag in seen:
            continue
        seen.add(tag)
        out.append(tag)
        if len(out) >= MAX_TAGS:
            break
    return out


def normalize_tags(value: Any) -> str:
    """标签归一化：统一存成逗号分隔串。"""
    return ",".join(split_tags(value))[:TAGS_TEXT_LIMIT]


def add_tag(current: Any, tag: Any) -> str:
    """给现有标签串追加一个标签（已存在则不重复）。"""
    tags = split_tags(current)
    extra = split_tags(tag)
    if extra and extra[0] not in tags:
        tags.append(extra[0])
    return ",".join(tags[:MAX_TAGS])


def remove_tag(current: Any, tag: Any) -> str:
    """从现有标签串移除一个标签。"""
    drop = split_tags(tag)
    tags = [t for t in split_tags(current) if t not in drop]
    return ",".join(tags)


def normalize_reconciled(value: Any) -> int:
    """对账标记归一化：0/1。"""
    if isinstance(value, str):
        return 1 if value.strip().lower() in {"1", "true", "yes", "on"} else 0
    return 1 if value else 0