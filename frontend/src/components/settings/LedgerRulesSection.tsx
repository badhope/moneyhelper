import { useCallback, useEffect, useState } from "react";
import { Pencil, Play, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { useToast } from "@/lib/toast";
import { useI18n } from "@/lib/i18n";
import { errMsg } from "@/lib/utils";
import { Section, inputCls, labelCls } from "./shared";

type Trigger = { type: string; value: string; negate?: boolean };
type Action = { type: string; value: string };
type Rule = {
  rule_id: string;
  name: string;
  enabled: boolean;
  strict: boolean;
  stop_processing: boolean;
  priority: number;
  triggers: Trigger[];
  actions: Action[];
};
type Draft = {
  rule_id?: string;
  name: string;
  enabled: boolean;
  strict: boolean;
  stop_processing: boolean;
  priority: string;
  triggers: { type: string; value: string; negate: boolean }[];
  actions: { type: string; value: string }[];
};
type TestMatch = {
  id: number;
  date: string;
  item: string;
  category: string;
  amount: number;
  after: Record<string, unknown>;
};

/** 无参数动作（不需要 value）——与后端 ledger_rules.ACTION_TYPES 对齐 */
const NO_VALUE_ACTIONS = new Set(["clear_category", "convert_deposit", "convert_withdrawal", "clear_note", "remove_all_tags"]);

const EMPTY_DRAFT: Draft = {
  name: "",
  enabled: true,
  strict: true,
  stop_processing: false,
  priority: "0",
  triggers: [{ type: "description_contains", value: "", negate: false }],
  actions: [{ type: "set_category", value: "" }],
};

/** 账本自动规则（对标 Firefly III Rules）：入账时按 priority 顺序自动改分类 / 摘要等 */
export function LedgerRulesSection() {
  const { t } = useI18n();
  const { toast } = useToast();
  const [rules, setRules] = useState<Rule[]>([]);
  const [triggerTypes, setTriggerTypes] = useState<string[]>([]);
  const [actionTypes, setActionTypes] = useState<string[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [pvItem, setPvItem] = useState("");
  const [pvAmount, setPvAmount] = useState("");
  const [pvCategory, setPvCategory] = useState("");
  const [pvResult, setPvResult] = useState<Record<string, unknown> | null>(null);
  const [testOut, setTestOut] = useState<{ name: string; matched: number; tested: number; matches: TestMatch[] } | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await api<{ rules: Rule[]; trigger_types: string[]; action_types: string[] }>("/api/ledger-rules");
      setRules(d.rules ?? []);
      setTriggerTypes(d.trigger_types ?? []);
      setActionTypes(d.action_types ?? []);
    } catch {
      /* 读取失败不阻塞设置页 */
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const startEdit = (r: Rule) => {
    setDraft({
      rule_id: r.rule_id,
      name: r.name,
      enabled: r.enabled,
      strict: r.strict,
      stop_processing: r.stop_processing,
      priority: String(r.priority),
      triggers: (r.triggers ?? []).map((x) => ({ type: x.type, value: x.value, negate: !!x.negate })),
      actions: (r.actions ?? []).map((x) => ({ type: x.type, value: x.value ?? "" })),
    });
    setTestOut(null);
  };

  const save = async () => {
    if (!draft) return;
    if (!draft.name.trim()) {
      toast(t("settings.ledgerRulesName"), "error");
      return;
    }
    const payload = {
      name: draft.name.trim(),
      enabled: draft.enabled,
      strict: draft.strict,
      stop_processing: draft.stop_processing,
      priority: Number(draft.priority) || 0,
      triggers: draft.triggers
        .filter((x) => x.value.trim() !== "")
        .map((x) => ({ type: x.type, value: x.value.trim(), negate: x.negate })),
      actions: draft.actions
        .filter((x) => NO_VALUE_ACTIONS.has(x.type) || x.value.trim() !== "")
        .map((x) => ({ type: x.type, value: NO_VALUE_ACTIONS.has(x.type) ? "" : x.value.trim() })),
    };
    setBusy(true);
    try {
      if (draft.rule_id) {
        await api(`/api/ledger-rules/${draft.rule_id}`, { method: "PUT", body: JSON.stringify(payload) });
      } else {
        await api("/api/ledger-rules", { method: "POST", body: JSON.stringify(payload) });
      }
      toast(t("settings.ledgerRulesSaved"), "ok");
      setDraft(null);
      await load();
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string) => {
    try {
      await api(`/api/ledger-rules/${id}`, { method: "DELETE" });
      await load();
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const runPreview = async () => {
    if (!pvItem.trim()) return;
    try {
      const d = await api<{ result?: Record<string, unknown> }>("/api/ledger-rules/preview", {
        method: "POST",
        body: JSON.stringify({
          item: pvItem.trim(),
          amount: Number(pvAmount) || -1,
          category: pvCategory.trim() || undefined,
        }),
      });
      setPvResult(d.result ?? null);
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const runTest = async (r: Rule) => {
    try {
      const d = await api<{ matched: number; tested: number; matches: TestMatch[] }>(
        `/api/ledger-rules/${r.rule_id}/test`,
        { method: "POST", body: JSON.stringify({ limit: 20 }) },
      );
      setTestOut({ name: r.name, matched: d.matched, tested: d.tested, matches: d.matches ?? [] });
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  return (
    <Section title={t("settings.ledgerRulesTitle")} desc={t("settings.ledgerRulesDesc")}>
      <div className="space-y-3">
        <div className="flex justify-end">
          <Button size="sm" variant="outline" onClick={() => { setDraft({ ...EMPTY_DRAFT }); setTestOut(null); }}>
            <Plus className="w-3.5 h-3.5" /> {t("settings.ledgerRulesNew")}
          </Button>
        </div>

        {rules.length === 0 && !draft ? (
          <div className="text-xs text-muted-foreground">{t("settings.ledgerRulesEmpty")}</div>
        ) : (
          <ul className="space-y-1.5">
            {rules.map((r) => (
              <li key={r.rule_id} className="rounded-lg border border-border/70 p-2.5 text-xs">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-medium">{r.name}</span>
                  <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                    {t("settings.ledgerRulesPriority")} {r.priority}
                  </span>
                  <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                    {r.strict ? t("settings.ledgerRulesStrictOn") : t("settings.ledgerRulesStrictOff")}
                  </span>
                  {r.stop_processing ? (
                    <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                      {t("settings.ledgerRulesStop")}
                    </span>
                  ) : null}
                  {!r.enabled ? (
                    <span className="rounded bg-amber-500/10 px-1.5 py-0.5 text-[10px] text-amber-600">
                      {t("settings.ledgerRulesDisabled")}
                    </span>
                  ) : null}
                  <span className="ml-auto flex items-center gap-1">
                    <Button size="sm" variant="ghost" onClick={() => startEdit(r)}>
                      <Pencil className="w-3 h-3" /> {t("settings.ledgerRulesEdit")}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => void runTest(r)}>
                      <Play className="w-3 h-3" /> {t("settings.ledgerRulesTest")}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => void remove(r.rule_id)}>
                      <Trash2 className="w-3 h-3" />
                    </Button>
                  </span>
                </div>
                <div className="mt-1 text-[11px] text-muted-foreground">
                  {r.triggers.map((tr) => `${tr.negate ? "¬" : ""}${tr.type}=${tr.value}`).join(" · ")} →{" "}
                  {r.actions.map((ac) => `${ac.type}${ac.value ? `=${ac.value}` : ""}`).join(" · ")}
                </div>
              </li>
            ))}
          </ul>
        )}

        {testOut ? (
          <div className="rounded-lg border border-dashed border-border p-2.5 text-xs">
            <div className="font-medium">
              {testOut.name} · {t("settings.ledgerRulesTestResult", { n: testOut.matched, total: testOut.tested })}
            </div>
            {testOut.matches.length > 0 ? (
              <ul className="mt-1 space-y-0.5 text-[11px] text-muted-foreground">
                {testOut.matches.slice(0, 8).map((m) => (
                  <li key={m.id} className="truncate">
                    {m.date} · {m.item} · {m.category} · {m.amount} → {String(m.after.category ?? "")} / {String(m.after.item ?? "")}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}

        {draft ? (
          <div className="space-y-2.5 rounded-lg border border-dashed border-border p-3">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className={labelCls} htmlFor="lr-name">{t("settings.ledgerRulesName")}</label>
                <input id="lr-name" className={inputCls} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
              </div>
              <div>
                <label className={labelCls} htmlFor="lr-priority">{t("settings.ledgerRulesPriority")}</label>
                <input id="lr-priority" className={inputCls} type="number" value={draft.priority} onChange={(e) => setDraft({ ...draft, priority: e.target.value })} />
              </div>
            </div>
            <div className="flex flex-wrap gap-3 text-xs">
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={draft.enabled} onChange={(e) => setDraft({ ...draft, enabled: e.target.checked })} />
                {t("settings.ledgerRulesEnabled")}
              </label>
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={draft.strict} onChange={(e) => setDraft({ ...draft, strict: e.target.checked })} />
                {t("settings.ledgerRulesStrict")}
              </label>
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={draft.stop_processing} onChange={(e) => setDraft({ ...draft, stop_processing: e.target.checked })} />
                {t("settings.ledgerRulesStop")}
              </label>
            </div>

            <div className="space-y-1.5">
              <div className="text-xs font-medium">{t("settings.ledgerRulesTriggers")}</div>
              {draft.triggers.map((tr, i) => (
                <div key={i} className="flex items-center gap-1.5">
                  <select
                    className={`${inputCls} h-8 min-w-0 flex-1`}
                    value={tr.type}
                    onChange={(e) => setDraft({ ...draft, triggers: draft.triggers.map((x, j) => (j === i ? { ...x, type: e.target.value } : x)) })}
                  >
                    {triggerTypes.map((tt) => <option key={tt} value={tt}>{tt}</option>)}
                  </select>
                  <input
                    className={`${inputCls} h-8 min-w-0 flex-1`}
                    value={tr.value}
                    onChange={(e) => setDraft({ ...draft, triggers: draft.triggers.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)) })}
                    placeholder={t("settings.ledgerRulesValue")}
                  />
                  <label className="flex shrink-0 items-center gap-1 text-[11px] text-muted-foreground">
                    <input type="checkbox" checked={tr.negate} onChange={(e) => setDraft({ ...draft, triggers: draft.triggers.map((x, j) => (j === i ? { ...x, negate: e.target.checked } : x)) })} />
                    ¬
                  </label>
                  <button type="button" className="px-1 text-sm text-muted-foreground hover:text-red-500" onClick={() => setDraft({ ...draft, triggers: draft.triggers.filter((_, j) => j !== i) })}>×</button>
                </div>
              ))}
              <Button size="sm" variant="ghost" onClick={() => setDraft({ ...draft, triggers: [...draft.triggers, { type: triggerTypes[0] ?? "description_contains", value: "", negate: false }] })}>
                + {t("settings.ledgerRulesAddTrigger")}
              </Button>
            </div>

            <div className="space-y-1.5">
              <div className="text-xs font-medium">{t("settings.ledgerRulesActions")}</div>
              {draft.actions.map((ac, i) => (
                <div key={i} className="flex items-center gap-1.5">
                  <select
                    className={`${inputCls} h-8 min-w-0 flex-1`}
                    value={ac.type}
                    onChange={(e) => setDraft({ ...draft, actions: draft.actions.map((x, j) => (j === i ? { ...x, type: e.target.value, value: NO_VALUE_ACTIONS.has(e.target.value) ? "" : x.value } : x)) })}
                  >
                    {actionTypes.map((at) => <option key={at} value={at}>{at}</option>)}
                  </select>
                  {NO_VALUE_ACTIONS.has(ac.type) ? (
                    <span className="min-w-0 flex-1 text-[11px] text-muted-foreground">—</span>
                  ) : (
                    <input
                      className={`${inputCls} h-8 min-w-0 flex-1`}
                      value={ac.value}
                      onChange={(e) => setDraft({ ...draft, actions: draft.actions.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)) })}
                      placeholder={t("settings.ledgerRulesValue")}
                    />
                  )}
                  <button type="button" className="px-1 text-sm text-muted-foreground hover:text-red-500" onClick={() => setDraft({ ...draft, actions: draft.actions.filter((_, j) => j !== i) })}>×</button>
                </div>
              ))}
              <Button size="sm" variant="ghost" onClick={() => setDraft({ ...draft, actions: [...draft.actions, { type: actionTypes[0] ?? "set_category", value: "" }] })}>
                + {t("settings.ledgerRulesAddAction")}
              </Button>
            </div>

            <div className="flex justify-end gap-1.5">
              <Button size="sm" variant="ghost" onClick={() => setDraft(null)}>{t("settings.ledgerRulesCancel")}</Button>
              <Button size="sm" onClick={() => void save()} disabled={busy}>{t("settings.ledgerRulesSave")}</Button>
            </div>
          </div>
        ) : null}

        <div className="space-y-1.5 rounded-lg border border-border/70 p-2.5">
          <div className="text-xs font-medium">{t("settings.ledgerRulesPreview")}</div>
          <div className="flex flex-wrap items-center gap-1.5">
            <input className={`${inputCls} h-8 min-w-0 flex-1`} value={pvItem} onChange={(e) => setPvItem(e.target.value)} placeholder={t("settings.ledgerRulesPreviewItem")} />
            <input className={`${inputCls} h-8 w-24`} type="number" value={pvAmount} onChange={(e) => setPvAmount(e.target.value)} placeholder={t("settings.ledgerRulesAmount")} />
            <input className={`${inputCls} h-8 w-24`} value={pvCategory} onChange={(e) => setPvCategory(e.target.value)} placeholder={t("settings.ledgerRulesCategory")} />
            <Button size="sm" variant="outline" onClick={() => void runPreview()}>{t("settings.ledgerRulesPreviewRun")}</Button>
          </div>
          {pvResult ? (
            <div className="text-[11px] text-muted-foreground">
              {(() => {
                const res = pvResult as { transaction?: Record<string, unknown>; hits?: { name?: string }[] };
                const hits = res.hits ?? [];
                const tx = res.transaction ?? {};
                const who = hits.length > 0 ? hits.map((h) => h.name || "rule").join(", ") : "-";
                return `${who} → ${String(tx.item ?? "")} / ${String(tx.category ?? "")} / ${String(tx.amount ?? "")}`;
              })()}
            </div>
          ) : null}
        </div>
      </div>
    </Section>
  );
}