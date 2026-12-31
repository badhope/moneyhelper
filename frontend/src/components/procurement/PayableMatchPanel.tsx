import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ClipboardCheck, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { inputCls, labelCls } from "@/components/ui/field";
import { getPayableMatch, type Payable, type PayableMatch } from "@/lib/api";
import { fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { errMsg } from "@/lib/utils";

/** 三单匹配（采购单 / 收货单 / 应付发票）结果查看与容差调整。 */
export function PayableMatchPanel({ payable, onClose }: { payable: Payable; onClose: () => void }) {
  const { t } = useI18n();
  const [priceTol, setPriceTol] = useState("2");
  const [qtyTol, setQtyTol] = useState("0");
  const [data, setData] = useState<PayableMatch | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(
    async (price = priceTol, qty = qtyTol) => {
      setLoading(true);
      setError("");
      try {
        const p = Number(price);
        const q = Number(qty);
        const res = await getPayableMatch(payable.id, {
          priceTolerancePct: Number.isFinite(p) ? p : undefined,
          qtyTolerancePct: Number.isFinite(q) ? q : undefined,
        });
        setData(res);
      } catch (e) {
        setError(errMsg(e));
        setData(null);
      } finally {
        setLoading(false);
      }
    },
    [payable.id, priceTol, qtyTol],
  );

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [payable.id]);

  return (
    <div className="mt-2 rounded-xl border border-primary/30 bg-primary/[0.025] p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-medium">
          <ClipboardCheck className="h-3.5 w-3.5 text-muted-foreground" />
          {t("procurement.matchTitle")} · {payable.payable_no}
        </div>
        <div className="flex items-end gap-1.5">
          <div className="w-24">
            <label className={labelCls} htmlFor={`match-price-${payable.id}`}>{t("procurement.priceTol")}</label>
            <input
              id={`match-price-${payable.id}`}
              className={inputCls}
              inputMode="decimal"
              value={priceTol}
              onChange={(e) => setPriceTol(e.target.value)}
            />
          </div>
          <div className="w-24">
            <label className={labelCls} htmlFor={`match-qty-${payable.id}`}>{t("procurement.qtyTol")}</label>
            <input
              id={`match-qty-${payable.id}`}
              className={inputCls}
              inputMode="decimal"
              value={qtyTol}
              onChange={(e) => setQtyTol(e.target.value)}
            />
          </div>
          <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
            {t("procurement.rematch")}
          </Button>
          <Button size="sm" variant="ghost" onClick={onClose}>
            {t("confirm.cancel")}
          </Button>
        </div>
      </div>

      {error ? <div className="mt-2 rounded-lg bg-red-500/10 px-2.5 py-1.5 text-xs text-red-700">{error}</div> : null}

      {loading ? (
        <div className="mt-2 h-16 animate-pulse rounded-lg bg-muted/25" />
      ) : data ? (
        <>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
            {data.matched ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/40 px-2 py-0.5 text-emerald-700">
                <CheckCircle2 className="h-3.5 w-3.5" />
                {t("procurement.matched")}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full border border-red-500/40 px-2 py-0.5 text-red-700">
                <XCircle className="h-3.5 w-3.5" />
                {t("procurement.unmatched")}
              </span>
            )}
            {!data.matched && data.reason ? (
              <span className="text-muted-foreground">
                {t("procurement.matchReason")}:{" "}
                {/^[A-Z_]+$/.test(data.reason)
                  ? t(`procurement.matchCode.${data.reason}`)
                  : data.reason}
              </span>
            ) : null}
            {data.po_id ? (
              <span className="text-muted-foreground">
                {t("procurement.matchPoRef")} PO #{data.po_id}
              </span>
            ) : null}
          </div>

          {data.discrepancies.length > 0 ? (
            <ul className="mt-2 space-y-1 rounded-lg bg-red-500/5 px-2.5 py-2 text-xs text-red-700">
              {data.discrepancies.map((d, i) => (
                <li key={i}>
                  [{d.code}] {d.message}
                </li>
              ))}
            </ul>
          ) : null}

          {data.lines.length > 0 ? (
            <div className="mt-2 overflow-x-auto rounded-lg border border-border/50 bg-background/50">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/30 text-muted-foreground">
                  <tr>
                    <th className="px-2 py-1.5">{t("procurement.lineCol")}</th>
                    <th className="px-2 py-1.5 text-right">{t("procurement.orderedQty")}</th>
                    <th className="px-2 py-1.5 text-right">{t("procurement.receivedQty")}</th>
                    <th className="px-2 py-1.5 text-right">{t("procurement.billedQty")}</th>
                    <th className="px-2 py-1.5 text-right">{t("procurement.poUnitPrice")}</th>
                    <th className="px-2 py-1.5 text-right">{t("procurement.billedUnitPrice")}</th>
                    <th className="px-2 py-1.5 text-right">{t("procurement.matchCheck")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.lines.map((line) => (
                    <tr key={line.po_line_id} className="border-t border-border/40">
                      <td className="px-2 py-1.5">
                        {line.line_no}. {line.description || t("procurement.lineNoDesc", { n: line.line_no })}
                      </td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{line.ordered_qty}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{line.received_qty}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{line.billed_qty}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{fmtMoney(line.po_unit_price)}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{fmtMoney(line.billed_unit_price)}</td>
                      <td className="px-2 py-1.5 text-right">
                        <span className={line.qty_ok ? "text-emerald-700" : "text-red-700"}>
                          {t("procurement.qtyShort")}{line.qty_ok ? "✓" : "✗"}
                        </span>
                        {" · "}
                        <span className={line.price_ok ? "text-emerald-700" : "text-red-700"}>
                          {t("procurement.priceShort")}{line.price_ok ? "✓" : "✗"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
            {data.totals.po_amount != null ? (
              <span>
                {t("procurement.matchPoTotal")}: <span className="tabular-nums text-foreground">{fmtMoney(data.totals.po_amount)}</span>
              </span>
            ) : null}
            {data.totals.received_value != null ? (
              <span>
                {t("procurement.matchReceivedValue")}: <span className="tabular-nums text-foreground">{fmtMoney(data.totals.received_value)}</span>
              </span>
            ) : null}
            {data.totals.billed_total != null ? (
              <span>
                {t("procurement.matchBilledTotal")}: <span className="tabular-nums text-foreground">{fmtMoney(data.totals.billed_total)}</span>
              </span>
            ) : null}
            <span>
              {t("procurement.matchPayableAmount")}: <span className="tabular-nums text-foreground">{fmtMoney(data.totals.payable_amount ?? payable.amount)}</span>
            </span>
          </div>
        </>
      ) : null}
    </div>
  );
}
