"""数据血缘事件（D-11，对标 OpenLineage 1.0 规范）。

把既有的 `provenance_log` 审计记录（谁在何时对哪个实体做了什么、before/after）
翻译成 OpenLineage `RunEvent` JSON，并派生 job→dataset 血缘图：
- `provenance_to_openlineage(entry)`：一条审计 → 一个 RunEvent
  （eventTime/run.runId=entry.id/job.name=action，输出 dataset 为 `entity_type:entity_id`，
  schema facet 取 before/after 键并集；metadata.inputs 里的名字成为输入 dataset；
  metadata.error 存在时 eventType=FAIL，否则 COMPLETE）；输出按 action 前缀推断
  INSERT/UPDATE/DELETE（add/create/import → INSERT，delete/remove → DELETE，其余 UPDATE）。
- `build_lineage_graph(events)`：节点 = job / dataset，边 = 输入 dataset→job、job→输出 dataset，
  去重并统计使用次数；`lineage_summary(events)` 给出 job/dataset/事件类型计数。
- `collect_lineage_events(...)`：复用 `get_provenances` 查询并打包成可直接落 OpenLineage
  消费端的事件包（含 graph 与 summary），不额外造数据。
"""

from __future__ import annotations

import json
from typing import Any

NAMESPACE = "moneyhelper"
PRODUCER = "https://github.com/badhope/moneyhelper"
RUN_EVENT_SCHEMA = "https://openlineage.io/spec/1-0-5/OpenLineage.json#/$defs/RunEvent"
DATASET_SCHEMA = "https://openlineage.io/spec/1-0-5/OpenLineage.json#/$defs/DatasetEvent"


def _facet(schema_url: str, **fields: Any) -> dict[str, Any]:
    return {"_producer": PRODUCER, "_schemaURL": schema_url, **fields}


def _dataset(name: str, *, fields: list[str] | None = None, version: str = "") -> dict[str, Any]:
    ds: dict[str, Any] = {
        "namespace": NAMESPACE,
        "name": str(name),
        "facets": {},
    }
    if fields is not None:
        ds["facets"]["schema"] = _facet(
            "https://openlineage.io/spec/facets/1-0-0/SchemaDatasetFacet.json",
            fields=[{"name": f, "type": "string"} for f in fields],
        )
    if version:
        ds["facets"]["version"] = _facet(
            "https://openlineage.io/spec/facets/1-0-0/DatasetVersionDatasetFacet.json",
            datasetVersion=str(version),
        )
    return ds


def _change_type(action: str) -> str:
    a = action.lower()
    if a.startswith(("add", "create", "import", "insert")):
        return "INSERT"
    if a.startswith(("delete", "remove")):
        return "DELETE"
    return "UPDATE"


def provenance_to_openlineage(
    entry: dict[str, Any], *, event_type: str | None = None
) -> dict[str, Any]:
    """把一条 provenance 记录（dict）转成 OpenLineage RunEvent。"""
    action = str(entry.get("action") or "")
    entity_type = str(entry.get("entity_type") or "")
    entity_id = str(entry.get("entity_id") or "")
    before = entry.get("before") if isinstance(entry.get("before"), dict) else None
    after = entry.get("after") if isinstance(entry.get("after"), dict) else None
    metadata = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
    if event_type is None:
        event_type = "FAIL" if metadata.get("error") else "COMPLETE"
    ds_name = f"{entity_type}:{entity_id}" if entity_id else entity_type
    keys: list[str] = []
    for snap in (before or {}, after or {}):
        for k in snap:
            if str(k) not in keys:
                keys.append(str(k))

    input_names: list[str] = []
    raw_inputs = metadata.get("inputs")
    if isinstance(raw_inputs, (list, tuple)):
        input_names = [str(x) for x in raw_inputs if str(x)]
    inputs = [_dataset(n) for n in input_names]

    out = _dataset(ds_name, fields=keys, version=str(metadata.get("version") or ""))
    out["facets"]["moneyhelper_change"] = _facet(
        "https://moneyhelper.local/spec/facets/EntityChangeDatasetFacet.json",
        changeType=_change_type(action),
        entityType=entity_type,
        entityId=entity_id,
    )

    job_facets: dict[str, Any] = {
        "moneyhelper_entity": _facet(
            "https://moneyhelper.local/spec/facets/EntityJobFacet.json",
            entityType=entity_type,
            entityId=entity_id,
            action=action,
        )
    }
    run_facets: dict[str, Any] = {
        "moneyhelper_context": _facet(
            "https://moneyhelper.local/spec/facets/ContextRunFacet.json",
            source=str(entry.get("source") or ""),
            username=str(entry.get("username") or ""),
            metadata={str(k): str(v)[:200] for k, v in metadata.items()},
        )
    }
    parent = metadata.get("parent_run_id")
    if parent:
        run_facets["parent"] = _facet(
            "https://openlineage.io/spec/facets/1-0-0/ParentRunFacet.json",
            run={"runId": str(parent)},
            job={"namespace": NAMESPACE, "name": ""},
        )

    return {
        "eventTime": str(entry.get("timestamp") or ""),
        "eventType": str(event_type),
        "run": {"runId": str(entry.get("id") or ""), "facets": run_facets},
        "job": {"namespace": NAMESPACE, "name": action, "facets": job_facets},
        "producer": PRODUCER,
        "schemaURL": RUN_EVENT_SCHEMA,
        "inputs": inputs,
        "outputs": [out],
    }


def _dataset_node_id(ds: dict[str, Any]) -> str:
    return f"dataset:{ds.get('namespace', NAMESPACE)}:{ds.get('name', '')}"


def build_lineage_graph(events: list[dict[str, Any]]) -> dict[str, Any]:
    """从 RunEvent 列表派生 job→dataset 血缘图（节点/边去重，带使用次数）。"""
    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[tuple[str, str, str], dict[str, Any]] = {}

    def _touch(node_id: str, type_: str, name: str) -> None:
        n = nodes.get(node_id)
        if n is None:
            nodes[node_id] = {"id": node_id, "type": type_, "name": name, "namespace": NAMESPACE, "touches": 0}
        nodes[node_id]["touches"] += 1

    for ev in events:
        job = ev.get("job") or {}
        job_id = f"job:{job.get('namespace', NAMESPACE)}:{job.get('name', '')}"
        _touch(job_id, "job", str(job.get("name") or ""))
        for ds in ev.get("inputs") or []:
            ds_id = _dataset_node_id(ds)
            _touch(ds_id, "dataset", str(ds.get("name") or ""))
            key = (ds_id, job_id, "input")
            edges[key] = {"from": ds_id, "to": job_id, "type": "input"}
        for ds in ev.get("outputs") or []:
            ds_id = _dataset_node_id(ds)
            _touch(ds_id, "dataset", str(ds.get("name") or ""))
            key = (job_id, ds_id, "output")
            edges[key] = {"from": job_id, "to": ds_id, "type": "output"}
    return {
        "nodes": sorted(nodes.values(), key=lambda n: (n["type"], n["id"])),
        "edges": sorted(edges.values(), key=lambda e: (e["type"], e["from"], e["to"])),
    }


def lineage_summary(events: list[dict[str, Any]]) -> dict[str, Any]:
    jobs: set[str] = set()
    datasets: set[str] = set()
    event_types: dict[str, int] = {}
    for ev in events:
        et = str(ev.get("eventType") or "")
        event_types[et] = event_types.get(et, 0) + 1
        job_name = str((ev.get("job") or {}).get("name") or "")
        if job_name:
            jobs.add(job_name)
        for ds in (ev.get("inputs") or []) + (ev.get("outputs") or []):
            datasets.add(str(ds.get("name") or ""))
    return {
        "event_count": len(events),
        "jobs": sorted(jobs),
        "datasets": sorted(datasets),
        "event_types": event_types,
    }


async def collect_lineage_events(
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    limit: int = 50,
    date_from: str = "",
    date_to: str = "",
) -> dict[str, Any]:
    """查询 provenance 并打包 OpenLineage 事件包（events + graph + summary）。"""
    from .provenance_read import get_provenances

    rows = await get_provenances(
        entity_type=entity_type,
        entity_id=entity_id,
        limit=limit,
        date_from=date_from,
        date_to=date_to,
    )
    events = [provenance_to_openlineage(r) for r in rows]
    return {
        "namespace": NAMESPACE,
        "producer": PRODUCER,
        "schemaURL": RUN_EVENT_SCHEMA,
        "facets_bundle": DATASET_SCHEMA,
        "count": len(events),
        "events": events,
        "graph": build_lineage_graph(events),
        "summary": lineage_summary(events),
    }


def dumps_event(event: dict[str, Any]) -> str:
    """单事件序列化（便于写 JSONL 给 OpenLineage 消费端）。"""
    return json.dumps(event, ensure_ascii=False, sort_keys=True)
