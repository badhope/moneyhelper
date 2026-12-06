/** 候选评测题面板：点踩样本列表、采纳/忽略、复制 CASES 片段。 */

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import * as clipboard from "@/lib/clipboard";
import { I18nProvider } from "@/lib/i18n";
import { Toaster } from "@/lib/toast";
import { EvalCandidates } from "./EvalCandidates";

vi.mock("@/lib/api", () => ({ api: vi.fn() }));

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <I18nProvider>
      <Toaster />
      {children}
    </I18nProvider>
  );
}

const PENDING = {
  items: [
    {
      id: 7,
      question: "我上个月在欧洲差旅花了多少？",
      tools: ["get_trend"],
      reason: "答非所问",
      created_at: "2026-12-06T01:00:00+08:00",
    },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(clipboard, "copyText").mockReturnValue(true);
});

describe("EvalCandidates", () => {
  it("列出点踩样本并采纳后从列表移除", async () => {
    const mock = api as unknown as ReturnType<typeof vi.fn>;
    mock.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST") return { ok: true, status: "accepted" };
      if (path.includes("status=accepted")) return { items: [] };
      return PENDING;
    });

    render(<EvalCandidates />, { wrapper });
    await waitFor(() => expect(screen.getByText(/欧洲差旅/)).toBeTruthy());
    expect(screen.getByText(/get_trend · 答非所问/)).toBeTruthy();

    await userEvent.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(screen.queryByText(/欧洲差旅/)).toBeNull());
    expect(mock).toHaveBeenCalledWith("/api/eval/candidates/7", expect.objectContaining({ method: "POST" }));
  });

  it("有已采纳题时复制 CASES 片段", async () => {
    const mock = api as unknown as ReturnType<typeof vi.fn>;
    mock.mockImplementation(async (path: string) => {
      if (path.includes("status=accepted")) return { items: [{ id: 1 }] };
      if (path.includes("export")) return { cases: [{ id: "feedback-1", q: "q" }] };
      return PENDING;
    });

    render(<EvalCandidates />, { wrapper });
    await waitFor(() => expect(screen.getByText(/Copy 1/)).toBeTruthy());
    await userEvent.click(screen.getByText(/Copy 1/));
    await waitFor(() => expect(clipboard.copyText).toHaveBeenCalled());
    const copied = (clipboard.copyText as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0];
    expect(JSON.parse(copied as string)[0].id).toBe("feedback-1");
  });

  it("没有候选时显示空态", async () => {
    (api as unknown as ReturnType<typeof vi.fn>).mockResolvedValue({ items: [] });
    render(<EvalCandidates />, { wrapper });
    await waitFor(() => expect(screen.getByText("No candidates yet — downvoted answers show up here.")).toBeTruthy());
  });
});