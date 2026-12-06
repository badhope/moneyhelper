"""评测记录：能力与工具两种口径共用一张表，趋势/排行榜都从库里读。"""

async def test_record_and_list(temp_db):
    from app import db

    rid = await db.record_eval(kind="capability", model="m1", total=50, passed=41)
    assert rid > 0
    rows = await db.list_eval_runs()
    assert rows[0]["score_pct"] == 82
    assert rows[0]["kind"] == "capability"


async def test_zero_passed_is_zero_not_fake(temp_db):
    from app import db

    await db.record_eval(kind="agent", model="m", total=9, passed=0)
    assert (await db.list_eval_runs())[0]["score_pct"] == 0


async def test_kind_filter(temp_db):
    from app import db

    await db.record_eval(kind="agent", model="a", total=9, passed=7)
    await db.record_eval(kind="capability", model="c", total=50, passed=45)
    assert [r["model"] for r in await db.list_eval_runs(kind="agent")] == ["a"]


async def test_latest_carries_details(temp_db):
    from app import db

    await db.record_eval(kind="capability", model="m", total=2, passed=1, details=[{"id": "q1"}])
    latest = await db.latest_eval()
    assert latest["details"][0]["id"] == "q1"


async def test_leaderboard_keeps_latest_per_model(temp_db):
    from app import db

    await db.record_eval(kind="capability", model="m", total=50, passed=10)
    await db.record_eval(kind="capability", model="m", total=50, passed=40)
    rows = await db.eval_leaderboard()
    assert len(rows) == 1 and rows[0]["passed"] == 40


async def test_leaderboard_excludes_tool_kind_by_default(temp_db):
    """两个口径题量不同，混排会给出假的可比性：默认榜只排能力评测。"""
    from app import db

    await db.record_eval(kind="agent", model="tool-only", total=9, passed=9)   # 100 分
    await db.record_eval(kind="capability", model="cap", total=50, passed=40)  # 80 分
    rows = await db.eval_leaderboard()
    assert [r["model"] for r in rows] == ["cap"]


async def test_history_api_empty_then_filled(client, temp_db):
    from app import db

    r = await client.get("/api/eval/history")
    assert r.status_code == 200 and r.json()["runs"] == []
    await db.record_eval(kind="agent", model="x", total=9, passed=6)
    got = (await client.get("/api/eval/history")).json()
    assert got["count"] == 1 and got["runs"][0]["model"] == "x"


async def test_leaderboard_api_reads_db(client, temp_db):
    from app import db

    await db.record_eval(kind="capability", model="m", total=50, passed=40)
    body = (await client.get("/api/eval/leaderboard")).json()
    assert body["leaderboard"][0]["question_count"] == 50
