import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { FxExposurePanel } from "./FxExposurePanel";

const mocks = vi.hoisted(() => ({ getFxExposure: vi.fn() }));
vi.mock("@/lib/api", () => ({ getFxExposure: mocks.getFxExposure }));

const DATA = {
  as_of: "2026-12-31",
  base_currency: "CNY",
  invoices: [
    {
      invoice_id: 7,
      invoice_no: "SI-202612-0001",
      customer_name: "Acme Ltd",
      status: "open",
      currency: "USD",
      book_fx_rate: 7.0,
      orig_amount_cents: 10000,
      outstanding_orig_cents: 10000,
      outstanding_orig: 100,
      carrying_cents: 70000,
      carrying: 700,
      as_of_rate: 7.2,
      revalued_base_cents: 72000,
      unrealized_gain_cents: 2000,
      unrealized_gain: 20,
    },
    {
      invoice_id: 8,
      invoice_no: "SI-202612-0002",
      customer_name: "NoRate GmbH",
      status: "open",
      currency: "EUR",
      book_fx_rate: 7.8,
      orig_amount_cents: 5000,
      outstanding_orig_cents: 5000,
      outstanding_orig: 50,
      carrying_cents: 39000,
      carrying: 390,
      as_of_rate: null,
      revalued_base_cents: null,
      unrealized_gain_cents: null,
      unrealized_gain: null,
    },
  ],
  by_currency: [
    {
      currency: "USD",
      invoice_count: 1,
      outstanding_orig_cents: 10000,
      outstanding_orig: 100,
      carrying_cents: 70000,
      carrying: 700,
      revalued_base_cents: 72000,
      revalued_base: 720,
      unrealized_gain_cents: 2000,
      unrealized_gain: 20,
      missing_rate_count: 0,
    },
  ],
  totals: {
    carrying_cents: 109000,
    revalued_base_cents: 72000,
    unrealized_gain_cents: 2000,
    missing_rate_count: 1,
  },
};

beforeEach(() => {
  localStorage.setItem("wo.lang", "zh");
  vi.clearAllMocks();
  mocks.getFxExposure.mockResolvedValue(DATA);
});

function renderPanel() {
  render(
    <I18nProvider>
      <FxExposurePanel />
    </I18nProvider>,
  );
}

describe("FxExposurePanel 外币应收敞口", () => {
  it("展示汇总、缺汇率提示与发票明细", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("SI-202612-0001")).toBeInTheDocument());
    expect(mocks.getFxExposure).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Acme Ltd")).toBeInTheDocument();
    expect(screen.getByText(/有 1 张发票缺少该日汇率/)).toBeInTheDocument();
    expect(screen.getAllByText("+¥20").length).toBeGreaterThan(0);
    expect(screen.getAllByText("USD 100.00").length).toBeGreaterThan(0);
    expect(screen.getByText(/只读重估预览/)).toBeInTheDocument();
  });

  it("改日期后点重估才重新请求", async () => {
    renderPanel();
    await waitFor(() => expect(mocks.getFxExposure).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText("重估日期"), { target: { value: "2026-11-30" } });
    expect(mocks.getFxExposure).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: /重估/ }));
    await waitFor(() => expect(mocks.getFxExposure).toHaveBeenCalledWith("2026-11-30"));
  });
});
