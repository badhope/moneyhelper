"""统一业务时区：Asia/Shanghai。

调度器（CronTrigger / AsyncIOScheduler）一直用 Asia/Shanghai，但报告内容的「今天」
却用 `datetime.now().astimezone()`（系统时区）：服务器跑在 UTC 或其它时区时，
北京时间 8 点触发的报告会把日期写成前一天，订阅到期窗口也跟着差一天。
这里把业务时区收成一个真源，调度、提醒、月结补偿都用它。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

try:  # 3.9+ 标准库；容器缺 tzdata 时退化为固定 +08:00（无夏令时，等价）
    from zoneinfo import ZoneInfo

    CN_TZ: timezone | ZoneInfo = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover - 无 tzdata 环境兜底
    CN_TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")


def now_cn() -> datetime:
    """当前北京时间（aware）。"""
    return datetime.now(CN_TZ)


def today_cn() -> date:
    """当前北京日期。"""
    return now_cn().date()


def now_cn_iso(timespec: str = "seconds") -> str:
    """当前北京时间的 ISO 字符串（带 +08:00 偏移，状态时间戳统一用这个）。"""
    return now_cn().isoformat(timespec=timespec)