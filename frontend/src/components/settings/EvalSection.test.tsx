/** 评测记录：能力/工具两种口径同一张表，设置页只认这一条趋势。 */

import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { I18nProvider } from "@/lib/i18n";
import { EvalSection } from "./EvalSection";

vi.mock("@/lib/api", () => ({ api: vi.fn() }));

function wrapper({ children }: { children: React.ReactNode }) {
  return <I18nProvider>{children}</I18nProvider>;
}

const RUNS = {
  runs: [
    { id: 5, kind: "capability", model: "deepseek-v3", total: 50, passed: 44, score_pct: 88, created_at: "2026-12-06T14:22:00+08:00" },
    { id: 4, kind: "agent", model: "gpt-4o-mini", total: 9, passed: 7, score_pct: 77.8, created_at: "2026-12-06T14:20:00+08:00" },
    { id: 3, kind: "capability", model: "gpt-4o-mini", total: 50, passed: 38, score_pct: 76, created_at: "2026-12-06T14:00:00+08:00" },
    { id: 2, kind: "agent", model: "deepseek-v3", total: 9, passed: 6, score_pct: 66.7, created_at: "2026-12-05T21:00:00+08:00" },
    { id: 1, kind: "capability", model: "deepseek-v3", total: 50, passed: 41, score_pct: 82, created_at: "2026-12-05T20:00:00+08:00" },
  ],
};

beforeEach(() => vi.clearAllMocks());

describe("EvalSection 评测记录", () => {
  it("启动即读历史，两种口径都显示在同一处", async () => {
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (String(path).startsWith("/api/eval/history")) return RUNS;
      if (String(path).startsWith("/api/feedback/summary")) return { total: 0, up: 0, down: 0 };
      return { items: [] };
    });
    render(<EvalSection />, { wrapper });

    await waitFor(() => expect(screen.getByText("gpt-4o-mini")).toBeTruthy());
    // 两个模型各一行：deepseek 只出现一次（分组后不再按次平铺）
    expect(screen.getAllByText("deepseek-v3").length).toBe(1);
    // 每个模型只显示最新一条：deepseek 能力 44/50
    expect(document.body.textContent).toContain("44/50");
    // 最新 88 对比同口径上一条 82 → ▲6
    expect(screen.getByText("▲6")).toBeTruthy();
  });

  it("历史为空时不渲染记录块", async () => {
    vi.mocked(api).mockImplementation(async () => ({ runs: [] }));
    render(<EvalSection />, { wrapper });
    await waitFor(() => expect(api).toHaveBeenCalled());
    expect(screen.queryByText("Eval history (capability / tools)")).toBeNull();
  });
});
