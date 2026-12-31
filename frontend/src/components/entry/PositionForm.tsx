import { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FieldError } from "@/components/ui/field-error";
import { useI18n } from "@/lib/i18n";
import { api } from "@/lib/api";
import { useMutate } from "@/lib/use-mutate";
import { errMsg } from "@/lib/utils";
import { KIND_OPTIONS, KIND_LABEL_KEYS } from "@/lib/kinds";
import { inputCls, labelCls } from "@/components/ui/field";

/** 新增持仓表单。 */
export function PositionForm({ onDone }: { onDone: () => void }) {
  const { t: tt } = useI18n();
  const [f, setF] = useState({
    symbol: "",
    name: "",
    kind: "股票",
    industry: "其他",
    shares: "",
    cost: "",
    last: "",
  });
  const [err, setErr] = useState("");

  const pos = useMutate<undefined, undefined>({
    fn: () =>
      api("/api/positions", {
        method: "POST",
        body: JSON.stringify({
          symbol: f.symbol.trim(),
          name: f.name.trim(),
          kind: f.kind,
          industry: f.industry.trim() || "其他",
          shares: Number(f.shares),
          cost: Number(f.cost),
          last: Number(f.last),
        }),
      }).then(() => undefined),
    key: undefined,
    silentError: true,
    onSettled: (_res, e) => {
      if (e) setErr(errMsg(e));
      else onDone();
    },
  });

  const submit = () => {
    setErr("");
    const shares = Number(f.shares);
    const cost = Number(f.cost);
    const last = Number(f.last);
    if (!f.symbol.trim()) {
      setErr(tt("entry.posCodeReq"));
      return;
    }
    if (!(shares > 0) || !(cost >= 0) || !(last >= 0)) {
      setErr(tt("entry.posNumErr"));
      return;
    }
    void pos.mutateAsync();
  };

  return (
    <div className="space-y-2.5">
      <div className="grid grid-cols-2 gap-2.5">
        <div>
          <label className={labelCls}>{tt("entry.posCode")}</label>
          <input className={inputCls} maxLength={6} value={f.symbol} onChange={(e) => setF({ ...f, symbol: e.target.value })} placeholder="600519" />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.name")}</label>
          <input className={inputCls} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder={tt("entry.posNamePh")} />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.kind")}</label>
          <select className={inputCls} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
            {KIND_OPTIONS.map((k) => (
              <option key={k} value={k}>{tt(KIND_LABEL_KEYS[k] ?? "entry.kindOther")}</option>
            ))}
          </select>
        </div>
        <div>
          <label className={labelCls}>{tt("entry.industry")}</label>
          <input className={inputCls} value={f.industry} onChange={(e) => setF({ ...f, industry: e.target.value })} placeholder={tt("entry.industryPh")} />
        </div>
        <div>
          <label className={labelCls}>{tt("entry.shares")}</label>
          <input className={inputCls} type="number" value={f.shares} min="0.01" step="any" onChange={(e) => setF({ ...f, shares: e.target.value })} placeholder="100" />
        </div>
        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className={labelCls}>{tt("entry.costPrice")}</label>
            <input className={inputCls} type="number" value={f.cost} min="0" step="any" onChange={(e) => setF({ ...f, cost: e.target.value })} placeholder="1680" />
          </div>
          <div>
            <label className={labelCls}>{tt("entry.currentPrice")}</label>
            <input className={inputCls} type="number" value={f.last} min="0" step="any" onChange={(e) => setF({ ...f, last: e.target.value })} placeholder="1521" />
          </div>
        </div>
      </div>
      {err ? <FieldError>{err}</FieldError> : null}
      <Button size="sm" onClick={submit} disabled={!f.symbol || !f.shares || !f.cost || !f.last || pos.isPending}>
        <Plus className="w-3.5 h-3.5" /> {tt("entry.addPosition")}
      </Button>
    </div>
  );
}


