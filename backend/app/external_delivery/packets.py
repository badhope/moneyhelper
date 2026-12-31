"""外部投递资料包文件生成（SMTP 附件与付款指令 CSV）。"""

from __future__ import annotations

import json
from typing import Any

from ..external_packets import consolidation_packet, payment_packet, tax_packet


def _packet_files(kind: str, packet: dict[str, Any]) -> list[tuple[str, str, str]]:
    packet_id = str(packet.get("packet_id") or "packet")
    files = [
        (
            f"{packet_id}.json",
            json.dumps(packet, ensure_ascii=False, indent=2),
            "application/json",
        ),
        (f"{packet_id}.sha256.txt", str(packet.get("source_hash") or ""), "text/plain"),
    ]
    if kind == "payment" and isinstance(packet.get("instructions"), list):
        header = [
            "seq",
            "expected_date",
            "account_code",
            "counterparty",
            "amount",
            "certainty",
            "note",
        ]
        rows = [header]
        for item in packet["instructions"]:
            rows.append(
                [
                    str(item.get("seq", "")),
                    str(item.get("expected_date", "")),
                    str(item.get("account_code", "")),
                    str(item.get("counterparty", "")),
                    str(item.get("amount", "")),
                    str(item.get("certainty", "")),
                    str(item.get("note", "")),
                ]
            )
        csv_text = "\n".join(",".join(_csv_cell(cell) for cell in row) for row in rows)
        files.append((f"{packet_id}.csv", "\ufeff" + csv_text, "text/csv"))
    return files


def _csv_cell(value: str) -> str:
    return (
        f'"{value.replace(chr(34), chr(34) * 2)}"'
        if any(ch in value for ch in '",\n')
        else value
    )


async def _build_packet(
    kind: str, tenant_id: int, user_id: int, period: str, group_id: str
) -> dict[str, Any]:
    if kind == "tax":
        return await tax_packet(tenant_id, period)
    if kind == "payment":
        return await payment_packet(tenant_id, period)
    if kind == "consolidation":
        if not str(group_id or "").strip():
            raise ValueError("合并包需要 group_id")
        return await consolidation_packet(user_id, group_id, period)
    raise ValueError("kind 必须是 tax / payment / consolidation")
