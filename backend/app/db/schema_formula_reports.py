"""公式报表设计器建表：自定义报表行公式 + 对比口径模板。"""

from __future__ import annotations

SQL = """CREATE TABLE IF NOT EXISTS formula_reports (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       INTEGER NOT NULL,
    name            TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    definition_json TEXT NOT NULL DEFAULT '{}',
    created_by      INTEGER,
    created_at      TEXT NOT NULL DEFAULT '',
    updated_at      TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_formula_report_tenant_name
    ON formula_reports(tenant_id, name);
"""
