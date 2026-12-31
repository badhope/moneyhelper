"""财税路由组共享的参数读取助手。"""

from __future__ import annotations

from typing import Any


def _f(payload: dict[str, Any], key: str, default: float = 0.0) -> float:
    """读取数值参数；只有缺省/None/空串才回落默认值。

    不能用 `value or default`：显式传入 0 是合法值（例如零税率、零成本），
    被 `or` 替换成默认税率会静默改变计算结果。
    """
    raw = (payload or {}).get(key, default)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{key} 必须是数字") from None
