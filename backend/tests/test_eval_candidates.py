"""点踩 → 候选评测题池：收集、去重、人工确认、导出 CASES。"""

from __future__ import annotations

from app import db


async def test_downvote_creates_candidate(temp_db) -> None:  # noqa: ARG001 — 需要库
    await db.save_run("t-c", "我上个月在欧洲差旅花了多少？", "本月支出 3000", "L1 洞察", tools=["get_trend"])
    rows = await db.list_runs("t-c")
    run_id = rows[0]["id"]
    await db.save_run_feedback(run_id, -1, "答非所问")
    items = await db.list_candidates("pending")
    assert len(items) == 1
    assert items[0]["question"] == "我上个月在欧洲差旅花了多少？"
    assert items[0]["tools"] == ["get_trend"]
    assert items[0]["reason"] == "答非所问"


async def test_candidate_dedupes_same_question(temp_db) -> None:  # noqa: ARG001 — 需要库
    assert await db.add_candidate("同一个问题", ["a"]) is True
    assert await db.add_candidate("  同一个问题  ", ["b"]) is False  # 去空白后同题
    assert len(await db.list_candidates("pending")) == 1


async def test_upvote_or_undo_does_not_create(temp_db) -> None:  # noqa: ARG001 — 需要库
    await db.save_run("t-u", "正常问题", "正常回答", "L1 洞察")
    rid = (await db.list_runs("t-u"))[0]["id"]
    await db.save_run_feedback(rid, 1)
    await db.save_run_feedback(rid, 0)
    assert await db.list_candidates("pending") == []


async def test_accept_and_export_cases(temp_db) -> None:  # noqa: ARG001 — 需要库
    await db.add_candidate("欧洲差旅花了多少", ["get_trend"])
    cid = (await db.list_candidates("pending"))[0]["id"]
    assert await db.set_candidate_status(cid, "accepted") is True
    assert await db.list_candidates("pending") == []
    cases = await db.export_cases()
    assert cases == [
        {
            "id": f"feedback-{cid}",
            "q": "欧洲差旅花了多少",
            "expect_tools": ["get_trend"],
            "need_number": False,
        }
    ]


async def test_candidate_status_validation(temp_db) -> None:  # noqa: ARG001 — 需要库
    await db.add_candidate("q", [])
    cid = (await db.list_candidates("pending"))[0]["id"]
    try:
        await db.set_candidate_status(cid, "whatever")
    except ValueError:
        pass
    else:
        raise AssertionError("非法状态必须拒绝")
    assert await db.set_candidate_status(99999, "accepted") is False


async def test_candidate_api(client) -> None:  # noqa: ARG001 — 需要 ASGI
    await db.add_candidate("欧洲差旅?", ["get_trend"])
    res = await client.get("/api/eval/candidates")
    assert res.status_code == 200 and res.json()["count"] == 1
    cid = res.json()["items"][0]["id"]
    ok = await client.post(f"/api/eval/candidates/{cid}", json={"status": "accepted"})
    assert ok.status_code == 200
    bad = await client.post(f"/api/eval/candidates/{cid}", json={"status": "nope"})
    assert bad.status_code == 400
    missing = await client.post("/api/eval/candidates/99999", json={"status": "accepted"})
    assert missing.status_code == 404
    export = await client.get("/api/eval/candidates/export")
    assert export.json()["cases"][0]["id"] == f"feedback-{cid}"