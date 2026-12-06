import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

vi.mock("@/lib/i18n", () => ({
  useI18n: vi.fn(() => ({ t: (k: string) => k, lang: "zh" })),
}));
vi.mock("@/lib/api", () => ({ api: vi.fn() }));

import { api } from "@/lib/api";
import { LlmTraceList, slowestTools } from "./LlmTraceList";

const CALL = (over: Record<string, unknown>) => ({
  id: 1, kind: "tool", model: "gpt-4o-mini", provider: "openai",
  prompt_tokens: 100, completion_tokens: 10, cost: 0.002, latency_ms: 800,
  fallback_count: 0, trim_clipped: 0, trim_dropped: 0,
  status: "ok", error: "", created_at: "2026-12-05T10:00:00+08:00",
  ...over,
});

describe("slowestTools", () => {
  it("按平均耗时降序、跳过没跑过的工具", () => {
    expect(
      slowestTools({
        a: { count: 1, avg_ms: 100, max_ms: 100, errors: 0 },
        b: { count: 2, avg_ms: 900, max_ms: 1000, errors: 0 },
        c: { count: 0, avg_ms: 0, max_ms: 0, errors: 0 },
      })
    ).toEqual([
      ["b", { count: 2, avg_ms: 900, max_ms: 1000, errors: 0 }],
      ["a", { count: 1, avg_ms: 100, max_ms: 100, errors: 0 }],
    ]);
  });
});

describe("LlmTraceList", () => {
  it("汇总行把子代理/工具/裁剪量算对，子代理行显示可读名", async () => {
    (api as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
      tool_ms: {
        get_kline: { count: 2, avg_ms: 1200, max_ms: 1500, errors: 0 },
        get_quote: { count: 1, avg_ms: 400, max_ms: 400, errors: 1 },
      },
      calls: [
        CALL({ id: 1, cached_tokens: 400 }),
        CALL({ id: 2, kind: "subagent", cost: 0.003, trim_clipped: 500 }),
        CALL({ id: 3, kind: "subagent", status: "failed", error: "timeout" }),
      ],
    });
    render(<LlmTraceList />);
    await waitFor(() => expect(screen.getByText(/3 settings.traceSumCalls/)).toBeTruthy());
    // 子代理计数 = 2（汇总行与两行条目），工具 = 1
    expect(screen.getByText(/settings.traceSumSubagent 2/)).toBeTruthy();
    expect(screen.getByText(/settings.traceTrim 500 tok/)).toBeTruthy();
    expect(screen.getAllByText(/settings.traceKindSubagent/).length).toBe(2);
    expect(screen.getByText("settings.traceFailed")).toBeTruthy();
    expect(screen.getByText(/get_kline 1200ms×2/)).toBeTruthy();
    // 汇总行与单条行都显示缓存命中
    expect(screen.getByText(/settings.traceCached 400 tok/)).toBeTruthy();
    expect(screen.getAllByText(/settings.traceCached 400/).length).toBe(2);
  });

  it("按轮次汇总：一问的多次调用合成一行，成本与耗时归属到问题", async () => {
    (api as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
      calls: [CALL({ id: 1 })],
      turns: [
        {
          trace_id: "tr-1", question: "这个月花了多少", created_at: "2026-12-05T10:00:00+08:00",
          route: "finance", llm: "gpt-4o-mini", calls: 3,
          prompt_tokens: 900, completion_tokens: 100, cost: 0.004, latency_ms: 4200,
        },
      ],
    });
    render(<LlmTraceList />);
    await waitFor(() => expect(screen.getByText("这个月花了多少")).toBeTruthy());
    expect(screen.getByText(/3 settings.traceTurnCalls/)).toBeTruthy();
    expect(screen.getByText(/4\.2s/)).toBeTruthy();
    expect(screen.getByText(/\$0\.0040/)).toBeTruthy();
  });
});
