import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, ReceiptText, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PillTabs } from "@/components/ui/pill-tabs";
import { AccountSelect } from "@/components/ui/account-select";
import { inputCls, labelCls } from "@/components/ui/field";
import {
  confirmSalesInvoice,
  createSalesInvoice,
  getArApAging,
  getArApSummary,
  getCurrencyOverview,
  listSalesInvoices,
  paySalesInvoice,
  submitSalesInvoice,
  voidSalesInvoice,
  type ArApAging,
  type ArApSummary,
  type GlAccount,
  type SalesInvoice,
} from "@/lib/api";
import { fmtDay, fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useLedgerRefs } from "@/lib/use-ledger-refs";
import { useToast } from "@/lib/toast";
import { useCapabilities } from "@/lib/use-capabilities";
import { cn, errMsg } from "@/lib/utils";

const today = () => new Date().toISOString().slice(0, 10);

function plainAmount(value: number, lang: "zh" | "en"): string {
  return Number(value).toLocaleString(lang === "zh" ? "zh-CN" : "en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

const STATUS_COLORS: Record<string, string> = {
  draft: "border-amber-500/40 text-amber-700",
  submitted: "border-sky-500/40 text-sky-700",
  open: "border-emerald-500/40 text-emerald-700",
  partial: "border-emerald-500/40 text-emerald-700",
  paid: "border-emerald-500/40 text-emerald-700",
  void: "border-border text-muted-foreground",
  credited: "border-border text-muted-foreground",
};

const BUCKET_KEYS = ["current", "1_30", "31_60", "61_90", "90_plus"] as const;

type AgingTable = {
  buckets?: Record<string, { count: number; amount: number }>;
  total?: { count: number; amount: number };
  by_counterparty?: Array<Record<string, unknown>>;
};

/** 销售发票（应收）：开票 → 提交 → 确认收入 → 收款（含外币汇兑）→ 作废 + 应收账龄。 */
export function SalesInvoicesPage() {
  const { t, lang } = useI18n();
  const { toast } = useToast();
  const { can } = useCapabilities();
  const refs = useLedgerRefs();
  const accounts: GlAccount[] = refs.accounts;

  const [view, setView] = useState<"invoices" | "aging">("invoices");
  const [invoices, setInvoices] = useState<SalesInvoice[]>([]);
  const [summary, setSummary] = useState<ArApSummary | null>(null);
  const [baseCurrency, setBaseCurrency] = useState("CNY");
  const [currencyOptions, setCurrencyOptions] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("");
  const [newOpen, setNewOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [aging, setAging] = useState<ArApAging | null>(null);
  const [agingSide, setAgingSide] = useState<"ar" | "ap">("ar");
  const [agingLoading, setAgingLoading] = useState(false);

  const [payingId, setPayingId] = useState<number | null>(null);
  const [payForm, setPayForm] = useState({
    amount: "",
    bank_account_id: "",
    paid_date: today(),
    note: "",
    fx_rate: "",
    fx_gain_loss_account_id: "",
  });

  const [form, setForm] = useState({
    customer_name: "",
    invoice_no: "",
    invoice_date: today(),
    due_date: "",
    amount: "",
    tax: "",
    currency: "",
    fx_rate: "",
    receivable_account_id: "",
    income_account_id: "",
    tax_payable_account_id: "",
  });

  const canWrite = can("sales:write");
  const canConfirm = can("sales:confirm");
  const canPay = can("sales:pay");

  const receivableAccounts = useMemo(
    () => accounts.filter((a) => a.type === "asset" && a.is_active),
    [accounts],
  );
  const incomeAccounts = useMemo(
    () => accounts.filter((a) => a.type === "income" && a.is_active),
    [accounts],
  );
  const liabilityAccounts = useMemo(
    () => accounts.filter((a) => a.type === "liability" && a.is_active),
    [accounts],
  );
  const bankAccounts = useMemo(
    () => accounts.filter((a) => a.type === "asset" && a.is_active),
    [accounts],
  );
  const fxAccounts = useMemo(
    () => accounts.filter((a) => (a.type === "income" || a.type === "expense") && a.is_active),
    [accounts],
  );

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [invs, sum] = await Promise.all([
        listSalesInvoices(statusFilter || undefined),
        getArApSummary(),
      ]);
      setInvoices(invs);
      setSummary(sum);
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, toast]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    void getCurrencyOverview()
      .then((overview) => {
        setBaseCurrency(overview.base || "CNY");
        const codes = overview.currencies
          .filter((c) => c.enabled !== false && c.enabled !== 0)
          .map((c) => c.code);
        setCurrencyOptions(Array.from(new Set([overview.base || "CNY", ...codes])));
      })
      .catch(() => {
        /* 币种字典读取失败不阻塞销售页主流程，至少保留基准币种 */
      });
  }, []);

  const loadAging = useCallback(async () => {
    setAgingLoading(true);
    try {
      setAging(await getArApAging());
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setAgingLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    if (view === "aging") void loadAging();
  }, [view, loadAging]);

  async function doCreate() {
    if (!form.customer_name.trim() || !form.invoice_date) return;
    if (!form.amount || Number(form.amount) <= 0) {
      toast(t("sales.amountInvalid"), "error");
      return;
    }
    if (!form.receivable_account_id || !form.income_account_id) {
      toast(t("sales.accountRequired"), "error");
      return;
    }
    const taxVal = form.tax ? Number(form.tax) : 0;
    if (taxVal > 0 && !form.tax_payable_account_id) {
      toast(t("sales.taxAccountRequired"), "error");
      return;
    }
    setSaving(true);
    try {
      await createSalesInvoice({
        customer_name: form.customer_name.trim(),
        invoice_no: form.invoice_no.trim() || undefined,
        invoice_date: form.invoice_date,
        due_date: form.due_date,
        amount: Number(form.amount),
        tax: taxVal,
        currency: form.currency || baseCurrency,
        fx_rate: form.fx_rate.trim() === "" ? undefined : Number(form.fx_rate),
        receivable_account_id: Number(form.receivable_account_id),
        income_account_id: Number(form.income_account_id),
        tax_payable_account_id: form.tax_payable_account_id
          ? Number(form.tax_payable_account_id)
          : null,
      });
      setForm((f) => ({
        ...f,
        customer_name: "",
        invoice_no: "",
        due_date: "",
        amount: "",
        tax: "",
        fx_rate: "",
      }));
      setNewOpen(false);
      toast(t("sales.created"), "ok");
      await load();
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setSaving(false);
    }
  }

  async function runAction(fn: () => Promise<unknown>, okKey: string) {
    try {
      await fn();
      toast(t(okKey), "ok");
      await load();
    } catch (e) {
      toast(errMsg(e), "error");
    }
  }

  function openPay(inv: SalesInvoice) {
    if (payingId === inv.id) {
      setPayingId(null);
      return;
    }
    setPayingId(inv.id);
    const isForeign = Boolean(inv.currency && inv.currency !== baseCurrency);
    let amount = "";
    if (inv.status === "open" || inv.status === "partial") {
      if (!isForeign) {
        amount = String(inv.outstanding ?? Math.max(0, (inv.amount || 0) - (inv.paid || 0)));
      } else if (!inv.paid) {
        amount = String(inv.orig_amount ?? (inv.orig_amount_cents ?? 0) / 100);
      }
    }
    setPayForm({
      amount,
      bank_account_id: "",
      paid_date: today(),
      note: "",
      fx_rate: "",
      fx_gain_loss_account_id: "",
    });
  }

  async function doPay(inv: SalesInvoice) {
    if (!payForm.amount || Number(payForm.amount) <= 0) {
      toast(t("sales.payAmountInvalid"), "error");
      return;
    }
    if (!payForm.bank_account_id) {
      toast(t("sales.bankRequired"), "error");
      return;
    }
    const isForeign = Boolean(inv.currency && inv.currency !== baseCurrency);
    setSaving(true);
    try {
      await paySalesInvoice(inv.id, {
        amount: Number(payForm.amount),
        bank_account_id: Number(payForm.bank_account_id),
        paid_date: payForm.paid_date || undefined,
        note: payForm.note.trim(),
        fx_rate: isForeign && payForm.fx_rate.trim() !== "" ? Number(payForm.fx_rate) : undefined,
        fx_gain_loss_account_id:
          isForeign && payForm.fx_gain_loss_account_id
            ? Number(payForm.fx_gain_loss_account_id)
            : undefined,
      });
      setPayingId(null);
      toast(t("sales.payDone"), "ok");
      await load();
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setSaving(false);
    }
  }

  const sideTable = aging
    ? (aging[agingSide] as unknown as AgingTable)
    : null;
  const noPermissions = !canWrite && !canConfirm && !canPay;

  return (
    <div className="space-y-3">
      <Card className="p-[var(--card-pad)]">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-1.5 text-sm font-medium">
              <ReceiptText className="h-4 w-4 text-muted-foreground" />
              {t("sales.title")}
            </div>
            <div className="mt-1 text-xs text-muted-foreground">{t("sales.desc")}</div>
            {noPermissions ? (
              <div className="mt-1 text-[11.5px] text-muted-foreground">{t("sales.readonly")}</div>
            ) : null}
          </div>
          <div className="flex flex-wrap gap-1.5">
            <Button
              size="sm"
              variant="outline"
              onClick={() => (view === "aging" ? void loadAging() : void load())}
              disabled={loading || agingLoading}
            >
              <RefreshCw className={cn("mr-1 h-3.5 w-3.5", (loading || agingLoading) && "animate-spin")} />
              {t("settings.refresh")}
            </Button>
            {view === "invoices" ? (
              <Button size="sm" onClick={() => setNewOpen((v) => !v)} aria-expanded={newOpen}>
                <Plus className="mr-1 h-3.5 w-3.5" />
                {t("sales.newInvoice")}
              </Button>
            ) : null}
          </div>
        </div>

        <div className="mt-3">
          <PillTabs
            value={view}
            onChange={setView}
            options={[
              { value: "invoices", label: t("sales.tabInvoices") },
              { value: "aging", label: t("sales.tabAging") },
            ]}
          />
        </div>

        {view === "invoices" && summary ? (
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            <div className="rounded-xl border border-border/60 bg-background/45 px-3 py-2.5">
              <div className="text-[11px] text-muted-foreground">{t("sales.arSummary", { n: summary.ar.count })}</div>
              <div className="mt-0.5 flex flex-wrap items-baseline gap-2">
                <span className="text-base font-semibold tabular-nums">{fmtMoney(summary.ar.outstanding)}</span>
                {summary.ar.overdue > 0 ? (
                  <span className="text-[11px] text-red-700 dark:text-red-400">
                    {t("sales.overdueSummary", { amount: fmtMoney(summary.ar.overdue), n: summary.ar.overdue_count })}
                  </span>
                ) : null}
              </div>
            </div>
            <div className="rounded-xl border border-border/60 bg-background/45 px-3 py-2.5">
              <div className="text-[11px] text-muted-foreground">{t("sales.apSummary", { n: summary.ap.count })}</div>
              <div className="mt-0.5 flex flex-wrap items-baseline gap-2">
                <span className="text-base font-semibold tabular-nums">{fmtMoney(summary.ap.outstanding)}</span>
                {summary.ap.overdue > 0 ? (
                  <span className="text-[11px] text-red-700 dark:text-red-400">
                    {t("sales.overdueSummary", { amount: fmtMoney(summary.ap.overdue), n: summary.ap.overdue_count })}
                  </span>
                ) : null}
              </div>
            </div>
          </div>
        ) : null}
      </Card>

      {view === "invoices" ? (
        <>
          {newOpen ? (
            <Card className="p-[var(--card-pad)]">
              <div className="text-sm font-medium">{t("sales.newInvoice")}</div>
              <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <label className={labelCls} htmlFor="sales-customer">{t("sales.customer")}</label>
                  <input
                    id="sales-customer"
                    className={inputCls}
                    value={form.customer_name}
                    maxLength={120}
                    onChange={(e) => setForm({ ...form, customer_name: e.target.value })}
                  />
                </div>
                <div>
                  <label className={labelCls} htmlFor="sales-invoiceNo">{t("sales.invoiceNo")}</label>
                  <input
                    id="sales-invoiceNo"
                    className={inputCls}
                    placeholder={t("sales.invoiceNoPh")}
                    value={form.invoice_no}
                    maxLength={40}
                    onChange={(e) => setForm({ ...form, invoice_no: e.target.value })}
                  />
                </div>
                <div>
                  <label className={labelCls} htmlFor="sales-invoiceDate">{t("sales.invoiceDate")}</label>
                  <input
                    id="sales-invoiceDate"
                    type="date"
                    className={inputCls}
                    value={form.invoice_date}
                    onChange={(e) => setForm({ ...form, invoice_date: e.target.value })}
                  />
                </div>
                <div>
                  <label className={labelCls} htmlFor="sales-dueDate">{t("sales.dueDate")}</label>
                  <input
                    id="sales-dueDate"
                    type="date"
                    className={inputCls}
                    value={form.due_date}
                    onChange={(e) => setForm({ ...form, due_date: e.target.value })}
                  />
                </div>
                <div>
                  <label className={labelCls} htmlFor="sales-amount">{t("sales.amount")}</label>
                  <input
                    id="sales-amount"
                    className={inputCls}
                    inputMode="decimal"
                    value={form.amount}
                    onChange={(e) => setForm({ ...form, amount: e.target.value })}
                  />
                </div>
                <div>
                  <label className={labelCls} htmlFor="sales-tax">{t("sales.tax")}</label>
                  <input
                    id="sales-tax"
                    className={inputCls}
                    inputMode="decimal"
                    value={form.tax}
                    onChange={(e) => setForm({ ...form, tax: e.target.value })}
                  />
                </div>
                <div>
                  <label className={labelCls} htmlFor="sales-currency">{t("sales.currency")}</label>
                  <select
                    id="sales-currency"
                    className={inputCls}
                    value={form.currency || baseCurrency}
                    onChange={(e) => setForm({ ...form, currency: e.target.value })}
                  >
                    {(currencyOptions.length ? currencyOptions : [baseCurrency]).map((code) => (
                      <option key={code} value={code}>
                        {code}{code === baseCurrency ? ` (${t("sales.baseCurrency")})` : ""}
                      </option>
                    ))}
                  </select>
                </div>
                {(form.currency || baseCurrency) !== baseCurrency ? (
                  <div>
                    <label className={labelCls} htmlFor="sales-fxRate">{t("sales.fxRate")}</label>
                    <input
                      id="sales-fxRate"
                      className={inputCls}
                      inputMode="decimal"
                      placeholder={t("sales.fxRatePh")}
                      value={form.fx_rate}
                      onChange={(e) => setForm({ ...form, fx_rate: e.target.value })}
                    />
                  </div>
                ) : null}
                <div>
                  <label className={labelCls} htmlFor="sales-receivable">{t("sales.receivableAccount")}</label>
                  <AccountSelect
                    id="sales-receivable"
                    className={inputCls}
                    accounts={receivableAccounts}
                    value={form.receivable_account_id}
                    onChange={(v) => setForm({ ...form, receivable_account_id: v })}
                  />
                </div>
                <div>
                  <label className={labelCls} htmlFor="sales-income">{t("sales.incomeAccount")}</label>
                  <AccountSelect
                    id="sales-income"
                    className={inputCls}
                    accounts={incomeAccounts}
                    value={form.income_account_id}
                    onChange={(v) => setForm({ ...form, income_account_id: v })}
                  />
                </div>
                <div>
                  <label className={labelCls} htmlFor="sales-taxAccount">{t("sales.taxAccount")}</label>
                  <AccountSelect
                    id="sales-taxAccount"
                    className={inputCls}
                    accounts={liabilityAccounts}
                    value={form.tax_payable_account_id}
                    onChange={(v) => setForm({ ...form, tax_payable_account_id: v })}
                  />
                </div>
              </div>
              <div className="mt-3 flex items-center gap-2">
                <Button size="sm" onClick={() => void doCreate()} disabled={saving || !canWrite}>
                  <Plus className="mr-1 h-3.5 w-3.5" />
                  {t("sales.create")}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setNewOpen(false)}>
                  {t("confirm.cancel")}
                </Button>
              </div>
            </Card>
          ) : null}

          <Card className="p-[var(--card-pad)]">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-medium">{t("sales.tabInvoices")}</div>
              <select
                className={cn(inputCls, "w-44")}
                aria-label={t("sales.statusFilter")}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">{t("sales.allStatus")}</option>
                {["draft", "submitted", "open", "partial", "paid", "void", "credited"].map((s) => (
                  <option key={s} value={s}>
                    {t(`sales.status_${s}`)}
                  </option>
                ))}
              </select>
            </div>

            {loading ? (
              <div className="h-24 animate-pulse rounded-xl bg-muted/25" />
            ) : invoices.length === 0 ? (
              <div className="py-4 text-center text-xs text-muted-foreground">{t("sales.empty")}</div>
            ) : (
              <div className="space-y-1.5">
                {invoices.map((inv) => {
                  const isForeign = Boolean(inv.currency && inv.currency !== baseCurrency);
                  const outstanding = inv.outstanding ?? Math.max(0, (inv.amount || 0) - (inv.paid || 0));
                  return (
                    <div key={inv.id} className="rounded-lg border border-border/70 px-3 py-2">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-mono text-xs text-muted-foreground">
                            {inv.invoice_no}
                            {isForeign ? ` · ${inv.currency} × ${inv.fx_rate}` : ""}
                          </div>
                          <div className="text-sm font-medium">
                            {inv.customer_name || t("org.none")} ·{" "}
                            {isForeign
                              ? `${inv.currency} ${plainAmount(inv.orig_amount ?? (inv.orig_amount_cents ?? 0) / 100, lang)}`
                              : fmtMoney(inv.amount)}
                          </div>
                          {isForeign ? (
                            <div className="text-xs text-muted-foreground">
                              {t("sales.bookedAmount")}: {fmtMoney(inv.amount)} · {t("sales.fxRate")} {inv.fx_rate}
                            </div>
                          ) : null}
                          <div className="text-xs text-muted-foreground">
                            {fmtDay(inv.invoice_date)}
                            {inv.due_date ? ` → ${fmtDay(inv.due_date)}` : ""}
                            {inv.tax > 0 ? ` · ${t("sales.tax")} ${fmtMoney(inv.tax)}` : ""}
                            {inv.paid && inv.paid > 0 ? ` · ${t("sales.paid")} ${fmtMoney(inv.paid)}` : ""}
                            {(["open", "partial"].includes(inv.status)) ? ` · ${t("sales.outstanding")} ${fmtMoney(outstanding)}` : ""}
                          </div>
                          {inv.gl_entry_no ? (
                            <div className="mt-1 text-xs text-muted-foreground">
                              {t("expenses.voucher")} {inv.gl_entry_no} ·{" "}
                              {inv.gl_status === "posted" ? t("gl.posted") : t("gl.draft")}
                            </div>
                          ) : null}
                          {inv.overdue ? (
                            <div className="mt-1 text-[11px] text-red-700 dark:text-red-400">{t("sales.overdueTag")}</div>
                          ) : null}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={cn(
                              "rounded-full border px-2 py-0.5 text-[11px]",
                              STATUS_COLORS[inv.status] ?? "border-border text-muted-foreground",
                            )}
                          >
                            {t(`sales.status_${inv.status}`)}
                          </span>
                          {inv.status === "draft" && canWrite ? (
                            <Button
                              size="sm"
                              onClick={() =>
                                void runAction(() => submitSalesInvoice(inv.id), "sales.submitted")
                              }
                            >
                              {t("expenses.submit")}
                            </Button>
                          ) : null}
                          {inv.status === "submitted" && canConfirm ? (
                            <Button
                              size="sm"
                              onClick={() =>
                                void runAction(() => confirmSalesInvoice(inv.id), "sales.confirmed")
                              }
                            >
                              {t("sales.confirm")}
                            </Button>
                          ) : null}
                          {["open", "partial"].includes(inv.status) && canPay ? (
                            <Button
                              size="sm"
                              variant="outline"
                              aria-expanded={payingId === inv.id}
                              onClick={() => openPay(inv)}
                            >
                              {t("sales.pay")}
                            </Button>
                          ) : null}
                          {["draft", "submitted", "open"].includes(inv.status) &&
                          !(inv.paid && inv.paid > 0) &&
                          canConfirm ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() =>
                                void runAction(() => voidSalesInvoice(inv.id), "sales.voided")
                              }
                            >
                              {t("sales.void")}
                            </Button>
                          ) : null}
                        </div>
                      </div>

                      {payingId === inv.id ? (
                        <div className="mt-2 rounded-xl border border-primary/30 bg-primary/[0.025] p-2.5">
                          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                            <div>
                              <label className={labelCls} htmlFor={`sales-pay-amount-${inv.id}`}>
                                {isForeign ? t("sales.payAmountOrig", { cur: inv.currency || "" }) : t("sales.payAmount")}
                              </label>
                              <input
                                id={`sales-pay-amount-${inv.id}`}
                                className={inputCls}
                                inputMode="decimal"
                                value={payForm.amount}
                                onChange={(e) => setPayForm({ ...payForm, amount: e.target.value })}
                              />
                            </div>
                            <div>
                              <label className={labelCls} htmlFor={`sales-pay-bank-${inv.id}`}>{t("sales.bankAccount")}</label>
                              <select
                                id={`sales-pay-bank-${inv.id}`}
                                className={inputCls}
                                value={payForm.bank_account_id}
                                onChange={(e) => setPayForm({ ...payForm, bank_account_id: e.target.value })}
                              >
                                <option value="">{t("sales.selectBank")}</option>
                                {bankAccounts.map((a) => (
                                  <option key={a.id} value={a.id}>
                                    {a.code} {a.name}
                                  </option>
                                ))}
                              </select>
                            </div>
                            <div>
                              <label className={labelCls} htmlFor={`sales-pay-date-${inv.id}`}>{t("sales.paidDate")}</label>
                              <input
                                id={`sales-pay-date-${inv.id}`}
                                type="date"
                                className={inputCls}
                                value={payForm.paid_date}
                                onChange={(e) => setPayForm({ ...payForm, paid_date: e.target.value })}
                              />
                            </div>
                            <div>
                              <label className={labelCls} htmlFor={`sales-pay-note-${inv.id}`}>{t("sales.payNote")}</label>
                              <input
                                id={`sales-pay-note-${inv.id}`}
                                className={inputCls}
                                value={payForm.note}
                                maxLength={300}
                                onChange={(e) => setPayForm({ ...payForm, note: e.target.value })}
                              />
                            </div>
                            {isForeign ? (
                              <>
                                <div>
                                  <label className={labelCls} htmlFor={`sales-pay-fx-${inv.id}`}>{t("sales.settleFxRate")}</label>
                                  <input
                                    id={`sales-pay-fx-${inv.id}`}
                                    className={inputCls}
                                    inputMode="decimal"
                                    placeholder={String(inv.fx_rate)}
                                    value={payForm.fx_rate}
                                    onChange={(e) => setPayForm({ ...payForm, fx_rate: e.target.value })}
                                  />
                                </div>
                                <div>
                                  <label className={labelCls} htmlFor={`sales-pay-fxacct-${inv.id}`}>{t("sales.fxGainLossAccount")}</label>
                                  <AccountSelect
                                    id={`sales-pay-fxacct-${inv.id}`}
                                    className={inputCls}
                                    accounts={fxAccounts}
                                    value={payForm.fx_gain_loss_account_id}
                                    onChange={(v) => setPayForm({ ...payForm, fx_gain_loss_account_id: v })}
                                  />
                                </div>
                              </>
                            ) : null}
                          </div>
                          {isForeign ? (
                            <div className="mt-1.5 text-[11px] text-muted-foreground">{t("sales.fxPayHint")}</div>
                          ) : null}
                          <div className="mt-2 flex items-center gap-2">
                            <Button size="sm" onClick={() => void doPay(inv)} disabled={saving}>
                              {t("sales.payConfirm")}
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => setPayingId(null)}>
                              {t("confirm.cancel")}
                            </Button>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        </>
      ) : (
        <Card className="p-[var(--card-pad)]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-sm font-medium">
              {t("sales.agingTitle")}
              {aging?.as_of ? ` · ${aging.as_of}` : ""}
            </div>
            <div className="flex gap-1.5">
              <Button
                size="sm"
                variant={agingSide === "ar" ? "default" : "outline"}
                onClick={() => setAgingSide("ar")}
              >
                {t("sales.agingAr")}
              </Button>
              <Button
                size="sm"
                variant={agingSide === "ap" ? "default" : "outline"}
                onClick={() => setAgingSide("ap")}
              >
                {t("sales.agingAp")}
              </Button>
            </div>
          </div>

          {agingLoading ? (
            <div className="mt-3 h-24 animate-pulse rounded-xl bg-muted/25" />
          ) : sideTable ? (
            <>
              <div className="mt-3 grid gap-2 sm:grid-cols-5">
                {BUCKET_KEYS.map((key) => (
                  <div key={key} className="rounded-xl border border-border/60 px-3 py-2">
                    <div className="text-[11px] text-muted-foreground">{t(`sales.bucket_${key}`)}</div>
                    <div className="mt-0.5 text-sm font-semibold tabular-nums">
                      {fmtMoney(sideTable.buckets?.[key]?.amount ?? 0)}
                    </div>
                    <div className="text-[10.5px] text-muted-foreground">
                      {t("sales.bucketCount", { n: sideTable.buckets?.[key]?.count ?? 0 })}
                    </div>
                  </div>
                ))}
              </div>

              <div className="mt-3 text-xs text-muted-foreground">
                {t("sales.agingTotal", {
                  n: sideTable.total?.count ?? 0,
                  amount: fmtMoney(sideTable.total?.amount ?? 0),
                })}
              </div>

              {(sideTable.by_counterparty || []).length > 0 ? (
                <div className="mt-2 overflow-x-auto rounded-xl border border-border/60">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-muted/30 text-muted-foreground">
                      <tr>
                        <th className="px-3 py-2">{t("sales.counterparty")}</th>
                        <th className="px-3 py-2 text-right">{t("sales.docCount")}</th>
                        {BUCKET_KEYS.map((key) => (
                          <th key={key} className="px-3 py-2 text-right">{t(`sales.bucket_${key}`)}</th>
                        ))}
                        <th className="px-3 py-2 text-right">{t("sales.total")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(sideTable.by_counterparty || []).map((row, index) => (
                        <tr key={index} className="border-t border-border/40">
                          <td className="px-3 py-2 font-medium">{String(row.counterparty ?? t("org.none"))}</td>
                          <td className="px-3 py-2 text-right tabular-nums">{Number(row.count ?? 0)}</td>
                          {BUCKET_KEYS.map((key) => (
                            <td key={key} className="px-3 py-2 text-right tabular-nums">
                              {fmtMoney(Number(row[key] ?? 0))}
                            </td>
                          ))}
                          <td className="px-3 py-2 text-right font-medium tabular-nums">
                            {fmtMoney(Number(row.total ?? 0))}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="mt-3 rounded-lg border border-dashed border-border/70 px-3 py-4 text-center text-xs text-muted-foreground">
                  {t("sales.agingEmpty")}
                </div>
              )}
            </>
          ) : (
            <div className="mt-3 text-xs text-muted-foreground">{t("sales.agingEmpty")}</div>
          )}
        </Card>
      )}
    </div>
  );
}
