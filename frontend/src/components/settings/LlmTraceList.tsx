import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { summarize } from "@/lib/trace-summary";

type Call = {
  id: number;
  kind: string;
  model: string;
  provider: string;
  prompt_tokens: number;
  completion_tokens: number;
  cost: number;
  latency_ms: number;
  fallback_count: number;
  trim_clipped: number;
  trim_dropped: number;
  cached_tokens?: number;
  status: string;
  error: string;
  created_at: string;
};

/**
 * 最近模型调用：回答"钱花在哪、为什么慢"。
 * 只展示事实（模型/延迟/用量/成本/成败），不展示 prompt 正文——正文含财务明细。
 */
type ToolMs = { count: number; avg_ms: number; max_ms: number; errors: number };

/** 一次问答的汇总：trace_id 把这一问的所有模型调用串起来（成本/耗时归属到问题）。 */
type Turn = {
  trace_id: string;
  question: string;
  created_at: string;
  route: string;
  llm: string;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost: number;
  latency_ms: number;
};

/** 最慢的三个工具：只挑有耗时的，按平均耗时降序（回答"时间花在哪"）。 */
export function slowestTools(tool_ms: Record<string, ToolMs> | undefined, limit = 3) {
  return Object.entries(tool_ms ?? {})
    .filter(([, v]) => v.count > 0)
    .sort((a, b) => b[1].avg_ms - a[1].avg_ms)
    .slice(0, limit);
}

export function LlmTraceList() {
  const { t } = useI18n();
  const [calls, setCalls] = useState<Call[]>([]);
  const [tools, setTools] = useState<Record<string, ToolMs>>({});
  const [turns, setTurns] = useState<Turn[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const sum = summarize(calls);
  const slowest = slowestTools(tools);

  async function load() {
    setLoading(true);
    setError("");
    try {
      const res = await api<{
        calls: Call[];
        turns?: Turn[];
        tool_ms?: Record<string, ToolMs>;
      }>("/api/llm/traces?limit=20");
      setCalls(res.calls ?? []);
      setTurns(res.turns ?? []);
      setTools(res.tool_ms ?? {});
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    // 只在挂载时拉一次；切换页签回来不会重复请求
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="pt-2 border-t border-border/60">
      <div className="mb-2 flex items-center justify-between">
        <div className="text-xs font-medium text-foreground/90">{t("settings.traceTitle")}</div>
        <Button variant="ghost" size="sm" onClick={load} disabled={loading}>
          <RefreshCw className={"h-3 w-3 " + (loading ? "animate-spin" : "")} />
          {t("settings.traceRefresh")}
        </Button>
      </div>
      <p className="mb-2 text-xs text-muted-foreground/70">{t("settings.traceHint")}</p>
      {error ? <p className="text-[11px] text-destructive">{error}</p> : null}
      {calls.length > 0 ? (
        <p className="mb-1.5 text-[11px] text-muted-foreground">
          {sum.total} {t("settings.traceSumCalls")} · {t("settings.traceSumSubagent")}{" "}
          {sum.byKind.subagent ?? 0} · {t("settings.traceSumTool")} {sum.byKind.tool ?? 0}
          {` · $${sum.cost.toFixed(4)}`}
          {sum.trimmed ? ` · ${t("settings.traceTrim")} ${sum.trimmed} tok` : ""}
          {sum.cached ? ` · ${t("settings.traceCached")} ${sum.cached} tok` : ""}
        </p>
      ) : null}
      {turns.length > 0 ? (
        <div className="mb-2 space-y-1">
          <div className="text-[11px] text-muted-foreground">{t("settings.traceTurns")}</div>
          {turns.map((turn) => (
            <div
              key={turn.trace_id}
              className="flex items-center justify-between gap-2 rounded border border-border/50 px-2 py-1 text-[11px]"
            >
              <span className="min-w-0 flex-1 truncate" title={turn.question}>
                {turn.question || "-"}
              </span>
              <span className="shrink-0 text-muted-foreground">
                {turn.calls} {t("settings.traceTurnCalls")} · {(turn.latency_ms / 1000).toFixed(1)}s · $
                {turn.cost.toFixed(4)} · {turn.prompt_tokens + turn.completion_tokens} tok
              </span>
            </div>
          ))}
        </div>
      ) : null}
      {slowest.length > 0 ? (
        <p className="mb-1.5 text-[11px] text-muted-foreground">
          {t("settings.traceSlowest")}：
          {slowest.map(([name, v], i) => (
            <span key={name}>
              {i > 0 ? " · " : ""}
              {name} {v.avg_ms}ms×{v.count}
            </span>
          ))}
        </p>
      ) : null}
      {!loading && calls.length === 0 ? (
        <p className="text-[11px] text-muted-foreground">{t("settings.traceEmpty")}</p>
      ) : (
        <div className="space-y-1">
          {calls.map((c) => (
            <div
              key={c.id}
              className="flex items-center justify-between gap-2 rounded border border-border/50 px-2 py-1 text-[11px]"
            >
              <span className="truncate text-muted-foreground">
                {c.model || "-"} ·{" "}
                {c.kind === "subagent" ? t("settings.traceKindSubagent") : c.kind}
              </span>
              <span className="shrink-0 text-muted-foreground">
                {c.latency_ms}ms · {c.prompt_tokens}+{c.completion_tokens} tok · ${c.cost.toFixed(4)}
                {c.fallback_count ? ` · fallback ×${c.fallback_count}` : ""}
                {c.trim_clipped ? ` · ${t("settings.traceTrim")} ${c.trim_clipped}` : ""}
                {c.cached_tokens ? ` · ${t("settings.traceCached")} ${c.cached_tokens}` : ""}
              </span>
              <span
                className={
                  c.status === "ok"
                    ? "shrink-0 text-emerald-500"
                    : "shrink-0 text-destructive"
                }
                title={c.error || ""}
              >
                {c.status === "ok" ? t("settings.traceOk") : t("settings.traceFailed")}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
