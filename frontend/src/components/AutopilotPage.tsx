/** 托管台（4.26.0）：模式概览 / 动作规则与运行 / 最近决策与边界。 */

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Bot, Loader2, ShieldCheck, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { fmtMoney } from "@/lib/format";
import { useLedgerRefs } from "@/lib/use-ledger-refs";
import { useI18n } from "@/lib/i18n";
import type { DataKind } from "@/lib/views";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { ActionCard } from "@/components/autopilot/ActionCard";
import {
  DECISION_ICON,
  DECISION_STYLE,
  MODE_STYLE,
  actionLabel,
  type Mode,
  type Overview,
  type PolicyConfig,
  type RunResult,
} from "@/components/autopilot/types";

export function AutopilotPage({ onGo }: { onGo: (kind: DataKind) => void }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const refs = useLedgerRefs();
  const [period, setPeriod] = useState(new Date().toISOString().slice(0, 7));
  const [results, setResults] = useState<Record<string, RunResult>>({});
  const [lastAll, setLastAll] = useState<RunResult[] | null>(null);
  const [pending, setPending] = useState<string>("");
  const [message, setMessage] = useState("");
  const [messageTone, setMessageTone] = useState<"info" | "error">("info");

  useEffect(() => {
    if (!message || messageTone === "error") return;
    const timer = window.setTimeout(() => setMessage(""), 1800);
    return () => window.clearTimeout(timer);
  }, [message, messageTone]);

  const overview = useQuery({
    queryKey: ["autopilot-overview"],
    queryFn: () => api<Overview>("/api/autopilot/overview"),
  });

  const savePolicy = useMutation({
    mutationFn: (input: { key: string; mode: Mode; enabled: boolean; config: PolicyConfig }) =>
      api(`/api/autopilot/policies/${input.key}`, {
        method: "PUT",
        body: JSON.stringify({ mode: input.mode, enabled: input.enabled, config: input.config }),
      }),
    onSuccess: () => {
      setMessageTone("info");
      setMessage(t("autopilot.saved"));
      void qc.invalidateQueries({ queryKey: ["autopilot-overview"] });
    },
    onError: (err) => {
      setMessageTone("error");
      setMessage(err instanceof Error ? err.message : String(err));
    },
  });

  const runOne = async (key: string, dryRun: boolean, confirm = false) => {
    setPending(key);
    setMessage("");
    setMessageTone("info");
    try {
      const res = await api<RunResult>(`/api/autopilot/actions/${key}/run`, {
        method: "POST",
        body: JSON.stringify({ period, dry_run: dryRun, confirm }),
      });
      setResults((prev) => ({ ...prev, [key]: res }));
      void qc.invalidateQueries({ queryKey: ["autopilot-overview"] });
    } catch (err) {
      setMessageTone("error");
      setMessage(err instanceof Error ? err.message : String(err));
    } finally {
      setPending("");
    }
  };

  const runAll = async (dryRun: boolean) => {
    setPending("all");
    setMessage("");
    setMessageTone("info");
    try {
      const res = await api<{ period: string; results: RunResult[] }>("/api/autopilot/run-all", {
        method: "POST",
        body: JSON.stringify({ period, dry_run: dryRun, confirm: false }),
      });
      setLastAll(res.results);
      setResults((prev) => {
        const next = { ...prev };
        for (const item of res.results) next[item.action_key] = item;
        return next;
      });
      void qc.invalidateQueries({ queryKey: ["autopilot-overview"] });
    } catch (err) {
      setMessageTone("error");
      setMessage(err instanceof Error ? err.message : String(err));
    } finally {
      setPending("");
    }
  };

  const policies = overview.data?.policies ?? [];
  const modeCounts = overview.data?.mode_counts ?? { manual: 0, assist: 0, auto: 0 };
  const stats = overview.data?.stats ?? { total: 0, executed: 0, awaiting: 0, blocked: 0, manual: 0 };
  const channels = overview.data?.ready_channels ?? [];
  const sortedRecent = useMemo(() => overview.data?.recent ?? [], [overview.data?.recent]);

  return (
    <div className="space-y-4">
      <section className="relative overflow-hidden rounded-[var(--radius)] border border-border/70 bg-gradient-to-br from-primary/12 via-background to-sky-500/10 p-4 sm:p-5">
        <div className="pointer-events-none absolute -right-16 -top-16 h-48 w-48 rounded-full bg-primary/15 blur-3xl" />
        <div className="relative flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-[0.18em] text-primary">
              <Sparkles className="h-3.5 w-3.5" />
              AI Autopilot
            </div>
            <h1 className="mt-1 text-[26px] font-semibold tracking-tight sm:text-[30px]">{t("autopilot.title")}</h1>
            <p className="mt-1 max-w-2xl text-[12.5px] leading-relaxed text-muted-foreground">{t("autopilot.subtitle")}</p>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px]">
              {(["manual", "assist", "auto"] as Mode[]).map((m) => (
                <span key={m} className={cn("rounded-full border px-2 py-0.5", MODE_STYLE[m])}>
                  {t(`autopilot.mode.${m}`)} · {modeCounts[m] ?? 0}
                </span>
              ))}
              <label className="ml-0 sm:ml-2 inline-flex items-center gap-1 rounded-full border border-border bg-background/70 px-2 py-0.5 text-muted-foreground">
                {t("autopilot.period")}
                <input
                  type="month"
                  value={period}
                  onChange={(e) => setPeriod(e.target.value)}
                  className="w-[118px] bg-transparent text-[11px] text-foreground outline-none"
                />
              </label>
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Button onClick={() => void runAll(false)} disabled={pending === "all"}>
              {pending === "all" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Bot className="h-4 w-4" />}
              {t("autopilot.oneClick")}
            </Button>
            <Button variant="outline" onClick={() => void runAll(true)} disabled={pending === "all"}>
              {t("autopilot.evaluate")}
            </Button>
          </div>
        </div>
      </section>

      {overview.isLoading && (
        <Card className="p-4 text-[12px] text-muted-foreground">{t("autopilot.loading")}</Card>
      )}
      {overview.isError && (
        <Card className="border-rose-500/30 p-4 text-[12px] text-rose-700 dark:text-rose-300">
          {t("autopilot.loadFail")}
        </Card>
      )}
      {message && (
        <Card
          className={cn(
            "p-3 text-[12px]",
            messageTone === "error"
              ? "border-rose-500/30 text-rose-700 dark:text-rose-300"
              : "border-sky-500/30 text-sky-700 dark:text-sky-300",
          )}
        >
          {message}
        </Card>
      )}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[
          ["autopilot.statsTotal", stats.total],
          ["autopilot.statsExecuted", stats.executed],
          ["autopilot.statsAwaiting", stats.awaiting],
          ["autopilot.statsBlocked", stats.blocked],
        ].map(([label, value]) => (
          <Card key={String(label)} className="p-3">
            <div className="text-[10.5px] text-muted-foreground">{t(String(label))}</div>
            <div className="mt-0.5 text-[22px] font-semibold tabular-nums">{Number(value)}</div>
          </Card>
        ))}
      </div>

      <section>
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-1">
          <h2 className="text-[15px] font-semibold">{t("autopilot.listTitle")}</h2>
          <span className="text-[11px] text-muted-foreground">{t("autopilot.listHint")}</span>
        </div>
        {policies.length === 0 && !overview.isLoading ? (
          <Card className="p-4 text-[12px] text-muted-foreground">{t("autopilot.resultEmpty")}</Card>
        ) : (
          <div className="grid gap-3 lg:grid-cols-2">
            {policies.map((action) => (
              <ActionCard
                key={action.action_key}
                action={action}
                channels={channels.filter((c) => c.kinds.includes("tax"))}
                accounts={refs.accounts}
                result={results[action.action_key]}
                busy={pending === action.action_key}
                onMode={(mode, config) => {
                  setResults((prev) => {
                    const next = { ...prev };
                    delete next[action.action_key];
                    return next;
                  });
                  setLastAll(null);
                  savePolicy.mutate({
                    key: action.action_key,
                    mode,
                    enabled: true,
                    config,
                  });
                }}
                onSaveConfig={(config) =>
                  savePolicy.mutate({ key: action.action_key, mode: action.mode, enabled: true, config })
                }
                onRun={(dryRun) => void runOne(action.action_key, dryRun, false)}
                onConfirm={() => void runOne(action.action_key, false, true)}
              />
            ))}
          </div>
        )}
      </section>

      {lastAll && (
        <section>
          <div className="mb-2 flex items-center gap-1.5">
            <h2 className="text-[15px] font-semibold">{t("autopilot.resultTitle")}</h2>
            <span className="text-[11px] text-muted-foreground">{lastAll.length} · {period}</span>
          </div>
          <Card className="divide-y divide-border/60 p-0">
            {lastAll.map((r) => {
              const Icon = DECISION_ICON[r.decision];
              return (
                <div key={r.action_key} className="flex flex-wrap items-start gap-2 p-3 text-[12px]">
                  <Icon className="mt-0.5 h-4 w-4 shrink-0" />
                  <span className="font-medium">{actionLabel(t, r.action_key)}</span>
                  <Badge className={cn("border px-1.5 py-0 text-[10px]", DECISION_STYLE[r.decision])}>
                    {t(`autopilot.decision.${r.decision}`)}
                  </Badge>
                  {r.reason && <span className="text-muted-foreground">{r.reason}</span>}
                  {typeof r.amount === "number" && r.amount > 0 && (
                    <span className="text-muted-foreground">{fmtMoney(r.amount)}</span>
                  )}
                </div>
              );
            })}
          </Card>
        </section>
      )}

      <div className="grid gap-3 lg:grid-cols-[1.5fr_1fr]">
        <section className="min-w-0">
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-1">
            <h2 className="text-[15px] font-semibold">{t("autopilot.recent")}</h2>
            <span className="text-[11px] text-muted-foreground">{t("autopilot.recentHint")}</span>
          </div>
          {sortedRecent.length === 0 ? (
            <Card className="p-4 text-[12px] text-muted-foreground">{t("autopilot.emptyRecent")}</Card>
          ) : (
            <Card className="divide-y divide-border/60 p-0">
              {sortedRecent.map((d) => {
                const Icon = DECISION_ICON[d.decision];
                return (
                  <div key={d.id} className="flex flex-wrap items-center gap-2 p-2.5 text-[11.5px]">
                    <Icon className="h-3.5 w-3.5 shrink-0" />
                    <Badge className={cn("border px-1.5 py-0 text-[10px]", DECISION_STYLE[d.decision])}>
                      {t(`autopilot.decision.${d.decision}`)}
                    </Badge>
                    <span className="font-medium">{actionLabel(t, d.action_key)}</span>
                    <span className="text-muted-foreground">{d.created_at.slice(0, 16).replace("T", " ")}</span>
                  </div>
                );
              })}
            </Card>
          )}
        </section>

        <aside className="space-y-3">
          <Card className="border-amber-500/25 bg-amber-500/5 p-3">
            <div className="flex items-start gap-2">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
              <p className="text-[11.5px] leading-relaxed text-muted-foreground">{t("autopilot.boundary")}</p>
            </div>
          </Card>
          <Card className="p-3">
            <h3 className="text-[12.5px] font-semibold">{t("autopilot.selfTitle")}</h3>
            <div className="mt-2 grid gap-1.5">
              {[
                ["statements", "autopilot.selfTax"],
                ["bank", "autopilot.selfBank"],
                ["external", "autopilot.selfExternal"],
                ["connect", "autopilot.selfConnect"],
                ["ecommerce", "autopilot.selfEcommerce"],
              ].map(([kind, label]) => (
                <button
                  key={kind}
                  type="button"
                  onClick={() => onGo(kind as DataKind)}
                  className="flex items-center justify-between rounded-md border border-border/60 px-2.5 py-2 text-left text-[12px] text-muted-foreground transition hover:bg-accent hover:text-foreground"
                >
                  {t(label)}
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              ))}
            </div>
          </Card>
        </aside>
      </div>
    </div>
  );
}
