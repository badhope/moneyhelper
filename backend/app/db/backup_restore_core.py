"""备份恢复·基础域：持仓/成员/借贷/家庭表决/流水/订阅/负债。"""

from __future__ import annotations

from typing import Any

import aiosqlite

from .backup_restore import _restore_table


async def _restore_core_tables(
    conn: aiosqlite.Connection,
    data: dict[str, Any],
    counts: dict[str, int],
    uid: str,
) -> None:
    counts["positions"] = await _restore_table(
        conn,
        "positions",
        data.get("positions"),
        "INSERT INTO positions(user_id,symbol,name,kind,industry,shares,cost,last,buy_date,fee)"
        " VALUES(:user_id,:symbol,:name,:kind,:industry,:shares,:cost,:last,:buy_date,:fee)",
    )
    # ---- 按外键依赖顺序恢复：members -> member_loans -> transactions ----
    # 反序会让带 owner_id 的流水在成员还不存在时触发 FOREIGN KEY 失败，
    # 而 _restore_table 的静默跳过会把它们悄悄丢掉（专家评审 P0-7）。
    counts["members"] = await _restore_table(
        conn,
        "members",
        data.get("members"),
        "INSERT INTO members(user_id,id,username,display_name,role,avatar_color,created_at)"
        " VALUES(:user_id,:id,:username,:display_name,:role,:avatar_color,:created_at)",
    )
    counts["member_loans"] = await _restore_table(
        conn,
        "member_loans",
        data.get("member_loans"),
        "INSERT INTO member_loans(user_id,id,from_member_id,to_member_id,amount,currency,note,settled,created_at,settled_at)"
        " VALUES(:user_id,:id,:from_member_id,:to_member_id,:amount,:currency,:note,:settled,:created_at,:settled_at)",
    )
    counts["family_motions"] = await _restore_table(
        conn,
        "family_motions",
        data.get("family_motions"),
        "INSERT INTO family_motions(user_id,id,title,amount,category,note,proposer_id,status,created_at,decided_at)"
        " VALUES(:user_id,:id,:title,:amount,:category,:note,:proposer_id,:status,:created_at,:decided_at)",
    )
    counts["family_votes"] = await _restore_table(
        conn,
        "family_votes",
        data.get("family_votes"),
        "INSERT INTO family_votes(user_id,motion_id,member_id,vote,note,created_at)"
        " VALUES(:user_id,:motion_id,:member_id,:vote,:note,:created_at)",
    )
    # 旧备份没有 note/tags/reconciled/currency/orig_amount/fx_rate 这些列：
    # 逐行补默认值再绑定，保证旧备份能恢复、新备份字段不丢（此前恢复会把这些列丢回默认值）。
    tx_rows: list[Any] = []
    raw_txs = data.get("transactions")
    for r in raw_txs if isinstance(raw_txs, list) else []:
        if isinstance(r, dict):
            row = dict(r)
            row.setdefault("note", "")
            row.setdefault("tags", "")
            row.setdefault("reconciled", 0)
            row.setdefault("currency", "")
            row.setdefault("orig_amount", row.get("amount"))
            row.setdefault("fx_rate", 1.0)
            tx_rows.append(row)
        else:
            tx_rows.append(r)
    counts["transactions"] = await _restore_table(
        conn,
        "transactions",
        tx_rows,
        "INSERT INTO transactions(user_id,date,item,category,amount,owner_id,is_shared,"
        "note,tags,reconciled,currency,orig_amount,fx_rate)"
        " VALUES(:user_id,:date,:item,:category,:amount,:owner_id,:is_shared,"
        ":note,:tags,:reconciled,:currency,:orig_amount,:fx_rate)",
    )
    counts["subscriptions"] = await _restore_table(
        conn,
        "subscriptions",
        data.get("subscriptions"),
        "INSERT INTO subscriptions(user_id,name,monthly,note,due_day)"
        " VALUES(:user_id,:name,:monthly,:note,:due_day)",
    )
    counts["debts"] = await _restore_table(
        conn,
        "debts",
        data.get("debts"),
        "INSERT INTO debts(user_id,name,monthly,balance,rate,due_day)"
        " VALUES(:user_id,:name,:monthly,:balance,:rate,:due_day)",
    )

    # 多币种（B-01d）：币种字典（内置已存在，自定义补入/覆盖）与汇率历史（按 日+方向 覆盖）
    cur_rows = data.get("currencies")
    if isinstance(cur_rows, list):
        n = 0
        for row in cur_rows:
            if not isinstance(row, dict) or not row.get("code"):
                continue
            await conn.execute(
                "INSERT INTO currencies(code,name,symbol,minor_unit,enabled) VALUES(?,?,?,?,?)"
                " ON CONFLICT(code) DO UPDATE SET name=excluded.name, symbol=excluded.symbol,"
                " minor_unit=excluded.minor_unit, enabled=excluded.enabled",
                (
                    str(row["code"]).upper(),
                    str(row.get("name") or row["code"]),
                    str(row.get("symbol") or ""),
                    int(row.get("minor_unit") if row.get("minor_unit") is not None else 2),
                    int(row.get("enabled") if row.get("enabled") is not None else 1),
                ),
            )
            n += 1
        counts["currencies"] = n
    fx_rows = data.get("exchange_rates")
    if isinstance(fx_rows, list):
        n = 0
        for row in fx_rows:
            if not isinstance(row, dict) or not row.get("base") or not row.get("quote"):
                continue
            await conn.execute(
                "INSERT INTO exchange_rates(base,quote,rate,date,source,created_at)"
                " VALUES(?,?,?,?,?,?)"
                " ON CONFLICT(base,quote,date) DO UPDATE SET rate=excluded.rate,"
                " source=excluded.source, created_at=excluded.created_at",
                (
                    str(row["base"]).upper(),
                    str(row["quote"]).upper(),
                    float(row.get("rate") or 0),
                    str(row.get("date") or ""),
                    str(row.get("source") or "manual"),
                    str(row.get("created_at") or ""),
                ),
            )
            n += 1
        counts["exchange_rates"] = n
