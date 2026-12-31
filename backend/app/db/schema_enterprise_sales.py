"""企业域建表 SQL · 销售扩展（客户 / 报价 / 销售订单 / 贷项通知单 / 循环发票）。

对标 ERPNext / Odoo / Invoice Ninja 的销售链路：
客户档案（信用额度）→ 报价单 → 销售订单 → 销售发票 → 贷项通知单（红字）；
循环发票按周期自动生成销售发票。
"""

from __future__ import annotations

SQL = """CREATE TABLE IF NOT EXISTS customers (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id          INTEGER NOT NULL,
    code               TEXT NOT NULL,
    name               TEXT NOT NULL,
    tax_no             TEXT NOT NULL DEFAULT '',
    contact            TEXT NOT NULL DEFAULT '',
    phone              TEXT NOT NULL DEFAULT '',
    email              TEXT NOT NULL DEFAULT '',
    address            TEXT NOT NULL DEFAULT '',
    credit_limit_cents INTEGER NOT NULL DEFAULT 0,
    payment_terms_days INTEGER NOT NULL DEFAULT 0,
    status             TEXT NOT NULL DEFAULT 'active',  -- active/inactive
    note               TEXT NOT NULL DEFAULT '',
    created_at         TEXT NOT NULL DEFAULT '',
    updated_at         TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_customer_tenant_code
    ON customers(tenant_id, code);
CREATE INDEX IF NOT EXISTS idx_customer_tenant_name
    ON customers(tenant_id, name);

-- 报价单：draft → sent → accepted → converted（或 rejected）
CREATE TABLE IF NOT EXISTS quotes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       INTEGER NOT NULL,
    quote_no        TEXT NOT NULL,
    customer_id     INTEGER,
    customer_name   TEXT NOT NULL,
    quote_date      TEXT NOT NULL,
    valid_until     TEXT NOT NULL DEFAULT '',
    amount_cents    INTEGER NOT NULL,
    tax_cents       INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'draft',  -- draft/sent/accepted/rejected/converted/expired
    notes           TEXT NOT NULL DEFAULT '',
    order_id        INTEGER,
    created_by      INTEGER,
    created_at      TEXT NOT NULL DEFAULT '',
    updated_at      TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_quote_tenant_no
    ON quotes(tenant_id, quote_no);
CREATE INDEX IF NOT EXISTS idx_quote_tenant_status
    ON quotes(tenant_id, status, id DESC);

-- 销售订单：draft → confirmed → fulfilled（已开票）；draft/confirmed → cancelled
CREATE TABLE IF NOT EXISTS sales_orders (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       INTEGER NOT NULL,
    order_no        TEXT NOT NULL,
    quote_id        INTEGER,
    customer_id     INTEGER,
    customer_name   TEXT NOT NULL,
    order_date      TEXT NOT NULL,
    expected_date   TEXT NOT NULL DEFAULT '',
    amount_cents    INTEGER NOT NULL,
    tax_cents       INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'draft',  -- draft/confirmed/invoicing/fulfilled/cancelled
    invoice_id      INTEGER,
    created_by      INTEGER,
    created_at      TEXT NOT NULL DEFAULT '',
    updated_at      TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_sales_order_tenant_no
    ON sales_orders(tenant_id, order_no);
CREATE INDEX IF NOT EXISTS idx_sales_order_tenant_status
    ON sales_orders(tenant_id, status, id DESC);

-- 贷项通知单（红字）：借 收入 / 借 应交税费，贷 应收账款；同时冲减原发票金额
CREATE TABLE IF NOT EXISTS credit_notes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       INTEGER NOT NULL,
    credit_no       TEXT NOT NULL,
    invoice_id      INTEGER NOT NULL,
    customer_name   TEXT NOT NULL DEFAULT '',
    credit_date     TEXT NOT NULL,
    amount_cents    INTEGER NOT NULL,
    tax_cents       INTEGER NOT NULL DEFAULT 0,
    reason          TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'posted',
    gl_entry_id     INTEGER,
    created_by      INTEGER,
    created_at      TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_credit_note_tenant_no
    ON credit_notes(tenant_id, credit_no);
CREATE INDEX IF NOT EXISTS idx_credit_note_invoice
    ON credit_notes(tenant_id, invoice_id, id);

-- 循环发票：按周期自动生成销售发票
CREATE TABLE IF NOT EXISTS recurring_invoices (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id               INTEGER NOT NULL,
    name                    TEXT NOT NULL,
    customer_id             INTEGER,
    customer_name           TEXT NOT NULL,
    frequency               TEXT NOT NULL,  -- weekly/monthly/quarterly/yearly
    interval_count          INTEGER NOT NULL DEFAULT 1,
    start_date              TEXT NOT NULL,
    next_run_date           TEXT NOT NULL,
    end_date                TEXT NOT NULL DEFAULT '',
    due_days                INTEGER NOT NULL DEFAULT 0,
    amount_cents            INTEGER NOT NULL,
    tax_cents               INTEGER NOT NULL DEFAULT 0,
    receivable_account_id   INTEGER NOT NULL,
    income_account_id       INTEGER NOT NULL,
    tax_payable_account_id  INTEGER,
    auto_confirm            INTEGER NOT NULL DEFAULT 0,
    status                  TEXT NOT NULL DEFAULT 'active',  -- active/paused/ended
    last_run_date           TEXT NOT NULL DEFAULT '',
    runs_count              INTEGER NOT NULL DEFAULT 0,
    created_by              INTEGER,
    created_at              TEXT NOT NULL DEFAULT '',
    updated_at              TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_recurring_invoice_tenant_status
    ON recurring_invoices(tenant_id, status, next_run_date);
"""
