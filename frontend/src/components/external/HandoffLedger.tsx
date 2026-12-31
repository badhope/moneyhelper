/** 交接留档台账：留档 → 人工确认已交接的两段路径与哈希一致性校验。 */
import type { ReactNode } from "react";
import {
  Archive,
  ArrowRight,
  Building2,
  CheckCircle2,
  ClipboardList,
  Clock3,
  FileCheck2,
  Handshake,
  Wallet,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { StatusBadge } from "@/components/external/ExternalPacketShared";
import { useI18n } from "@/lib/i18n";
import type { HandoffLedger as HandoffLedgerData, HandoffRecord } from "@/lib/use-external-packets";

function handoffKindLabel(kind: string, t: (key: string) => string): string {
  if (kind === "tax") return t("external.handoffKindTax");
  if (kind === "payment") return t("external.handoffKindPayment");
  if (kind === "consolidation") return t("external.handoffKindConsolidation");
  return kind;
}

function deliveryBadge(record: HandoffRecord, t: (key: string) => string) {
  if (!record.delivery_status) return null;
  const tone = record.delivery_status === "accepted" ? "ok" : record.delivery_status === "failed" ? "danger" : "warn";
  const label =
    record.delivery_status === "accepted"
      ? t("external.deliveryAccepted")
      : record.delivery_status === "failed"
        ? t("external.deliveryFailed")
        : t("external.deliveryPending");
  return (
    <Badge variant={tone} className="gap-1 px-2 py-0.5 text-[10.5px]">
      <ArrowRight className="h-3 w-3" />
      {label}
      {record.delivery_channel ? ` · ${t(`external.channel.${record.delivery_channel}.name`)}` : ""}
    </Badge>
  );
}

function handoffKindVisual(kind: string): { icon: ReactNode; className: string } {
  if (kind === "tax") {
    return { icon: <FileCheck2 className="h-4 w-4" />, className: "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300" };
  }
  if (kind === "payment") {
    return { icon: <Wallet className="h-4 w-4" />, className: "bg-amber-500/14 text-amber-700 dark:text-amber-300" };
  }
  return { icon: <Building2 className="h-4 w-4" />, className: "bg-indigo-500/12 text-indigo-700 dark:text-indigo-300" };
}

function formatTs(value: string): string {
  return value ? value.replace("T", " ").slice(0, 16) : "";
}

function LedgerJourney({ record, t }: { record: HandoffRecord; t: (key: string) => string }) {
  const handed = record.state === "handed_over";
  return (
    <div className="grid min-w-0 gap-2 rounded-2xl border border-border/45 bg-background/45 px-3 py-2.5 sm:flex sm:items-center">
      <div className="flex min-w-0 items-center gap-2">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-amber-500/12 text-amber-700 dark:text-amber-300">
          <Archive className="h-3.5 w-3.5" />
        </span>
        <div className="min-w-0">
          <div className="text-[11.5px] font-medium text-muted-foreground">{t("external.ledgerStepArchive")}</div>
          <div className="truncate text-[12.5px] font-semibold tabular-nums">{formatTs(record.archived_at) || "—"}</div>
        </div>
      </div>
      <div className="hidden min-w-[34px] flex-1 items-center gap-1 sm:flex">
        <div className={`h-[2px] flex-1 rounded-full ${handed ? "bg-emerald-500/55" : "bg-border"}`} />
        <ArrowRight className={`h-3.5 w-3.5 shrink-0 ${handed ? "text-emerald-600 dark:text-emerald-400" : "text-muted-foreground/50"}`} />
      </div>
      <div className="flex min-w-0 items-center gap-2">
        <span
          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${
            handed ? "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300" : "bg-muted/55 text-muted-foreground"
          }`}
        >
          {handed ? <Handshake className="h-3.5 w-3.5" /> : <Clock3 className="h-3.5 w-3.5" />}
        </span>
        <div className="min-w-0">
          <div className="text-[11.5px] font-medium text-muted-foreground">{t("external.ledgerStepHandoff")}</div>
          <div className={`truncate text-[12.5px] font-semibold tabular-nums ${handed ? "text-emerald-700 dark:text-emerald-400" : "text-muted-foreground"}`}>
            {handed ? formatTs(record.handed_at) : t("external.ledgerPending")}
          </div>
        </div>
      </div>
    </div>
  );
}

function LedgerRecordCard({
  record,
  matches,
  acking,
  onAck,
  index,
}: {
  record: HandoffRecord;
  matches: boolean | null;
  acking: boolean;
  onAck: () => void;
  index: number;
}) {
  const { t } = useI18n();
  const visual = handoffKindVisual(record.kind);
  const handed = record.state === "handed_over";
  return (
    <article
      className="animate-fade-in relative overflow-hidden rounded-2xl border border-border/50 bg-card p-4 shadow-xs transition-all duration-300 hover:-translate-y-0.5 hover:border-border hover:shadow-[var(--shadow-soft)] sm:p-5"
      style={{ animationDelay: `${index * 45}ms` }}
    >
      <div className={`absolute inset-y-0 left-0 w-1 ${handed ? "bg-emerald-500/60" : "bg-amber-500/55"}`} aria-hidden />
      <div className="flex flex-wrap items-start justify-between gap-3 pl-1">
        <div className="flex min-w-0 items-start gap-3">
          <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${visual.className}`}>{visual.icon}</div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[15.5px] font-semibold">{handoffKindLabel(record.kind, t)}</span>
              <StatusBadge status={record.state} t={t} />
              {deliveryBadge(record, t)}
              <span className="rounded-lg bg-muted/45 px-2 py-0.5 text-[11px] text-muted-foreground">{record.period}</span>
            </div>
            <div className="mt-1 break-all font-mono text-[12px] text-muted-foreground">{record.packet_id}</div>
          </div>
        </div>
        {handed ? (
          <span className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-emerald-500/10 px-3 text-[12px] font-semibold text-emerald-700 dark:text-emerald-300">
            <CheckCircle2 className="h-4 w-4" />
            {formatTs(record.handed_at)}
          </span>
        ) : (
          <Button size="sm" variant="outline" onClick={onAck} disabled={acking} className="h-9 rounded-xl px-3.5 text-[13px]">
            {acking ? t("external.handoffAcking") : t("external.handoffAck")}
          </Button>
        )}
      </div>

      <div className="mt-4 grid gap-3 pl-1 md:grid-cols-[minmax(0,1fr)_340px] 2xl:grid-cols-1">
        <div className="min-w-0 space-y-3">
          {record.note ? (
            <div>
              <div className="text-[11.5px] font-medium text-muted-foreground">{t("external.ledgerNote")}</div>
              <div className="mt-0.5 text-[13px] leading-relaxed">{record.note}</div>
            </div>
          ) : null}
          <div>
            <div className="text-[11.5px] font-medium text-muted-foreground">{t("external.ledgerHash")}</div>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <code className="break-all font-mono text-[12px] text-muted-foreground">{record.source_hash || "—"}</code>
              {matches === null ? null : (
                <Badge variant={matches ? "ok" : "danger"} className="px-2 py-0.5 text-[10.5px]">
                  {matches ? t("external.hashMatched") : t("external.hashMismatch")}
                </Badge>
              )}
            </div>
          </div>
          {handed && record.handed_note && record.handed_note !== record.note ? (
            <div className="rounded-xl bg-emerald-500/6 px-3 py-2 text-[12px] text-emerald-800 dark:text-emerald-300">
              <span className="font-medium">{t("external.ledgerNote")}</span> · {record.handed_note}
            </div>
          ) : null}
        </div>
        <LedgerJourney record={record} t={t} />
      </div>
    </article>
  );
}

export function HandoffLedger({
  data,
  loading,
  error,
  note,
  onNote,
  onAck,
  ackPendingId,
  flash,
  hashes,
}: {
  data?: HandoffLedgerData;
  loading: boolean;
  error: unknown;
  note: string;
  onNote: (value: string) => void;
  onAck: (packetId: string) => void;
  ackPendingId?: string;
  flash: { tone: "ok" | "danger"; text: string } | null;
  hashes: Record<string, string>;
}) {
  const { t } = useI18n();
  const records = data?.records ?? [];
  return (
    <Card className="rounded-[24px] border-border/60 p-4 shadow-[var(--shadow-soft)] sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-primary/10 text-primary">
            <ClipboardList className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-[18px] font-bold tracking-tight sm:text-[19px]">{t("external.ledgerTitle")}</h2>
              {data ? (
                <>
                  <Badge variant="muted" className="px-2.5 py-1 text-[11.5px]">
                    {t("external.handoffTotal")} {data.total}
                  </Badge>
                  <Badge variant="warn" className="px-2.5 py-1 text-[11.5px]">
                    {t("external.handoffArchived")} {data.archived_count}
                  </Badge>
                  <Badge variant="ok" className="px-2.5 py-1 text-[11.5px]">
                    {t("external.handoffHanded")} {data.handed_count}
                  </Badge>
                </>
              ) : null}
            </div>
            <p className="mt-1 max-w-3xl text-[12.5px] leading-relaxed text-muted-foreground">{t("external.ledgerHint")}</p>
          </div>
        </div>
        <label className="flex w-full flex-wrap items-center gap-2 text-[12px] text-muted-foreground sm:w-auto">
          <span className="font-medium text-foreground">{t("external.handoffNote")}</span>
          <input
            className="h-10 w-full rounded-xl border border-border/70 bg-background px-3 text-[13px] text-foreground outline-none transition-colors placeholder:text-muted-foreground/70 focus:border-primary sm:w-64"
            value={note}
            maxLength={120}
            placeholder={t("external.handoffNotePlaceholder")}
            onChange={(event) => onNote(event.target.value)}
          />
        </label>
      </div>

      {flash ? (
        <div
          className={
            "mt-4 flex items-start gap-2 rounded-xl px-3 py-2.5 text-[12px] " +
            (flash.tone === "ok"
              ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "bg-red-500/10 text-red-700 dark:text-red-300")
          }
        >
          {flash.tone === "ok" ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0" />}
          <span>{flash.text}</span>
        </div>
      ) : null}

      {loading ? (
        <div className="mt-5 grid gap-3">
          <div className="h-28 animate-pulse rounded-2xl bg-muted/25" />
          <div className="h-28 animate-pulse rounded-2xl bg-muted/25" />
        </div>
      ) : error ? (
        <div className="mt-5 rounded-xl bg-red-500/8 px-3 py-3 text-[12.5px] text-down">{t("external.loadFailed")}</div>
      ) : records.length === 0 ? (
        <div className="mt-5">
          <EmptyState mode="compact" text={t("external.ledgerEmpty")} />
        </div>
      ) : (
        <div className="mt-5 grid gap-3 2xl:grid-cols-2">
          {records.map((record, index) => {
            const currentHash = hashes[record.packet_id];
            const matches = currentHash ? currentHash === record.source_hash : null;
            return (
              <LedgerRecordCard
                key={record.packet_id}
                record={record}
                matches={matches}
                acking={ackPendingId === record.packet_id}
                onAck={() => onAck(record.packet_id)}
                index={index}
              />
            );
          })}
        </div>
      )}

      <div className="mt-4 border-t border-border/40 pt-3 text-[11.5px] leading-relaxed text-muted-foreground">
        {data?.boundary ?? t("external.boundaryText")}
      </div>
    </Card>
  );
}
