import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { fmtPct, pnlClass } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type { FundNavItem, IndexQuoteItem, MoverItem, SourceStatusItem } from "@/lib/use-connect";
import { MoverBars } from "./MoverBars";

type IndicesPayload = { items: IndexQuoteItem[]; source: string; note: string };
type MoversPayload = { items: MoverItem[]; source: string; note: string };
type FundPayload = { items: FundNavItem[]; missing: string[]; note: string };

/** 来源直连：指数、涨跌榜、基金净值与数据源状态（原 ConnectPage 内联区块）。 */
export function SourcesTab({
  lang,
  sourceStatus,
  statusFetching,
  onRefreshStatus,
  indices,
  movers,
  moversPending,
  moverKind,
  onMoverKindChange,
  fundCodes,
  onFundCodesChange,
  fund,
  fundFetching,
}: {
  lang: string;
  sourceStatus: SourceStatusItem[];
  statusFetching: boolean;
  onRefreshStatus: () => void;
  indices?: IndicesPayload;
  movers?: MoversPayload;
  moversPending: boolean;
  moverKind: "gainers" | "losers" | "turnover";
  onMoverKindChange: (v: "gainers" | "losers" | "turnover") => void;
  fundCodes: string;
  onFundCodesChange: (v: string) => void;
  fund?: FundPayload;
  fundFetching: boolean;
}) {
  const { t } = useI18n();
  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_20rem]">
          {/* min-w-0：grid item 默认 min-width:auto，会被内部表格的固有宽度撑破卡片（实测手机端 table 398px > card 358px） */}
          <div className="min-w-0 space-y-3">
            <Card className="p-[var(--card-pad)]">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-1">
                <div className="text-[13px] font-semibold">{t("connect.indicesTitle")}</div>
                <span className="truncate text-[11px] text-muted-foreground">
                  {indices ? `${t("connect.source")}: ${indices.source}` : ""}
                </span>
              </div>
              {indices?.items?.length ? (
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {indices?.items?.map((i) => {
                    const pct = i.change_pct ?? 0;
                    const idxMax = Math.max(1, ...(indices?.items ?? []).map((x) => Math.abs(x.change_pct ?? 0)));
                    return (
                      <div key={i.symbol} className="rounded-lg bg-muted/25 px-2.5 py-2">
                        <div className="text-[11px] text-muted-foreground">{i.name}</div>
                        <div className="mt-0.5 text-base font-bold tabular-nums">
                          {i.price.toLocaleString(lang === "zh" ? "zh-CN" : "en-US", { maximumFractionDigits: 2 })}
                        </div>
                        <div className={cn("text-[11px] tabular-nums", pnlClass(pct))}>{fmtPct(pct, true)}</div>
                        <div className={cn("mt-1.5 h-1 overflow-hidden rounded-full bg-muted", pnlClass(pct))}>
                          <div className="h-full rounded-full bg-current" style={{ width: `${Math.min(100, (Math.abs(pct) / idxMax) * 100)}%` }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <EmptyState mode="compact" text={indices?.note || t("connect.noData")} />
              )}
            </Card>

            <Card className="p-[var(--card-pad)]">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <div className="text-[13px] font-semibold">{t("connect.moversTitle")}</div>
                <div className="flex max-w-full flex-wrap items-center gap-1.5">
                  <Segmented
                    size="sm"
                    value={moverKind}
                    onChange={onMoverKindChange}
                    options={[
                      { value: "gainers", label: t("connect.gainers") },
                      { value: "losers", label: t("connect.losers") },
                      { value: "turnover", label: t("connect.turnover") },
                    ]}
                  />
                  {movers?.source ? (
                    <span className="text-[10.5px] text-muted-foreground">{movers.source}</span>
                  ) : null}
                </div>
              </div>
              {moversPending ? (
                <Skeleton className="h-24 w-full" />
              ) : movers?.items?.length ? (
                <MoverBars items={movers?.items ?? []} />
              ) : (
                <EmptyState mode="compact" text={movers?.note || t("connect.noData")} />
              )}
            </Card>

            <Card className="p-[var(--card-pad)]">
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="text-[13px] font-semibold">{t("connect.fundTitle")}</div>
                <input
                  value={fundCodes}
                  onChange={(e) => onFundCodesChange(e.target.value)}
                  placeholder="110011, 000001"
                  className="w-40 rounded-md border border-border bg-background px-2 py-1 text-[12px]"
                />
              </div>
              {fundFetching ? (
                <Skeleton className="h-16 w-full" />
              ) : fund?.items?.length ? (
                <div className="space-y-1.5">
                  {fund?.items?.map((f) => (
                    <div key={f.code} className="flex items-center gap-2 text-[12px]">
                      <span className="min-w-0 flex-1 truncate font-medium">{f.name}</span>
                      <span className="text-muted-foreground">{f.code}</span>
                      <span className="tabular-nums">{f.nav}</span>
                      <span className={cn("w-16 text-right tabular-nums", pnlClass(f.change_pct))}>{fmtPct(f.change_pct, true)}</span>
                      <span className="w-20 text-right text-[10.5px] text-muted-foreground">{f.date}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyState mode="compact" text={fund?.note || t("connect.noData")} />
              )}
            </Card>
          </div>

          <Card className="h-fit p-[var(--card-pad)]">
            <div className="mb-2 flex items-center justify-between">
              <div className="text-[13px] font-semibold">{t("connect.statusTitle")}</div>
              <Button size="sm" variant="ghost" onClick={() => void onRefreshStatus()}>
                <RefreshCw className={cn("h-3.5 w-3.5", statusFetching && "animate-spin")} />
              </Button>
            </div>
            <div className="space-y-1.5">
              {sourceStatus.map((s) => (
                <div key={s.id} className="flex items-center gap-2 text-[12px]">
                  <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", s.ok ? "bg-emerald-500" : "bg-red-500")} />
                  <span className="min-w-0 flex-1 truncate">{t(`connect.src.${s.id}`)}</span>
                  <span className="truncate text-[10.5px] text-muted-foreground">{s.detail}</span>
                </div>
              ))}
            </div>
            <p className="mt-2 border-t border-border/60 pt-2 text-[10.5px] leading-relaxed text-muted-foreground">
              {t("connect.statusHint")}
            </p>
          </Card>
        </div>
  );
}
