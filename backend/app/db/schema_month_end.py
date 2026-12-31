"""月结清单进度（R9-03）：按租户 + 月份 + 清单项持久化，支持多人共享与审计。"""

from __future__ import annotations

SQL = """CREATE TABLE IF NOT EXISTS month_end_progress (
    tenant_id  INTEGER NOT NULL,
    month      TEXT NOT NULL,
    item_id    TEXT NOT NULL,
    done       INTEGER NOT NULL DEFAULT 0,
    updated_by INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (tenant_id, month, item_id)
);
CREATE INDEX IF NOT EXISTS idx_month_end_progress_tenant_month
    ON month_end_progress(tenant_id, month);
"""
