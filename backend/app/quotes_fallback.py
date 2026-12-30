"""多源行情聚合与降级（D-02，对标 OpenBB 的 provider 链）。

按优先级依次询问各数据源，**只向下一源请求上一源没拿到的标的**（部分覆盖也能聚合），
每个源的耗时/返回/异常都记入 attempts；全部源都失败时对剩余标的回落到快照价。
纯聚合逻辑，不直接碰网络——数据源函数由调用方注入（quotes.py 注入东财/新浪）。
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Awaitable, Callable
from typing import Any

Provider = tuple[str, Callable[[list[str]], Awaitable[dict[str, float]]]]


def _valid_price(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x) or x <= 0:
        return None
    return x


async def fetch_quotes_with_fallback(
    symbols: list[str],
    providers: list[Provider],
    snapshot: dict[str, float] | None = None,
    timeout_s: float = 8.0,
) -> dict[str, Any]:
    """聚合多源行情。

    返回 {quotes: {symbol: price}, sources: {symbol: provider|"snapshot"}, attempts: [...],
          missing: [...], providers_used: [...], degraded: bool}。
    attempts 每项：{provider, requested: n, returned: n, symbols: [...], error: str|None, elapsed_ms: float}。
    """
    uniq: list[str] = []
    seen: set[str] = set()
    for s in symbols:
        k = str(s).strip()
        if k and k not in seen:
            seen.add(k)
            uniq.append(k)

    quotes: dict[str, float] = {}
    sources: dict[str, str] = {}
    attempts: list[dict[str, Any]] = []
    used: list[str] = []
    remaining = list(uniq)

    for name, fn in providers:
        if not remaining:
            break
        requested = list(remaining)
        start = time.monotonic()
        err: str | None = None
        got: dict[str, Any] = {}
        try:
            got = await asyncio.wait_for(fn(requested), timeout=timeout_s) or {}
            if not isinstance(got, dict):
                err = "返回值不是对象"
                got = {}
        except asyncio.TimeoutError:
            err = f"超时（>{timeout_s}s）"
        except Exception as exc:  # noqa: BLE001 — 单个源异常必须降级而不是中断
            err = f"{type(exc).__name__}: {exc}"
        filled: list[str] = []
        for sym in requested:
            px = _valid_price(got.get(sym))
            if px is not None:
                quotes[sym] = px
                sources[sym] = name
                filled.append(sym)
        remaining = [s for s in remaining if s not in quotes]
        if filled and name not in used:
            used.append(name)
        attempts.append(
            {
                "provider": name,
                "requested": len(requested),
                "returned": len(filled),
                "symbols": filled,
                "error": err,
                "elapsed_ms": round((time.monotonic() - start) * 1000, 2),
            }
        )

    if snapshot:
        for sym in list(remaining):
            px = _valid_price(snapshot.get(sym))
            if px is not None:
                quotes[sym] = px
                sources[sym] = "snapshot"
                remaining.remove(sym)

    return {
        "quotes": quotes,
        "sources": sources,
        "attempts": attempts,
        "missing": remaining,
        "providers_used": used,
        "degraded": bool(snapshot and any(v == "snapshot" for v in sources.values())),
    }
