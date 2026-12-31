/** 税务核对前置包卡片。 */
import { BookOpen, Download, FileCheck2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { BlockHeading, DonutRing, FigureBlock } from "@/components/external/ExternalVisuals";
import {
  ArchiveButton,
  CheckPanel,
  PacketCard,
  downloadJson,
} from "@/components/external/ExternalPacketShared";
import { fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import type { HandoffRecord, TaxPacket } from "@/lib/use-external-packets";

function AccountList({ rows }: { rows: TaxPacket["account_summary"] }) {
  const { t } = useI18n();
  return (
    <div className="mt-6">
      <BlockHeading
        icon={<BookOpen className="h-4 w-4" />}
        title={t("external.taxAccounts")}
        hint={t("external.taxAccountsHint")}
      />
      <div className="mt-3 grid gap-2 md:grid-cols-2">
        {rows.map((row) => (
          <div
            key={row.account_code}
            className="group rounded-xl border border-border/45 bg-background/40 px-3 py-3 transition-colors hover:border-border hover:bg-background/65"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-md bg-muted/55 px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                    {row.account_code}
                  </span>
                  <span className="truncate text-[12.5px] font-medium">{row.account_name}</span>
                </div>
                <div className="mt-1 text-[11px] text-muted-foreground">
                  {t("external.taxDebit")} {fmtMoney(row.debit)} · {t("external.taxCredit")} {fmtMoney(row.credit)}
                </div>
              </div>
              <div className="shrink-0 text-right">
                <div
                  className={`text-[16px] font-semibold leading-tight tabular-nums ${
                    row.balance < 0 ? "text-red-700 dark:text-red-400" : ""
                  }`}
                >
                  {fmtMoney(row.balance)}
                </div>
                <div className="mt-1 text-[10.5px] text-muted-foreground">{t("external.taxBalance")}</div>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function LegendRow({
  color,
  label,
  value,
  percent,
}: {
  color: string;
  label: string;
  value: string;
  percent: number;
}) {
  return (
    <div>
      <div className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 items-center gap-1.5 text-[11.5px] text-muted-foreground">
          <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: color }} />
          <span className="truncate">{label}</span>
        </span>
        <span className="shrink-0 text-[12px] font-semibold tabular-nums">{value}</span>
      </div>
      <div className="mt-1 h-1 overflow-hidden rounded-full bg-border/55">
        <div className="h-full rounded-full" style={{ width: `${percent}%`, background: color }} />
      </div>
    </div>
  );
}

export function TaxCard({
  packet,
  loading,
  error,
  handoff,
  archivePending,
  onArchive,
}: {
  packet?: TaxPacket;
  loading: boolean;
  error: unknown;
  handoff?: HandoffRecord;
  archivePending: boolean;
  onArchive: () => void;
}) {
  const { t } = useI18n();
  const income = Number(packet?.summary.income ?? 0);
  const expense = Number(packet?.summary.expense ?? 0);
  const profit = Number(packet?.summary.profit ?? 0);
  const base = income > 0 ? income : Math.max(expense + profit, 1);
  const expenseShare = Math.max(0, Math.min((expense / base) * 100, 100));
  const profitShare = Math.max(0, Math.min((profit / base) * 100, 100));
  return (
    <PacketCard
      icon={<FileCheck2 className="h-5 w-5" />}
      iconClass="bg-emerald-500/12 text-emerald-700 dark:text-emerald-300"
      accent="#10b981"
      title={t("external.taxTitle")}
      hint={t("external.taxHint")}
      status={packet?.status}
      action={
        <>
          <ArchiveButton record={handoff} pending={archivePending} onArchive={onArchive} />
          <Button
            size="sm"
            variant="outline"
            onClick={() => packet && downloadJson(packet, `${packet.packet_id}.json`)}
            disabled={!packet}
            className="h-9 rounded-xl px-3.5 text-[13px]"
          >
            <Download className="h-4 w-4" />
            {t("external.downloadJson")}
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
          <div className="mt-5 grid gap-4 rounded-[22px] border border-border/50 bg-gradient-to-br from-emerald-500/6 via-background/40 to-transparent p-4 sm:p-5 lg:grid-cols-[1.08fr_0.92fr]">
            <div>
              <div className="text-[12px] font-medium tracking-wide text-muted-foreground">{t("external.taxNet")}</div>
              <div className="mt-1.5 text-[32px] font-bold leading-none tracking-tight tabular-nums num-in sm:text-[36px]">
                {fmtMoney(packet.summary.tax_net)}
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Badge variant="warn" className="px-2.5 py-1 text-[11.5px]">
                  {t("external.taxNotSubmitted")}
                </Badge>
                <span className="break-all font-mono text-[11px] text-muted-foreground">{packet.packet_id}</span>
              </div>
              <div className="mt-5 grid grid-cols-2 gap-2">
                <FigureBlock label={t("external.taxIncome")} value={fmtMoney(income)} tone="positive" />
                <FigureBlock
                  label={t("external.taxEntries")}
                  value={`${packet.posted_entries} / ${packet.draft_entries}`}
                  hint={`${t("external.taxPosted")} / ${t("external.taxDraftsShort")}`}
                />
              </div>
            </div>
            <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-border/40 bg-background/45 p-3 sm:flex-row sm:gap-5">
              <DonutRing
                size={136}
                thickness={11}
                ariaLabel={t("external.taxSplit")}
                segments={[
                  { value: expense, color: "#d97706" },
                  { value: profit, color: "hsl(var(--primary))" },
                ]}
                center={
                  <>
                    <span className="text-[22px] font-bold tabular-nums">{Math.round(profitShare)}%</span>
                    <span className="mt-0.5 text-[10.5px] text-muted-foreground">{t("external.taxMargin")}</span>
                  </>
                }
              />
              <div className="w-full min-w-[138px] space-y-3 sm:w-auto">
                <div className="text-[11.5px] font-semibold text-muted-foreground">{t("external.taxSplit")}</div>
                <LegendRow color="#d97706" label={t("external.taxExpense")} value={fmtMoney(expense)} percent={expenseShare} />
                <LegendRow
                  color="hsl(var(--primary))"
                  label={t("external.taxProfit")}
                  value={fmtMoney(profit)}
                  percent={profitShare}
                />
              </div>
            </div>
          </div>
          <CheckPanel checks={packet.checks} />
          {packet.account_summary.length ? <AccountList rows={packet.account_summary} /> : null}
          <div className="mt-5 border-t border-border/40 pt-3 text-[11.5px] leading-relaxed text-muted-foreground">
            {packet.boundary}
          </div>
        </>
      )}
    </PacketCard>
  );
}
