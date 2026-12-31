"""销售发票（应收）流（C2-03，对标 Frappe Books SalesInvoice + PaymentFor）。

状态机：draft →(submit)→ submitted →(confirm 确认收入)→ open →(收款)→ partial → paid
        draft / submitted / open（未收款）→ void
- confirm：生成总账凭证并立即过账：借 应收账款[价税合计]，贷 营业收入[不含税]，贷 应交税费[税额]
- 收款：借 银行存款，贷 应收账款；支持分次部分收款（外币结算差额入汇兑损益）
- void：草稿/已提交直接作废；已确认未收款 → 生成红冲凭证（借 收入 / 借 税 / 贷 应收）并过账
- 写操作在 get_write_lock 内串行；金额全部整数分存储。

拆包：common（查询/装饰/账户校验/状态小工具）、create（创建）、payment（收款）、
lifecycle（确认与作废）、reports（应收应付汇总/账龄）；本文件保留原导入门面。
"""

from __future__ import annotations

from .common import (
    _SELECT,
    _assert_account,
    _claim_status,
    _decorate,
    _release_status,
    sales_invoice_get,
    sales_invoice_list,
    sales_invoice_submit,
)
from .create import sales_invoice_create
from .lifecycle import sales_invoice_confirm, sales_invoice_void
from .payment import sales_invoice_record_payment
from .reports import ar_ap_aging, ar_ap_summary

__all__ = [
    "_SELECT",
    "_assert_account",
    "_claim_status",
    "_decorate",
    "_release_status",
    "ar_ap_aging",
    "ar_ap_summary",
    "sales_invoice_confirm",
    "sales_invoice_create",
    "sales_invoice_get",
    "sales_invoice_list",
    "sales_invoice_record_payment",
    "sales_invoice_submit",
    "sales_invoice_void",
]
