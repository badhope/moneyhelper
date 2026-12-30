"""条目命名与语气判定：命中词优先，否则去噪取主干。"""

from __future__ import annotations

import re

from .nlparse_lexicon import CURRENCY_WORDS, NOISE_WORDS


def _clean_item(rest: str, category: str, hit: str | None) -> str:
    """从剩余文本提炼名称：命中关键词用关键词，否则去噪词后取主干。"""
    if hit:
        return hit
    t = rest
    for w in NOISE_WORDS:
        t = t.replace(w, " ")
    # 去币种词/符号/ISO 代码（「买咖啡 $5」→「买咖啡」）
    for w in CURRENCY_WORDS:
        t = t.replace(w, " ")
    t = re.sub(r"[¥￥$€£₩]|\b(?:USD|EUR|GBP|JPY|HKD|TWD|KRW|SGD|AUD|CAD|CNY|RMB|MOP)\b", " ", t)
    t = re.sub(r"\d[\d,.]*", " ", t)  # 去掉残留金额数字
    t = re.sub(r"\s+", " ", t).strip(" ，。！？、")
    t = re.sub(r"^[,，:：\-]+|[,，:：\-]+$", "", t).strip()
    return t[:40] or category


# 咨询/意图词：命中且无记账动作词时，不当作一句话记账（避免「我月收入24800，想
# 开始理财」被记成收入、分析/建议类提问被入账等语义劫持）。
QUERY_MARKERS = (
    "想", "建议", "推荐", "分析", "怎么样", "如何", "怎么", "计划", "适合",
    "配置", "帮我", "看看", "优化", "能否", "可以吗", "理财", "投资", "评估",
    "规划", "目标", "策略",
)
# 明确记账动作词：命中其一即认定是记账语气（咨询词同时命中时仍记账）。
RECORD_VERBS = (
    "记一笔", "花了", "买了", "买", "消费", "支付", "付了", "交", "充值",
    "打车", "吃饭", "喝了", "工资", "奖金", "报销", "退款", "到账", "分红",
    "利息", "发了", "转了", "存了", "还了", "扣了",
)


# 空格分隔的多笔：「午餐 45 打车 28」→ 两笔。
# 判定要严：日期/时间/量词都可能长得像「文字+数字」，误切会把一笔拆成多笔，
# 比不拆更糟（凭空多记假账）。先排日期形态，再要求至少两组「像条目的词 + 合理金额」。
_MULTI_RE = re.compile(
    r"(?<![年月日\d])([\u4e00-\u9fa5A-Za-z]{1,10})\s*(\d+(?:\.\d{1,2})?)\s*(?:元|块)?"
)

# 出现在数字前说明是日期/时间/计量，不是记账条目
_NOT_ITEM_WORDS = frozenset({
    "年", "月", "日", "号", "时", "点", "分", "秒",
    "第", "共", "约", "近", "前", "后", "折", "期",
})
