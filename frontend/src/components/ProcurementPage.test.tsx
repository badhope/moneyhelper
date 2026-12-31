import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProcurementPage } from "./ProcurementPage";

const mocks = vi.hoisted(() => ({
  listVendors: vi.fn(),
  listPurchaseOrders: vi.fn(),
  listPayables: vi.fn(),
  createVendor: vi.fn(),
  createPurchaseOrder: vi.fn(),
  getPurchaseOrder: vi.fn(),
  submitPurchaseOrder: vi.fn(),
  approvePurchaseOrder: vi.fn(),
  createPayable: vi.fn(),
  submitPayable: vi.fn(),
  approvePayable: vi.fn(),
  payPayable: vi.fn(),
  createPurchaseOrderReceipt: vi.fn(),
  listPurchaseOrderReceipts: vi.fn(),
  getPayableMatch: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ ...mocks }));
vi.mock("@/lib/i18n", () => ({
  useI18n: () => ({ t: (k: string) => k, lang: "zh" }),
}));
vi.mock("@/lib/use-capabilities", () => ({
  useCapabilities: () => ({
    role: "owner",
    permissions: new Set<string>(),
    loading: false,
    can: () => true,
  }),
}));
vi.mock("@/lib/toast", () => ({ useToast: () => ({ toast: vi.fn() }) }));

const ACCOUNTS = [
  { id: 31, tenant_id: 1, code: "6602", name: "管理费用", type: "expense", parent_id: null, is_active: true, normal_balance: "debit", created_at: "" },
  { id: 32, tenant_id: 1, code: "2202", name: "应付账款", type: "liability", parent_id: null, is_active: true, normal_balance: "credit", created_at: "" },
  { id: 33, tenant_id: 1, code: "1002", name: "银行存款", type: "asset", parent_id: null, is_active: true, normal_balance: "debit", created_at: "" },
];
vi.mock("@/lib/use-ledger-refs", () => ({
  useLedgerRefs: () => ({ accounts: ACCOUNTS, periods: [], loading: false, error: null, invalidate: () => {} }),
}));

const VENDOR = {
  id: 1, tenant_id: 1, code: "V001", name: "供应商甲", tax_no: "", contact: "", phone: "",
  status: "active", created_at: "",
};
const DRAFT_ORDER = {
  id: 1, tenant_id: 1, po_no: "PO-202612-0001", vendor_id: 1, vendor_name: "供应商甲",
  order_date: "2026-12-01", expected_date: "", amount_cents: 10000, amount: 100,
  description: "", status: "draft", approved_by: null, approved_at: "", created_at: "", updated_at: "",
};
const APPROVED_ORDER = {
  ...DRAFT_ORDER, id: 2, po_no: "PO-202612-0002", amount: 200, amount_cents: 20000, status: "approved",
};
const PO_DETAIL = {
  ...APPROVED_ORDER,
  lines: [
    { id: 21, line_id: 21, po_id: 2, line_no: 1, description: "螺丝", quantity: 10, unit_price_cents: 2000, unit_price: 20, amount_cents: 20000, amount: 200 },
  ],
};
const PAYABLE = {
  id: 5, tenant_id: 1, payable_no: "AP-202612-0001", vendor_id: 1, vendor_name: "供应商甲",
  po_id: 2, po_no: "PO-202612-0002", invoice_no: "INV-001", invoice_date: "2026-12-02",
  due_date: "", amount_cents: 10000, amount: 100, tax_cents: 0, tax: 0,
  expense_account_id: 31, payable_account_id: 32, status: "approved",
  gl_entry_id: null, payment_id: null, approved_by: null, approved_at: "", created_at: "", updated_at: "",
};

beforeEach(() => {
  vi.clearAllMocks();
  mocks.listVendors.mockResolvedValue([VENDOR]);
  mocks.listPurchaseOrders.mockResolvedValue([DRAFT_ORDER, APPROVED_ORDER]);
  mocks.listPayables.mockResolvedValue([PAYABLE]);
  mocks.getPurchaseOrder.mockResolvedValue(PO_DETAIL);
  mocks.createPurchaseOrder.mockResolvedValue({ ok: true, order: DRAFT_ORDER });
  mocks.createPayable.mockResolvedValue({ ok: true, payable: PAYABLE });
  mocks.createPurchaseOrderReceipt.mockResolvedValue({ ok: true, receipt: { id: 1, grn_no: "GRN-1" } });
  mocks.listPurchaseOrderReceipts.mockResolvedValue([]);
  mocks.getPayableMatch.mockResolvedValue({
    payable_id: 5,
    payable_no: "AP-202612-0001",
    po_id: 2,
    price_tolerance_pct: 2,
    qty_tolerance_pct: 0,
    matched: false,
    reason: "无收货记录",
    discrepancies: [{ code: "NO_RECEIPT", message: "尚无收货单", po_line_id: 21 }],
    lines: [
      {
        po_line_id: 21, line_no: 1, description: "螺丝", ordered_qty: 10, received_qty: 0,
        billed_qty: 5, po_unit_price_cents: 2000, billed_unit_price_cents: 2500,
        po_unit_price: 20, billed_unit_price: 25, qty_ok: false, price_ok: false,
      },
    ],
    totals: { po_amount: 200, received_value: 0, billed_total: 125, payable_amount: 100 },
  });
});

function renderPage() {
  render(<ProcurementPage />);
}

describe("ProcurementPage 采购/应付新增能力", () => {
  it("新建采购单填写明细行后提交 lines，金额留空", async () => {
    renderPage();
    await waitFor(() => expect(mocks.listPayables).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "procurement.orders" }));
    fireEvent.click(screen.getByRole("button", { name: /procurement.newOrder/ }));

    fireEvent.change(screen.getByLabelText("procurement.vendor"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("procurement.lineDesc"), { target: { value: "螺丝" } });
    fireEvent.change(screen.getByLabelText("procurement.lineQty"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("procurement.lineUnitPrice"), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: /procurement.createOrder/ }));

    await waitFor(() => expect(mocks.createPurchaseOrder).toHaveBeenCalled());
    const payload = mocks.createPurchaseOrder.mock.calls[0][0] as Record<string, unknown>;
    expect(payload).toMatchObject({
      vendor_id: 1,
      description: "",
      lines: [{ description: "螺丝", quantity: 2, unit_price: 15 }],
    });
    expect(payload.amount).toBeUndefined();
  });

  it("已审核采购单打开收货面板，加载明细并登记收货", async () => {
    renderPage();
    await waitFor(() => expect(mocks.listPurchaseOrders).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "procurement.orders" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /procurement.receipts/ })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /procurement.receipts/ }));

    await waitFor(() => expect(mocks.getPurchaseOrder).toHaveBeenCalledWith(2));
    expect(mocks.listPurchaseOrderReceipts).toHaveBeenCalledWith(2);
    const qtyInput = await screen.findByLabelText("procurement.receiveNowFor");
    expect(screen.getByText(/螺丝/)).toBeInTheDocument();
    fireEvent.change(qtyInput, { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("procurement.receiptNote"), { target: { value: "第一批" } });
    fireEvent.click(screen.getByRole("button", { name: "procurement.receiveSubmit" }));

    await waitFor(() => expect(mocks.createPurchaseOrderReceipt).toHaveBeenCalled());
    expect(mocks.createPurchaseOrderReceipt).toHaveBeenCalledWith(
      2,
      expect.objectContaining({
        note: "第一批",
        lines: [{ po_line_id: 21, quantity: 4 }],
      }),
    );
  });

  it("应付单查看三单匹配，调整容差后重新请求并展示差异", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByRole("button", { name: /procurement.threeWayMatch/ })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /procurement.threeWayMatch/ }));

    await waitFor(() => expect(mocks.getPayableMatch).toHaveBeenCalledWith(5, { priceTolerancePct: 2, qtyTolerancePct: 0 }));
    expect(await screen.findByText("procurement.unmatched")).toBeInTheDocument();
    expect(screen.getAllByText(/无收货记录/).length).toBeGreaterThan(0);
    expect(screen.getByText(/尚无收货单/)).toBeInTheDocument();
    expect(screen.getAllByText(/螺丝/).length).toBeGreaterThan(0);
    expect(screen.getByText(/procurement.matchBilledTotal/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("procurement.priceTol"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("procurement.qtyTol"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "procurement.rematch" }));
    await waitFor(() =>
      expect(mocks.getPayableMatch).toHaveBeenLastCalledWith(5, { priceTolerancePct: 5, qtyTolerancePct: 1 }),
    );
  });

  it("新建应付单选择采购单后按明细行开票，金额留空由明细合计", async () => {
    renderPage();
    await waitFor(() => expect(mocks.listPayables).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /procurement.newPayable/ }));

    fireEvent.change(screen.getByLabelText("procurement.vendor"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("procurement.po"), { target: { value: "2" } });
    await waitFor(() => expect(mocks.getPurchaseOrder).toHaveBeenCalledWith(2));
    const qtyInput = await screen.findByLabelText("procurement.billQtyFor");
    fireEvent.change(qtyInput, { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("procurement.billPriceFor"), { target: { value: "25" } });
    fireEvent.change(screen.getByLabelText("procurement.expenseAccount"), { target: { value: "31" } });
    fireEvent.change(screen.getByLabelText("procurement.payableAccount"), { target: { value: "32" } });
    fireEvent.click(screen.getByRole("button", { name: /procurement.createPayable/ }));

    await waitFor(() => expect(mocks.createPayable).toHaveBeenCalled());
    const payload = mocks.createPayable.mock.calls[0][0] as Record<string, unknown>;
    expect(payload).toMatchObject({
      vendor_id: 1,
      po_id: 2,
      expense_account_id: 31,
      payable_account_id: 32,
      lines: [{ po_line_id: 21, quantity: 5, unit_price: 25, description: "螺丝" }],
    });
    expect(payload.amount).toBeUndefined();
  });
});
