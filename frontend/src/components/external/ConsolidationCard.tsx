/** 合并审计前置包卡片。 */
import { Building2, Download, Link2, ShieldAlert, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { ProgressLine, ScaleRow } from "@/components/external/ExternalVisuals";
import {
  ArchiveButton,
  CheckPanel,
  PacketCard,
  downloadJson,
} from "@/components/external/ExternalPacketShared";
import { fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import type { ConsolidationPacket, HandoffRecord } from "@/lib/use-external-packets";

function EntityCard({ entity }: { entity: ConsolidationPacket["entities"][number] }) {
  const { t } = useI18n();
  return (
    <div className="rounded-2xl border border-border/45 bg-background/40 p-3.5 transition-all hover:-translate-y-0.5 hover:border-border hover:shadow-[var(--shadow-soft)]">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 text-[13px] font-semibold">{entity.name || `#${entity.tenant_id}`}</div>
        <Badge variant={entity.status === "ok" ? "ok" : "warn"} className="shrink-0 px-2 py-0.5 text-[10.5px]">
          {t(`external.status.${entity.status === "ok" ? "ok" : "review"}`)}
        </Badge>
      </div>
      <div className="mt-2 flex items-end justify-between gap-2">
        <div>
          <div className="text-[25px] font-bold leading-none tabular-nums">{entity.ownership_pct}%</div>
          <div className="mt-1 text-[10.5px] text-muted-foreground">{t("external.consolidationOwnership")}</div>
        </div>
        <div className="flex flex-col items-end gap-1">
          <Badge variant="muted" className="px-2 py-0.5 font-mono text-[10px]">
            {entity.method}
          </Badge>
          <Badge variant={entity.included ? "ok" : "muted"} className="px-2 py-0.5 text-[10.5px]">
            {entity.included ? t("external.consolidationIncluded") : t("external.consolidationExcluded")}
          </Badge>
        </div>
      </div>
      <ProgressLine value={entity.ownership_pct} tone={entity.included ? "indigo" : "amber"} className="mt-3" />
    </div>
  );
}

export function ConsolidationCard({
  packet,
  loading,
  error,
  groups,
  groupId,
  onGroup,
  handoff,
  archivePending,
  onArchive,
}: {
  packet?: ConsolidationPacket;
  loading: boolean;
  error: unknown;
  groups: { id: string; name: string }[];
  groupId: string;
  onGroup: (value: string) => void;
  handoff?: HandoffRecord;
  archivePending: boolean;
  onArchive: () => void;
}) {
  const { t } = useI18n();
  const revenue = Number(packet?.summary.consolidated?.revenue ?? 0);
  const profit = Number(packet?.summary.consolidated?.net_profit ?? 0);
  const assets = Number(packet?.summary.consolidated?.total_assets ?? 0);
  const scale = Math.max(revenue, assets, profit, 1);
  return (
    <PacketCard
      icon={<Building2 className="h-5 w-5" />}
      iconClass="bg-indigo-500/12 text-indigo-700 dark:text-indigo-300"
      accent="#6366f1"
      title={t("external.consolidationTitle")}
      hint={t("external.consolidationHint")}
      status={packet?.status}
      action={
        <>
          <ArchiveButton record={handoff} pending={archivePending} onArchive={onArchive} />
          <select
            className="h-9 rounded-xl border border-border/70 bg-background px-3 text-[13px] font-medium text-foreground outline-none transition-colors focus:border-primary"
            value={groupId}
            onChange={(event) => onGroup(event.target.value)}
            aria-label={t("external.group")}
          >
            {groups.map((group) => (
              <option key={group.id} value={group.id}>
                {group.name}
              </option>
            ))}
          </select>
          <Button
            size="sm"
            variant="outline"
            onClick={() => packet && downloadJson(packet, `${packet.packet_id}.json`)}
            disabled={!packet}
            className="h-9 rounded-xl px-3.5 text-[13px]"
          >
            <Download className="h-4 w-4" />
            {t("external.downloadAudit")}
          </Button>
        </>
      }
    >
      {groups.length === 0 ? (
        <div className="mt-5">
          <EmptyState mode="compact" text={t("external.groupEmpty")} />
        </div>
      ) : loading ? (
        <div className="mt-5 h-64 animate-pulse rounded-2xl bg-muted/25" />
      ) : error || !packet ? (
        <div className="mt-5 rounded-xl bg-red-500/8 px-3 py-3 text-[12.5px] text-down">{t("external.loadFailed")}</div>
      ) : (
        <>
          <div className="mt-5 grid gap-4 rounded-[22px] border border-border/50 bg-gradient-to-br from-indigo-500/7 via-background/40 to-transparent p-4 sm:p-5 lg:grid-cols-[0.92fr_1.08fr]">
            <div className="rounded-2xl border border-border/40 bg-background/45 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-[13px] font-semibold">{packet.group.name || packet.group.id}</div>
                <Badge variant="muted" className="px-2.5 py-1 text-[11px]">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {t("external.auditNotLegal")}
                </Badge>
              </div>
              <div className="mt-3 space-y-1">
                <ScaleRow label={t("external.consolidationRevenue")} value={fmtMoney(revenue)} ratio={100} color="hsl(var(--primary))" />
                <ScaleRow
                  label={t("external.consolidationProfit")}
                  value={fmtMoney(profit)}
                  ratio={(profit / scale) * 100}
                  color="#6366f1"
                  hint={revenue > 0 ? `${t("external.taxMargin")} ${Math.round((profit / revenue) * 100)}%` : undefined}
                />
                <ScaleRow
                  label={t("external.consolidationAssets")}
                  value={fmtMoney(assets)}
                  ratio={(assets / scale) * 100}
                  color="#f59e0b"
                />
              </div>
            </div>
            <div>
              <div className="flex flex-wrap items-end justify-between gap-2">
                <div>
                  <div className="text-[13px] font-semibold">{t("external.consolidationEntities")}</div>
                  <div className="mt-0.5 text-[11px] text-muted-foreground">{t("external.consolidationEntitiesHint")}</div>
                </div>
                <span className="text-[11.5px] text-muted-foreground">
                  {packet.entities.filter((entity) => entity.included).length} / {packet.entities.length}
                </span>
              </div>
              <div className="mt-2.5 grid gap-2 sm:grid-cols-2">
                {packet.entities.map((entity) => (
                  <EntityCard key={entity.tenant_id} entity={entity} />
                ))}
              </div>
            </div>
          </div>

          <div className="mt-3 flex items-start gap-2 rounded-xl border border-border/45 bg-muted/15 px-3 py-2.5 text-[11.5px] text-muted-foreground">
            <Link2 className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600 dark:text-indigo-400" />
            <span className="shrink-0 font-medium text-foreground">{t("external.consolidationHash")}</span>
            <code className="break-all font-mono">{packet.source_hash}</code>
          </div>
          <CheckPanel checks={packet.checks} />
          {(packet.warnings ?? []).map((warning) => (
            <div
              key={warning}
              className="mt-2 flex items-start gap-2 rounded-xl bg-amber-500/10 px-3 py-2.5 text-[12px] text-amber-700 dark:text-amber-300"
            >
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{warning}</span>
            </div>
          ))}
          <div className="mt-4 text-[11.5px] leading-relaxed text-muted-foreground">{packet.boundary}</div>
        </>
      )}
    </PacketCard>
  );
}
