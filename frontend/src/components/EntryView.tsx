import { useState } from "react";
import { Trash2, Sparkles, FileUp, Landmark, Repeat, Search, Target, Pencil, Combine } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { ConfirmDialog } from "@/components/ui/confirm";
import { useToast } from "@/lib/toast";
import { useI18n } from "@/lib/i18n";
import { api, deleteGoal } from "@/lib/api";
import { useMutate } from "@/lib/use-mutate";
import { errMsg } from "@/lib/utils";
import { store as appStore, useDashboard } from "@/lib/store";
import { fmtMoney } from "@/lib/format";
import { GoalsPanel, GoalsList } from "@/components/GoalsPanel";
import { Section } from "@/components/entry/Section";
import { PositionForm } from "@/components/entry/PositionForm";
import { EditTransactionForm } from "@/components/entry/EditTransactionForm";
import { NlForm } from "@/components/entry/NlForm";
import { ImportPanel } from "@/components/entry/ImportPanel";
import { DebtForm } from "@/components/entry/DebtForm";
import { SubscriptionForm } from "@/components/entry/SubscriptionForm";

type ListTab = "transactions" | "debts" | "subscriptions" | "goals";
type Panel = "import" | "position" | "debt" | "subscription" | "goal" | null;

type TxRow = {
  id: number;
  date: string;
  item: string;
  category: string;
  amount: number;
  note?: string;
  tags?: string;
  reconciled?: number;
  currency?: string;
  orig_amount?: number | null;
  fx_rate?: number;
};

export function EntryView() {
  const { t: tt } = useI18n();
  const { toast } = useToast();
  const { dashboard } = useDashboard();
  const [tab, setTab] = useState<ListTab>("transactions");
  const [panel, setPanel] = useState<Panel>(null);
  const [txQuery, setTxQuery] = useState("");
  const [editingTx, setEditingTx] = useState<TxRow | null>(null);
  const [merging, setMerging] = useState(false);

  // 统一删除确认：待删项 = { type, label, id/name, onConfirm }
  type DeleteTarget =
    | { type: "tx"; id: number; name: string }
    | { type: "debt"; name: string }
    | { type: "sub"; name: string }
    | { type: "goal"; name: string };
  const [pendingDelete, setPendingDelete] = useState<DeleteTarget | null>(null);

  // 三处裸 DELETE 统一收口：成功 bump + 弹 ok toast，失败弹错误 toast（原实现静默吞掉）
  const delTx = useMutate<{ id: number; item: string }, void>({
    fn: ({ id }) => api(`/api/transactions/${id}`, { method: "DELETE" }).then(() => undefined),
    key: "entry.deletedItem",
    vars: (a) => ({ name: a.item }),
    onSettled: (_res, e) => { if (!e) setPendingDelete(null); },
  });
  const delDebt = useMutate<string, void>({
    fn: (name) => api(`/api/debts/${encodeURIComponent(name)}`, { method: "DELETE" }).then(() => undefined),
    key: "entry.deletedDebt",
    vars: (a) => ({ name: a }),
    onSettled: (_res, e) => { if (!e) setPendingDelete(null); },
  });
  const delSub = useMutate<string, void>({
    fn: (name) => api(`/api/subscriptions/${encodeURIComponent(name)}`, { method: "DELETE" }).then(() => undefined),
    key: "entry.deletedSub",
    vars: (a) => ({ name: a }),
    onSettled: (_res, e) => { if (!e) setPendingDelete(null); },
  });
  const goalDel = useMutate<string, void>({
    fn: (name) => deleteGoal(name).then(() => undefined),
    key: "goals.deleted",
    vars: (a) => ({ name: a }),
    onSettled: (_res, e) => { if (!e) setPendingDelete(null); },
  });

  const doMerge = async () => {
    if (!dashboard || merging) return;
    setMerging(true);
    try {
      const m = dashboard.transactions[0]?.date.slice(0, 7) ?? (() => {
        const d = new Date();
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
      })();
      const r = await api<{ merged: number }>("/api/transactions/merge", {
        method: "POST",
        body: JSON.stringify({ month: m }),
      });
      if (r.merged > 0) {
        appStore.bump();
        toast(tt("entry.mergeDone", { n: r.merged }), "ok");
      } else {
        toast(tt("entry.mergeNone"), "ok");
      }
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setMerging(false);
    }
  };

  const actions: { id: Panel; label: string; icon: React.ReactNode }[] = [
    { id: "import", label: tt("entry.actionImport"), icon: <FileUp className="w-3.5 h-3.5" /> },
    { id: "position", label: tt("entry.actionPositions"), icon: <Sparkles className="w-3.5 h-3.5" /> },
    { id: "debt", label: tt("entry.actionDebt"), icon: <Landmark className="w-3.5 h-3.5" /> },
    { id: "subscription", label: tt("entry.actionSubscription"), icon: <Repeat className="w-3.5 h-3.5" /> },
    { id: "goal", label: tt("entry.actionGoal"), icon: <Target className="w-3.5 h-3.5" /> },
  ];

  const tabs: { id: ListTab; label: string; count?: number }[] = [
    { id: "transactions", label: tt("entry.tabTransactions"), count: dashboard?.transactions.length },
    { id: "debts", label: tt("entry.tabDebts"), count: dashboard?.debts.items.length },
    { id: "subscriptions", label: tt("entry.tabSubscriptions"), count: dashboard?.subscriptions.items.length },
    { id: "goals", label: tt("entry.tabGoals"), count: dashboard?.goals.length },
  ];

  // 流水本地搜索：名称/分类/日期 任一命中
  const txQueryL = txQuery.trim().toLowerCase();
  const txRows = (dashboard?.transactions ?? []).filter((t) => {
    if (!txQueryL) return true;
    return (
      t.item.toLowerCase().includes(txQueryL) ||
      t.category.toLowerCase().includes(txQueryL) ||
      t.date.includes(txQueryL)
    );
  });

  const openPanel = (id: Panel) => setPanel((cur) => (cur === id ? null : id));

  return (
    <div className="space-y-3">
      {/* 主入口：{tt("entry.nlLedger")}，永远在最上面 */}
      <NlForm onDone={() => appStore.bump()} />

      {/* 快捷动作：点开哪个显示哪个，不全部铺开 */}
      <div className="flex gap-2 flex-wrap">
        {actions.map((a) => (
          <Button
            key={a.id}
            size="sm"
            variant={panel === a.id ? "default" : "outline"}
            onClick={() => openPanel(a.id)}
          >
            {a.icon} {a.label}
          </Button>
        ))}
      </div>

      {panel === "import" && <ImportPanel onDone={() => appStore.bump()} />}
      {panel === "position" && (
        <Section title={tt("entry.sectionPosition")} badge={<Badge variant="muted">{tt("entry.priceHint")}</Badge>}>
          <PositionForm onDone={() => appStore.bump()} />
        </Section>
      )}
      {panel === "debt" && (
        <Section title={tt("entry.sectionDebt")}>
          <DebtForm onDone={() => appStore.bump()} />
        </Section>
      )}
      {panel === "subscription" && (
        <Section title={tt("entry.sectionSubscription")}>
          <SubscriptionForm onDone={() => appStore.bump()} />
        </Section>
      )}
      {panel === "goal" && (
        <Section title={tt("entry.sectionGoal")}>
          <GoalsPanel onDone={() => appStore.bump()} />
        </Section>
      )}

      {/* 列表管理：流水 + 负债/订阅/目标（5 页签下唯一的账户管理入口；持仓管理在持仓页） */}
      <Section
        title={tt("entry.myLedger")}
        badge={
          <div className="flex gap-1.5">
            {tabs.map((t) => (
              <button
                key={t.id}
                type="button"
                className={`rounded-full px-2.5 py-0.5 text-xs font-medium transition-colors ${
                  tab === t.id
                    ? "bg-primary/15 text-primary"
                    : "bg-muted text-muted-foreground hover:text-foreground"
                }`}
                onClick={() => setTab(t.id)}
              >
                {t.label}
                {t.count != null && <span className="ml-1 tabular-nums">{t.count}</span>}
              </button>
            ))}
          </div>
        }
      >
        {tab === "transactions" && (
          dashboard && dashboard.transactions.length > 0 ? (
            <div>
              <div className="mb-2 flex items-center gap-2">
                <div className="relative flex-1">
                  <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
                  <input
                    className="w-full rounded-lg border border-input bg-background pl-8 pr-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                    value={txQuery}
                    onChange={(e) => setTxQuery(e.target.value)}
                    placeholder={tt("entry.searchPh")}
                  />
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void doMerge()}
                  disabled={merging}
                  aria-label={tt("entry.mergeMonth", { m: (dashboard?.transactions[0]?.date ?? "").slice(0, 7) })}
                >
                  <Combine className="w-3.5 h-3.5" /> {tt("entry.mergeSame")}
                </Button>
              </div>
              {editingTx ? (
                <div className="rounded-lg border border-primary/30 bg-primary/5 p-3">
                  <EditTransactionForm
                    tx={editingTx}
                    onCancel={() => setEditingTx(null)}
                    onDone={() => {
                      setEditingTx(null);
                      appStore.bump();
                    }}
                  />
                </div>
              ) : (
                <div className="scroll-thin overflow-x-auto">
                  {/* 表头：日期 / 条目 / 分类 / 金额，操作列悬停出现。
                      股票与记账软件的流水都是单行表格——两行式（日期独占一行）会把
                      11 条流水的页面拉长一倍，扫读成本高。 */}
                  <div className="hidden grid-cols-[6.5rem_minmax(0,1fr)_7rem_7.5rem_4.5rem] gap-3 border-b border-border bg-muted/50 px-2 py-1.5 text-[11px] font-medium text-muted-foreground sm:grid">
                    <span>{tt("entry.date")}</span>
                    <span>{tt("entry.name")}</span>
                    <span>{tt("entry.category")}</span>
                    <span className="text-right">{tt("entry.amount")}</span>
                    <span />
                  </div>
                  {(() => {
                    const shown = [...txRows].sort((a, b) => (a.date < b.date ? 1 : -1)).slice(0, 200);
                    return shown.map((t) => (
                      <div
                        key={t.id}
                        className="group/tx flex items-center gap-2 border-b border-border/40 px-2 py-2 text-[13px] transition-colors last:border-0 hover:bg-accent/40 sm:grid sm:grid-cols-[6.5rem_minmax(0,1fr)_7rem_7.5rem_4.5rem] sm:gap-3"
                      >
                        <span className="hidden shrink-0 tabular-nums text-muted-foreground sm:block">{t.date}</span>
                        <span className="min-w-0 flex-1 truncate">
                          {t.item}
                          <span className="ml-2 text-[11px] text-muted-foreground sm:hidden">
                            {t.date} · {t.category}
                          </span>
                        </span>
                        <span className="hidden truncate text-[11px] text-muted-foreground sm:block">{t.category}</span>
                        <span className={`shrink-0 text-right tabular-nums ${t.amount > 0 ? "text-up" : "text-down"}`}>
                          {fmtMoney(t.amount, true)}
                          {t.fx_rate && t.fx_rate !== 1 && t.orig_amount != null ? (
                            <span className="block text-[10px] font-normal text-muted-foreground">
                              {t.currency} {Math.abs(t.orig_amount)} @ {t.fx_rate}
                            </span>
                          ) : null}
                        </span>
                        <span className="flex shrink-0 items-center justify-end gap-0.5 opacity-60 transition-opacity group-hover/tx:opacity-100">
                          <button
                            className="rounded p-1 text-muted-foreground hover:bg-accent hover:text-primary"
                            onClick={() =>
                              setEditingTx({
                                id: t.id,
                                date: t.date,
                                item: t.item,
                                category: t.category,
                                amount: t.amount,
                                currency: t.currency,
                                orig_amount: t.orig_amount,
                                fx_rate: t.fx_rate,
                              })
                            }
                            aria-label={tt("entry.editTx", { item: t.item })}
                            title={tt("entry.editTx", { item: t.item })}
                          >
                            <Pencil className="w-3.5 h-3.5" />
                          </button>
                          <button
                            className="rounded p-1 text-muted-foreground hover:bg-red-500/10 hover:text-red-600"
                            onClick={() => setPendingDelete({ type: "tx", id: t.id, name: t.item })}
                            aria-label={tt("entry.deleteItem", { name: t.item })}
                            title={tt("entry.deleteItem", { name: t.item })}
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </span>
                      </div>
                    ));
                  })()}
                  {txRows.length === 0 && (
                    <div className="py-4 text-center text-xs text-muted-foreground">{tt("entry.noMatchTx", { q: txQuery })}</div>
                  )}
                  {txQueryL === "" && dashboard.transactions.length > 200 && (
                    <div className="py-2 text-center text-xs text-muted-foreground">
                      {tt("entry.txCount", { n: dashboard.transactions.length })}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <EmptyState mode="compact" text={tt("entry.noTx")} />
          )
        )}

        {tab === "debts" && (
          dashboard && dashboard.debts.items.length > 0 ? (
            <div>
              {dashboard.debts.items.map((d) => (
                <div key={d.name} className="flex items-center justify-between py-1.5 text-sm">
                  <span>
                    {d.name} <span className="text-muted-foreground text-xs">{(d.rate * 100).toFixed(1)}%</span>
                  </span>
                  <span className="flex items-center gap-2">
                    <span className="tabular-nums text-muted-foreground">{tt("entry.perMonth", { v: fmtMoney(d.monthly) })}</span>
                    <button
                      className="text-muted-foreground hover:text-red-600"
                      onClick={() => setPendingDelete({ type: "debt", name: d.name })}
                      aria-label={tt("entry.deleteItem", { name: d.name })}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState mode="compact" text={tt("entry.noDebts")} />
          )
        )}

        {tab === "subscriptions" && (
          <div>
            {dashboard && dashboard.subscriptions.items.length > 0 ? (
              <ul className="space-y-1.5">
                {dashboard.subscriptions.items.map((s) => (
                  <li key={s.name} className="flex items-center justify-between text-sm">
                    <span>
                      <Repeat className="w-3.5 h-3.5 inline mr-1.5 text-muted-foreground" />
                      {s.name}
                      {s.due_day && <span className="text-xs text-muted-foreground ml-1.5">{tt("entry.dueDaySuffix", { d: s.due_day })}</span>}
                    </span>
                    <span className="flex items-center gap-2">
                      <span className="tabular-nums text-muted-foreground">{tt("entry.perMonth", { v: fmtMoney(s.monthly) })}</span>
                      <button
                        className="text-muted-foreground hover:text-red-600"
                        onClick={() => setPendingDelete({ type: "sub", name: s.name })}
                        aria-label={tt("entry.deleteSub", { name: s.name })}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState mode="compact" text={tt("entry.noSubs")} />
            )}
            <div className="mt-3 text-[11px] text-muted-foreground">
              {tt("entry.subTotal", { v: fmtMoney(dashboard?.subscriptions.monthly_total ?? 0) })}
            </div>
          </div>
        )}
        {tab === "goals" && (
          <div>
            <GoalsList goals={dashboard?.goals ?? []} onDone={() => appStore.bump()} onRequestDelete={(name) => setPendingDelete({ type: "goal", name })} />
          </div>
        )}
      </Section>

      {/* 统一删除确认：流水 / 负债 / 订阅 / 目标 */}
      {pendingDelete && pendingDelete.type === "tx" && (
        <ConfirmDialog
          open
          onOpenChange={(o) => { if (!o) setPendingDelete(null); }}
          title={tt("entry.deleteTitle", { name: pendingDelete.name })}
          description={tt("entry.deleteTxDesc")}
          danger
          onConfirm={() => {
            const d = pendingDelete;
            setPendingDelete(null);
            void delTx.mutateAsync({ id: d.id, item: d.name });
          }}
        />
      )}
      {pendingDelete && pendingDelete.type === "debt" && (
        <ConfirmDialog
          open
          onOpenChange={(o) => { if (!o) setPendingDelete(null); }}
          title={tt("entry.deleteDebtTitle", { name: pendingDelete.name })}
          description={tt("entry.deleteDebtDesc")}
          danger
          onConfirm={() => {
            const d = pendingDelete;
            setPendingDelete(null);
            void delDebt.mutateAsync(d.name);
          }}
        />
      )}
      {pendingDelete && pendingDelete.type === "sub" && (
        <ConfirmDialog
          open
          onOpenChange={(o) => { if (!o) setPendingDelete(null); }}
          title={tt("entry.deleteSubTitle", { name: pendingDelete.name })}
          description={tt("entry.deleteSubDesc")}
          danger
          onConfirm={() => {
            const d = pendingDelete;
            setPendingDelete(null);
            void delSub.mutateAsync(d.name);
          }}
        />
      )}
      {pendingDelete && pendingDelete.type === "goal" && (
        <ConfirmDialog
          open
          onOpenChange={(o) => { if (!o) setPendingDelete(null); }}
          title={tt("goals.deleteTitle", { name: pendingDelete.name })}
          description={tt("goals.deleteDesc")}
          danger
          onConfirm={() => {
            const d = pendingDelete;
            setPendingDelete(null);
            void goalDel.mutateAsync(d.name);
          }}
        />
      )}
    </div>
  );
}
