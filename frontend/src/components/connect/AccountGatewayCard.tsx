import { CheckCircle2, ExternalLink, FileSpreadsheet, Link2, ShieldCheck } from "lucide-react";
import { Card } from "@/components/ui/card";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type { ControlTier } from "@/lib/use-connect";

const CONTROL_TIERS: ControlTier[] = ["read", "import", "handoff", "manual", "confirm"];

/** 账号接入的总说明：能接什么、接到什么程度、哪些动作永远不会交给模型。
 *  这张卡不是权限开关，权限仍由连接器 kind/supports_trade 决定；它只把真实边界说清楚。 */
export function AccountGatewayCard({
  counts,
  total,
}: {
  counts?: Record<ControlTier, number>;
  total: number;
}) {
  const { t } = useI18n();
  const icon: Record<ControlTier, typeof ShieldCheck> = {
    read: ShieldCheck,
    import: FileSpreadsheet,
    handoff: Link2,
    manual: ExternalLink,
    confirm: CheckCircle2,
  };
  const tint: Record<ControlTier, string> = {
    read: "text-emerald-600 dark:text-emerald-400",
    import: "text-sky-600 dark:text-sky-400",
    handoff: "text-indigo-600 dark:text-indigo-400",
    manual: "text-muted-foreground",
    confirm: "text-amber-600 dark:text-amber-400",
  };
  return (
    <Card className="border-primary/25 bg-primary/[0.025] p-[var(--card-pad)]">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 text-[13px] font-semibold">
            <ShieldCheck className="h-4 w-4 text-primary" />
            {t("connect.accountTitle")}
          </div>
          <p className="mt-1 max-w-3xl text-[11.5px] leading-relaxed text-muted-foreground">
            {t("connect.accountDesc")}
          </p>
        </div>
        <span className="rounded-full border border-border bg-card px-2 py-0.5 text-[10px] text-muted-foreground">
          {t("connect.accountBadge")}
        </span>
      </div>

      <div className="mt-2.5 grid grid-cols-2 gap-1.5 sm:grid-cols-5">
        {CONTROL_TIERS.map((tier) => {
          const Icon = icon[tier];
          const n = counts?.[tier] ?? 0;
          return (
            <div key={tier} className="rounded-lg border border-border/70 bg-card px-2 py-1.5">
              <div className="flex items-center gap-1 text-[10.5px] font-medium">
                <Icon className={cn("h-3 w-3", tint[tier])} />
                <span>{t(`connect.control.${tier}`)}</span>
                <span className="ml-auto tabular-nums text-muted-foreground">{n}</span>
              </div>
              <div className="mt-0.5 truncate text-[9.5px] text-muted-foreground/80">
                {t(`connect.controlHint.${tier}`)}
              </div>
            </div>
          );
        })}
      </div>

      <p className="mt-2 border-t border-border/60 pt-2 text-[10.5px] leading-relaxed text-muted-foreground">
        {t("connect.accountSafety", { total })}
      </p>
    </Card>
  );
}
