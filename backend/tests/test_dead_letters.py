"""D-10 持久化工作流死信队列与批量重放（对标 Temporal DLQ / Prefect retry）。"""

from __future__ import annotations

from app import automation_runner
from app.automation_runner import replay_dead_letters, run_workflow


async def test_dead_letter_queue_and_batch_replay(client, monkeypatch) -> None:
    state = {"fail": True}

    async def probe_step() -> dict:
        if state["fail"]:
            return {"status": "failed", "error": "boom"}
        return {"status": "done", "value": 42}

    monkeypatch.setitem(
        automation_runner.WORKFLOWS,
        "dl_probe",
        {"name": "死信探针", "scope": "test", "description": "", "steps": [("试探步", probe_step)]},
    )

    # 空队列
    empty = await client.get("/api/automation/dead-letters")
    assert empty.status_code == 200
    assert empty.json()["count"] == 0
    assert empty.json()["summary"] == {
        "total": 0, "unacked": 0, "replayed": 0, "by_workflow": {}, "by_severity": {},
    }
    noop = await client.post("/api/automation/dead-letters/replay", json={})
    assert noop.status_code == 200 and noop.json()["count"] == 0 and noop.json()["results"] == []

    # 两次失败 → 两条未确认死信
    r1 = await run_workflow("dl_probe")
    r2 = await run_workflow("dl_probe")
    assert r1["status"] == "failed" and r2["status"] == "failed"

    gl = await client.get("/api/automation/dead-letters?include_acked=false")
    assert gl.status_code == 200
    d = gl.json()
    assert d["count"] == 2 and d["summary"]["unacked"] == 2 and d["summary"]["replayed"] == 0
    assert d["summary"]["by_workflow"] == {"dl_probe": 2} and d["summary"]["by_severity"] == {"error": 2}
    first = next(x for x in d["dead_letters"] if x["run_id"] == r1["id"])
    assert first["workflow"] == "dl_probe" and first["workflow_name"] == "死信探针"
    assert first["run_status"] == "failed" and "boom" in first["run_error"]
    assert first["severity"] == "error" and first["acknowledged"] is False and first["replayable"] is True
    assert first["failed_steps"] == [{"name": "试探步", "attempts": 1, "error": "boom"}]
    assert first["replay_count"] == 0 and first["last_replay_id"] == "" and first["last_replay_at"] == ""
    assert first["alert_id"]

    # 指定 run_id 单条重放（步骤恢复成功）+ 自动确认告警
    state["fail"] = False
    rp = await client.post(
        "/api/automation/dead-letters/replay", json={"run_ids": [r1["id"]], "acknowledge": True}
    )
    assert rp.status_code == 200, rp.text
    out = rp.json()
    assert out["succeeded"] == 1 and out["failed"] == 0 and out["acknowledged"] == 1
    item = out["results"][0]
    assert item["ok"] is True and item["status"] == "done" and item["acknowledged"] is True
    assert item["replay_run_id"] and item["replay_run_id"] != r1["id"]

    # 未确认列表只剩 r2；含已确认里 r1 显示 replay_count=1 与最近重放
    gl = await client.get("/api/automation/dead-letters?include_acked=false")
    assert [x["run_id"] for x in gl.json()["dead_letters"]] == [r2["id"]]
    assert gl.json()["summary"]["unacked"] == 1 and gl.json()["summary"]["replayed"] == 1
    all_d = (await client.get("/api/automation/dead-letters")).json()
    d1 = next(x for x in all_d["dead_letters"] if x["run_id"] == r1["id"])
    assert d1["acknowledged"] is True and d1["replay_count"] == 1
    assert d1["last_replay_id"] == item["replay_run_id"] and d1["last_replay_at"]

    # 不传 run_ids → 批量重放剩余未确认死信并确认
    rp2 = await client.post("/api/automation/dead-letters/replay", json={})
    assert rp2.status_code == 200
    out2 = rp2.json()
    assert out2["count"] == 1 and out2["results"][0]["run_id"] == r2["id"]
    assert out2["results"][0]["ok"] is True and out2["acknowledged"] == 1
    final = (await client.get("/api/automation/dead-letters?include_acked=false")).json()
    assert final["count"] == 0 and final["summary"]["unacked"] == 0 and final["summary"]["replayed"] == 2
    assert (await client.get("/api/automation/dead-letters")).json()["summary"]["total"] == 2

    # 重放后仍失败：replayed 也允许（人工重试不丢证据）；acknowledge=false 保留未确认
    state["fail"] = True
    r3 = await run_workflow("dl_probe")
    res = await client.post(
        "/api/automation/dead-letters/replay", json={"run_ids": [r3["id"]], "acknowledge": False}
    )
    o3 = res.json()["results"][0]
    assert o3["ok"] is True and o3["status"] == "failed" and o3["acknowledged"] is False
    # 此时原死信重放一次，但重放也失败又会生成一条新的死信（失败运行各有告警）
    unacked_runs = {x["run_id"] for x in (await client.get("/api/automation/dead-letters?include_acked=false")).json()["dead_letters"]}
    assert r3["id"] in unacked_runs and o3["replay_run_id"] in unacked_runs

    # 参数校验与不存在的 run_id 逐条报错
    bad1 = await client.post("/api/automation/dead-letters/replay", json={"run_ids": "nope"})
    assert bad1.status_code == 400
    bad2 = await client.post("/api/automation/dead-letters/replay", json={"limit": "abc"})
    assert bad2.status_code == 400
    missing = await client.post("/api/automation/dead-letters/replay", json={"run_ids": ["nope"]})
    assert missing.status_code == 200
    assert missing.json()["failed"] == 1
    assert missing.json()["results"][0] == {
        "run_id": "nope", "alert_id": "", "ok": False, "error": "死信不存在", "acknowledged": False,
    }


async def test_replay_dead_letters_direct(client) -> None:  # noqa: ARG001 — 需要 temp_db
    out = await replay_dead_letters(limit=5)
    assert out == {"ok": True, "count": 0, "succeeded": 0, "failed": 0, "acknowledged": 0, "results": []}
