import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

vi.mock("@/lib/i18n", () => ({
  useI18n: vi.fn(() => ({ t: (k: string) => k, lang: "zh" })),
}));
vi.mock("@/lib/api", () => ({ api: vi.fn() }));

import { api } from "@/lib/api";
import { LlmTraceList } from "./LlmTraceList";

const CALL = (over: Record<string, unknown>) => ({
  id: 1, kind: "tool", model: "gpt-4o-mini", provider: "openai",
  prompt_tokens: 100, completion_tokens: 10, cost: 0.002, latency_ms: 800,
  fallback_count: 0, trim_clipped: 0, trim_dropped: 0,
  status: "ok", error: "", created_at: "2026-12-05T10:00:00+08:00",
  ...over,
});

describe("LlmTraceList", () => {
  it("汇总行把子代理/工具/裁剪量算对，子代理行显示可读名", async () => {
    (api as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({
      calls: [
        CALL({ id: 1 }),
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
  });
});
