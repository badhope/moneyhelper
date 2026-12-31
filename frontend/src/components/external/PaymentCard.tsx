/** 付款草稿前置包卡片。 */
import { CalendarDays, Download, ShieldAlert, ShieldCheck, Wallet } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockHeading, CashFlowChart, FigureBlock } from "@/components/external/ExternalVisuals";
import {
  ArchiveButton,
  CheckPanel,
  PacketCard,
  certaintyLabel,
  downloadPaymentCsv,
} from "@/components/external/ExternalPacketShared";
import { fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import type { HandoffRecord, PaymentPacket } from "@/lib/use-external-packets";

export function PaymentCard({
  packet,
  loading,
  error,
  handoff,
  archivePending,
  onArchive,
}: {
  packet?: PaymentPacket;
  loading: boolean;
  error: unknown;
  handoff?: HandoffRecord;
  archivePending: boolean;
  onArchive: () => void;
}) {
  const { t } = useI18n();
  const opening = Number(packet?.opening ?? 0);
  const total = Number(packet?.total ?? 0);
  const floor = Number(packet?.target_min ?? 0);
  const closing = opening - total;
  const below = closing < floor;
  return (
    <PacketCard
      icon={<Wallet className="h-5 w-5" />}
      iconClass="bg-amber-500/14 text-amber-700 dark:text-amber-300"
      accent="#f59e0b"
      title={t("external.paymentTitle")}
      hint={t("external.paymentHint")}
      status={packet?.status}
      action={
        <>
          <ArchiveButton record={handoff} pending={archivePending} onArchive={onArchive} />
          <Button
            size="sm"
            variant="outline"
            onClick={() => packet && downloadPaymentCsv(packet)}
            disabled={!packet || packet.count === 0}
            className="h-9 rounded-xl px-3.5 text-[13px]"
          >
            <Download className="h-4 w-4" />
            {t("external.downloadCsv")}
          </Button>
        </>
      }
    >
      {loading ? (
        <div className="mt-5 h-64 animate-pulse rounded-2xl bg-muted/25" />
      ) : error || !packet ? (
        <div className="mt-5 rounded-xl bg-red-500/8 px-3 py-3 text-[12.5px] text-down">{t("external.loadFailed")}</div>
      ) : (
        <>
          <div className="mt-5 grid gap-4 rounded-[22px] border border-border/50 bg-gradient-to-br from-amber-500/6 via-background/40 to-transparent p-4 sm:p-5 lg:grid-cols-[0.78fr_1.22fr]">
            <div>
              <div className="text-[12px] font-medium tracking-wide text-muted-foreground">{t("external.paymentTotal")}</div>
              <div className="mt-1.5 text-[32px] font-bold leading-none tracking-tight tabular-nums num-in sm:text-[36px]">
                {fmtMoney(total)}
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Badge variant="warn" className="px-2.5 py-1 text-[11.5px]">
                  {t("external.paymentDraftBadge")}
                </Badge>
                <span className="rounded-lg bg-muted/45 px-2 py-1 text-[11.5px] text-muted-foreground">
                  {packet.count} {t("external.paymentCount")}
                </span>
              </div>
              <div className="mt-5 grid grid-cols-2 gap-2">
                <FigureBlock label={t("external.paymentOpening")} value={fmtMoney(opening)} />
                <FigureBlock label={t("external.paymentGuard")} value={fmtMoney(floor)} />
              </div>
              <div className="mt-2">
                <FigureBlock
                  label={t("external.paymentLiquidity")}
                  value={fmtMoney(closing)}
                  tone={below ? "negative" : "positive"}
                  hint={below ? t("external.paymentBelowBuffer") : t("external.paymentAboveBuffer")}
                />
              </div>
            </div>
            <div>
              <div className="flex flex-wrap items-end justify-between gap-2">
                <div>
                  <div className="text-[13px] font-semibold">{t("external.paymentFlow")}</div>
                  <div className="mt-0.5 text-[11px] text-muted-foreground">{t("external.paymentFlowHint")}</div>
                </div>
                <Badge variant={below ? "danger" : "ok"} className="px-2.5 py-1 text-[11.5px]">
                  {below
                    ? t("external.paymentBelowBufferWithGap", { gap: fmtMoney(floor - closing) })
                    : t("external.paymentAboveBufferWithGap", { gap: fmtMoney(closing - floor) })}
                </Badge>
              </div>
              <div className="mt-2.5">
                <CashFlowChart
                  opening={opening}
                  outflow={total}
                  closing={closing}
                  floor={floor}
                  labels={[
                    t("external.paymentOpening"),
                    t("external.paymentOutflowShort"),
                    t("external.paymentLiquidity"),
                  ]}
                  formatter={(value) => fmtMoney(value)}
                />
              </div>
            </div>
          </div>

          {below ? (
            <div className="mt-3 flex items-start gap-2 rounded-xl border border-red-500/15 bg-red-500/8 px-3 py-2.5 text-[12px] text-red-700 dark:text-red-300">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{t("external.paymentBufferWarning", { gap: fmtMoney(floor - closing) })}</span>
            </div>
          ) : null}

          <div className="mt-6">
            <BlockHeading
              icon={<CalendarDays className="h-4 w-4" />}
              title={t("external.paymentSchedule")}
              hint={t("external.paymentScheduleHint")}
              aside={
                <Badge variant="muted" className="px-2.5 py-1 text-[11.5px]">
                  {packet.count}
                </Badge>
              }
            />
            {packet.count === 0 ? (
              <div className="mt-3">
                <EmptyState mode="compact" text={t("external.paymentEmpty")} />
              </div>
            ) : (
              <ol className="mt-3 space-y-2">
                {packet.instructions.map((row) => (
                  <li
                    key={row.seq}
                    className="flex items-start gap-3 rounded-xl border border-border/45 bg-background/40 px-3 py-3 transition-all hover:-translate-y-px hover:border-border hover:bg-background/65"
                  >
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-amber-500/12 text-[13px] font-bold text-amber-700 dark:text-amber-300">
                      {row.seq}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                        <div className="flex min-w-0 flex-wrap items-center gap-2">
                          <span className="truncate text-[13.5px] font-semibold">{row.counterparty || "—"}</span>
                          <span className="rounded-md bg-muted/45 px-1.5 py-0.5 font-mono text-[10.5px] text-muted-foreground">
                            {row.account_code}
                          </span>
                        </div>
                        <span className="shrink-0 text-[16px] font-bold tabular-nums">{fmtMoney(row.amount)}</span>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11.5px] text-muted-foreground">
                        <span className="inline-flex items-center gap-1">
                          <CalendarDays className="h-3.5 w-3.5" />
                          {row.expected_date}
                        </span>
                        <span>·</span>
                        <Badge
                          variant={row.certainty === "high" ? "ok" : row.certainty === "low" ? "warn" : "muted"}
                          className="px-2 py-0.5 text-[10.5px]"
                        >
                          {certaintyLabel(row.certainty, t)}
                        </Badge>
                        {row.review ? <span className="text-amber-700 dark:text-amber-300">{row.review}</span> : null}
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </div>
          <CheckPanel checks={packet.checks} />
          <div className="mt-4 flex items-start gap-2 rounded-xl border border-border/45 bg-muted/15 px-3 py-2.5 text-[12px] leading-relaxed text-muted-foreground">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
            <span>{t("external.paymentNever")}</span>
          </div>
          <div className="mt-3 text-[11.5px] leading-relaxed text-muted-foreground">{packet.boundary}</div>
        </>
      )}
    </PacketCard>
  );
}
