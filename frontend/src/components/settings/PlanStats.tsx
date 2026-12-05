import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type Stats = { days: number; plans: number; steps: number; done: number; rate: number };

/** 计划完成率：只统计真的写过清单的轮次；没数据就不显示，不占位。 */
export function PlanStats() {
  const { t } = useI18n();
  const [s, setS] = useState<Stats | null>(null);

  useEffect(() => {
    void api<Stats>("/api/llm/plan-stats?days=30")
      .then((r) => setS(r.plans ? r : null))
      .catch(() => setS(null));
  }, []);

  if (!s) return null;
  return (
    <p className="mt-1 text-[11px] text-muted-foreground">
      {t("settings.planStatsWindow")} · {s.plans} {t("settings.planStatsPlans")} ·{" "}
      {t("settings.planStatsDone")} {s.done}/{s.steps}（{Math.round(s.rate * 100)}%）
    </p>
  );
}
