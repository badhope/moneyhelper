"""账本自动规则表（对标 Firefly III Rules）：触发条件 + 动作，按 priority 顺序执行。

与 attribution_rules 不同：那张表只产「归因候选」不改账；本表是入账时直接生效的
自动规则（Firefly III 的 Rule / RuleTrigger / RuleAction 语义）。
"""

from __future__ import annotations

SQL = """
CREATE TABLE IF NOT EXISTS ledger_rules (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       INTEGER NOT NULL DEFAULT 0,
    user_id         INTEGER NOT NULL DEFAULT 0,
    rule_id         TEXT NOT NULL,
    name            TEXT NOT NULL DEFAULT '',
    enabled         INTEGER NOT NULL DEFAULT 1,
    strict          INTEGER NOT NULL DEFAULT 1,   -- 1=全部触发都满足(AND)；0=任一满足(OR)
    stop_processing INTEGER NOT NULL DEFAULT 0,   -- 1=命中后停止后续规则
    priority        INTEGER NOT NULL DEFAULT 0,   -- 越小越先
    triggers_json   TEXT NOT NULL DEFAULT '[]',
    actions_json    TEXT NOT NULL DEFAULT '[]',
    created_at      TEXT NOT NULL DEFAULT '',
    updated_at      TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_ledger_rules_tenant_user_rule
    ON ledger_rules(tenant_id, user_id, rule_id);
CREATE INDEX IF NOT EXISTS idx_ledger_rules_order
    ON ledger_rules(tenant_id, user_id, enabled, priority);
"""