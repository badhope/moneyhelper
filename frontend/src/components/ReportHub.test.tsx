import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import type { GlIntegrity } from "@/lib/api/gl";
import { ReportHub } from "./ReportHub";

const OK: GlIntegrity = {
  ok: true,
  posted_entries: 5,
  draft_entries: 1,
  unbalanced_count: 0,
  unbalanced_entries: [],
  total_debit: 100,
  total_credit: 100,
  balanced: true,
};

function renderHub(extra: Partial<React.ComponentProps<typeof ReportHub>> = {}) {
  const onGoGlTab = vi.fn();
  const onGoWorkspaceTab = vi.fn();
  render(
    <I18nProvider>
      <ReportHub onGoGlTab={onGoGlTab} onGoWorkspaceTab={onGoWorkspaceTab} {...extra} />
    </I18nProvider>,
  );
  return { onGoGlTab, onGoWorkspaceTab };
}

beforeEach(() => {
  localStorage.setItem("wo.lang", "zh");
});

describe("ReportHub 报表入口分层", () => {
  it("三类分组都在，点击卡片跳到对应页签", () => {
    const { onGoGlTab, onGoWorkspaceTab } = renderHub();
    expect(screen.getByText("总账类")).toBeInTheDocument();
    expect(screen.getByText("财务报表类")).toBeInTheDocument();
    expect(screen.getByText("分析类")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /核对表/ }));
    expect(onGoGlTab).toHaveBeenCalledWith("trial");
    expect(onGoWorkspaceTab).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /资产负债表/ }));
    fireEvent.click(screen.getByRole("button", { name: /利润表/ }));
    fireEvent.click(screen.getByRole("button", { name: /现金流量表/ }));
    expect(onGoWorkspaceTab.mock.calls.map((c) => c[0])).toEqual([
      "statements",
      "statements",
      "statements",
    ]);

    fireEvent.click(screen.getByRole("button", { name: /月度复盘/ }));
    fireEvent.click(screen.getByRole("button", { name: /公司财税/ }));
    expect(onGoWorkspaceTab.mock.calls.map((c) => c[0]).slice(-2)).toEqual(["review", "tax"]);
  });

  it("进阶报表按需展开：初始不发请求，点公式报表后才加载模板", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const payload = url.includes("/api/reports/formulas")
        ? { reports: [] }
        : { as_of: "2026-12-31", base_currency: "CNY", invoices: [], by_currency: [], totals: { carrying_cents: 0, revalued_base_cents: 0, unrealized_gain_cents: 0, missing_rate_count: 0 } };
      return new Response(JSON.stringify(payload), { status: 200, headers: { "Content-Type": "application/json" } });
    });
    vi.stubGlobal("fetch", fetchMock);
    try {
      renderHub();
      expect(fetchMock).not.toHaveBeenCalled();
      fireEvent.click(screen.getByRole("button", { name: /公式报表设计器/ }));
      await waitFor(() => expect(fetchMock).toHaveBeenCalled());
      expect(String(fetchMock.mock.calls[0][0])).toContain("/api/reports/formulas");
      expect(await screen.findByText(/还没有公式报表模板/)).toBeInTheDocument();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("凭证借贷校验：通过 / 不平 / 失败三种反馈", async () => {
    const checkIntegrity = vi
      .fn<() => Promise<GlIntegrity>>()
      .mockResolvedValueOnce(OK)
      .mockResolvedValueOnce({ ...OK, ok: false, unbalanced_count: 2, balanced: false })
      .mockRejectedValueOnce(new Error("boom"));
    renderHub({ checkIntegrity });

    fireEvent.click(screen.getByRole("button", { name: "立即校验" }));
    await waitFor(() =>
      expect(screen.getByText("校验通过：5 张已过账凭证借贷平衡")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "立即校验" }));
    await waitFor(() => expect(screen.getByText("发现 2 张借贷不平凭证")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "立即校验" }));
    await waitFor(() => expect(screen.getByText("校验失败，请稍后再试")).toBeInTheDocument());
    expect(checkIntegrity).toHaveBeenCalledTimes(3);
  });
});
