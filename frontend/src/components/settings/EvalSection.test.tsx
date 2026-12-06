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
    { id: 2, kind: "agent", model: "gpt-4o-mini", total: 9, passed: 7, score_pct: 77.8, created_at: "2026-12-06T02:00:00+08:00" },
    { id: 1, kind: "capability", model: "deepseek-v3", total: 50, passed: 41, score_pct: 82, created_at: "2026-12-05T21:00:00+08:00" },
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

    await waitFor(() => expect(screen.getByText("deepseek-v3")).toBeInTheDocument());
    expect(screen.getByText("gpt-4o-mini")).toBeInTheDocument();
    expect(screen.getByText("capability")).toBeInTheDocument();
    expect(screen.getByText("tools")).toBeInTheDocument();
    expect(screen.getByText("41/50")).toBeInTheDocument();
  });

  it("历史为空时不渲染记录块", async () => {
    vi.mocked(api).mockImplementation(async () => ({ runs: [] }));
    render(<EvalSection />, { wrapper });
    await waitFor(() => expect(api).toHaveBeenCalled());
    expect(screen.queryByText("Eval history (capability / tools)")).toBeNull();
  });
});
