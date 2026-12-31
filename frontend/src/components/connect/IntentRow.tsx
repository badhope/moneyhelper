import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type { TradeIntent } from "@/lib/use-connect";

export function IntentRow({
  intent,
  onExecute,
  onReject,
  busy,
}: {
  intent: TradeIntent;
  onExecute: (i: TradeIntent) => void;
  onReject: (i: TradeIntent) => void;
  busy: boolean;
}) {
  const { t } = useI18n();
  const done = intent.status === "executed";
  const rejected = intent.status === "rejected";
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-border/50 py-2 text-[12px] last:border-0">
      <span className={cn("rounded px-1.5 py-0.5 text-[10px]", intent.side === "buy" ? "bg-red-500/10 text-up" : "bg-emerald-500/10 text-down")}>
        {t(intent.side === "buy" ? "connect.buy" : "connect.sell")}
      </span>
      <span className="font-medium">{intent.name || intent.symbol}</span>
      <span className="text-muted-foreground">{intent.symbol}</span>
      <span className="tabular-nums">{fmtMoney(intent.price)} × {intent.shares}</span>
      <span className="tabular-nums text-muted-foreground">{fmtMoney(intent.amount)}</span>
      <Badge variant={intent.mode === "live" ? "warn" : "muted"} className="px-1.5 py-0 text-[10px]">
        {intent.mode === "live" ? t("connect.modeLive") : t("connect.modePaper")}
      </Badge>
      <Badge variant={done ? "ok" : rejected ? "danger" : "outline"} className="px-1.5 py-0 text-[10px]">
        {t(`connect.intent.${intent.status}`)}
      </Badge>
      <span className="ml-auto flex items-center gap-1.5">
        {!done && !rejected && (
          <>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onExecute(intent)}>
              {intent.mode === "live" ? t("connect.handoff") : t("connect.execute")}
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => onReject(intent)}>
              {t("connect.cancel")}
            </Button>
          </>
        )}
        {done && intent.result?.handoff_url ? (
          <a className="text-[11.5px] text-primary hover:underline" href={String(intent.result.handoff_url)} target="_blank" rel="noreferrer noopener">
            {t("connect.openBroker")}
          </a>
        ) : null}
      </span>
    </div>
  );
}
