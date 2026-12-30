"""执行计划：复杂任务先写清单，边做边勾选，压缩后仍能找回目标。

对齐 Claude Code 的 TodoWrite（计划是模型主动调用的工具，不是装饰卡）与
Cursor 的 plan mode（先给计划再动手）。这里只做状态与文案，不含模型调用：
清单由模型写、模型改，压缩丢历史时由 :func:`reinject` 把计划重新挂回上下文。
"""

from __future__ import annotations

from typing import Any

MAX_STEPS = 6
MARK = "［执行计划］"
_STATUS = ("pending", "doing", "done")

TODO_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "todo_write",
        "description": (
            "为多步任务写/更新执行计划（2-5 步）。每完成一步就再调用一次，"
            "把该项 status 改成 done；发现原计划不适用时直接改写。"
            "单步、闲聊、一次取数能答完的问题不要调用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string", "description": "一步做什么，不超过 20 字"},
                            "detail": {"type": "string", "description": "可选：用什么工具/查什么"},
                            "status": {"type": "string", "enum": list(_STATUS)},
                        },
                        "required": ["title"],
                    },
                }
            },
            "required": ["items"],
        },
    },
}


class PlanState:
    """一轮问答内的计划状态；只存标题/状态，正文留在消息里。"""

    def __init__(self) -> None:
        self.steps: list[dict[str, str]] = []

    def apply(self, args: dict[str, Any]) -> str:
        raw = args.get("items")
        if not isinstance(raw, list) or not raw:
            return "未收到计划项（items 为空）。若要写计划，请给出 2-5 条 title。"
        # 保留已完成状态：模型只改部分项时，不会把已做完的步骤打回 pending
        done_before = {s["title"]: s["status"] for s in self.steps if s["status"] == "done"}
        steps: list[dict[str, str]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()[:40]
            if not title:
                continue
            status = str(item.get("status") or "").strip()
            if status not in _STATUS:
                status = done_before.get(title, "pending")
            steps.append(
                {
                    "id": f"s{len(steps) + 1}",
                    "title": title,
                    "detail": str(item.get("detail") or "").strip()[:60],
                    "status": status,
                }
            )
            if len(steps) >= MAX_STEPS:
                break
        if not steps:
            # 全是畸形项（缺 title / 不是对象）：不能把已有计划清空，返回提示让模型重试
            return "未收到有效计划项（每项需要非空 title）。计划保持不变，请重试。"
        self.steps = steps
        done = sum(1 for s in steps if s["status"] == "done")
        return f"计划已更新：{len(steps)} 步，完成 {done} 步。继续执行未完成项，每完成一步回来标记 done。"

    def block(self, tool: str, error: str = "") -> bool:
        """工具失败就把当前那一步标成"待换方式"，让模型和用户都看得见卡在哪。

        只改细节不加步骤：自动重写由模型用 todo_write 完成，代码不替它编方案。
        """
        for step in self.steps:
            if step["status"] != "done":
                note = f"（{tool} 失败{': ' + error if error else ''}）"
                if note in step["detail"]:
                    return False
                step["detail"] = (step["detail"] + note)[:120]
                return True
        return False

    def event(self, route: str = "") -> dict[str, Any]:
        """前端 plan 事件：复用既有卡（label/detail），新增 status 让勾选可见。"""
        return {
            "type": "plan",
            "data": {
                "steps": [
                    {
                        "id": s["id"],
                        "label": s["title"],
                        "detail": s["detail"],
                        "status": s["status"],
                    }
                    for s in self.steps
                ],
                "mode": "agent",
                "route": route,
            },
        }

    def reminder(self) -> str:
        icon = {"pending": "○", "doing": "●", "done": "✓"}
        lines = [f"{i + 1}. {icon[s['status']]} {s['title']}" for i, s in enumerate(self.steps)]
        return MARK + "本轮任务清单（✓已完成，●进行中，○待办）：\n" + "\n".join(lines)


def reinject(messages: list[dict[str, Any]], plan: PlanState) -> list[dict[str, Any]]:
    """压缩后把计划挂回去：长任务压缩掉早期轮次时，目标不能一起丢。

    先删旧计划块再插到最前，避免每轮压缩累加多份；没有计划就不动消息。
    """
    if not plan.steps:
        return messages
    kept = [
        m
        for m in messages
        if not (m.get("role") == "system" and str(m.get("content") or "").startswith(MARK))
    ]
    note = {"role": "system", "content": plan.reminder()}
    if kept and kept[0].get("role") == "system":
        return [kept[0], note, *kept[1:]]
    return [note, *kept]


PROMPT = (
    "多步任务（需要查两个以上数据源、或要先算再写）先用 todo_write 写 2-5 步清单，"
    "再逐步执行；每完成一步更新该步 status 为 done。简单问题不要写计划。"
)
