"""多币种与汇率：币种字典、历史汇率、换算与基准币种切换。

口径约定（对标 Firefly III）：
- 流水表 `amount` 恒为**基准币金额**（所有既有报表 / 预算 / 现金流内核直接继续用）；
- `currency` = 原始币种（空串按基准币解释）、`orig_amount` = 原始币种金额（带正负号）、
  `fx_rate` = 入账时用的 1 原始币 = fx_rate 基准币；
- 基准币种存 `settings.currency_base`（默认 CNY）。切换基准币种会把全部流水按
  历史日期汇率重算成新基准币；缺任何一条汇率就整体拒绝（不静默按 1:1 算）。
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any

from ..tz import now_cn_iso, today_cn
from . import _core
from .tenant import current_user_id

_CODE_RE = re.compile(r"^[A-Z]{3}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class RateNotFound(LookupError):
    """缺少可用的汇率（需要用户补录）。"""


def normalize_code(code: Any) -> str:
    return str(code or "").strip().upper()


def _valid_date(d: str) -> bool:
    if not _DATE_RE.fullmatch(d):
        return False
    try:
        datetime.strptime(d, "%Y-%m-%d")
    except ValueError:
        return False
    return True


# ---------- 币种字典 ----------


async def list_currencies() -> list[dict[str, Any]]:
    return await _core.fetch_all("SELECT * FROM currencies ORDER BY code")


async def get_currency(code: str) -> dict[str, Any] | None:
    row = await _core.fetch_one(
        "SELECT * FROM currencies WHERE code=?", (normalize_code(code),)
    )
    return dict(row) if row else None


async def upsert_currency(
    code: str, name: str, symbol: str = "", minor_unit: int = 2
) -> dict[str, Any]:
    c = normalize_code(code)
    if not _CODE_RE.fullmatch(c):
        raise ValueError("币种代码需为 3 位字母（ISO 4217，如 USD）")
    nm = str(name or "").strip()[:40]
    if not nm:
        raise ValueError("币种名称必填")
    try:
        mu = max(0, min(int(minor_unit), 4))
    except (TypeError, ValueError):
        mu = 2
    conn = await _core._conn()
    await conn.execute(
        "INSERT INTO currencies(code,name,symbol,minor_unit,enabled) VALUES(?,?,?,?,1) "
        "ON CONFLICT(code) DO UPDATE SET name=excluded.name, symbol=excluded.symbol,"
        " minor_unit=excluded.minor_unit, enabled=1",
        (c, nm, str(symbol or "").strip()[:8], mu),
    )
    await conn.commit()
    return {"ok": True, "code": c, "name": nm}


# ---------- 基准币种 ----------


async def get_base_currency() -> str:
    from .queries import get_settings

    settings = await get_settings()
    code = normalize_code(settings.get("currency_base"))
    return code or "CNY"


async def set_base_currency(code: str) -> dict[str, Any]:
    """切换基准币种：按各流水日期把全部流水重算为新基准币金额。

    原始币种与原始金额保留在 `currency` / `orig_amount`，所以来回切换不丢信息。
    缺任何一条所需汇率 → 抛 RateNotFound，整个切换拒绝（事务性：先算完再写）。
    """
    new = normalize_code(code)
    cur = await _core.fetch_one("SELECT code FROM currencies WHERE code=?", (new,))
    if cur is None:
        raise ValueError(f"未知币种：{code!r}")
    old = await get_base_currency()
    if new == old:
        return {"ok": True, "base": new, "reconverted": 0}
    uid = current_user_id()
    rows = await _core.fetch_all(
        "SELECT id, date, amount, orig_amount, currency FROM transactions WHERE user_id=?",
        (uid,),
    )
    missing: set[tuple[str, str, str]] = set()
    plan: list[tuple[float, float, str, float, int]] = []
    for r in rows:
        src = normalize_code(r["currency"]) or old
        orig = float(r["orig_amount"]) if r["orig_amount"] is not None else float(r["amount"])
        d = str(r["date"] or "")
        if src == new:
            rate = 1.0
        else:
            try:
                rate = await _get_rate_strict(src, new, d)
            except RateNotFound:
                missing.add((src, new, d))
                continue
        plan.append((round(orig * rate, 2), round(rate, 8), src, orig, int(r["id"])))
    if missing:
        detail = "、".join(f"{s}→{t}（{d}）" for s, t, d in sorted(missing)[:8])
        raise RateNotFound(
            f"切换基准币种需要 {len(missing)} 条汇率：{detail}，请先录入后再切换"
        )
    conn = await _core._conn()
    for base_amt, rate, src, orig, rid in plan:
        await conn.execute(
            "UPDATE transactions SET amount=?, currency=?, orig_amount=?, fx_rate=?"
            " WHERE user_id=? AND id=?",
            (base_amt, src, orig, rate, uid, rid),
        )
    await conn.commit()
    from .queries import set_setting

    await set_setting("currency_base", new)
    return {"ok": True, "base": new, "reconverted": len(plan)}


async def resolve_entry(
    amount: float,
    currency: str | None,
    date: str,
    fx_rate: float | None = None,
) -> tuple[str, float, float, float]:
    """记账换算：返回 `(原始币种, 原始金额, 基准币金额, 汇率)`。

    - currency 空 / 等于基准币：原样入账（汇率 1，原始金额=基准币金额）。
    - 外币：fx_rate 显式给则校验后使用；否则取 date 当日（生效日 ≤ date 最近一条）汇率；
      缺汇率抛 ValueError（带可读提示），绝不静默按 1:1 入账。
    """
    base = await get_base_currency()
    code = normalize_code(currency) or base
    orig = float(amount)
    if not math.isfinite(orig) or orig == 0:
        raise ValueError("金额必须是有限非零数字")
    if code == base:
        return base, orig, orig, 1.0
    if await _core.fetch_one("SELECT code FROM currencies WHERE code=?", (code,)) is None:
        raise ValueError(f"未知币种：{code}")
    if fx_rate is not None and str(fx_rate).strip() != "":
        try:
            fx = float(fx_rate)
        except (TypeError, ValueError):
            raise ValueError("汇率不合法") from None
        if not math.isfinite(fx) or fx <= 0:
            raise ValueError("汇率需为大于 0 的有限数字")
    else:
        try:
            fx = await get_rate(code, base, date)
        except RateNotFound:
            raise ValueError(
                f"缺少 {date} {code}→{base} 汇率，请先在「设置 → 币种与汇率」录入"
            ) from None
    base_amt = round(orig * fx, 2)
    if base_amt == 0:
        raise ValueError("金额太小，按该汇率换算后基准币为 0")
    return code, orig, base_amt, fx


# ---------- 汇率 ----------


async def _latest_direct(base: str, quote: str, date: str | None) -> float | None:
    if date:
        row = await _core.fetch_one(
            "SELECT rate FROM exchange_rates WHERE base=? AND quote=? AND date<=?"
            " ORDER BY date DESC LIMIT 1",
            (base, quote, date),
        )
    else:
        row = await _core.fetch_one(
            "SELECT rate FROM exchange_rates WHERE base=? AND quote=?"
            " ORDER BY date DESC LIMIT 1",
            (base, quote),
        )
    return float(row["rate"]) if row else None


async def _rate_via_pivot(frm: str, pivot: str, to: str, date: str) -> float | None:
    a = await _latest_direct(frm, pivot, date)
    if a is None:
        inv = await _latest_direct(pivot, frm, date)
        if inv and inv > 0:
            a = 1.0 / inv
    b = await _latest_direct(pivot, to, date)
    if b is None:
        inv = await _latest_direct(to, pivot, date)
        if inv and inv > 0:
            b = 1.0 / inv
    if a and b:
        return a * b
    return None


async def get_rate(frm: str, to: str, date: str | None = None) -> float:
    """取 1 单位 frm = ? 单位 to 的汇率（直连 → 反向 → 经基准币/CNY/USD 三角）。

    缺汇率抛 RateNotFound；`date` 缺省 = 北京今天；取「生效日 <= date 的最近一条」。
    """
    a, b = normalize_code(frm), normalize_code(to)
    if not a or not b:
        raise ValueError("币种代码不能为空")
    if a == b:
        return 1.0
    d = str(date or today_cn().isoformat())
    direct = await _latest_direct(a, b, d)
    if direct is not None:
        return direct
    inv = await _latest_direct(b, a, d)
    if inv is not None and inv > 0:
        return 1.0 / inv
    pivots: list[str] = []
    try:
        pivots.append(await get_base_currency())
    except Exception:  # noqa: BLE001 — 取设置失败不阻断换算兜底
        pass
    for p in ("CNY", "USD"):
        if p not in pivots:
            pivots.append(p)
    for p in pivots:
        if p in (a, b):
            continue
        rate = await _rate_via_pivot(a, p, b, d)
        if rate:
            return rate
    raise RateNotFound(f"缺少 {d} {a}→{b} 汇率")


async def try_get_rate(frm: str, to: str, date: str | None = None) -> float | None:
    try:
        return await get_rate(frm, to, date)
    except RateNotFound:
        return None


async def _get_rate_strict(frm: str, to: str, date: str | None = None) -> float:
    return await get_rate(frm, to, date)


async def convert(amount: float, frm: str, to: str, date: str | None = None) -> float:
    rate = await get_rate(frm, to, date)
    return round(float(amount) * rate, 2)


async def upsert_rate(
    base: str,
    quote: str,
    rate: float,
    date: str | None = None,
    source: str = "manual",
) -> dict[str, Any]:
    b, q = normalize_code(base), normalize_code(quote)
    if not _CODE_RE.fullmatch(b) or not _CODE_RE.fullmatch(q):
        raise ValueError("币种需为 3 位字母代码（如 USD）")
    if b == q:
        raise ValueError("base 与 quote 不能是同一币种")
    try:
        r = float(rate)
    except (TypeError, ValueError):
        raise ValueError("汇率不合法") from None
    if not math.isfinite(r) or r <= 0:
        raise ValueError("汇率需为大于 0 的有限数字")
    d = str(date or today_cn().isoformat()).strip()
    if not _valid_date(d):
        raise ValueError("日期需为有效 YYYY-MM-DD")
    for c in (b, q):
        if await _core.fetch_one("SELECT code FROM currencies WHERE code=?", (c,)) is None:
            raise ValueError(f"未知币种：{c}（先添加币种再录汇率）")
    conn = await _core._conn()
    await conn.execute(
        "INSERT INTO exchange_rates(base,quote,rate,date,source,created_at)"
        " VALUES(?,?,?,?,?,?)"
        " ON CONFLICT(base,quote,date) DO UPDATE SET rate=excluded.rate,"
        " source=excluded.source, created_at=excluded.created_at",
        (b, q, r, d, str(source or "manual")[:20], now_cn_iso()),
    )
    await conn.commit()
    return {"ok": True, "base": b, "quote": q, "rate": r, "date": d}


async def list_rates(limit: int = 200) -> list[dict[str, Any]]:
    lim = max(1, min(int(limit or 200), 1000))
    return await _core.fetch_all(
        "SELECT * FROM exchange_rates ORDER BY date DESC, base, quote, id DESC LIMIT ?",
        (lim,),
    )


async def latest_rates() -> list[dict[str, Any]]:
    """每个方向只取最新生效日的一条（设置页/换算参考用）。"""
    return await _core.fetch_all(
        "SELECT r.* FROM exchange_rates r JOIN ("
        " SELECT base, quote, MAX(date) AS md FROM exchange_rates GROUP BY base, quote"
        ") m ON r.base=m.base AND r.quote=m.quote AND r.date=m.md"
        " ORDER BY r.base, r.quote"
    )


async def delete_rate(rate_id: int) -> dict[str, Any]:
    conn = await _core._conn()
    cur = await conn.execute("DELETE FROM exchange_rates WHERE id=?", (int(rate_id),))
    await conn.commit()
    return {"ok": True, "deleted": cur.rowcount or 0}