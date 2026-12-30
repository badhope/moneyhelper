import { useState } from "react";
import { CheckCircle2, FileBarChart2, LineChart, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { getGlIntegrity, type GlIntegrity } from "@/lib/api/gl";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/**
 * 报表入口（C2-04，对标 Frappe Books 的报表分层）：
 * 把原来散在几个页签里的报表入口收拢成一个「报表」页签，按三类分组：
 *   总账类（试算平衡 / 凭证借贷校验）→ 留在本页切页签或原地校验；
 *   财务报表类（资产负债表 / 利润表 / 现金流量表）→ 跳到同工作区的「财务报表」；
 *   分析类（月度复盘 / 公司财税）→ 跳到对应页签。
 */
export interface ReportHubProps {
  onGoGlTab: (tab: "trial") => void;
  onGoWorkspaceTab: (tab: string) => void;
  /** 测试可注入；默认调用 /api/gl/integrity */
  checkIntegrity?: () => Promise<GlIntegrity>;
}

export function ReportHub({ onGoGlTab, onGoWorkspaceTab, checkIntegrity }: ReportHubProps) {
  const { t } = useI18n();
  const [integrity, setIntegrity] = useState<GlIntegrity | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const runCheck = async () => {
    setBusy(true);
    setFailed(false);
    try {
      const fn = checkIntegrity ?? getGlIntegrity;
      setIntegrity(await fn());
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  const itemCls =
    "flex flex-col items-start gap-1 rounded-xl border border-border/70 p-3 text-left transition-colors hover:border-primary/40";

  return (
    <div className="space-y-3">
      <Card className="p-[var(--card-pad)]">
        <div className="text-sm font-medium">{t("gl.tabReports")}</div>
        <div className="mt-1 text-xs text-muted-foreground">{t("rpt.intro")}</div>
      </Card>

      <Card className="p-[var(--card-pad)]">
        <div className="mb-2 flex items-center gap-1.5 text-sm font-medium">
          <ShieldCheck className="h-4 w-4 text-muted-foreground" />
          {t("rpt.groupLedger")}
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          <button type="button" className={itemCls} onClick={() => onGoGlTab("trial")}>
            <span className="text-sm font-medium">{t("gl.trialBalance")}</span>
            <span className="text-xs text-muted-foreground">{t("rpt.trialDesc")}</span>
          </button>
          <div className={cn(itemCls, "cursor-default")}>
            <span className="text-sm font-medium">{t("rpt.integrity")}</span>
            <span className="text-xs text-muted-foreground">{t("rpt.integrityDesc")}</span>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <Button size="sm" variant="outline" onClick={() => void runCheck()} disabled={busy}>
                {busy ? t("rpt.checking") : t("rpt.checkNow")}
              </Button>
              {failed && (
                <span className="text-xs text-red-600">{t("rpt.integrityError")}</span>
              )}
              {integrity && (
                <span
                  className={cn(
                    "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px]",
                    integrity.ok
                      ? "border-emerald-500/40 text-emerald-700"
                      : "border-red-500/40 text-red-700",
                  )}
                >
                  <CheckCircle2 className="h-3 w-3" />
                  {integrity.ok
                    ? t("rpt.integrityOk", { n: String(integrity.posted_entries) })
                    : t("rpt.integrityBad", { n: String(integrity.unbalanced_count) })}
                </span>
              )}
            </div>
          </div>
        </div>
      </Card>

      <Card className="p-[var(--card-pad)]">
        <div className="mb-2 flex items-center gap-1.5 text-sm font-medium">
          <FileBarChart2 className="h-4 w-4 text-muted-foreground" />
          {t("rpt.groupStatements")}
        </div>
        <div className="grid gap-2 sm:grid-cols-3">
          {(["balanceSheet", "incomeStatement", "cashFlow"] as const).map((k) => (
            <button
              key={k}
              type="button"
              className={itemCls}
              onClick={() => onGoWorkspaceTab("statements")}
            >
              <span className="text-sm font-medium">{t(`rpt.${k}`)}</span>
              <span className="text-xs text-muted-foreground">{t("rpt.gotoStatements")}</span>
            </button>
          ))}
        </div>
      </Card>

      <Card className="p-[var(--card-pad)]">
        <div className="mb-2 flex items-center gap-1.5 text-sm font-medium">
          <LineChart className="h-4 w-4 text-muted-foreground" />
          {t("rpt.groupAnalysis")}
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          <button type="button" className={itemCls} onClick={() => onGoWorkspaceTab("review")}>
            <span className="text-sm font-medium">{t("rpt.monthlyReview")}</span>
            <span className="text-xs text-muted-foreground">{t("rpt.monthlyReviewDesc")}</span>
          </button>
          <button type="button" className={itemCls} onClick={() => onGoWorkspaceTab("tax")}>
            <span className="text-sm font-medium">{t("rpt.tax")}</span>
            <span className="text-xs text-muted-foreground">{t("rpt.taxDesc")}</span>
          </button>
        </div>
      </Card>
    </div>
  );
}
