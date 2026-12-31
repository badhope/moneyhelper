import { BadgeCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Segmented } from "@/components/ui/segmented";
import { useI18n } from "@/lib/i18n";
import type { TradeIntent } from "@/lib/use-connect";
import { IntentRow } from "./IntentRow";
import type { IntentDraft } from "./useConnectPage";

/** 交易指令：新建模拟/实盘指令与指令列表（原 ConnectPage 内联区块）。 */
export function OrdersTab({
  draft,
  onDraftChange,
  intents,
  openIntents,
  createPending,
  actionPending,
  onCreateIntent,
  onExecute,
  onReject,
}: {
  draft: IntentDraft;
  onDraftChange: (draft: IntentDraft) => void;
  intents: TradeIntent[];
  openIntents: TradeIntent[];
  createPending: boolean;
  actionPending: boolean;
  onCreateIntent: () => void;
  onExecute: (intent: TradeIntent) => void;
  onReject: (intent: TradeIntent) => void;
}) {
  const { t } = useI18n();
  return (
    <div className="grid gap-3 lg:grid-cols-[22rem_minmax(0,1fr)]">
          <Card className="h-fit p-[var(--card-pad)]">
            <div className="flex items-center gap-1.5 text-[13px] font-semibold">
              <BadgeCheck className="h-4 w-4 text-primary" />
              {t("connect.newOrder")}
            </div>
            <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">{t("connect.orderHint")}</p>
            <div className="mt-2 space-y-2">
              <div className="flex gap-2">
                <input
                  value={draft.symbol}
                  onChange={(e) => onDraftChange({ ...draft, symbol: e.target.value })}
                  placeholder={t("connect.symbolPh")}
                  className="min-w-0 flex-1 rounded-md border border-border bg-background px-2 py-1.5 text-[12px]"
                />
                <input
                  value={draft.name}
                  onChange={(e) => onDraftChange({ ...draft, name: e.target.value })}
                  placeholder={t("connect.namePh")}
                  className="min-w-0 flex-1 rounded-md border border-border bg-background px-2 py-1.5 text-[12px]"
                />
              </div>
              <div className="flex gap-2">
                <Segmented
                  size="sm"
                  value={draft.side}
                  onChange={(v) => onDraftChange({ ...draft, side: v })}
                  options={[
                    { value: "buy", label: t("connect.buy") },
                    { value: "sell", label: t("connect.sell") },
                  ]}
                />
                <Segmented
                  size="sm"
                  value={draft.mode}
                  onChange={(v) => onDraftChange({ ...draft, mode: v })}
                  options={[
                    { value: "paper", label: t("connect.modePaper") },
                    { value: "live", label: t("connect.modeLive") },
                  ]}
                />
              </div>
              <div className="flex gap-2">
                <input
                  value={draft.price}
                  onChange={(e) => onDraftChange({ ...draft, price: e.target.value })}
                  placeholder={t("connect.pricePh")}
                  inputMode="decimal"
                  className="min-w-0 flex-1 rounded-md border border-border bg-background px-2 py-1.5 text-[12px]"
                />
                <input
                  value={draft.shares}
                  onChange={(e) => onDraftChange({ ...draft, shares: e.target.value })}
                  placeholder={t("connect.sharesPh")}
                  inputMode="numeric"
                  className="min-w-0 flex-1 rounded-md border border-border bg-background px-2 py-1.5 text-[12px]"
                />
              </div>
              <Button size="sm" className="w-full" disabled={createPending} onClick={onCreateIntent}>
                {t("connect.createIntent")}
              </Button>
            </div>
          </Card>

          <Card className="p-[var(--card-pad)]">
            <div className="mb-1 flex items-center justify-between">
              <div className="text-[13px] font-semibold">{t("connect.intentList")}</div>
              <span className="text-[11px] text-muted-foreground">
                {t("connect.pendingCount", { n: openIntents.length })}
              </span>
            </div>
            {intents.length === 0 ? (
              <EmptyState mode="compact" text={t("connect.noIntents")} />
            ) : (
              <div>
                {intents.map((i) => (
                  <IntentRow
                    key={i.id}
                    intent={i}
                    busy={actionPending}
                    onExecute={onExecute}
                    onReject={onReject}
                  />
                ))}
              </div>
            )}
            <p className="mt-2 border-t border-border/60 pt-2 text-[10.5px] leading-relaxed text-muted-foreground">
              {t("connect.orderSafety")}
            </p>
          </Card>
        </div>
  );
}
