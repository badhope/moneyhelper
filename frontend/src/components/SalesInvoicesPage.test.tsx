import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { SalesInvoicesPage } from "./SalesInvoicesPage";

const mocks = vi.hoisted(() => ({
  listSalesInvoices: vi.fn(),
  getArApSummary: vi.fn(),
  getCurrencyOverview: vi.fn(),
  createSalesInvoice: vi.fn(),
  submitSalesInvoice: vi.fn(),
  confirmSalesInvoice: vi.fn(),
  paySalesInvoice: vi.fn(),
  voidSalesInvoice: vi.fn(),
  getArApAging: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  listSalesInvoices: mocks.listSalesInvoices,
  getArApSummary: mocks.getArApSummary,
  getCurrencyOverview: mocks.getCurrencyOverview,
  createSalesInvoice: mocks.createSalesInvoice,
  submitSalesInvoice: mocks.submitSalesInvoice,
  confirmSalesInvoice: mocks.confirmSalesInvoice,
  paySalesInvoice: mocks.paySalesInvoice,
  voidSalesInvoice: mocks.voidSalesInvoice,
  getArApAging: mocks.getArApAging,
}));

vi.mock("@/lib/use-capabilities", () => ({
  useCapabilities: () => ({
    role: "owner",
    permissions: new Set(["sales:read", "sales:write", "sales:confirm", "sales:pay"]),
    loading: false,
    can: () => true,
  }),
}));

const ACCOUNTS = [
  { id: 10, tenant_id: 1, code: "1002", name: "银行存款-工行", type: "asset", parent_id: null, is_active: true, normal_balance: "debit", created_at: "" },
  { id: 11, tenant_id: 1, code: "1122", name: "应收账款", type: "asset", parent_id: null, is_active: true, normal_balance: "debit", created_at: "" },
  { id: 12, tenant_id: 1, code: "6001", name: "主营业务收入", type: "income", parent_id: null, is_active: true, normal_balance: "credit", created_at: "" },
  { id: 13, tenant_id: 1, code: "2221", name: "应交税费", type: "liability", parent_id: null, is_active: true, normal_balance: "credit", created_at: "" },
  { id: 20, tenant_id: 1, code: "6603", name: "财务费用-汇兑损益", type: "expense", parent_id: null, is_active: true, normal_balance: "debit", created_at: "" },
];

vi.mock("@/lib/use-ledger-refs", () => ({
  useLedgerRefs: () => ({ accounts: ACCOUNTS, periods: [], loading: false, error: null, invalidate: () => {} }),
}));

const draft = {
  id: 1, tenant_id: 1, invoice_no: "SI-202612-0001", customer_name: "客户甲",
  customer_id: null, invoice_date: "2026-12-01", due_date: "2026-12-15",
  amount_cents: 113000, amount: 1130, tax_cents: 13000, tax: 130,
  paid_cents: 0, paid: 0, credited_cents: 0, outstanding: 1130, outstanding_cents: 113000,
  receivable_account_id: 11, income_account_id: 12, tax_payable_account_id: 13,
  sales_order_id: null, status: "draft", gl_entry_id: null, void_gl_entry_id: null,
  confirmed_by: null, confirmed_at: "", created_by: 1, created_at: "", updated_at: "",
  currency: "CNY", fx_rate: 1, orig_amount_cents: 113000, orig_tax_cents: 13000,
  orig_amount: 1130, orig_tax: 130, overdue: false,
};

const submitted = {
  ...draft, id: 3, invoice_no: "SI-202612-0003", customer_name: "客户乙", status: "submitted",
  due_date: "2026-12-20",
};

const openUsd = {
  ...draft, id: 2, invoice_no: "SI-202612-0002", customer_name: "Acme Ltd", status: "open",
  due_date: "2026-11-01", amount_cents: 70000, amount: 700, tax: 0, tax_cents: 0,
  currency: "USD", fx_rate: 7, orig_amount_cents: 10000, orig_tax_cents: 0,
  orig_amount: 100, orig_tax: 0, outstanding: 700, outstanding_cents: 70000, overdue: true,
};

const SUMMARY = {
  ar: { count: 2, outstanding: 1830, overdue: 700, overdue_count: 1 },
  ap: { count: 1, outstanding: 500, overdue: 0, overdue_count: 0 },
};

beforeEach(() => {
  localStorage.setItem("wo.lang", "zh");
  vi.clearAllMocks();
  mocks.listSalesInvoices.mockResolvedValue([draft, submitted, openUsd]);
  mocks.getArApSummary.mockResolvedValue(SUMMARY);
  mocks.getCurrencyOverview.mockResolvedValue({
    base: "CNY",
    currencies: [
      { code: "CNY", enabled: 1 },
      { code: "USD", enabled: 1 },
      { code: "EUR", enabled: 0 },
    ],
  });
  mocks.createSalesInvoice.mockResolvedValue({ ok: true, invoice: { ...draft, id: 9 } });
  mocks.submitSalesInvoice.mockResolvedValue({ ok: true, invoice: draft });
  mocks.confirmSalesInvoice.mockResolvedValue({ ok: true, invoice: submitted });
  mocks.paySalesInvoice.mockResolvedValue({ ok: true, invoice: openUsd });
  mocks.voidSalesInvoice.mockResolvedValue({ ok: true, invoice: draft });
  mocks.getArApAging.mockResolvedValue({
    as_of: "2026-12-31",
    ar: {
      buckets: {
        current: { count: 1, amount: 1130 },
        "1_30": { count: 1, amount: 100 },
        "31_60": { count: 0, amount: 0 },
        "61_90": { count: 0, amount: 0 },
        "90_plus": { count: 0, amount: 0 },
      },
      total: { count: 2, amount: 1230 },
      by_counterparty: [{ counterparty: "客户甲", count: 2, total: 1230, current: 1130, "1_30": 100, "31_60": 0, "61_90": 0, "90_plus": 0 }],
      items: [],
    },
    ap: { buckets: {}, total: { count: 0, amount: 0 }, by_counterparty: [], items: [] },
  });
});

function renderPage() {
  render(
    <I18nProvider>
      <SalesInvoicesPage />
    </I18nProvider>,
  );
}

describe("SalesInvoicesPage 销售发票（应收）", () => {
  it("加载应收应付汇总与发票列表，提交/确认/作废按钮按状态触发", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("SI-202612-0001")).toBeInTheDocument());
    expect(screen.getByText("应收未收（2 张）")).toBeInTheDocument();
    expect(screen.getByText("应付未付（1 张）")).toBeInTheDocument();
    expect(screen.getByText(/逾期 ¥700（1 张）/)).toBeInTheDocument();
    expect(screen.getAllByText(/USD 100\.00/).length).toBeGreaterThan(0);
    expect(screen.getByText("已逾期")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "提交" }));
    await waitFor(() => expect(mocks.submitSalesInvoice).toHaveBeenCalledWith(1));

    fireEvent.click(screen.getByRole("button", { name: "确认收入" }));
    await waitFor(() => expect(mocks.confirmSalesInvoice).toHaveBeenCalledWith(3));

    const openCard = screen.getAllByText(/Acme Ltd/)[0].closest("div.rounded-lg") as HTMLElement;
    fireEvent.click(within(openCard).getByRole("button", { name: "作废" }));
    await waitFor(() => expect(mocks.voidSalesInvoice).toHaveBeenCalledWith(2));
  });

  it("外币发票收款按原币金额提交，带结算汇率与汇兑损益科目", async () => {
    renderPage();
    await waitFor(() => expect(screen.getAllByText(/Acme Ltd/)[0]).toBeInTheDocument());
    const openCard = screen.getAllByText(/Acme Ltd/)[0].closest("div.rounded-lg") as HTMLElement;
    fireEvent.click(within(openCard).getByRole("button", { name: "登记收款" }));

    const amount = within(openCard).getByLabelText("收款金额（USD）") as HTMLInputElement;
    expect(amount.value).toBe("100");
    fireEvent.change(within(openCard).getByLabelText("收款账户"), { target: { value: "10" } });
    fireEvent.change(within(openCard).getByLabelText("结算汇率"), { target: { value: "7.2" } });
    fireEvent.change(within(openCard).getByLabelText("汇兑损益科目"), { target: { value: "20" } });
    fireEvent.click(within(openCard).getByRole("button", { name: "确认收款" }));

    await waitFor(() => expect(mocks.paySalesInvoice).toHaveBeenCalled());
    expect(mocks.paySalesInvoice).toHaveBeenCalledWith(
      2,
      expect.objectContaining({
        amount: 100,
        bank_account_id: 10,
        fx_rate: 7.2,
        fx_gain_loss_account_id: 20,
      }),
    );
  });

  it("新建发票填写客户/金额/税额/科目并提交草稿", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("SI-202612-0001")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /新建销售发票/ }));

    fireEvent.change(screen.getByLabelText("客户名称"), { target: { value: "新客户" } });
    fireEvent.change(screen.getByLabelText("价税合计"), { target: { value: "1060" } });
    fireEvent.change(screen.getByLabelText("税额"), { target: { value: "60" } });
    fireEvent.change(screen.getByLabelText("应收科目"), { target: { value: "11" } });
    fireEvent.change(screen.getByLabelText("收入科目"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("应交税费科目"), { target: { value: "13" } });
    fireEvent.click(screen.getByRole("button", { name: /创建草稿/ }));

    await waitFor(() => expect(mocks.createSalesInvoice).toHaveBeenCalled());
    expect(mocks.createSalesInvoice).toHaveBeenCalledWith(
      expect.objectContaining({
        customer_name: "新客户",
        amount: 1060,
        tax: 60,
        currency: "CNY",
        receivable_account_id: 11,
        income_account_id: 12,
        tax_payable_account_id: 13,
      }),
    );
    const payload = mocks.createSalesInvoice.mock.calls[0][0] as Record<string, unknown>;
    expect(payload.fx_rate).toBeUndefined();
    expect(payload.invoice_no).toBeUndefined();
  });

  it("切换账龄分析展示分桶与往来单位汇总", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("SI-202612-0001")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "账龄分析" }));
    await waitFor(() => expect(mocks.getArApAging).toHaveBeenCalled());
    await waitFor(() => expect(screen.getByText("客户甲")).toBeInTheDocument());
    expect(screen.getByText("共 2 张，未结清 ¥1,230")).toBeInTheDocument();
    expect(screen.getAllByText("90 天以上").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "应付" }));
    expect(screen.getByText("当前没有未结清明细。")).toBeInTheDocument();
  });
});
