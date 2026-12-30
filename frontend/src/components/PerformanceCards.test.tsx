import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import type { PerformanceResult } from "@/lib/api/performance";
import { PerformanceCards } from "./PerformanceCards";

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <I18nProvider>{ui}</I18nProvider>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  localStorage.setItem("wo.lang", "zh");
});

describe("PerformanceCards 组合绩效指标卡", () => {
  it("可用时展示 TWR / XIRR / 最大回撤 / 年化", async () => {
    const fetcher = vi.fn<() => Promise<PerformanceResult>>().mockResolvedValue({
      available: true,
      days: 365,
      count: 12,
      twr_pct: 12.34,
      mwr_pct: 15.5,
      max_drawdown_pct: -8.2,
      annualized_pct: 11.1,
    });
    render(wrap(<PerformanceCards fetcher={fetcher} />));
    await waitFor(() => expect(screen.getByText("时间加权收益 TWR")).toBeInTheDocument());
    expect(screen.getByText("+12.34%")).toBeInTheDocument();
    expect(screen.getByText("+15.50%")).toBeInTheDocument();
    expect(screen.getByText("-8.20%")).toBeInTheDocument();
    expect(screen.getByText("+11.10%")).toBeInTheDocument();
    expect(screen.getByText(/365/)).toBeInTheDocument();
  });

  it("不可用时说明原因，不渲染假数字", async () => {
    const fetcher = vi
      .fn<() => Promise<PerformanceResult>>()
      .mockResolvedValue({ available: false, reason: "净资产快照只有 1 条" });
    render(wrap(<PerformanceCards fetcher={fetcher} />));
    await waitFor(() => expect(screen.getByText("净资产快照只有 1 条")).toBeInTheDocument());
    expect(screen.queryByText("时间加权收益 TWR")).toBeNull();
  });

  it("加载失败给出提示", async () => {
    const fetcher = vi.fn<() => Promise<PerformanceResult>>().mockRejectedValue(new Error("boom"));
    render(wrap(<PerformanceCards fetcher={fetcher} />));
    await waitFor(() => expect(screen.getByText("组合绩效加载失败")).toBeInTheDocument());
  });
});
