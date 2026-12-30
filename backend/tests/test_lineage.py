"""D-11 OpenLineage 数据血缘事件与血缘图。"""

from __future__ import annotations

from app.lineage import (
    NAMESPACE,
    PRODUCER,
    RUN_EVENT_SCHEMA,
    build_lineage_graph,
    lineage_summary,
    provenance_to_openlineage,
)
from app.provenance import flush_writes, record_provenance

ENTRY_ADD = {
    "id": "prov-1",
    "timestamp": "2026-12-31T01:00:00+00:00",
    "action": "add_transaction",
    "entity_type": "transaction",
    "entity_id": "tx-42",
    "before": None,
    "after": {"amount": 35.5, "category": "餐饮", "date": "2026-12-31"},
    "source": "api",
    "username": "alice",
    "metadata": {"inputs": ["import:csv", "ledger_import"], "version": "v3", "request_id": "req-9"},
}
ENTRY_DELETE = {
    "id": "prov-2",
    "timestamp": "2026-12-31T01:05:00+00:00",
    "action": "delete_position",
    "entity_type": "position",
    "entity_id": "600519",
    "before": {"shares": 100, "cost": 1500},
    "after": None,
    "source": "undo",
    "username": "bob",
    "metadata": {"error": "partial rollback", "parent_run_id": "prov-1"},
}


def test_provenance_to_openlineage_add_and_delete() -> None:
    ev = provenance_to_openlineage(ENTRY_ADD)
    assert ev["eventType"] == "COMPLETE"
    assert ev["eventTime"] == ENTRY_ADD["timestamp"]
    assert ev["run"]["runId"] == "prov-1"
    assert ev["job"] == {
        "namespace": NAMESPACE,
        "name": "add_transaction",
        "facets": {
            "moneyhelper_entity": {
                **ev["job"]["facets"]["moneyhelper_entity"],
            }
        },
    }
    assert ev["job"]["facets"]["moneyhelper_entity"]["entityId"] == "tx-42"
    assert ev["producer"] == PRODUCER and ev["schemaURL"] == RUN_EVENT_SCHEMA
    assert [d["name"] for d in ev["inputs"]] == ["import:csv", "ledger_import"]
    assert all(d["namespace"] == NAMESPACE for d in ev["inputs"])
    out = ev["outputs"][0]
    assert out["name"] == "transaction:tx-42"
    assert [f["name"] for f in out["facets"]["schema"]["fields"]] == ["amount", "category", "date"]
    assert out["facets"]["version"]["datasetVersion"] == "v3"
    assert out["facets"]["moneyhelper_change"]["changeType"] == "INSERT"
    ctx = ev["run"]["facets"]["moneyhelper_context"]
    assert ctx["source"] == "api" and ctx["username"] == "alice"
    assert ctx["metadata"]["request_id"] == "req-9"
    assert "parent" not in ev["run"]["facets"]

    ev2 = provenance_to_openlineage(ENTRY_DELETE)
    assert ev2["eventType"] == "FAIL"  # metadata.error → FAIL
    assert ev2["inputs"] == []
    out2 = ev2["outputs"][0]
    assert out2["name"] == "position:600519"
    assert [f["name"] for f in out2["facets"]["schema"]["fields"]] == ["shares", "cost"]
    assert out2["facets"]["moneyhelper_change"]["changeType"] == "DELETE"
    assert ev2["run"]["facets"]["parent"]["run"] == {"runId": "prov-1"}
    # 显式 event_type 覆盖；无 entity_id 时 dataset 名退化为 entity_type；未知动作 → UPDATE
    ev3 = provenance_to_openlineage(
        {"id": "p3", "timestamp": "t", "action": "confirm_category", "entity_type": "budget", "entity_id": ""},
        event_type="START",
    )
    assert ev3["eventType"] == "START" and ev3["outputs"][0]["name"] == "budget"
    assert ev3["outputs"][0]["facets"]["moneyhelper_change"]["changeType"] == "UPDATE"


def test_build_lineage_graph_and_summary() -> None:
    events = [provenance_to_openlineage(ENTRY_ADD), provenance_to_openlineage(ENTRY_ADD), provenance_to_openlineage(ENTRY_DELETE)]
    g = build_lineage_graph(events)
    node_ids = [n["id"] for n in g["nodes"]]
    assert node_ids == [
        "dataset:moneyhelper:import:csv",
        "dataset:moneyhelper:ledger_import",
        "dataset:moneyhelper:position:600519",
        "dataset:moneyhelper:transaction:tx-42",
        "job:moneyhelper:add_transaction",
        "job:moneyhelper:delete_position",
    ]
    add_job = next(n for n in g["nodes"] if n["id"] == "job:moneyhelper:add_transaction")
    assert add_job["touches"] == 2 and add_job["type"] == "job"
    tx_node = next(n for n in g["nodes"] if n["id"] == "dataset:moneyhelper:transaction:tx-42")
    assert tx_node["touches"] == 2
    edge_set = {(e["from"], e["to"], e["type"]) for e in g["edges"]}
    assert edge_set == {
        ("dataset:moneyhelper:import:csv", "job:moneyhelper:add_transaction", "input"),
        ("dataset:moneyhelper:ledger_import", "job:moneyhelper:add_transaction", "input"),
        ("job:moneyhelper:add_transaction", "dataset:moneyhelper:transaction:tx-42", "output"),
        ("job:moneyhelper:delete_position", "dataset:moneyhelper:position:600519", "output"),
    }
    s = lineage_summary(events)
    assert s["event_count"] == 3
    assert s["jobs"] == ["add_transaction", "delete_position"]
    assert s["datasets"] == ["import:csv", "ledger_import", "position:600519", "transaction:tx-42"]
    assert s["event_types"] == {"COMPLETE": 2, "FAIL": 1}
    assert build_lineage_graph([]) == {"nodes": [], "edges": []}
    assert lineage_summary([]) == {"event_count": 0, "jobs": [], "datasets": [], "event_types": {}}


async def test_lineage_endpoints(client, temp_db) -> None:  # noqa: ARG001
    await record_provenance(
        "add_transaction", "transaction", "lineage-tx-1",
        before=None, after={"amount": 12, "category": "早餐"},
        source="api", username="lineage-user", metadata={"inputs": ["import:csv"]},
    )
    await record_provenance(
        "delete_position", "position", "lineage-pos-9",
        before={"shares": 10}, after=None, source="undo", username="lineage-user",
        metadata={"error": "boom"},
    )
    await flush_writes()

    r = await client.get("/api/lineage/events", params={"entity_id": "lineage-tx-1"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["count"] == 1 and d["namespace"] == NAMESPACE
    assert d["events"][0]["job"]["name"] == "add_transaction"
    assert d["events"][0]["outputs"][0]["name"] == "transaction:lineage-tx-1"
    assert d["summary"]["event_count"] == 1 and d["summary"]["event_types"] == {"COMPLETE": 1}
    assert {n["type"] for n in d["graph"]["nodes"]} == {"job", "dataset"}
    assert any(e["type"] == "input" and e["from"] == "dataset:moneyhelper:import:csv" for e in d["graph"]["edges"])
    assert any(e["type"] == "output" and e["to"] == "dataset:moneyhelper:transaction:lineage-tx-1" for e in d["graph"]["edges"])

    r2 = await client.get("/api/lineage/events", params={"entity_id": "lineage-pos-9"})
    d2 = r2.json()
    assert d2["count"] == 1 and d2["events"][0]["eventType"] == "FAIL"
    assert d2["events"][0]["outputs"][0]["facets"]["moneyhelper_change"]["changeType"] == "DELETE"

    g = await client.get("/api/lineage/graph", params={"entity_id": "lineage-tx-1"})
    assert g.status_code == 200
    gd = g.json()
    assert gd["count"] == 1 and gd["graph"]["nodes"] and len(gd["graph"]["edges"]) == 2
    assert gd["summary"]["jobs"] == ["add_transaction"]

    empty = await client.get("/api/lineage/events", params={"entity_id": "不存在的实体"})
    assert empty.status_code == 200 and empty.json()["count"] == 0
    assert empty.json()["graph"] == {"nodes": [], "edges": []}
    bad = await client.get("/api/lineage/events", params={"limit": 0})
    assert bad.status_code == 422
