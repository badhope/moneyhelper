import { useEffect, useState } from "react";
import {
  CalendarCheck,
  Landmark,
  Receipt,
  Loader2,
  Mail,
  ListChecks,
  Play,
} from "lucide-react";
import type { GlAccount } from "@/lib/api";
import { fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import {
  DECISION_ICON,
  DECISION_STYLE,
  MODE_STYLE,
  actionDesc,
  actionLabel,
  type Channel,
  type Mode,
  type Policy,
  type PolicyConfig,
  type RunResult,
} from "./types";

export function ActionCard({
  action,
  channels,
  accounts,
  result,
  busy,
  onMode,
  onSaveConfig,
  onRun,
  onConfirm,
}: {
  action: Policy;
  channels: Channel[];
  accounts: GlAccount[];
  result?: RunResult;
  busy: boolean;
  onMode: (mode: Mode, config: PolicyConfig) => void;
  onSaveConfig: (config: PolicyConfig) => void;
  onRun: (dryRun: boolean) => void;
  onConfirm: () => void;
}) {
  const { t } = useI18n();
  const isTax = action.action_key === "tax_deliver";
  const isAttribution = action.action_key === "attribution_confirm";
  const isBank = action.action_key === "bank_match";
  const isInvoice = action.action_key === "invoice_post";
  const defaultMax = isAttribution ? 10000 : 50000;
  const [channel, setChannel] = useState(String(action.config.channel_id ?? ""));
  const [maxAmount, setMaxAmount] = useState(String(action.config.max_amount ?? defaultMax));
  const [minConfidence, setMinConfidence] = useState(
    String(action.config.min_confidence ?? 0.7),
  );
  const [windowDays, setWindowDays] = useState(String(action.config.window_days ?? 3));
  const [debitCode, setDebitCode] = useState(String(action.config.debit_code ?? "6602"));
  const [taxCode, setTaxCode] = useState(String(action.config.tax_code ?? "2203"));
  const [creditCode, setCreditCode] = useState(String(action.config.credit_code ?? "2202"));
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    setChannel(String(action.config.channel_id ?? ""));
    setMaxAmount(String(action.config.max_amount ?? defaultMax));
    setMinConfidence(String(action.config.min_confidence ?? 0.7));
    setWindowDays(String(action.config.window_days ?? 3));
    setDebitCode(String(action.config.debit_code ?? "6602"));
    setTaxCode(String(action.config.tax_code ?? "2203"));
    setCreditCode(String(action.config.credit_code ?? "2202"));
    setDirty(false);
  }, [action.config.channel_id, action.config.max_amount, action.config.min_confidence, action.config.window_days, action.config.debit_code, action.config.tax_code, action.config.credit_code, defaultMax]);

  const configNow = (): PolicyConfig => {
    if (isTax) {
      return {
        ...action.config,
        channel_id: channel,
        max_amount: Number(maxAmount) || 0,
      };
    }
    if (isAttribution) {
      return {
        ...action.config,
        max_amount: Number(maxAmount) || 0,
        min_confidence: Number(minConfidence),
      };
    }
    if (isBank) {
      return {
        ...action.config,
        max_amount: Number(maxAmount) || 0,
        window_days: Number(windowDays) || 0,
      };
    }
    if (isInvoice) {
      return {
        ...action.config,
        debit_code: debitCode,
        tax_code: taxCode,
        credit_code: creditCode,
        max_amount: Number(maxAmount) || 0,
      };
    }
    return action.config;
  };

  const ready = isTax ? channels.length > 0 : isInvoice ? accounts.length > 0 : true;
  const status = result?.decision;
  const expenseAccounts = accounts.filter((a) => a.type === "expense" && a.is_active);
  const taxAccounts = accounts.filter(
    (a) => ["asset", "liability"].includes(a.type) && a.is_active,
  );
  const creditAccounts = accounts.filter(
    (a) => ["liability", "asset", "equity"].includes(a.type) && a.is_active,
  );

  return (
    <Card className={cn("relative overflow-hidden border-border/70 p-4", isInvoice && "lg:col-span-2")}>
      <div className="pointer-events-none absolute -right-10 -top-12 h-32 w-32 rounded-full bg-primary/10 blur-3xl" />
      <div className="relative flex items-start gap-3">
        <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
          {isInvoice ? (
            <Receipt className="h-4 w-4" />
          ) : isTax ? (
            <Mail className="h-4 w-4" />
          ) : isAttribution ? (
            <ListChecks className="h-4 w-4" />
          ) : isBank ? (
            <Landmark className="h-4 w-4" />
          ) : (
            <CalendarCheck className="h-4 w-4" />
          )}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <h3 className="text-[14px] font-semibold">{actionLabel(t, action.action_key)}</h3>
            {status ? (
              <Badge className={cn("border px-1.5 py-0 text-[10px]", DECISION_STYLE[status])}>
                {t(`autopilot.decision.${status}`)}
              </Badge>
            ) : (
              <Badge className={cn("border px-1.5 py-0 text-[10px]", ready ? DECISION_STYLE.manual : DECISION_STYLE.blocked)}>
                {ready ? t("autopilot.ready") : t(isInvoice ? "autopilot.noAccounts" : "autopilot.noReadyChannel")}
              </Badge>
            )}
            {!action.enabled ? <Badge variant="muted" className="px-1.5 py-0 text-[10px]">{t("autopilot.disabled")}</Badge> : null}
          </div>
          <p className="mt-0.5 text-[11.5px] leading-relaxed text-muted-foreground">
            {actionDesc(t, action.action_key)}
          </p>
        </div>
      </div>

      <div className="relative mt-3 grid grid-cols-3 gap-1 rounded-lg bg-muted/40 p-1">
        {(["manual", "assist", "auto"] as Mode[]).map((mode) => (
          <button
            key={mode}
            type="button"
            disabled={busy}
            onClick={() => onMode(mode, configNow())}
            className={cn(
              "rounded-md border px-2 py-1.5 text-[11.5px] font-medium transition disabled:opacity-60",
              action.mode === mode
                ? MODE_STYLE[mode]
                : "border-transparent text-muted-foreground hover:bg-background hover:text-foreground",
            )}
          >
            {t(`autopilot.mode.${mode}`)}
          </button>
        ))}
      </div>
      <p className="mt-1.5 text-[11px] leading-relaxed text-muted-foreground">
        {t(`autopilot.mode${action.mode === "manual" ? "Manual" : action.mode === "assist" ? "Assist" : "Auto"}Hint`)}
      </p>

      {isTax && (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
            {t("autopilot.channel")}
            <select
              className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
              value={channel}
              onChange={(e) => {
                setChannel(e.target.value);
                setDirty(true);
                onSaveConfig({
                  ...action.config,
                  channel_id: e.target.value,
                  max_amount: Number(maxAmount) || 0,
                });
              }}
            >
              <option value="">{t("autopilot.channelAuto")}</option>
              {channels.map((c) => (
                <option key={c.channel_id} value={c.channel_id}>
                  {c.label} · {c.channel_id}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
            {t("autopilot.maxAmount")}
            <input
              type="number"
              min={0}
              step={1000}
              className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
              value={maxAmount}
              onChange={(e) => {
                setMaxAmount(e.target.value);
                setDirty(true);
              }}
              onBlur={() => onSaveConfig(configNow())}
            />
          </label>
        </div>
      )}
      {isTax && (
        <p className="mt-1 text-[10.5px] leading-relaxed text-muted-foreground">
          {t("autopilot.maxAmountHint")}
        </p>
      )}

      {isBank && (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
            {t("autopilot.bankMaxAmount")}
            <input
              type="number"
              min={0}
              step={1000}
              className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
              value={maxAmount}
              onChange={(e) => {
                setMaxAmount(e.target.value);
                setDirty(true);
              }}
              onBlur={() => onSaveConfig(configNow())}
            />
          </label>
          <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
            {t("autopilot.bankWindowDays")}
            <input
              type="number"
              min={0}
              max={30}
              step={1}
              className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
              value={windowDays}
              onChange={(e) => {
                setWindowDays(e.target.value);
                setDirty(true);
              }}
              onBlur={() => onSaveConfig(configNow())}
            />
          </label>
        </div>
      )}
      {isBank && (
        <p className="mt-1 text-[10.5px] leading-relaxed text-muted-foreground">
          {t("autopilot.bankMaxHint")}
        </p>
      )}

      {isAttribution && (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
            {t("autopilot.batchMaxAmount")}
            <input
              type="number"
              min={0}
              step={1000}
              className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
              value={maxAmount}
              onChange={(e) => {
                setMaxAmount(e.target.value);
                setDirty(true);
              }}
              onBlur={() => onSaveConfig(configNow())}
            />
          </label>
          <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
            {t("autopilot.minConfidence")}
            <input
              type="number"
              min={0}
              max={1}
              step={0.01}
              className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
              value={minConfidence}
              onChange={(e) => {
                setMinConfidence(e.target.value);
                setDirty(true);
              }}
              onBlur={() => onSaveConfig(configNow())}
            />
          </label>
        </div>
      )}
      {isAttribution && (
        <p className="mt-1 text-[10.5px] leading-relaxed text-muted-foreground">
          {t("autopilot.minConfidenceHint")}
        </p>
      )}

      {isInvoice && (
        <div className="mt-3 space-y-2">
          <div className="grid gap-2 sm:grid-cols-3">
            <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
              {t("autopilot.invoiceDebitAccount")}
              <select
                className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
                value={debitCode}
                onChange={(e) => {
                  setDebitCode(e.target.value);
                  setDirty(true);
                  onSaveConfig({
                    ...action.config,
                    debit_code: e.target.value,
                    tax_code: taxCode,
                    credit_code: creditCode,
                    max_amount: Number(maxAmount) || 0,
                  });
                }}
              >
                {expenseAccounts.map((a) => (
                  <option key={a.id} value={a.code}>
                    {a.code} · {a.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
              {t("autopilot.invoiceTaxAccount")}
              <select
                className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
                value={taxCode}
                onChange={(e) => {
                  setTaxCode(e.target.value);
                  setDirty(true);
                  onSaveConfig({
                    ...action.config,
                    debit_code: debitCode,
                    tax_code: e.target.value,
                    credit_code: creditCode,
                    max_amount: Number(maxAmount) || 0,
                  });
                }}
              >
                {taxAccounts.map((a) => (
                  <option key={a.id} value={a.code}>
                    {a.code} · {a.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
              {t("autopilot.invoiceCreditAccount")}
              <select
                className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
                value={creditCode}
                onChange={(e) => {
                  setCreditCode(e.target.value);
                  setDirty(true);
                  onSaveConfig({
                    ...action.config,
                    debit_code: debitCode,
                    tax_code: taxCode,
                    credit_code: e.target.value,
                    max_amount: Number(maxAmount) || 0,
                  });
                }}
              >
                {creditAccounts.map((a) => (
                  <option key={a.id} value={a.code}>
                    {a.code} · {a.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="grid gap-1 text-[11px] font-medium text-muted-foreground">
              {t("autopilot.invoiceMaxAmount")}
              <input
                type="number"
                min={0}
                step={1000}
                className="h-9 rounded-md border border-border bg-background px-2 text-[12px] text-foreground"
                value={maxAmount}
                onChange={(e) => {
                  setMaxAmount(e.target.value);
                  setDirty(true);
                }}
                onBlur={() => onSaveConfig(configNow())}
              />
            </label>
            <p className="self-end text-[10.5px] leading-relaxed text-muted-foreground">
              {t("autopilot.invoiceHint")}
            </p>
          </div>
        </div>
      )}

      {result && (
        <div className={cn("mt-3 rounded-lg border p-2.5 text-[11.5px]", DECISION_STYLE[result.decision])}>
          <div className="flex items-start gap-1.5">
            {(() => {
              const Icon = DECISION_ICON[result.decision];
              return <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0" />;
            })()}
            <div className="min-w-0 flex-1">
              {result.decision === "blocked" || result.decision === "failed" ? (
                <p>{t(`autopilot.result${result.decision === "blocked" ? "Blocked" : "Failed"}`, { reason: result.reason ?? "" })}</p>
              ) : result.decision === "awaiting" ? (
                <p>{result.confirm_reason ? t("autopilot.confirmReason", { reason: result.confirm_reason }) : t("autopilot.resultAwaiting")}</p>
              ) : result.decision === "executed" ? (
                <p>
                  {result.outcome?.duplicate
                    ? t("autopilot.resultDuplicate")
                    : isAttribution
                      ? t("autopilot.resultExecutedAttribution", {
                          n: result.outcome?.confirmed ?? result.count ?? 0,
                        })
                      : isBank
                        ? t("autopilot.resultExecutedBank", {
                            n: result.outcome?.matched ?? result.count ?? 0,
                          })
                        : isInvoice
                          ? t("autopilot.resultExecutedInvoice", {
                              n: result.outcome?.posted ?? result.count ?? 0,
                            })
                          : t("autopilot.resultExecuted")}
                </p>
              ) : (
                <p>
                  {result.dry_run
                    ? isAttribution
                      ? t("autopilot.resultDryRunAttribution", { n: result.count ?? 0 })
                      : isBank
                        ? t("autopilot.resultDryRunBank", { n: result.count ?? 0 })
                        : isInvoice
                          ? t("autopilot.resultDryRunInvoice", { n: result.count ?? 0 })
                          : t("autopilot.resultDryRun")
                    : isAttribution
                      ? t("autopilot.resultManualAttribution")
                      : isBank
                        ? t("autopilot.resultManualBank")
                        : isInvoice
                          ? t("autopilot.resultManualInvoice")
                          : t("autopilot.resultManual")}
                </p>
              )}
              <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[10.5px] opacity-90">
                {typeof result.amount === "number" && result.amount > 0 && (
                  <span>
                    {t(isAttribution ? "autopilot.attributionAmount" : isBank ? "autopilot.bankAmount" : isInvoice ? "autopilot.invoiceAmount" : "autopilot.amount")}{" "}
                    {fmtMoney(result.amount)}
                  </span>
                )}
                {typeof result.count === "number" && result.count > 0 && (
                  <span>{t(isInvoice ? "autopilot.invoiceCount" : "autopilot.candidateCount", { n: result.count })}</span>
                )}
                {typeof result.outcome?.confirmed === "number" && result.outcome.confirmed > 0 && (
                  <span>{t("autopilot.confirmedCount", { n: result.outcome.confirmed })}</span>
                )}
                {typeof result.outcome?.matched === "number" && result.outcome.matched > 0 && (
                  <span>{t("autopilot.bankMatchedCount", { n: result.outcome.matched })}</span>
                )}
                {typeof result.outcome?.posted === "number" && result.outcome.posted > 0 && (
                  <span>{t("autopilot.invoicePostedCount", { n: result.outcome.posted })}</span>
                )}
                {isBank && typeof result.window_days === "number" && (
                  <span>{t("autopilot.bankWindow", { n: result.window_days })}</span>
                )}
                {result.channel_label && <span>{t("autopilot.channelLabel")} {result.channel_label}</span>}
                {result.packet_id && <span>{t("autopilot.packet")} {result.packet_id}</span>}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="mt-3 flex flex-wrap gap-2">
        {result?.decision === "awaiting" ? (
          <Button size="sm" onClick={onConfirm} disabled={busy}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
            {t("autopilot.confirmRun")}
          </Button>
        ) : (
          <Button size="sm" onClick={() => onRun(false)} disabled={busy}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
            {t("autopilot.run")}
          </Button>
        )}
        <Button size="sm" variant="outline" onClick={() => onRun(true)} disabled={busy}>
          {t("autopilot.evaluate")}
        </Button>
        {dirty && (isTax || isAttribution || isBank || isInvoice) ? (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => onSaveConfig(configNow())}
            disabled={busy}
          >
            {t("autopilot.saveRule")}
          </Button>
        ) : null}
      </div>
      <p className="mt-2 text-[10.5px] leading-relaxed text-muted-foreground">{action.boundary}</p>
    </Card>
  );
}

