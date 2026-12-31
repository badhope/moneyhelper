import { afterEach, describe, expect, it, vi } from "vitest";
import { getFxExposure } from "./currency";
import { previewFormulaReport } from "./formulaReports";
import { getPayableMatch } from "./procurement";
import { paySalesInvoice } from "./salesInvoice";

afterEach(() => {
  vi.unstubAllGlobals();
});

function okFetch(payload: unknown) {
  return vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response(
    JSON.stringify(payload),
    { status: 200, headers: { "Content-Type": "application/json" } },
  ));
}

describe("ERP F 批 API 客户端", () => {
  it("公式报表预览带 tenant_id 并提交 rows/variables/compare", async () => {
    const fetchMock = okFetch({ ok: true, rows: [] });
    vi.stubGlobal("fetch", fetchMock);
    await previewFormulaReport(
      {
        rows: [{ label: "毛利", formula: "revenue - expenses" }],
        variables: { revenue: 100, expenses: 40 },
        period: "2026-11",
        compare: "mom",
      },
      7,
    );
    const url = String(fetchMock.mock.calls[0][0]);
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(url).toContain("/api/reports/formulas/preview?tenant_id=7");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toMatchObject({
      rows: [{ label: "毛利", formula: "revenue - expenses" }],
      variables: { revenue: 100, expenses: 40 },
      period: "2026-11",
      compare: "mom",
    });
  });

  it("三单匹配容差按 query 参数传递", async () => {
    const fetchMock = okFetch({
      payable_id: 1,
      matched: false,
      reason: "NO_RECEIPT",
      discrepancies: [],
      lines: [],
      totals: {},
    });
    vi.stubGlobal("fetch", fetchMock);
    await getPayableMatch(9, { priceTolerancePct: 1.5, qtyTolerancePct: 0 }, 3);
    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toContain("/api/procurement/payables/9/match?");
    expect(url).toContain("tenant_id=3");
    expect(url).toContain("price_tolerance_pct=1.5");
    expect(url).toContain("qty_tolerance_pct=0");
  });

  it("销售发票收款提交原币金额与汇兑损益科目", async () => {
    const fetchMock = okFetch({ ok: true, invoice: { id: 9 } });
    vi.stubGlobal("fetch", fetchMock);
    await paySalesInvoice(
      9,
      {
        amount: 100,
        bank_account_id: 2,
        fx_rate: 7.2,
        fx_gain_loss_account_id: 5,
        paid_date: "2026-12-31",
      },
      4,
    );
    const url = String(fetchMock.mock.calls[0][0]);
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(url).toContain("/api/sales-invoices/9/pay?tenant_id=4");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toMatchObject({
      amount: 100,
      bank_account_id: 2,
      fx_rate: 7.2,
      fx_gain_loss_account_id: 5,
    });
  });

  it("外币敞口透传 as_of", async () => {
    const fetchMock = okFetch({ as_of: "2026-12-31", invoices: [], by_currency: [], totals: {} });
    vi.stubGlobal("fetch", fetchMock);
    await getFxExposure("2026-12-31");
    expect(String(fetchMock.mock.calls[0][0])).toContain(
      "/api/currency/fx-exposure?as_of=2026-12-31",
    );
  });
});
