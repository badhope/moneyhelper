/** 追踪面板的聚合口径：只算事实（次数/成本/裁剪量），不猜原因。 */
export type TraceCall = {
  kind: string;
  cost: number;
  trim_clipped?: number;
  trim_dropped?: number;
  cached_tokens?: number;
};

export type TraceSummary = {
  total: number;
  /** 按 kind 计数（tool / subagent / narrate / json …） */
  byKind: Record<string, number>;
  cost: number;
  /** 被上下文预算截掉/丢掉的 token 合计：判断“是历史太长还是工具太肥” */
  trimmed: number;
  /** 缓存命中的 prompt token 合计：回答“缓存省了多少” */
  cached: number;
};

export function summarize(calls: TraceCall[]): TraceSummary {
  const byKind: Record<string, number> = {};
  let cost = 0;
  let trimmed = 0;
  let cached = 0;
  for (const c of calls) {
    const kind = c.kind || "other";
    byKind[kind] = (byKind[kind] ?? 0) + 1;
    cost += Number(c.cost ?? 0);
    trimmed += Number(c.trim_clipped ?? 0) + Number(c.trim_dropped ?? 0);
    cached += Number(c.cached_tokens ?? 0);
  }
  return { total: calls.length, byKind, cost, trimmed, cached };
}
