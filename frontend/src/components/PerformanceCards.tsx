/** 组合绩效指标卡（C3-05，对标 Ghostfolio TWR / MWR）：TWR / XIRR(MWR) / 最大回撤 / 年化。 */

import { Activity } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { getPortfolioPerformance, type PerformanceResult } from "@/lib/api/performance";
import { useI18n } from "@/lib/i18n";
import { fmtPct } from "@/lib/format";

export interface PerformanceCardsProps {
  days?: number;
  /** 测试可注入；默认调 GET /api/portfolio/performance */
  fetcher?: () => Promise<PerformanceResult>;
}

function pctText(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return fmtPct(v, true);
}

export function PerformanceCards({ days = 365, fetcher }: PerformanceCardsProps) {
  const { t } = useI18n();
  const { data, isLoading, isError } = useQuery({
    queryKey: ["portfolio-performance", days],
    queryFn: fetcher ?? (() => getPortfolioPerformance(days)),
  });

  if (isLoading) {
    return (
      <Card className="p-[var(--card-pad)]">
        <Skeleton className="mb-3 h-4 w-24" />
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-10 rounded" />
          ))}
        </div>
      </Card>
    );
  }
  if (isError || !data) {
    return (
      <Card className="p-[var(--card-pad)]">
        <div className="text-sm text-muted-foreground">{t("perf.loadFail")}</div>
      </Card>
    );
  }

  return (
    <Card className="p-[var(--card-pad)]">
      <div className="mb-3 flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm font-medium">
          <Activity className="h-4 w-4 text-primary" />
          {t("perf.title")}
        </div>
        {data.available && data.count ? (
          <span className="text-xs text-muted-foreground">
            {t("perf.days")} {data.days} · {data.count}
          </span>
        ) : null}
      </div>
      {!data.available ? (
        <div className="text-xs text-muted-foreground">{data.reason || t("perf.unavailable")}</div>
      ) : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label={t("perf.twr")} value={pctText(data.twr_pct)} />
          <Stat label={t("perf.mwr")} value={pctText(data.mwr_pct)} />
          <Stat label={t("perf.maxDrawdown")} value={pctText(data.max_drawdown_pct)} />
          <Stat label={t("perf.annualized")} value={pctText(data.annualized_pct)} />
        </div>
      )}
    </Card>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-border/60 px-3 py-2">
      <div className="text-[11px] text-muted-foreground">{label}</div>
      <div className="mt-0.5 text-base font-medium tabular-nums">{value}</div>
    </div>
  );
}
