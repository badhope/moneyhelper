import { describe, expect, it } from "vitest";
import { summarize } from "./trace-summary";

describe("summarize", () => {
  it("按 kind 计数并汇总成本/裁剪量", () => {
    const s = summarize([
      { kind: "tool", cost: 0.002, trim_clipped: 100 },
      { kind: "subagent", cost: 0.003, trim_dropped: 20 },
      { kind: "subagent", cost: 0 },
    ]);
    expect(s.total).toBe(3);
    expect(s.byKind).toEqual({ tool: 1, subagent: 2 });
    expect(s.cost).toBeCloseTo(0.005);
    expect(s.trimmed).toBe(120);
    expect(s.cached).toBe(0);
  });

  it("汇总缓存命中 token", () => {
    const s = summarize([
      { kind: "tool", cost: 0.001, cached_tokens: 400 },
      { kind: "tool", cost: 0.001, cached_tokens: 120 },
      { kind: "narrate", cost: 0 },
    ]);
    expect(s.cached).toBe(520);
  });

  it("空列表不炸、缺字段按 0 处理", () => {
    expect(summarize([])).toEqual({ total: 0, byKind: {}, cost: 0, trimmed: 0, cached: 0 });
    expect(summarize([{ kind: "", cost: 0 }]).byKind).toEqual({ other: 1 });
  });
});
