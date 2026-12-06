/** 候选评测题：用户点踩的回答自动进池，人工确认后才进题库。

为什么放这里：题库是手写的，故障是从真实使用里冒出来的。点踩样本带着
"问的是什么、当时调了哪些工具"，确认后导出成 CASES 片段即可复现。
 */

import { useEffect, useState } from "react";
import { Check, Copy, RefreshCw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { copyText } from "@/lib/clipboard";
import { useI18n } from "@/lib/i18n";
import { useToast } from "@/lib/toast";
import { errMsg } from "@/lib/utils";

interface Candidate {
  id: number;
  question: string;
  tools: string[];
  reason: string;
  created_at: string;
}

export function EvalCandidates() {
  const { t } = useI18n();
  const { toast } = useToast();
  const [items, setItems] = useState<Candidate[]>([]);
  const [accepted, setAccepted] = useState(0);
  const [busy, setBusy] = useState(false);

  async function load() {
    setBusy(true);
    try {
      const [pending, ok] = await Promise.all([
        api<{ items: Candidate[] }>("/api/eval/candidates"),
        api<{ items: Candidate[] }>("/api/eval/candidates?status=accepted"),
      ]);
      setItems(pending.items ?? []);
      setAccepted((ok.items ?? []).length);
    } catch {
      // 候选池是辅助面板：拉取失败不打扰设置页其他功能
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function decide(c: Candidate, status: "accepted" | "rejected") {
    setItems((prev) => prev.filter((x) => x.id !== c.id)); // 乐观移除，失败再拉回
    try {
      await api(`/api/eval/candidates/${c.id}`, {
        method: "POST",
        body: JSON.stringify({ status }),
      });
      if (status === "accepted") setAccepted((n) => n + 1);
    } catch (e) {
      toast(errMsg(e), "error");
      void load();
    }
  }

  async function copyCases() {
    try {
      const r = await api<{ cases: unknown[] }>("/api/eval/candidates/export");
      if (!r.cases?.length) {
        toast(t("settings.evalCandEmptyExport"), "error");
        return;
      }
      await copyText(JSON.stringify(r.cases, null, 2));
      toast(t("settings.evalCandCopied"));
    } catch (e) {
      toast(errMsg(e), "error");
    }
  }

  return (
    <div className="mt-3 border-t border-border/60 pt-2">
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-foreground/90">
          {t("settings.evalCandTitle")} {items.length ? `(${items.length})` : ""}
        </span>
        <div className="flex items-center gap-1">
          {accepted > 0 && (
            <Button variant="ghost" size="sm" onClick={() => void copyCases()}>
              <Copy className="mr-1 h-3 w-3" />
              {t("settings.evalCandExport", { n: String(accepted) })}
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={() => void load()} disabled={busy}>
            <RefreshCw className={"h-3 w-3 " + (busy ? "animate-spin" : "")} />
          </Button>
        </div>
      </div>
      <p className="mb-2 text-[11px] text-muted-foreground/70">{t("settings.evalCandHint")}</p>
      {items.length === 0 ? (
        <p className="text-[11px] text-muted-foreground">{t("settings.evalCandEmpty")}</p>
      ) : (
        <div className="space-y-1">
          {items.map((c) => (
            <div
              key={c.id}
              className="flex items-start gap-2 rounded border border-border/50 px-2 py-1.5 text-[11px]"
            >
              <div className="min-w-0 flex-1">
                <div className="truncate text-foreground/90" title={c.question}>
                  {c.question}
                </div>
                <div className="truncate text-muted-foreground">
                  {c.tools.length ? c.tools.join(", ") : t("settings.evalCandNoTools")}
                  {c.reason ? ` · ${c.reason}` : ""}
                </div>
              </div>
              <button
                type="button"
                aria-label={t("settings.evalCandAccept")}
                onClick={() => void decide(c, "accepted")}
                className="shrink-0 rounded p-1 text-emerald-600 hover:bg-emerald-500/10"
              >
                <Check className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                aria-label={t("settings.evalCandReject")}
                onClick={() => void decide(c, "rejected")}
                className="shrink-0 rounded p-1 text-muted-foreground hover:bg-muted"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}