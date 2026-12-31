/** 命令面板回归：关闭时不渲染任何节点（退出 Tab 序列），打开时为模态对话框并归还焦点。 */

import { useState } from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { ThemeProvider } from "@/lib/theme";
import { Toaster } from "@/lib/toast";
import { CommandPalette } from "./CommandPalette";

vi.mock("@/lib/api", () => ({
  listUndoables: vi.fn(async () => []),
  undoById: vi.fn(async () => ({ ok: true })),
}));

function wrap(ui: React.ReactNode) {
  return (
    <ThemeProvider>
      <I18nProvider>
        <Toaster />
        {ui}
      </I18nProvider>
    </ThemeProvider>
  );
}

const noop = () => undefined;

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});

describe("CommandPalette", () => {
  it("关闭后不留在 DOM / Tab 序列中", () => {
    const { container } = render(
      wrap(
        <CommandPalette
          open={false}
          onOpenChange={noop}
          onNavigateChat={noop}
          onNavigateFeature={noop}
          onOpenSettings={noop}
          onNewSession={noop}
        />,
      ),
    );
    expect(container.querySelector("input, [cmdk-root]")).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("打开是模态对话框，Esc 关闭并归还焦点", () => {
    function Host() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            打开命令面板
          </button>
          <CommandPalette
            open={open}
            onOpenChange={setOpen}
            onNavigateChat={noop}
            onNavigateFeature={noop}
            onOpenSettings={noop}
            onNewSession={noop}
          />
        </>
      );
    }
    render(wrap(<Host />));
    const trigger = screen.getByRole("button", { name: "打开命令面板" });
    trigger.focus();
    fireEvent.click(trigger);
    const dialog = screen.getByRole("dialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(dialog.getAttribute("aria-label")).toMatch(/命令面板|Command palette/i);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });
});
