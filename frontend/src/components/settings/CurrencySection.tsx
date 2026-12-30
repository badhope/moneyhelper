import { useCallback, useEffect, useState } from "react";
import { Coins, RefreshCw, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { useToast } from "@/lib/toast";
import { useI18n } from "@/lib/i18n";
import { Section, inputCls, labelCls } from "./shared";

type Currency = { code: string; name: string; symbol: string; minor_unit: number };
type Rate = {
  id: number;
  base: string;
  quote: string;
  rate: number;
  date: string;
  source: string;
};
type Overview = { base: string; currencies: Currency[]; latest_rates: Rate[]; rates: Rate[] };

/**
 * 多币种与汇率（对标 Firefly III currencies / exchange_rates）。
 * 基准币种决定报表口径（流水 amount 恒为基准币金额）；切换基准币会按历史日期汇率
 * 重算全部流水，缺任何一条汇率后端会 409 并列出缺哪几条（不会静默按 1:1 算）。
 */
export function CurrencySection() {
  const { t } = useI18n();
  const { toast } = useToast();
  const [ov, setOv] = useState<Overview | null>(null);
  const [busy, setBusy] = useState(false);
  const [baseDraft, setBaseDraft] = useState("CNY");
  const [rBase, setRBase] = useState("USD");
  const [rQuote, setRQuote] = useState("CNY");
  const [rRate, setRRate] = useState("");
  const [rDate, setRDate] = useState(() => new Date().toISOString().slice(0, 10));

  const load = useCallback(async () => {
    try {
      setOv(await api<Overview>("/api/currency"));
    } catch {
      /* 读取失败不阻塞设置页 */
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const base = ov?.base ?? "";
  useEffect(() => {
    if (base) {
      setBaseDraft(base);
      setRQuote(base);
    }
  }, [base]);

  const codes = ov?.currencies ?? [];

  const saveBase = async () => {
    if (!ov || !baseDraft || baseDraft === ov.base) return;
    setBusy(true);
    try {
      const r = await api<{ ok: boolean; base: string; reconverted: number }>("/api/currency/base", {
        method: "PUT",
        body: JSON.stringify({ code: baseDraft }),
      });
      toast(t("settings.currencyBaseSaved", { n: r.reconverted }), "ok");
      await load();
    } catch (e) {
      toast((e as Error).message, "error");
      setBaseDraft(ov.base);
    } finally {
      setBusy(false);
    }
  };

  const addRate = async () => {
    const rate = Number(rRate);
    if (!rRate.trim() || !Number.isFinite(rate) || rate <= 0) {
      toast(t("settings.currencyRateInvalid"), "error");
      return;
    }
    setBusy(true);
    try {
      await api("/api/currency/rates", {
        method: "POST",
        body: JSON.stringify({ base: rBase, quote: rQuote, rate, date: rDate || undefined }),
      });
      toast(t("settings.currencyRateSaved"), "ok");
      setRRate("");
      await load();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const removeRate = async (id: number) => {
    setBusy(true);
    try {
      await api(`/api/currency/rates/${id}`, { method: "DELETE" });
      toast(t("settings.currencyRateDeleted"), "ok");
      await load();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const refresh = async () => {
    setBusy(true);
    try {
      const r = await api<{ updated: number; date: string }>("/api/currency/rates/refresh", {
        method: "POST",
        body: JSON.stringify({}),
      });
      toast(t("settings.currencyRefreshed", { n: r.updated, date: r.date }), "ok");
      await load();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const rates = ov?.rates ?? [];

  return (
    <div className="space-y-4">
      <Section title={t("settings.currencyTitle")} icon={<Coins className="h-4 w-4" />} desc={t("settings.currencyDesc")}>
        <div className="space-y-4">
          {/* 基准币种 */}
          <div>
            <div className={labelCls}>{t("settings.currencyBase")}</div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                className={`${inputCls} w-56`}
                value={baseDraft}
                onChange={(e) => setBaseDraft(e.target.value)}
                aria-label={t("settings.currencyBase")}
              >
                {codes.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.code} · {c.name}
                    {c.symbol ? ` (${c.symbol})` : ""}
                  </option>
                ))}
              </select>
              <Button size="sm" variant="outline" onClick={() => void saveBase()} disabled={busy || !ov || baseDraft === ov.base}>
                {t("settings.currencyBaseApply")}
              </Button>
            </div>
            <p className="mt-1 text-[11px] text-muted-foreground">{t("settings.currencyBaseHint")}</p>
          </div>

          {/* 录入汇率 */}
          <div className="space-y-2 rounded-lg border border-dashed border-border p-3">
            <div className="text-xs font-medium">{t("settings.currencyAddRate")}</div>
            <div className="flex flex-wrap items-end gap-2">
              <label className="text-xs">
                <span className={`${labelCls} block`}>{t("settings.currencyFrom")}</span>
                <select className={`${inputCls} w-28`} value={rBase} onChange={(e) => setRBase(e.target.value)}>
                  {codes.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.code}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-xs">
                <span className={`${labelCls} block`}>{t("settings.currencyTo")}</span>
                <select className={`${inputCls} w-28`} value={rQuote} onChange={(e) => setRQuote(e.target.value)}>
                  {codes.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.code}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-xs">
                <span className={`${labelCls} block`}>{t("settings.currencyRate")}</span>
                <input
                  className={`${inputCls} w-28 tabular-nums`}
                  inputMode="decimal"
                  placeholder="7.15"
                  value={rRate}
                  onChange={(e) => setRRate(e.target.value)}
                />
              </label>
              <label className="text-xs">
                <span className={`${labelCls} block`}>{t("settings.currencyDate")}</span>
                <input className={`${inputCls} w-36`} type="date" value={rDate} onChange={(e) => setRDate(e.target.value)} />
              </label>
              <Button size="sm" onClick={() => void addRate()} disabled={busy}>
                {t("settings.currencySaveRate")}
              </Button>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[11px] text-muted-foreground">{t("settings.currencyRateHint")}</p>
              <Button size="sm" variant="outline" onClick={() => void refresh()} disabled={busy}>
                <RefreshCw className="mr-1 h-3.5 w-3.5" />
                {t("settings.currencyRefresh")}
              </Button>
            </div>
          </div>

          {/* 汇率列表 */}
          <div>
            <div className="mb-1 text-xs font-medium">{t("settings.currencyRatesTitle")}</div>
            {rates.length === 0 ? (
              <div className="text-xs text-muted-foreground">{t("settings.currencyRatesEmpty")}</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="text-muted-foreground">
                    <tr>
                      <th className="py-1 pr-2 text-left font-normal">{t("settings.currencyColPair")}</th>
                      <th className="py-1 pr-2 text-left font-normal">{t("settings.currencyRate")}</th>
                      <th className="py-1 pr-2 text-left font-normal">{t("settings.currencyDate")}</th>
                      <th className="py-1 pr-2 text-left font-normal">{t("settings.currencyColSource")}</th>
                      <th className="py-1 text-right font-normal" />
                    </tr>
                  </thead>
                  <tbody>
                    {rates.slice(0, 30).map((r) => (
                      <tr key={r.id} className="border-t border-border">
                        <td className="py-1 pr-2">
                          {r.base} → {r.quote}
                        </td>
                        <td className="py-1 pr-2 tabular-nums">{r.rate}</td>
                        <td className="py-1 pr-2 tabular-nums">{r.date}</td>
                        <td className="py-1 pr-2 text-muted-foreground">
                          {r.source === "refresh" ? t("settings.currencySourceRefresh") : t("settings.currencySourceManual")}
                        </td>
                        <td className="py-1 text-right">
                          <button
                            type="button"
                            aria-label={t("settings.currencyDelete")}
                            title={t("settings.currencyDelete")}
                            className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                            onClick={() => void removeRate(r.id)}
                            disabled={busy}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </Section>
    </div>
  );
}