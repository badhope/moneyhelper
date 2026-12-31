import { useCallback, useEffect, useState } from "react";
import { Globe2, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { inputCls, labelCls } from "@/components/ui/field";
import { getFxExposure, type FxExposure } from "@/lib/api";
import { fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function plainAmount(value: number, lang: "zh" | "en"): string {
  return Number(value).toLocaleString(lang === "zh" ? "zh-CN" : "en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function signedMoney(cents: number): string {
  const value = cents / 100;
  const sign = value > 0 ? "+" : "";
  return `${sign}${fmtMoney(value)}`;
}

/** 外币应收敞口与未实现汇兑损益（ERP #24）：只读重估预览，不自动过账。 */
export function FxExposurePanel() {
  const { t, lang } = useI18n();
  const [asOf, setAsOf] = useState(today);
  const [data, setData] = useState<FxExposure | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async (day: string) => {
    setLoading(true);
    setError("");
    try {
      setData(await getFxExposure(day.trim()));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(asOf);
    // 首次只加载默认日期；修改日期由查询按钮触发，避免每次输入日期都打接口
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <Card className="p-[var(--card-pad)]">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-1.5 text-sm font-medium">
            <Globe2 className="h-4 w-4 text-muted-foreground" />
            {t("fx.title")}
          </div>
          <div className="mt-1 text-xs text-muted-foreground">{t("fx.desc")}</div>
        </div>
        <div className="flex items-end gap-2">
          <div>
            <label className={labelCls} htmlFor="fx-asof">{t("fx.asOf")}</label>
            <input
              id="fx-asof"
              type="date"
              className={inputCls}
              value={asOf}
              onChange={(e) => setAsOf(e.target.value)}
            />
          </div>
          <Button size="sm" onClick={() => void load(asOf)} disabled={loading}>
            <RefreshCw className={`mr-1 h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            {t("fx.query")}
          </Button>
        </div>
      </div>

      {error ? <div className="mt-3 rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-700">{error}</div> : null}

      {loading ? (
        <div className="mt-4 h-28 animate-pulse rounded-xl bg-muted/25" />
      ) : data ? (
        <>
          <div className="mt-4 grid gap-2 sm:grid-cols-4">
            <div className="rounded-xl border border-border/60 bg-background/45 px-3 py-2.5">
              <div className="text-[11px] text-muted-foreground">{t("fx.base")}</div>
              <div className="mt-0.5 text-sm font-semibold">{data.base_currency}</div>
            </div>
            <div className="rounded-xl border border-border/60 bg-background/45 px-3 py-2.5">
              <div className="text-[11px] text-muted-foreground">{t("fx.carrying")}</div>
              <div className="mt-0.5 text-sm font-semibold tabular-nums">{fmtMoney(data.totals.carrying_cents / 100)}</div>
            </div>
            <div className="rounded-xl border border-border/60 bg-background/45 px-3 py-2.5">
              <div className="text-[11px] text-muted-foreground">{t("fx.revalued")}</div>
              <div className="mt-0.5 text-sm font-semibold tabular-nums">{fmtMoney(data.totals.revalued_base_cents / 100)}</div>
            </div>
            <div className="rounded-xl border border-border/60 bg-background/45 px-3 py-2.5">
              <div className="text-[11px] text-muted-foreground">{t("fx.unrealized")}</div>
              <div
                className={`mt-0.5 text-sm font-semibold tabular-nums ${
                  data.totals.unrealized_gain_cents >= 0 ? "text-emerald-700 dark:text-emerald-400" : "text-red-700 dark:text-red-400"
                }`}
              >
                {signedMoney(data.totals.unrealized_gain_cents)}
              </div>
            </div>
          </div>

          {data.totals.missing_rate_count > 0 ? (
            <div className="mt-3 rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
              {t("fx.missingRates", { n: data.totals.missing_rate_count })}
            </div>
          ) : null}

          {data.invoices.length === 0 ? (
            <div className="mt-4 rounded-lg border border-dashed border-border/70 px-3 py-5 text-center text-xs text-muted-foreground">
              {t("fx.empty")}
            </div>
          ) : (
            <>
              <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {data.by_currency.map((row) => (
                  <div key={row.currency} className="rounded-xl border border-border/60 p-3">
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-semibold">{row.currency}</span>
                      <span className="text-[11px] text-muted-foreground">
                        {t("fx.invoiceCount", { n: row.invoice_count })}
                      </span>
                    </div>
                    <div className="mt-2 space-y-1 text-xs">
                      <div className="flex justify-between gap-2">
                        <span className="text-muted-foreground">{t("fx.outstandingOrig")}</span>
                        <span className="font-medium tabular-nums">{row.currency} {plainAmount(row.outstanding_orig, lang)}</span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span className="text-muted-foreground">{t("fx.carrying")}</span>
                        <span className="tabular-nums">{fmtMoney(row.carrying)}</span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span className="text-muted-foreground">{t("fx.unrealized")}</span>
                        <span className={`font-medium tabular-nums ${row.unrealized_gain_cents >= 0 ? "text-emerald-700 dark:text-emerald-400" : "text-red-700 dark:text-red-400"}`}>
                          {signedMoney(row.unrealized_gain_cents)}
                        </span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              <div className="mt-4 overflow-x-auto rounded-xl border border-border/60">
                <table className="w-full text-left text-xs">
                  <thead className="bg-muted/30 text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2">{t("fx.colInvoice")}</th>
                      <th className="px-3 py-2">{t("fx.colCustomer")}</th>
                      <th className="px-3 py-2 text-right">{t("fx.colOutstandingOrig")}</th>
                      <th className="px-3 py-2 text-right">{t("fx.colRate")}</th>
                      <th className="px-3 py-2 text-right">{t("fx.colRevalued")}</th>
                      <th className="px-3 py-2 text-right">{t("fx.colGain")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.invoices.map((inv) => (
                      <tr key={inv.invoice_id} className="border-t border-border/40">
                        <td className="px-3 py-2">
                          <div className="font-mono text-[11px]">{inv.invoice_no}</div>
                          <div className="text-[10.5px] text-muted-foreground">{inv.currency} · {inv.status}</div>
                        </td>
                        <td className="px-3 py-2">{inv.customer_name}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{inv.currency} {plainAmount(inv.outstanding_orig, lang)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{inv.as_of_rate ?? "—"}</td>
                        <td className="px-3 py-2 text-right tabular-nums">
                          {inv.revalued_base_cents == null ? "—" : fmtMoney(inv.revalued_base_cents / 100)}
                        </td>
                        <td className={`px-3 py-2 text-right tabular-nums ${(inv.unrealized_gain_cents ?? 0) >= 0 ? "text-emerald-700 dark:text-emerald-400" : "text-red-700 dark:text-red-400"}`}>
                          {inv.unrealized_gain_cents == null ? "—" : signedMoney(inv.unrealized_gain_cents)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}

          <div className="mt-3 border-t border-border/40 pt-2 text-[11px] text-muted-foreground">{t("fx.boundary")}</div>
        </>
      ) : null}
    </Card>
  );
}
