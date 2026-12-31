/** API 域：销售发票（应收）——草稿/提交/确认收入/收款/作废与应收应付汇总账龄。 */

import { api } from "./client";
import { orgQuery } from "./family";

export interface SalesInvoice {
  id: number;
  tenant_id: number;
  invoice_no: string;
  customer_name: string;
  customer_id: number | null;
  invoice_date: string;
  due_date: string;
  amount_cents: number;
  amount: number;
  tax_cents: number;
  tax: number;
  paid_cents: number;
  credited_cents: number;
  receivable_account_id: number;
  income_account_id: number;
  tax_payable_account_id: number | null;
  sales_order_id: number | null;
  status: string; // draft / submitted / confirming / open / partial / paid / void / credited
  gl_entry_id: number | null;
  gl_entry_no?: string;
  gl_status?: string;
  void_gl_entry_id: number | null;
  confirmed_by: number | null;
  confirmed_at: string;
  created_by: number | null;
  created_at: string;
  updated_at: string;
  paid?: number;
  outstanding?: number;
  outstanding_cents?: number;
  overdue?: boolean;
  currency?: string | null;
  fx_rate?: number;
  orig_amount_cents?: number;
  orig_tax_cents?: number;
  orig_amount?: number;
  orig_tax?: number;
}

export interface SalesInvoiceInput {
  customer_name?: string;
  customer_id?: number | null;
  invoice_date: string;
  due_date?: string;
  amount: number;
  tax?: number;
  receivable_account_id: number;
  income_account_id: number;
  tax_payable_account_id?: number | null;
  invoice_no?: string;
  currency?: string;
  fx_rate?: number;
}

export interface SalesInvoicePayInput {
  amount: number;
  bank_account_id: number;
  paid_date?: string;
  note?: string;
  fx_rate?: number;
  fx_gain_loss_account_id?: number | null;
}

export interface ArApBucket {
  counterparty?: string;
  [key: string]: unknown;
}

export interface ArApSummary {
  ar: { count: number; outstanding: number; overdue: number; overdue_count: number };
  ap: { count: number; outstanding: number; overdue: number; overdue_count: number };
}

export interface ArApAging {
  as_of: string;
  ar: ArApBucket;
  ap: ArApBucket;
}

const salesQuery = (status?: string, tenantId?: number) => {
  const q = new URLSearchParams();
  if (tenantId != null) q.set("tenant_id", String(tenantId));
  if (status) q.set("status", status);
  const text = q.toString();
  return text ? `?${text}` : "";
};

export const listSalesInvoices = (status?: string, tenantId?: number) =>
  api<{ invoices: SalesInvoice[] }>(
    `/api/sales-invoices${salesQuery(status, tenantId)}`,
  ).then((r) => r.invoices);

export const getSalesInvoice = (id: number, tenantId?: number) =>
  api<SalesInvoice>(`/api/sales-invoices/${id}${orgQuery(tenantId)}`);

export const createSalesInvoice = (body: SalesInvoiceInput, tenantId?: number) =>
  api<{ ok: boolean; invoice: SalesInvoice }>(
    `/api/sales-invoices${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const submitSalesInvoice = (id: number, tenantId?: number) =>
  api<{ ok: boolean; invoice: SalesInvoice }>(
    `/api/sales-invoices/${id}/submit${orgQuery(tenantId)}`,
    { method: "POST" },
  );

export const confirmSalesInvoice = (id: number, tenantId?: number) =>
  api<{ ok: boolean; invoice: SalesInvoice }>(
    `/api/sales-invoices/${id}/confirm${orgQuery(tenantId)}`,
    { method: "POST" },
  );

export const paySalesInvoice = (id: number, body: SalesInvoicePayInput, tenantId?: number) =>
  api<{ ok: boolean; invoice: SalesInvoice }>(
    `/api/sales-invoices/${id}/pay${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const voidSalesInvoice = (id: number, tenantId?: number) =>
  api<{ ok: boolean; invoice: SalesInvoice }>(
    `/api/sales-invoices/${id}/void${orgQuery(tenantId)}`,
    { method: "POST" },
  );

export const getArApSummary = (tenantId?: number) =>
  api<ArApSummary>(`/api/ar-ap/summary${orgQuery(tenantId)}`);

export const getArApAging = (asOf?: string, tenantId?: number) =>
  api<ArApAging>(`/api/ar-ap/aging${salesQuery(asOf, tenantId)}`);
