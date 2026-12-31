/** API 域：采购与应付。
 *
 * 从 api.ts 拆出（原 1230-1387 行），api.ts 以 `export *` 汇总，调用方路径不变。
 */

import {
  api,
} from "./client";
import { orgQuery } from "./family";

// ---------------------------------------------------------------------------

export interface Vendor {
  id: number;
  tenant_id: number;
  code: string;
  name: string;
  tax_no: string;
  contact: string;
  phone: string;
  status: string;
  created_at: string;
}

export interface PurchaseOrder {
  id: number;
  tenant_id: number;
  po_no: string;
  vendor_id: number;
  vendor_code?: string;
  vendor_name?: string;
  order_date: string;
  expected_date: string;
  amount_cents: number;
  amount: number;
  description: string;
  status: string; // draft / submitted / approved / cancelled
  approved_by: number | null;
  approved_at: string;
  created_at: string;
  updated_at: string;
  lines?: PurchaseOrderLine[];
}

export interface PurchaseOrderLine {
  id: number;
  line_id: number;
  po_id: number;
  line_no: number;
  description: string;
  quantity: number;
  unit_price_cents: number;
  unit_price: number;
  amount_cents: number;
  amount: number;
}

export interface GoodsReceiptLine {
  id: number;
  line_id: number;
  grn_id: number;
  po_line_id: number;
  line_no: number;
  description: string;
  quantity: number;
  unit_price_cents: number;
  unit_price: number;
  amount_cents: number;
  amount: number;
}

export interface GoodsReceipt {
  id: number;
  tenant_id: number;
  grn_no: string;
  po_id: number;
  po_no?: string;
  vendor_id: number;
  vendor_name?: string;
  receipt_date: string;
  note: string;
  status: string;
  created_by: number | null;
  created_at: string;
  lines: GoodsReceiptLine[];
  total_amount_cents: number;
  total_amount: number;
}

export interface PayableLine {
  id: number;
  line_id: number;
  payable_id: number;
  po_line_id: number | null;
  description: string;
  quantity: number;
  unit_price_cents: number;
  unit_price: number;
  amount_cents: number;
  amount: number;
}

export interface MatchDiscrepancy {
  code: string;
  message: string;
  po_line_id?: number;
}

export interface PayableMatchLine {
  po_line_id: number;
  line_no: number;
  description: string;
  ordered_qty: number;
  received_qty: number;
  billed_qty: number;
  po_unit_price_cents: number;
  billed_unit_price_cents: number;
  po_unit_price: number;
  billed_unit_price: number;
  qty_ok: boolean;
  price_ok: boolean;
}

export interface PayableMatch {
  payable_id: number;
  payable_no: string;
  po_id: number | null;
  price_tolerance_pct: number;
  qty_tolerance_pct: number;
  matched: boolean;
  reason: string;
  discrepancies: MatchDiscrepancy[];
  lines: PayableMatchLine[];
  totals: {
    po_amount_cents?: number;
    po_amount?: number;
    received_value_cents?: number;
    received_value?: number;
    billed_total_cents?: number;
    billed_total?: number;
    payable_amount_cents?: number;
    payable_amount?: number;
  };
}

export interface Payable {
  id: number;
  tenant_id: number;
  payable_no: string;
  vendor_id: number;
  vendor_code?: string;
  vendor_name?: string;
  po_id: number | null;
  po_no?: string;
  invoice_no: string;
  invoice_date: string;
  due_date: string;
  amount_cents: number;
  amount: number;
  tax_cents: number;
  tax: number;
  expense_account_id: number;
  payable_account_id: number;
  status: string; // draft / submitted / approving / approved / paid
  gl_entry_id: number | null;
  gl_entry_no?: string;
  gl_status?: string;
  payment_id: number | null;
  payment_no?: string;
  approved_by: number | null;
  approved_at: string;
  created_at: string;
  updated_at: string;
  lines?: PayableLine[];
}

export const listVendors = (tenantId?: number) =>
  api<{ vendors: Vendor[] }>(`/api/procurement/vendors${orgQuery(tenantId)}`).then(
    (r) => r.vendors,
  );

export const createVendor = (
  body: { code: string; name: string; tax_no?: string; contact?: string; phone?: string },
  tenantId?: number,
) =>
  api<{ ok: boolean; vendor: Vendor }>(
    `/api/procurement/vendors${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const listPurchaseOrders = (tenantId?: number) =>
  api<{ orders: PurchaseOrder[] }>(
    `/api/procurement/orders${orgQuery(tenantId)}`,
  ).then((r) => r.orders);

export const createPurchaseOrder = (
  body: {
    vendor_id: number;
    order_date: string;
    expected_date?: string;
    amount?: number;
    description?: string;
    lines?: { description?: string; quantity: number; unit_price: number }[];
  },
  tenantId?: number,
) =>
  api<{ ok: boolean; order: PurchaseOrder }>(
    `/api/procurement/orders${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const getPurchaseOrder = (id: number, tenantId?: number) =>
  api<PurchaseOrder>(`/api/procurement/orders/${id}${orgQuery(tenantId)}`);

export const createPurchaseOrderReceipt = (
  poId: number,
  body: {
    receipt_date?: string;
    note?: string;
    lines: { po_line_id: number; quantity: number }[];
  },
  tenantId?: number,
) =>
  api<{ ok: boolean; receipt: GoodsReceipt }>(
    `/api/procurement/orders/${poId}/receipts${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const listPurchaseOrderReceipts = (poId: number, tenantId?: number) =>
  api<{ receipts: GoodsReceipt[] }>(
    `/api/procurement/orders/${poId}/receipts${orgQuery(tenantId)}`,
  ).then((r) => r.receipts);

export const getPurchaseOrderReceipt = (grnId: number, tenantId?: number) =>
  api<GoodsReceipt>(`/api/procurement/receipts/${grnId}${orgQuery(tenantId)}`);

export const submitPurchaseOrder = (id: number, tenantId?: number) =>
  api<{ ok: boolean; order: PurchaseOrder }>(
    `/api/procurement/orders/${id}/submit${orgQuery(tenantId)}`,
    { method: "POST" },
  );

export const approvePurchaseOrder = (id: number, tenantId?: number) =>
  api<{ ok: boolean; order: PurchaseOrder }>(
    `/api/procurement/orders/${id}/approve${orgQuery(tenantId)}`,
    { method: "POST" },
  );

export const listPayables = (tenantId?: number) =>
  api<{ payables: Payable[] }>(
    `/api/procurement/payables${orgQuery(tenantId)}`,
  ).then((r) => r.payables);

export const createPayable = (
  body: {
    vendor_id: number;
    po_id?: number | null;
    invoice_no?: string;
    invoice_date: string;
    due_date?: string;
    amount?: number;
    tax?: number;
    expense_account_id: number;
    payable_account_id: number;
    lines?: { po_line_id: number; quantity: number; unit_price?: number; description?: string }[];
  },
  tenantId?: number,
) =>
  api<{ ok: boolean; payable: Payable }>(
    `/api/procurement/payables${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const getPayable = (id: number, tenantId?: number) =>
  api<Payable>(`/api/procurement/payables/${id}${orgQuery(tenantId)}`);

export const getPayableMatch = (
  payableId: number,
  opts: { priceTolerancePct?: number; qtyTolerancePct?: number } = {},
  tenantId?: number,
) => {
  const params = new URLSearchParams();
  if (tenantId != null) params.set("tenant_id", String(tenantId));
  if (opts.priceTolerancePct != null) params.set("price_tolerance_pct", String(opts.priceTolerancePct));
  if (opts.qtyTolerancePct != null) params.set("qty_tolerance_pct", String(opts.qtyTolerancePct));
  const query = params.toString();
  return api<PayableMatch>(
    `/api/procurement/payables/${payableId}/match${query ? `?${query}` : ""}`,
  );
};

export const submitPayable = (id: number, tenantId?: number) =>
  api<{ ok: boolean; payable: Payable }>(
    `/api/procurement/payables/${id}/submit${orgQuery(tenantId)}`,
    { method: "POST" },
  );

export const approvePayable = (id: number, tenantId?: number) =>
  api<{ ok: boolean; payable: Payable }>(
    `/api/procurement/payables/${id}/approve${orgQuery(tenantId)}`,
    { method: "POST" },
  );

export const payPayable = (
  id: number,
  body: { bank_account_id: number; note?: string },
  tenantId?: number,
) =>
  api<{ ok: boolean; payable: Payable }>(
    `/api/procurement/payables/${id}/pay${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );
