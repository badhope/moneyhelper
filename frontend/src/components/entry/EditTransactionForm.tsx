import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { FieldError } from "@/components/ui/field-error";
import { useI18n } from "@/lib/i18n";
import { api } from "@/lib/api";
import { useMutate } from "@/lib/use-mutate";
import { errMsg } from "@/lib/utils";
import { CATEGORY_OPTIONS, CAT_LABEL_KEYS } from "@/lib/kinds";
import { inputCls, labelCls } from "@/components/ui/field";

/** 编辑已有流水：提交 PUT /api/transactions/:id。 */
export function EditTransactionForm({
  tx,
  onCancel,
  onDone,
}: {
  tx: {
    id: number;
    date: string;
    item: string;
    category: string;
    amount: number;
    note?: string;
    tags?: string;
    reconciled?: number;
    currency?: string;
    orig_amount?: number | null;
    fx_rate?: number;
  };
  onCancel: () => void;
  onDone: () => void;
}) {
  const { t: tt } = useI18n();
  // 外币流水：编辑的是原币金额（currency 随提交，后端按当日汇率折算基准币）
  const origSigned = tx.orig_amount ?? tx.amount;
  const [f, setF] = useState({
    date: tx.date,
    item: tx.item,
    category: tx.category,
    amount: String(Math.abs(origSigned)),
    sign: origSigned > 0 ? "+" : "-",
    currency: tx.currency ?? "",
    note: tx.note ?? "",
    tags: tx.tags ?? "",
    reconciled: !!tx.reconciled,
  });
  const [err, setErr] = useState("");
  const [codes, setCodes] = useState<string[]>([]);

  useEffect(() => {
    let alive = true;
    api<{ currencies: { code: string }[] }>("/api/currency")
      .then((d) => {
        if (alive) setCodes((d.currencies ?? []).map((c) => c.code));
      })
      .catch(() => {
        /* 取不到币种字典时仍可编辑原币种 */
      });
    return () => {
      alive = false;
    };
  }, []);

  const edit = useMutate<undefined, undefined>({
    fn: () => {
      const amt = Number(f.amount);
      const signed = f.sign === "+" ? amt : -amt;
      return api(`/api/transactions/${tx.id}`, {
        method: "PUT",
        body: JSON.stringify({
          date: f.date,
          item: f.item.trim(),
          category: f.category,
          amount: signed,
          ...(f.currency ? { currency: f.currency } : {}),
          note: f.note.trim(),
          tags: f.tags.trim(),
          reconciled: f.reconciled,
        }),
      }).then(() => undefined);
    },
    key: "entry.editSaved",
    vars: () => ({ name: f.item }),
    silentError: true,
    onSettled: (_res, e) => {
      if (e) setErr(errMsg(e));
      else onDone();
    },
  });

  const submit = () => {
    setErr("");
    const amt = Number(f.amount);
    if (!f.item.trim() || !(amt > 0)) {
      setErr(tt("entry.posNumErr"));
      return;
    }
    void edit.mutateAsync();
  };

  return (
    <div className="space-y-2.5">
      <div className="text-xs font-medium text-muted-foreground">{tt("entry.editTx", { item: tx.item })}</div>
      <div className="grid grid-cols-2 gap-2.5">
        <div>
          <label className={labelCls}>{tt("entry.date")}</label>
          <input className={inputCls} type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.category")}</label>
          <select className={inputCls} value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
            {CATEGORY_OPTIONS.map((c) => (
              <option key={c} value={c}>{tt(CAT_LABEL_KEYS[c] ?? "entry.catOther")}</option>
            ))}
          </select>
        </div>
        <div>
          <label className={labelCls}>{tt("entry.name")}</label>
          <input className={inputCls} value={f.item} onChange={(e) => setF({ ...f, item: e.target.value })} />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.amount")}</label>
          <div className="flex gap-1">
            <select
              className="rounded-lg border border-input bg-background px-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              value={f.sign}
              onChange={(e) => setF({ ...f, sign: e.target.value })}
            >
              <option value="-">-</option>
              <option value="+">+</option>
            </select>
            <input
              className={inputCls}
              type="number"
              value={f.amount}
              onChange={(e) => setF({ ...f, amount: e.target.value })}
            />
          </div>
        </div>
        <div>
          <label className={labelCls}>{tt("entry.currency")}</label>
          <select
            className={inputCls}
            value={f.currency}
            onChange={(e) => setF({ ...f, currency: e.target.value })}
            aria-label={tt("entry.currency")}
          >
            <option value="">{tt("entry.currencyDefault")}</option>
            {Array.from(new Set([...codes, ...(f.currency ? [f.currency] : [])])).map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>
      </div>
      {tx.fx_rate && tx.fx_rate !== 1 && tx.orig_amount != null ? (
        <div className="text-[11px] text-muted-foreground">
          {tt("entry.fxHint", { cur: tx.currency ?? "", amt: String(Math.abs(tx.orig_amount)), rate: String(tx.fx_rate) })}
        </div>
      ) : null}
      <div className="grid grid-cols-2 gap-2.5">
        <div>
          <label className={labelCls}>{tt("entry.tags")}</label>
          <input className={inputCls} value={f.tags} onChange={(e) => setF({ ...f, tags: e.target.value })} placeholder={tt("entry.tagsPh")} />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.note")}</label>
          <input className={inputCls} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder={tt("entry.notePh")} />
        </div>
      </div>
      <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <input type="checkbox" checked={f.reconciled} onChange={(e) => setF({ ...f, reconciled: e.target.checked })} />
        {tt("entry.reconciled")}
      </label>
      {err ? <FieldError>{err}</FieldError> : null}
      <div className="flex gap-2">
        <Button size="sm" variant="outline" onClick={onCancel}>
          {tt("entry.cancel")}
        </Button>
        <Button size="sm" onClick={submit} disabled={!f.item || !f.amount || edit.isPending}>
          {tt("entry.save")}
        </Button>
      </div>
    </div>
  );
}

