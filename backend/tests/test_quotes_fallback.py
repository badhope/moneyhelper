"""D-02 多源行情聚合降级（对标 OpenBB provider 链）。"""

from __future__ import annotations

import asyncio

import pytest
from app import quotes
from app.quotes_fallback import fetch_quotes_with_fallback


@pytest.fixture(autouse=True)
async def _clean_quotes_cache():
    yield
    await quotes.invalidate_quotes_cache()


async def test_fallback_chain_partial_merge_and_snapshot() -> None:
    calls: list[tuple[str, list[str]]] = []

    async def p1(syms):
        calls.append(("p1", list(syms)))
        return {"A": 10.0, "B": -1}  # B 负价无效

    async def p2(syms):
        calls.append(("p2", list(syms)))
        return {"B": 20.0, "C": "30"}

    async def p3(syms):
        calls.append(("p3", list(syms)))
        return {"C": 31.0}  # C 已由 p2 拿到；p3 补不到 D → 留给快照

    out = await fetch_quotes_with_fallback(
        ["A", "B", "C", "D", "A", ""],
        [("eastmoney", p1), ("sina", p2), ("tencent", p3)],
        snapshot={"C": 1.0, "D": 40.0},
    )
    assert out["quotes"] == {"A": 10.0, "B": 20.0, "C": 30.0, "D": 40.0}
    assert out["sources"] == {"A": "eastmoney", "B": "sina", "C": "sina", "D": "snapshot"}
    # 去重、去空后：p1 拿 A；p2 只请求剩余 B/C/D；p3 只请求仍缺的 D
    assert calls == [("p1", ["A", "B", "C", "D"]), ("p2", ["B", "C", "D"]), ("p3", ["D"])]
    assert out["providers_used"] == ["eastmoney", "sina"]
    assert out["missing"] == [] and out["degraded"] is True
    assert [a["provider"] for a in out["attempts"]] == ["eastmoney", "sina", "tencent"]
    assert out["attempts"][2]["requested"] == 1 and out["attempts"][2]["returned"] == 0
    att = out["attempts"][0]
    assert att["requested"] == 4 and att["returned"] == 1 and att["symbols"] == ["A"] and att["error"] is None
    assert isinstance(att["elapsed_ms"], (int, float))
    assert out["attempts"][1]["symbols"] == ["B", "C"]


async def test_fallback_full_first_provider_no_extra_calls() -> None:
    called = []

    async def p1(syms):
        called.append("p1")
        return {s: 1.5 for s in syms}

    async def p2(syms):
        called.append("p2")
        return {}

    out = await fetch_quotes_with_fallback(["X", "Y"], [("eastmoney", p1), ("sina", p2)])
    assert out["quotes"] == {"X": 1.5, "Y": 1.5}
    assert called == ["p1"] and out["providers_used"] == ["eastmoney"]
    assert out["degraded"] is False and len(out["attempts"]) == 1
    assert out["missing"] == []


async def test_fallback_errors_timeouts_and_missing() -> None:
    async def boom(_syms):
        raise RuntimeError("dns fail")

    async def slow(_syms):
        await asyncio.sleep(0.2)
        return {"A": 1.0}

    async def bad_type(_syms):
        return ["not", "a", "dict"]  # type: ignore[return-value]

    async def zero(_syms):
        return {"A": 0, "B": None}

    out = await fetch_quotes_with_fallback(
        ["A", "B"],
        [("boom", boom), ("slow", slow), ("bad", bad_type), ("zero", zero)],
        timeout_s=0.05,
    )
    assert out["quotes"] == {} and out["providers_used"] == []
    assert out["missing"] == ["A", "B"]
    errs = [a["error"] for a in out["attempts"]]
    assert "RuntimeError: dns fail" in errs[0]
    assert "超时" in errs[1]
    assert errs[2] == "返回值不是对象"
    assert errs[3] is None and out["attempts"][3]["returned"] == 0
    # 无任何可用源且无快照：全 missing
    assert out["degraded"] is False


async def test_live_quotes_uses_merged_sources_and_diagnostics(monkeypatch, temp_db) -> None:  # noqa: ARG001 — 必须隔离库，否则全量跑时前面用例留下的账号会触发 401
    async def _settings():
        return {"quote_source_mode": "auto"}

    monkeypatch.setattr(quotes.db, "get_settings", _settings)

    async def em(syms):
        return {"000001": 11.5} if "000001" in syms else {}

    async def sina(syms):
        return {"000858": 1530.0} if "000858" in syms else {}

    monkeypatch.setattr(quotes, "_eastmoney_quotes", em)
    monkeypatch.setattr(quotes, "_sina_quotes", sina)
    positions = [
        {"symbol": "000001", "kind": "股票", "last": 11.0},
        {"symbol": "000858", "kind": "股票", "last": 1500.0},
        {"symbol": "CASH", "kind": "现金", "last": 55000.0},
    ]
    out = await quotes.live_quotes(positions)
    assert out == {"000001": 11.5, "000858": 1530.0}
    assert quotes.last_source() == "eastmoney+sina"
    atts = quotes.last_attempts()
    assert [a["provider"] for a in atts] == ["eastmoney", "sina"]
    assert atts[1]["requested"] == 1 and atts[1]["symbols"] == ["000858"]

    # 部分源缺失 + 快照补齐：东财给 000001，新浪失败，000858 用快照
    async def fail(_syms):
        return {}

    await quotes.invalidate_quotes_cache()
    monkeypatch.setattr(quotes, "_sina_quotes", fail)
    out2 = await quotes.live_quotes(positions)
    assert out2 == {"000001": 11.5, "000858": 1500.0}
    assert quotes.last_source() == "eastmoney"

    # 路由诊断
    r = await _client_get("/api/market/quotes/fallback")
    assert r.status_code == 200
    d = r.json()
    assert d["providers"] == ["eastmoney", "sina", "snapshot"]
    assert d["last_source"] == "eastmoney" and len(d["last_attempts"]) == 2


async def _client_get(path: str):
    import httpx
    from app import main

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://127.0.0.1:8787") as ac:
        return await ac.get(path)
