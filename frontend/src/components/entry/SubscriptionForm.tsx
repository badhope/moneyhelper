import { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FieldError } from "@/components/ui/field-error";
import { useI18n } from "@/lib/i18n";
import { api } from "@/lib/api";
import { useMutate } from "@/lib/use-mutate";
import { cn, errMsg } from "@/lib/utils";
import { inputCls, labelCls } from "@/components/ui/field";

/** 新增订阅表单。 */
export function SubscriptionForm({ onDone }: { onDone: () => void }) {
  const { t: tt } = useI18n();
  const [f, setF] = useState({ name: "", monthly: "", dueDay: "", note: "", autoPost: false });
  const [err, setErr] = useState("");

  const sub = useMutate<undefined, undefined>({
    fn: () =>
      api("/api/subscriptions", {
        method: "POST",
        body: JSON.stringify({
          name: f.name.trim(),
          monthly: Number(f.monthly),
          due_day: f.dueDay.trim(),
          note: f.note.trim(),
          auto_post: f.autoPost,
        }),
      }).then(() => undefined),
    key: undefined,
    silentError: true,
    onSettled: (_res, e) => {
      if (e) setErr(errMsg(e));
      else {
        setF({ name: "", monthly: "", dueDay: "", note: "", autoPost: false });
        onDone();
      }
    },
  });

  const submit = () => {
    setErr("");
    if (!f.name.trim()) { setErr(tt("entry.subNameReq")); return; }
    if (!(Number(f.monthly) > 0)) { setErr(tt("entry.subMonthlyReq")); return; }
    void sub.mutateAsync();
  };

  return (
    <div className="space-y-2.5">
      <div className="grid grid-cols-2 gap-2.5">
        <div>
          <label className={labelCls}>{tt("entry.name")}</label>
          <input className={cn(inputCls, !f.name.trim() && err && "border-red-400")} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder={tt("entry.subNamePh")} />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.monthlyCost")}</label>
          <input className={cn(inputCls, Number(f.monthly) <= 0 && err && "border-red-400")} type="number" value={f.monthly} onChange={(e) => setF({ ...f, monthly: e.target.value })} placeholder="68" min="0.01" step="any" />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.dueDay")}</label>
          <input className={inputCls} type="number" min="1" max="31" value={f.dueDay} onChange={(e) => setF({ ...f, dueDay: e.target.value })} placeholder="5" />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.note")}</label>
          <input className={inputCls} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder={tt("entry.notePh")} />
        </div>
      </div>
      <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <input type="checkbox" checked={f.autoPost} onChange={(e) => setF({ ...f, autoPost: e.target.checked })} />
        {tt("entry.autoPostSub")}
      </label>
      {err ? <FieldError>{err}</FieldError> : null}
      <Button size="sm" onClick={submit} disabled={!f.name || !f.monthly || sub.isPending}>
        <Plus className="w-3.5 h-3.5" /> {tt("entry.addSubscription")}
      </Button>
    </div>
  );
}

