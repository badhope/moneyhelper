import { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FieldError } from "@/components/ui/field-error";
import { useI18n } from "@/lib/i18n";
import { api } from "@/lib/api";
import { useMutate } from "@/lib/use-mutate";
import { cn, errMsg } from "@/lib/utils";
import { inputCls, labelCls } from "@/components/ui/field";

/** 新增负债表单。 */
export function DebtForm({ onDone }: { onDone: () => void }) {
  const { t: tt } = useI18n();
  const [f, setF] = useState({ name: "", monthly: "", balance: "", rate: "", dueDay: "" });
  const [err, setErr] = useState("");

  const debt = useMutate<undefined, undefined>({
    fn: () =>
      api("/api/debts", {
        method: "POST",
        body: JSON.stringify({
          name: f.name.trim(),
          monthly: Number(f.monthly),
          balance: Number(f.balance),
          rate: Number(f.rate) / 100,
          due_day: f.dueDay.trim(),
        }),
      }).then(() => undefined),
    key: undefined,
    onSettled: (_res, e) => {
      if (e) setErr(errMsg(e));
      else {
        setF({ name: "", monthly: "", balance: "", rate: "", dueDay: "" });
        onDone();
      }
    },
  });

  const submit = () => {
    setErr("");
    if (!f.name.trim()) { setErr(tt("entry.debtNameReq")); return; }
    if (!(Number(f.monthly) > 0)) { setErr(tt("entry.debtMonthlyReq")); return; }
    void debt.mutateAsync();
  };

  return (
    <div className="space-y-2.5">
      <div className="grid grid-cols-2 gap-2.5">
        <div>
          <label className={labelCls}>{tt("entry.name")}</label>
          <input className={cn(inputCls, !f.name.trim() && err && "border-red-400")} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder={tt("entry.debtNamePh")} />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.monthlyPay")}</label>
          <input className={cn(inputCls, Number(f.monthly) <= 0 && err && "border-red-400")} type="number" value={f.monthly} onChange={(e) => setF({ ...f, monthly: e.target.value })} placeholder="6800" min="0.01" step="any" />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.balance")}</label>
          <input className={inputCls} type="number" value={f.balance} onChange={(e) => setF({ ...f, balance: e.target.value })} placeholder="1280000" />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.rate")}</label>
          <input className={inputCls} type="number" value={f.rate} onChange={(e) => setF({ ...f, rate: e.target.value })} placeholder="3.45" />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.dueDay")}</label>
          <input className={inputCls} type="number" min="1" max="31" value={f.dueDay} onChange={(e) => setF({ ...f, dueDay: e.target.value })} placeholder="15" />
        </div>
      </div>
      {err ? <FieldError>{err}</FieldError> : null}
      <Button size="sm" onClick={submit} disabled={!f.name || debt.isPending}>
        <Plus className="w-3.5 h-3.5" /> {tt("entry.addDebt")}
      </Button>
    </div>
  );
}

