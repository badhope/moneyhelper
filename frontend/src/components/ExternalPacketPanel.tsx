/** 外部协同前置包（4.21.1）：税务核对、付款草稿、合并审计，附交接留档台账。
 *  这一版把原来的密排表格改成可读的检查项、科目卡、付款时间线与交接路径；
 *  只导出，不代执行。 */
import { useEffect, useMemo, useState } from "react";
import { Archive, BadgeCheck, Files, Handshake, Landmark, ShieldCheck, UserCheck } from "lucide-react";
import { Card } from "@/components/ui/card";
import { ExternalDeliveryCenter } from "@/components/ExternalDeliveryCenter";
import { OverviewMetric } from "@/components/external/ExternalVisuals";
import { BoundaryNote, HeroProgress } from "@/components/external/ExternalPacketShared";
import { ConsolidationCard } from "@/components/external/ConsolidationCard";
import { HandoffLedger } from "@/components/external/HandoffLedger";
import { PaymentCard } from "@/components/external/PaymentCard";
import { TaxCard } from "@/components/external/TaxCard";
import { useI18n } from "@/lib/i18n";
import { useConsolidationGroups } from "@/lib/use-consolidation";
import {
  useAckHandoff,
  useArchiveHandoff,
  useConsolidationPacket,
  useHandoffLedger,
  usePaymentPacket,
  useTaxPacket,
  type HandoffRecord,
} from "@/lib/use-external-packets";
import { usePlanPeriods } from "@/lib/use-enterprise-plan";

export function ExternalPacketPanel() {
  const { t } = useI18n();
  const periods = usePlanPeriods();
  const groupsQuery = useConsolidationGroups();
  const [period, setPeriod] = useState("");
  const [groupId, setGroupId] = useState("");

  const groupOptions = useMemo(
    () => (groupsQuery.data?.groups ?? []).map((group) => ({ id: String(group.id), name: String(group.name) })),
    [groupsQuery.data],
  );

  useEffect(() => {
    if (period) return;
    const latest = periods.data?.periods?.[0];
    if (latest) setPeriod(latest);
  }, [period, periods.data]);

  useEffect(() => {
    if (!groupId && groupOptions.length) setGroupId(groupOptions[0].id);
  }, [groupId, groupOptions]);

  const tax = useTaxPacket(period);
  const payment = usePaymentPacket(period);
  const consolidation = useConsolidationPacket(groupId || null, period);
  const ledger = useHandoffLedger(50);
  const archive = useArchiveHandoff();
  const ack = useAckHandoff();
  const [note, setNote] = useState("");
  const [flash, setFlash] = useState<{ tone: "ok" | "danger"; text: string } | null>(null);

  const recordsByPacket = useMemo(() => {
    const map = new Map<string, HandoffRecord>();
    for (const record of ledger.data?.records ?? []) map.set(record.packet_id, record);
    return map;
  }, [ledger.data]);

  const currentHashes: Record<string, string> = {};
  if (tax.data?.source_hash) currentHashes[tax.data.packet_id] = tax.data.source_hash;
  if (payment.data?.source_hash) currentHashes[payment.data.packet_id] = payment.data.source_hash;
  if (consolidation.data?.source_hash) currentHashes[consolidation.data.packet_id] = consolidation.data.source_hash;

  const currentPackets = [tax.data, payment.data, consolidation.data].filter(Boolean);
  const allChecks = [tax.data?.checks ?? [], payment.data?.checks ?? [], consolidation.data?.checks ?? []].flat();
  const checksPassed = allChecks.filter((check) => check.status === "ok").length;
  const currentRecords = currentPackets
    .map((packet) => (packet ? recordsByPacket.get(packet.packet_id) : undefined))
    .filter((record): record is HandoffRecord => Boolean(record));
  const archivedCount = currentRecords.length;
  const handedCount = currentRecords.filter((record) => record.state === "handed_over").length;
  const packetCount = currentPackets.length;
  const attention = allChecks.length - checksPassed;

  function archivePacket(kind: HandoffRecord["kind"], packetId?: string, group?: string) {
    if (!packetId) return;
    setFlash(null);
    archive.mutate(
      { kind, period, group_id: group, note },
      {
        onSuccess: (result) =>
          setFlash({
            tone: "ok",
            text: result.created ? t("external.archiveDone") : t("external.archivedBadge"),
          }),
        onError: (error: Error) =>
          setFlash({ tone: "danger", text: `${t("external.handoffFailed")}：${error.message}` }),
      },
    );
  }

  function acknowledge(packetId: string) {
    setFlash(null);
    ack.mutate(
      { packet_id: packetId, note },
      {
        onSuccess: () => setFlash({ tone: "ok", text: t("external.handoffAckDone") }),
        onError: (error: Error) =>
          setFlash({ tone: "danger", text: `${t("external.handoffFailed")}：${error.message}` }),
      },
    );
  }

  return (
    <div className="view-enter grid gap-4">
      <Card className="relative overflow-hidden rounded-[28px] border-border/60 p-5 shadow-[var(--shadow-soft)] sm:p-7">
        <div
          className="pointer-events-none absolute inset-0"
          style={{
            backgroundImage:
              "radial-gradient(110% 130% at 100% -10%, hsl(var(--primary) / 0.14), transparent 46%), radial-gradient(90% 100% at 0% 0%, hsl(var(--brand-gold) / 0.10), transparent 52%)",
          }}
        />
        <div className="pointer-events-none absolute -right-20 -top-24 h-64 w-64 rounded-full border border-primary/10 bg-primary/5 blur-2xl" />
        <div className="relative flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-primary/85">
              <Landmark className="h-4 w-4" />
              {t("external.heroKicker")}
            </div>
            <h1 className="mt-2 text-[25px] font-bold leading-tight tracking-tight sm:text-[30px]">{t("external.title")}</h1>
            <p className="mt-2 max-w-3xl text-[13px] leading-relaxed text-muted-foreground sm:text-[13.5px]">
              {t("external.subtitle")}
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-primary/18 bg-primary/8 px-2.5 py-1 text-[11.5px] font-medium text-primary">
                <ShieldCheck className="h-3.5 w-3.5" />
                {t("external.heroReadOnly")}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-border/60 bg-background/55 px-2.5 py-1 text-[11.5px] text-muted-foreground">
                <UserCheck className="h-3.5 w-3.5" />
                {t("external.heroHuman")}
              </span>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex h-11 items-center gap-2 rounded-2xl border border-border/70 bg-background/65 px-3 backdrop-blur-sm">
              <span className="text-[11.5px] font-medium text-muted-foreground">{t("external.currentPeriod")}</span>
              <select
                className="min-w-[96px] bg-transparent text-[14px] font-semibold text-foreground outline-none"
                value={period}
                onChange={(event) => setPeriod(event.target.value)}
                aria-label={t("external.period")}
              >
                {(periods.data?.periods ?? []).map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </label>
            <div className="hidden sm:block">
              <HeroProgress handed={handedCount} total={packetCount} />
            </div>
          </div>
        </div>

        <div className="relative mt-5 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          <OverviewMetric
            icon={<Files className="h-4 w-4" />}
            label={t("external.overviewPacks")}
            value={packetCount ? String(packetCount) : "—"}
            hint={t("external.overviewPacksHint")}
            accent="primary"
            progress={packetCount ? 100 : 0}
          />
          <OverviewMetric
            icon={<BadgeCheck className="h-4 w-4" />}
            label={t("external.overviewChecks")}
            value={allChecks.length ? `${checksPassed}/${allChecks.length}` : "—"}
            hint={attention === 0 ? t("external.overviewChecksAll") : t("external.overviewChecksHint", { n: attention })}
            accent={attention === 0 ? "emerald" : "amber"}
            progress={allChecks.length ? (checksPassed / allChecks.length) * 100 : 0}
          />
          <OverviewMetric
            icon={<Archive className="h-4 w-4" />}
            label={t("external.overviewArchived")}
            value={String(archivedCount)}
            hint={t("external.overviewArchivedHint", { n: handedCount })}
            accent="amber"
            progress={packetCount ? (archivedCount / packetCount) * 100 : 0}
          />
          <OverviewMetric
            icon={<Handshake className="h-4 w-4" />}
            label={t("external.overviewHanded")}
            value={String(handedCount)}
            hint={t("external.overviewHandedHint", { n: ledger.data?.total ?? 0 })}
            accent="emerald"
            progress={packetCount ? (handedCount / packetCount) * 100 : 0}
          />
        </div>
      </Card>

      <BoundaryNote />

      <ExternalDeliveryCenter
        period={period}
        groupId={groupId}
        packets={[
          { kind: "tax", packetId: tax.data?.packet_id ?? "", status: tax.data?.status ?? "missing" },
          { kind: "payment", packetId: payment.data?.packet_id ?? "", status: payment.data?.status ?? "missing" },
          {
            kind: "consolidation",
            packetId: consolidation.data?.packet_id ?? "",
            status: consolidation.data?.status ?? "missing",
          },
        ]}
      />

      <TaxCard
        packet={tax.data}
        loading={tax.isLoading}
        error={tax.error}
        handoff={tax.data ? recordsByPacket.get(tax.data.packet_id) : undefined}
        archivePending={archive.isPending && archive.variables?.kind === "tax"}
        onArchive={() => archivePacket("tax", tax.data?.packet_id)}
      />
      <PaymentCard
        packet={payment.data}
        loading={payment.isLoading}
        error={payment.error}
        handoff={payment.data ? recordsByPacket.get(payment.data.packet_id) : undefined}
        archivePending={archive.isPending && archive.variables?.kind === "payment"}
        onArchive={() => archivePacket("payment", payment.data?.packet_id)}
      />
      <ConsolidationCard
        packet={consolidation.data}
        loading={consolidation.isLoading}
        error={consolidation.error}
        groups={groupOptions}
        groupId={groupId}
        onGroup={setGroupId}
        handoff={consolidation.data ? recordsByPacket.get(consolidation.data.packet_id) : undefined}
        archivePending={archive.isPending && archive.variables?.kind === "consolidation"}
        onArchive={() => archivePacket("consolidation", consolidation.data?.packet_id, groupId)}
      />
      <HandoffLedger
        data={ledger.data}
        loading={ledger.isLoading}
        error={ledger.error}
        note={note}
        onNote={setNote}
        onAck={acknowledge}
        ackPendingId={ack.isPending ? ack.variables?.packet_id : undefined}
        flash={flash}
        hashes={currentHashes}
      />
    </div>
  );
}
