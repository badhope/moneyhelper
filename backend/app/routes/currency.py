"""多币种与汇率路由（B-01c）：币种字典、基准币种切换、汇率增删查、联网刷新。"""

from __future__ import annotations

import re

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from .. import db
from ..db.currency import RateNotFound
from ..db.tenant import current_tenant_id
from ..tz import today_cn

router = APIRouter()

# 公开汇率源：ECB 参考汇率（免密钥，支持以 CNY 为 base）。
# 仅用于「联网刷新」快捷录入；拉不到就 502 并提示手动录入，记账主链路不依赖网络。
# 2026-12 起老域名 api.frankfurter.app 会 301 到 api.frankfurter.dev/v1，直接用新域名 + 跟随重定向。
_FX_PROVIDER_URL = "https://api.frankfurter.dev/v1/latest"


async def _fetch_remote_rates(base: str) -> tuple[str, dict[str, float]]:
    """拉取「1 base = ? 各币种」；返回 (数据日期, {币种: 汇率})。测试可 monkeypatch。"""
    import httpx

    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        resp = await client.get(_FX_PROVIDER_URL, params={"from": base})
        resp.raise_for_status()
        data = resp.json()
    rates = data.get("rates")
    if not isinstance(rates, dict) or not rates:
        raise RuntimeError("汇率源返回空数据")
    out = {
        str(k).upper(): float(v)
        for k, v in rates.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) > 0
    }
    return str(data.get("date") or ""), out


@router.get("/api/currency")
async def get_currency_overview() -> dict:
    """当前基准币种 + 币种字典 + 最新/近期汇率（设置页一次加载齐）。"""
    return {
        "base": await db.currency.get_base_currency(),
        "currencies": await db.currency.list_currencies(),
        "latest_rates": await db.currency.latest_rates(),
        "rates": await db.currency.list_rates(limit=100),
    }


@router.post("/api/currency")
async def add_currency(payload: dict) -> dict:
    p = payload or {}
    try:
        return await db.currency.upsert_currency(
            str(p.get("code") or ""),
            str(p.get("name") or ""),
            str(p.get("symbol") or ""),
            p.get("minor_unit", 2),
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@router.put("/api/currency/base")
async def put_base_currency(payload: dict) -> dict:
    code = str((payload or {}).get("code") or "").strip()
    if not code:
        return JSONResponse({"error": "code required"}, status_code=400)
    try:
        return await db.currency.set_base_currency(code)
    except RateNotFound as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@router.post("/api/currency/rates")
async def create_rate(payload: dict) -> dict:
    p = payload or {}
    try:
        return await db.currency.upsert_rate(
            str(p.get("base") or ""),
            str(p.get("quote") or ""),
            p.get("rate"),
            date=str(p.get("date") or "").strip() or None,
            source="manual",
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@router.get("/api/currency/fx-exposure")
async def get_fx_exposure(as_of: str = "") -> JSONResponse:
    scope = current_tenant_id()
    try:
        out = await db.fx_exposure(scope, as_of)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(out)


@router.delete("/api/currency/rates/{rate_id}")
async def remove_rate(rate_id: int) -> dict:
    return await db.currency.delete_rate(rate_id)


@router.post("/api/currency/rates/refresh")
async def refresh_rates(payload: dict | None = None) -> dict:
    """联网刷新：以 base（缺省当前基准币）为基准拉最新汇率写入，source=refresh。

    网络不可用 / 汇率源异常 → 502 + 可读提示（仍可手动录入，不影响记账）。
    未知币种（字典里没有的）跳过并在 skipped 里返回。
    """
    base = await db.currency.get_base_currency()
    want = str((payload or {}).get("base") or "").strip().upper() or base
    known = {c["code"] for c in await db.currency.list_currencies()}
    try:
        d, rates = await _fetch_remote_rates(want)
    except Exception as exc:  # noqa: BLE001 — 网络/解析异常统一转可读提示
        return JSONResponse(
            {"error": f"联网刷新汇率失败：{exc}（可手动录入汇率）"}, status_code=502
        )
    date = d if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) else today_cn().isoformat()
    updated, skipped = 0, []
    for code, rate in rates.items():
        if code not in known or code == want:
            skipped.append(code)
            continue
        await db.currency.upsert_rate(want, code, rate, date=date, source="refresh")
        updated += 1
    return {
        "ok": True,
        "base": want,
        "date": date,
        "updated": updated,
        "skipped": skipped[:20],
    }