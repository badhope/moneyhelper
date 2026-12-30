"""CSV 列映射预设表（B-02，对标 Firefly III data-importer 的列角色配置保存）。"""

SCHEMA_IMPORT_PRESETS = """
CREATE TABLE IF NOT EXISTS import_presets (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL DEFAULT 0,
    name       TEXT NOT NULL,
    payload    TEXT NOT NULL DEFAULT '{}',  -- {mapping:{date,amount,type,desc,debit,credit,currency}, delimiter}
    created_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_import_presets_user_name
    ON import_presets(user_id, name);
"""
