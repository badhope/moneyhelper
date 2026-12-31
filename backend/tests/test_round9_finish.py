"""九轮收尾回归：XLSX 导入 / 收益口径 / 月结共享持久化 / 企业应付逾期口径 / 审计链。"""

from __future__ import annotations

import base64
import io
import json
from datetime import date, datetime

import pytest
from app import db, tools


def _xlsx_bytes() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "流水"
    ws.append(["交易日期", "金额", "商品说明"])
    ws.append([datetime(2026, 1, 2), -12.5, "午餐"])
    ws.append([datetime(2026, 1, 3), 3000, "工资"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def test_xlsx_import_preview_and_reject_bad_file(client) -> None:
    raw = _xlsx_bytes()
    r = await client.post(
        "/api/import/xlsx",
        json={
            "content_base64": base64.b64encode(raw).decode(),
            "drop_duplicate_lines": False,
        },
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["source_format"] == "xlsx"
    assert data["sheet"] == "流水"
    assert data["total"] == 2
    first = data["rows"][0]
    assert first["date"] == "2026-01-02"
    assert first["amount"] == -12.5
    assert "午餐" in first["item"]

    bad = await client.post("/api/import/xlsx", json={"content_base64": "not-base64!!"})
    assert bad.status_code == 400
    not_xlsx = await client.post(
        "/api/import/xlsx",
        json={"content_base64": base64.b64encode(b"hello").decode()},
    )
    assert not_xlsx.status_code == 400
    assert "XLSX" in not_xlsx.json()["error"]


async def test_returns_ignore_ordinary_transactions(client) -> None:
    await db.execute("DELETE FROM positions")
    await db.execute("DELETE FROM transactions")
    await db.add_position(
        {
            "symbol": "600519",
            "name": "贵州茅台",
            "kind": "股票",
            "industry": "白酒",
            "shares": 10,
            "cost": 100,
            "last": 110,
            "buy_date": "2025-01-02",
            "fee": 0,
        }
    )
    base = (await client.get("/api/calculations/returns?months=6")).json()
    assert base["simple_return"]["value"] == pytest.approx(0.10)
    assert base["simple_return"]["net_inflows"] == 0.0
    assert base["position_count"] == 1
    assert base["basis"] == "positions_cost"
    assert "xirr" in base and "value" in base["xirr"]

    # 普通账本里一笔 5000 元非工资收入，旧实现会把它当追加本金压低收益率
    await db.add_transaction("2026-01-05", "报销到账", "其他", 5000.0)
    after = (await client.get("/api/calculations/returns?months=6")).json()
    assert after["simple_return"]["value"] == pytest.approx(
        base["simple_return"]["value"]
    )
    assert after["simple_return"]["net_inflows"] == 0.0
    assert after["xirr"]["value"] == pytest.approx(base["xirr"]["value"])


async def test_month_end_progress_shared_persisted_and_audited(client) -> None:
    month = "2026-11"
    r = await client.put(
        f"/api/finance/month-end/{month}/items/bank_recon",
        json={"done": True},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["done"] == 1
    assert next(i for i in body["items"] if i["id"] == "bank_recon")["done"] is True

    # 不带任何本地状态/查询参数重新拉取：服务端仍记得，换设备/换人可见
    got = (await client.get(f"/api/finance/month-end/{month}")).json()
    assert got["persisted"] is True
    assert got["done"] == 1
    assert got["updated"][0]["item_id"] == "bank_recon"
    assert got["updated"][0]["updated_at"]

    # 非法清单项 / 非布尔值拒绝
    assert (
        await client.put(
            f"/api/finance/month-end/{month}/items/not_an_item", json={"done": True}
        )
    ).status_code == 400
    assert (
        await client.put(
            f"/api/finance/month-end/{month}/items/bank_recon", json={"done": "yes"}
        )
    ).status_code == 400

    # 取消勾选
    off = await client.put(
        f"/api/finance/month-end/{month}/items/bank_recon",
        json={"done": False},
    )
    assert off.status_code == 200
    assert off.json()["done"] == 0

    # 两次成功写操作都进审计哈希链（中间件自动记账，含动作人/路径/结果），链仍可验证
    rows = await db.fetch_all(
        "SELECT action, method, path, status, actor FROM audit_logs"
        " WHERE path LIKE ? AND status=200 ORDER BY id",
        (f"%/api/finance/month-end/{month}/items/bank_recon",),
    )
    assert len(rows) == 2
    assert all(
        r["action"] == "WRITE" and r["method"] == "PUT" and r["actor"] for r in rows
    )
    verify = (await client.get("/api/audit/verify")).json()
    assert verify["ok"] is True


async def test_month_end_progress_tenant_scoped(client) -> None:
    await db.month_end.set_item(42, "2026-11", "cash_count", True, 7)
    assert await db.month_end.get_completed(42, "2026-11") == ["cash_count"]
    assert await db.month_end.get_completed(0, "2026-11") == []


async def test_payables_overdue_uses_beijing_today(monkeypatch, temp_db) -> None:
    async def fake_vendors(_tid: int):
        return [{"id": 1}]

    async def fake_orders(_tid: int):
        return []

    async def fake_payables(_tid: int):
        return [
            {
                "payable_no": "AP-1",
                "due_date": "2026-01-10",
                "amount": 100,
                "status": "approved",
            },
            {
                "payable_no": "AP-2",
                "due_date": "2026-01-20",
                "amount": 200,
                "status": "approved",
            },
            {
                "payable_no": "AP-3",
                "due_date": "2026-01-01",
                "amount": 300,
                "status": "paid",
            },
        ]

    monkeypatch.setattr(db, "vendor_list", fake_vendors)
    monkeypatch.setattr(db, "po_list", fake_orders)
    monkeypatch.setattr(db, "payable_list", fake_payables)
    monkeypatch.setattr("app.tools_enterprise.today_cn", lambda: date(2026, 1, 15))

    out = json.loads(await tools.tool_get_payables_summary({}))
    overdue = out["payables"]["overdue"]
    assert [x["payable_no"] for x in overdue] == ["AP-1"]
    assert out["payables"]["unpaid"] == 2
    assert out["payables"]["unpaid_amount"] == 300.0
