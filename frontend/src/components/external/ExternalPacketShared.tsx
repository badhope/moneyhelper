/** 外部前置包公共小件：下载、状态徽标、留档按钮、边界说明、检查面板、资料包卡片与进度环。 */
import type { ReactNode } from "react";
import { Archive, CheckCircle2, Clock3, ListChecks, ShieldAlert, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { BlockHeading, DonutRing, ProgressLine } from "@/components/external/ExternalVisuals";
import { useI18n } from "@/lib/i18n";
import type {
  ExternalCheck,
  HandoffRecord,
  PaymentPacket,
} from "@/lib/use-external-packets";

function downloadBlob(content: string, filename: string, mime: string) {
  const url = URL.createObjectURL(new Blob([content], { type: mime }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function downloadJson(packet: unknown, filename: string) {
  downloadBlob(JSON.stringify(packet, null, 2), filename, "application/json;charset=utf-8");
}

function csvCell(value: unknown): string {
  const text = String(value ?? "");
  return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

export function downloadPaymentCsv(packet: PaymentPacket) {
  const header = ["seq", "expected_date", "account_code", "counterparty", "amount", "certainty", "note"];
  const lines = packet.instructions.map((row) =>
    [row.seq, row.expected_date, row.account_code, row.counterparty, row.amount, row.certainty, row.note]
      .map(csvCell)
      .join(","),
  );
  downloadBlob(`\ufeff${[header.join(","), ...lines].join("\n")}`, `${packet.packet_id}.csv`, "text/csv;charset=utf-8");
}

function statusTone(status: string): "ok" | "warn" | "danger" | "muted" {
  if (status === "ready" || status === "ok" || status === "handed_over") return "ok";
  if (status === "archived") return "warn";
  if (status === "error" || status === "blocked") return "danger";
  if (status === "review" || status === "manual") return "warn";
  return "muted";
}

export function StatusBadge({ status, t }: { status: string; t: (key: string, vars?: Record<string, string | number>) => string }) {
  return (
    <Badge variant={statusTone(status)} className="px-2.5 py-1 text-[11.5px]">
      {t(`external.status.${status}`)}
    </Badge>
  );
}

export function ArchiveButton({
  record,
  pending,
  onArchive,
}: {
  record?: HandoffRecord;
  pending: boolean;
  onArchive: () => void;
}) {
  const { t } = useI18n();
  if (record) {
    return (
      <Badge variant={record.state === "handed_over" ? "ok" : "warn"} className="h-9 gap-1.5 px-3 text-[12.5px]">
        {record.state === "handed_over" ? <CheckCircle2 className="h-4 w-4" /> : <Archive className="h-4 w-4" />}
        {t(`external.status.${record.state}`)}
      </Badge>
    );
  }
  return (
    <Button
      size="sm"
      variant="secondary"
      onClick={onArchive}
      disabled={pending}
      className="h-9 rounded-xl px-3.5 text-[13px] shadow-sm"
    >
      <Archive className="h-4 w-4" />
      {pending ? t("external.archiving") : t("external.archive")}
    </Button>
  );
}

export function BoundaryNote() {
  const { t } = useI18n();
  return (
    <div className="flex items-start gap-3 rounded-2xl border border-amber-500/20 bg-gradient-to-r from-amber-500/8 to-transparent px-4 py-3.5 text-[12.5px] leading-relaxed text-amber-800 dark:text-amber-200">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-amber-500/15">
        <ShieldAlert className="h-4 w-4" />
      </div>
      <div>
        <div className="font-semibold">{t("external.boundaryTitle")}</div>
        <div className="mt-1 text-amber-700/85 dark:text-amber-300/80">{t("external.boundaryText")}</div>
      </div>
    </div>
  );
}

function CheckIcon({ status }: { status: ExternalCheck["status"] }) {
  if (status === "ok") return <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />;
  if (status === "error" || status === "blocked") return <XCircle className="h-4 w-4 text-red-600 dark:text-red-400" />;
  return <Clock3 className="h-4 w-4 text-amber-600 dark:text-amber-400" />;
}

export function CheckPanel({ checks }: { checks: ExternalCheck[] }) {
  const { t } = useI18n();
  const passed = checks.filter((check) => check.status === "ok").length;
  return (
    <div className="mt-6">
      <BlockHeading
        icon={<ListChecks className="h-4 w-4" />}
        title={t("external.taxChecks")}
        hint={t("external.checkHint")}
        aside={
          <div className="text-[12px] font-semibold text-muted-foreground">
            {t("external.checkPassed", { ok: passed, total: checks.length })}
          </div>
        }
      />
      <ProgressLine
        value={checks.length ? (passed / checks.length) * 100 : 0}
        tone={passed === checks.length ? "emerald" : "amber"}
        className="mt-2.5"
      />
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        {checks.map((check) => (
          <div
            key={check.id}
            className="flex items-start gap-2.5 rounded-xl border border-border/45 bg-background/45 px-3 py-2.5 transition-colors hover:border-border"
          >
            <span className="mt-0.5 shrink-0">
              <CheckIcon status={check.status} />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-[11px] font-medium text-muted-foreground">{check.id}</span>
                <StatusBadge status={check.status} t={t} />
              </div>
              <div className="mt-1 text-[12px] leading-relaxed text-muted-foreground">{check.detail}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function PacketCard({
  icon,
  title,
  hint,
  status,
  action,
  accent,
  iconClass,
  children,
}: {
  icon: ReactNode;
  title: string;
  hint: string;
  status?: string;
  action: ReactNode;
  accent: string;
  iconClass: string;
  children: ReactNode;
}) {
  const { t } = useI18n();
  return (
    <Card className="relative overflow-hidden rounded-[24px] border-border/60 bg-card p-0 shadow-[var(--shadow-soft)] transition-shadow duration-300 hover:shadow-[var(--shadow-lift)]">
      <div className="h-[5px] w-full" style={{ background: `linear-gradient(90deg, ${accent}, ${accent}22 45%, transparent)` }} />
      <div className="p-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl ${iconClass}`}>{icon}</div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-[18px] font-bold tracking-tight sm:text-[19px]">{title}</h2>
                {status ? <StatusBadge status={status} t={t} /> : null}
              </div>
              <p className="mt-1 max-w-2xl text-[12.5px] leading-relaxed text-muted-foreground">{hint}</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">{action}</div>
        </div>
        {children}
      </div>
    </Card>
  );
}

export function certaintyLabel(certainty: string, t: (key: string) => string): string {
  if (certainty === "high") return t("external.certainty.high");
  if (certainty === "low") return t("external.certainty.low");
  return t("external.certainty.medium");
}

export function HeroProgress({ handed, total }: { handed: number; total: number }) {
  const { t } = useI18n();
  const percent = total > 0 ? Math.round((handed / total) * 100) : 0;
  return (
    <div className="flex items-center gap-3">
      <DonutRing
        size={92}
        thickness={8}
        ariaLabel={t("external.heroProgress")}
        segments={[
          { value: handed, color: "hsl(var(--primary))" },
          { value: Math.max(total - handed, 0), color: "hsl(var(--border))" },
        ]}
        center={
          <>
            <span className="text-[19px] font-bold tabular-nums">{percent}%</span>
            <span className="mt-0.5 text-[9.5px] text-muted-foreground">{t("external.heroHandedShort")}</span>
          </>
        }
      />
      <div className="max-w-[130px]">
        <div className="text-[12px] font-semibold">{t("external.heroProgress")}</div>
        <div className="mt-1 text-[11.5px] leading-relaxed text-muted-foreground">
          {t("external.heroProgressHint", { done: handed, total })}
        </div>
      </div>
    </div>
  );
}
