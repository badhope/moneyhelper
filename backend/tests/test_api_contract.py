"""A-22 核心 API 契约：/api/ask 校验与 SSE、/api/runs、/api/confirm、OpenAPI 路由快照。

修复的 bug：POST /api/ask 的 question 传数字/数组时，旧实现直接 `.strip()` →
AttributeError → 500（应为 400 + 可读文案）；thread_id 非字符串同理。
"""

from __future__ import annotations

import json
from pathlib import Path

# 关键端点必须在 OpenAPI 里存在（方法 + 路径）
CRITICAL = [
    "POST /api/ask",
    "POST /api/ask/stop",
    "POST /api/ask/agui",
    "POST /api/confirm",
    "GET /api/history",
    "DELETE /api/runs/{run_id}",
    "POST /api/runs/{run_id}/feedback",
    "POST /api/nl-add",
    "POST /api/import/generic",
    "POST /api/import/commit",
    "GET /api/dashboard",
    "GET /api/ledger-rules",
    "GET /api/webhooks",
]


def _current_routes() -> list[str]:
    import app.main as m

    schema = m.app.openapi()
    return sorted(
        f"{meth.upper()} {p}"
        for p, ops in schema["paths"].items()
        for meth in ops
        if meth.lower() in ("get", "post", "put", "delete", "patch")
    )


def test_critical_routes_present() -> None:
    routes = set(_current_routes())
    missing = [r for r in CRITICAL if r not in routes]
    assert not missing, f"关键端点缺失：{missing}"


def test_openapi_route_snapshot_unchanged() -> None:
    """路由快照：新增/删除端点必须同步更新 docs/openapi-routes.snapshot.json。"""
    snap_path = Path(__file__).resolve().parents[2] / "docs" / "openapi-routes.snapshot.json"
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    current = _current_routes()
    assert current == snap["routes"], (
        f"OpenAPI 路由与快照不一致：新增 {sorted(set(current) - set(snap['routes']))[:10]}，"
        f"删除 {sorted(set(snap['routes']) - set(current))[:10]}"
    )
    assert snap["count"] == len(current)


async def test_ask_question_type_validation(client) -> None:
    for bad in (123, ["x"], {"a": 1}, None, "", "   "):
        r = await client.post("/api/ask", json={"question": bad})
        assert r.status_code == 400, f"question={bad!r} → {r.status_code}"
    r = await client.post("/api/ask", json={"question": "字" * 2001})
    assert r.status_code == 400


async def test_ask_non_string_thread_id_does_not_500(client) -> None:
    async with client.stream(
        "POST", "/api/ask", json={"question": "你好", "thread_id": 12345}
    ) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        body = (await resp.aread()).decode()
    events = [json.loads(ln[6:]) for ln in body.splitlines() if ln.startswith("data: ")]
    assert any(e.get("type") == "final" for e in events)


async def test_runs_delete_unknown_is_noop(client) -> None:
    r = await client.delete("/api/runs/99999999")
    assert r.status_code == 200 and r.json().get("deleted") == 0


async def test_stop_and_confirm_error_codes(client) -> None:
    r = await client.post("/api/ask/stop", json={})
    assert r.status_code == 400
    r = await client.post("/api/ask/stop", json={"thread_id": "t-1"})
    assert r.status_code == 200 and r.json().get("ok") is True

    r = await client.post("/api/confirm", json={"decision": "confirm"})
    assert r.status_code == 400
    r = await client.post("/api/confirm", json={"token": "x", "decision": "maybe"})
    assert r.status_code == 400
    r = await client.post("/api/confirm", json={"token": "nope", "decision": "confirm"})
    assert r.status_code == 409