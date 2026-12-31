"""采购三单匹配（ERP #12）建表：采购单明细 / 收货单(GRN) / 应付单明细。

库存台账仍不在范围内（#10/#26），这里只做单据行级数量与单价匹配。
"""

from __future__ import annotations

SQL = """CREATE TABLE IF NOT EXISTS purchase_order_lines (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id        INTEGER NOT NULL,
    po_id            INTEGER NOT NULL,
    line_no          INTEGER NOT NULL,
    description      TEXT NOT NULL DEFAULT '',
    quantity         REAL NOT NULL,
    unit_price_cents INTEGER NOT NULL,
    amount_cents     INTEGER NOT NULL,
    created_at       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_po_line_po
    ON purchase_order_lines(tenant_id, po_id, line_no);

CREATE TABLE IF NOT EXISTS goods_receipts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id    INTEGER NOT NULL,
    grn_no       TEXT NOT NULL,
    po_id        INTEGER NOT NULL,
    vendor_id    INTEGER NOT NULL,
    receipt_date TEXT NOT NULL,
    note         TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'posted',
    created_by   INTEGER,
    created_at   TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_grn_tenant_no
    ON goods_receipts(tenant_id, grn_no);
CREATE INDEX IF NOT EXISTS idx_grn_tenant_po
    ON goods_receipts(tenant_id, po_id, id DESC);

CREATE TABLE IF NOT EXISTS goods_receipt_lines (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id    INTEGER NOT NULL,
    grn_id       INTEGER NOT NULL,
    po_line_id   INTEGER NOT NULL,
    quantity     REAL NOT NULL,
    created_at   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_grn_line_grn
    ON goods_receipt_lines(tenant_id, grn_id);
CREATE INDEX IF NOT EXISTS idx_grn_line_po_line
    ON goods_receipt_lines(tenant_id, po_line_id);

CREATE TABLE IF NOT EXISTS payable_lines (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id        INTEGER NOT NULL,
    payable_id       INTEGER NOT NULL,
    po_line_id       INTEGER,
    description      TEXT NOT NULL DEFAULT '',
    quantity         REAL NOT NULL DEFAULT 0,
    unit_price_cents INTEGER NOT NULL DEFAULT 0,
    amount_cents     INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_payable_line_payable
    ON payable_lines(tenant_id, payable_id, id);
"""
