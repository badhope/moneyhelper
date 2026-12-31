"""老库补列：`CREATE TABLE IF NOT EXISTS` 不会改老表，这里逐项 ALTER。"""

from __future__ import annotations

from ..logging_utils import get_logger
from . import _core

log = get_logger(__name__)


async def _migrate_add_columns() -> None:
    """老库增量迁移：为已有表补新列（CREATE TABLE IF NOT EXISTS 不会改老表）。"""
    assert _core._db is not None
    cols = {
        # 会话列表深化：置顶与归档（旧库补列，默认都不置顶、不归档）
        "sessions": {
            "pinned": "INTEGER NOT NULL DEFAULT 0",
            "archived": "INTEGER NOT NULL DEFAULT 0",
        },
        # 调用追踪加入"上下文裁剪"事实：回答变短时可分辨是历史太长还是工具太肥
        "llm_calls": {
            "trim_clipped": "INTEGER NOT NULL DEFAULT 0",
            "trim_dropped": "INTEGER NOT NULL DEFAULT 0",
            # 缓存命中的 prompt token：回答"缓存省了多少"
            "cached_tokens": "INTEGER NOT NULL DEFAULT 0",
            # 一次问答的串联标记：把模型调用挂到具体那一问上
            "trace_id": "TEXT NOT NULL DEFAULT ''",
        },
        "subscriptions": {
            "due_day": "TEXT NOT NULL DEFAULT ''",
            "auto_post": "INTEGER NOT NULL DEFAULT 0",
            "last_posted": "TEXT NOT NULL DEFAULT ''",
        },
        "debts": {"due_day": "TEXT NOT NULL DEFAULT ''"},
        # 问答来源可溯源：route/llm 落库后历史回答也能显示真实来源（此前只能显示等级）
        "runs": {
            "route": "TEXT NOT NULL DEFAULT ''",
            "llm": "TEXT NOT NULL DEFAULT ''",
            "route_reason": "TEXT NOT NULL DEFAULT ''",
            "tools": "TEXT NOT NULL DEFAULT ''",
            "actions": "TEXT NOT NULL DEFAULT '[]'",
            # 已发送消息回看附件：只存 id/文件名/类型，正文仍在 attachments 表
            "attachments_json": "TEXT NOT NULL DEFAULT '[]'",
            # 当轮执行计划（历史回看能看到清单与勾选结果）
            "plan_json": "TEXT NOT NULL DEFAULT '[]'",
            # 用户主动停止：部分回答落库后历史回看能分辨"没答完"
            "stopped": "INTEGER NOT NULL DEFAULT 0",
            "trace_id": "TEXT NOT NULL DEFAULT ''",
            # harness：按轮 token 计量（模型真实回传，无模型时保持 0）
            "tokens_in": "INTEGER NOT NULL DEFAULT 0",
            "tokens_out": "INTEGER NOT NULL DEFAULT 0",
            # 回答依据与质量反馈：随回答落库，历史回看与评测汇总共用
            "sources_json": "TEXT NOT NULL DEFAULT '[]'",
            # 工具执行轨迹（name/args/summary），历史回看时还原“它做了哪几步”
            "steps_json": "TEXT NOT NULL DEFAULT '[]'",
            "feedback_rating": "INTEGER NOT NULL DEFAULT 0",
            "feedback_reason": "TEXT NOT NULL DEFAULT ''",
            "feedback_at": "TEXT NOT NULL DEFAULT ''",
        },
        # 主动遗忘：记录每次被注入/使用的时间，便于按未使用时长清理
        "user_memory": {"last_used": "TEXT NOT NULL DEFAULT ''"},
        # 知识库：附件可标记为「入库」，问答时按 BM25 检索其片段
        "attachments": {
            "indexed": "INTEGER NOT NULL DEFAULT 0",
            "mime": "TEXT NOT NULL DEFAULT ''",
            "data": "TEXT NOT NULL DEFAULT ''",
        },
        # 审计哈希链：旧库补列；历史行没有哈希，验链时作为 legacy 前缀跳过
        "audit_logs": {
            "prev_hash": "TEXT NOT NULL DEFAULT ''",
            "entry_hash": "TEXT NOT NULL DEFAULT ''",
        },
        # 切片 7b：用户显式选择的工作租户（全局租户切换）
        "users": {"active_tenant_id": "INTEGER"},
        # 切片 8：付款可关联报销单或应付单；应付付款生成付款凭证草稿
        "payments": {"payable_id": "INTEGER", "gl_entry_id": "INTEGER"},
        # 切片 9：银行流水可自动生成凭证，用 gl_entry_id 记下归属（兼作幂等标记）
        "bank_transactions": {"gl_entry_id": "INTEGER"},
        # 4.16.45：会话卡可指向跨会话项目库；旧库补列，旧数据仍按 thread 独立
        "thread_projects": {"project_id": "INTEGER"},
        # ERP 补齐：销售发票挂客户主数据、累计红字金额、来源销售订单
        "sales_invoices": {
            "customer_id": "INTEGER",
            "credited_cents": "INTEGER NOT NULL DEFAULT 0",
            "sales_order_id": "INTEGER",
            "currency": "TEXT NOT NULL DEFAULT ''",
            "fx_rate": "REAL NOT NULL DEFAULT 1",
            "orig_amount_cents": "INTEGER NOT NULL DEFAULT 0",
            "orig_tax_cents": "INTEGER NOT NULL DEFAULT 0",
        },
        "sales_invoice_payments": {
            "orig_amount_cents": "INTEGER NOT NULL DEFAULT 0",
            "fx_rate": "REAL NOT NULL DEFAULT 1",
            "fx_gain_cents": "INTEGER NOT NULL DEFAULT 0",
            "fx_gain_loss_account_id": "INTEGER",
        },
        # 4.19.0：归因规则增加商户、金额区间与成员维度；0 表示不限
        "attribution_rules": {
            "merchant": "TEXT NOT NULL DEFAULT ''",
            "min_amount_cents": "INTEGER NOT NULL DEFAULT 0",
            "max_amount_cents": "INTEGER NOT NULL DEFAULT 0",
            "member_id": "INTEGER",
        },
    }
    # transactions 表：新增 owner_id（交易归属成员）与 is_shared（是否共享）
    tx_cols = await _core._db.execute("PRAGMA table_info(transactions)")
    tx_existing = {row["name"] for row in await tx_cols.fetchall()}
    if "owner_id" not in tx_existing:
        await _core._db.execute(
            "ALTER TABLE transactions ADD COLUMN owner_id INTEGER REFERENCES members(id)"
        )
    if "is_shared" not in tx_existing:
        await _core._db.execute(
            "ALTER TABLE transactions ADD COLUMN is_shared INTEGER NOT NULL DEFAULT 1"
        )
    # 对标 Firefly III：交易备注 notes / 标签 tags / 对账标记 reconciled
    if "note" not in tx_existing:
        await _core._db.execute(
            "ALTER TABLE transactions ADD COLUMN note TEXT NOT NULL DEFAULT ''"
        )
    if "tags" not in tx_existing:
        await _core._db.execute(
            "ALTER TABLE transactions ADD COLUMN tags TEXT NOT NULL DEFAULT ''"
        )
    if "reconciled" not in tx_existing:
        await _core._db.execute(
            "ALTER TABLE transactions ADD COLUMN reconciled INTEGER NOT NULL DEFAULT 0"
        )
    # 多币种（B-01）：原始币种 / 原始币种金额 / 入账汇率；amount 仍为基准币金额
    if "currency" not in tx_existing:
        await _core._db.execute(
            "ALTER TABLE transactions ADD COLUMN currency TEXT NOT NULL DEFAULT ''"
        )
    if "orig_amount" not in tx_existing:
        await _core._db.execute("ALTER TABLE transactions ADD COLUMN orig_amount REAL")
    if "fx_rate" not in tx_existing:
        await _core._db.execute(
            "ALTER TABLE transactions ADD COLUMN fx_rate REAL NOT NULL DEFAULT 1"
        )

    for table, adds in cols.items():
        cur = await _core._db.execute(f"PRAGMA table_info({table})")
        existing = {row["name"] for row in await cur.fetchall()}
        for col, decl in adds.items():
            if col not in existing:
                await _core._db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")

    # 调用追踪按轮次串联的索引：必须等旧库补完 trace_id 列再建
    await _core._db.execute(
        "CREATE INDEX IF NOT EXISTS idx_llm_calls_trace ON llm_calls(user_id, trace_id)"
    )

    # 付款唯一性按来源拆分：报销付款 claim_id>0；应付付款 payable_id 非空。
    # 旧库原索引是全表 UNIQUE(tenant_id,claim_id)，必须替换成部分索引，
    # 否则所有应付付款都会以 claim_id=0 互相冲突。
    await _core._db.execute("DROP INDEX IF EXISTS idx_payment_tenant_claim")
    await _core._db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_payment_tenant_claim"
        " ON payments(tenant_id, claim_id) WHERE claim_id > 0"
    )
    await _core._db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_payment_tenant_payable"
        " ON payments(tenant_id, payable_id) WHERE payable_id IS NOT NULL"
    )


# 需要按租户隔离的表。四张"业务字段作主键"的表要重建（复合主键），
# 其余表只需加 user_id 列。
