"""多币种与汇率（对标 Firefly III currencies / exchange_rates）。

- `currencies`：可记账币种字典（ISO 4217 三位代码），内置常用币种 + 允许自定义。
- `exchange_rates`：按生效日存的历史汇率（1 单位 base = rate 单位 quote），
  同一天同方向唯一（UPSERT）。
- 基准币种存 `settings.currency_base`（默认 CNY）。
"""

SCHEMA_CURRENCY = """
CREATE TABLE IF NOT EXISTS currencies (
    code       TEXT PRIMARY KEY,           -- ISO 4217 大写三位代码：CNY / USD / EUR ...
    name       TEXT NOT NULL,
    symbol     TEXT NOT NULL DEFAULT '',
    minor_unit INTEGER NOT NULL DEFAULT 2, -- 小数位：JPY=0，KRW=0，其余多为 2
    enabled    INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS exchange_rates (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    base       TEXT NOT NULL,              -- 1 单位 base = rate 单位 quote
    quote      TEXT NOT NULL,
    rate       REAL NOT NULL,
    date       TEXT NOT NULL,              -- 生效日 YYYY-MM-DD
    source     TEXT NOT NULL DEFAULT 'manual',  -- manual / refresh / seed
    created_at TEXT NOT NULL DEFAULT '',
    UNIQUE(base, quote, date)
);
CREATE INDEX IF NOT EXISTS idx_fx_pair_date ON exchange_rates(base, quote, date DESC);

INSERT OR IGNORE INTO currencies(code, name, symbol, minor_unit) VALUES
    ('CNY', '人民币', '¥', 2),
    ('USD', '美元', '$', 2),
    ('EUR', '欧元', '€', 2),
    ('JPY', '日元', '¥', 0),
    ('HKD', '港币', 'HK$', 2),
    ('GBP', '英镑', '£', 2),
    ('TWD', '新台币', 'NT$', 2),
    ('KRW', '韩元', '₩', 0),
    ('SGD', '新加坡元', 'S$', 2),
    ('AUD', '澳大利亚元', 'A$', 2),
    ('CAD', '加拿大元', 'C$', 2),
    ('CHF', '瑞士法郎', 'Fr', 2),
    ('MOP', '澳门元', 'MOP$', 2),
    ('THB', '泰铢', '฿', 2),
    ('MYR', '马来西亚林吉特', 'RM', 2);
"""