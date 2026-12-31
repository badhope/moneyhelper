import { useCallback, useEffect, useMemo, useState } from "react";
import { PackageCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { inputCls, labelCls } from "@/components/ui/field";
import {
  createPurchaseOrderReceipt,
  getPurchaseOrder,
  listPurchaseOrderReceipts,
  type GoodsReceipt,
  type PurchaseOrder,
  type PurchaseOrderLine,
} from "@/lib/api";
import { fmtDay, fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { errMsg } from "@/lib/utils";

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

/** 采购单收货登记：按 PO 明细录入本次到货数量，并展示已收与历史收货单。 */
export function PurchaseReceiptPanel({
  po,
  onClose,
  onDone,
}: {
  po: PurchaseOrder;
  onClose: () => void;
  onDone: () => void | Promise<void>;
}) {
  const { t } = useI18n();
  const [lines, setLines] = useState<PurchaseOrderLine[]>([]);
  const [receipts, setReceipts] = useState<GoodsReceipt[]>([]);
  const [qty, setQty] = useState<Record<number, string>>({});
  const [receiptDate, setReceiptDate] = useState(today);
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [detail, grns] = await Promise.all([
        getPurchaseOrder(po.id),
        listPurchaseOrderReceipts(po.id),
      ]);
      setLines(detail.lines || []);
      setReceipts(grns);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [po.id]);

  useEffect(() => {
    void load();
  }, [load]);

  const receivedByLine = useMemo(() => {
    const map: Record<number, number> = {};
    for (const r of receipts) {
      for (const l of r.lines || []) {
        map[l.po_line_id] = (map[l.po_line_id] || 0) + Number(l.quantity || 0);
      }
    }
    return map;
  }, [receipts]);

  const filled = lines
    .map((l) => ({ po_line_id: l.id, quantity: Number(qty[l.id] || 0) }))
    .filter((l) => Number.isFinite(l.quantity) && l.quantity > 0);

  async function submit() {
    if (!filled.length) {
      setError(t("procurement.receiptNeedQty"));
      return;
    }
    setBusy(true);
    setError("");
    try {
      await createPurchaseOrderReceipt(po.id, {
        receipt_date: receiptDate || undefined,
        note: note.trim(),
        lines: filled,
      });
      setQty({});
      setNote("");
      await load();
      await onDone();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-2 rounded-xl border border-primary/30 bg-primary/[0.025] p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-medium">
          <PackageCheck className="h-3.5 w-3.5 text-muted-foreground" />
          {t("procurement.receiptsTitle")} · {po.po_no}
        </div>
        <Button size="sm" variant="ghost" onClick={onClose}>
          {t("confirm.cancel")}
        </Button>
      </div>

      {error ? <div className="mt-2 rounded-lg bg-red-500/10 px-2.5 py-1.5 text-xs text-red-700">{error}</div> : null}

      {loading ? (
        <div className="mt-2 h-16 animate-pulse rounded-lg bg-muted/25" />
      ) : lines.length === 0 ? (
        <div className="mt-2 text-xs text-muted-foreground">{t("procurement.noPoLines")}</div>
      ) : (
        <>
          <div className="mt-2 overflow-x-auto rounded-lg border border-border/50 bg-background/50">
            <table className="w-full text-left text-xs">
              <thead className="bg-muted/30 text-muted-foreground">
                <tr>
                  <th className="px-2 py-1.5">{t("procurement.lineCol")}</th>
                  <th className="px-2 py-1.5 text-right">{t("procurement.orderedQty")}</th>
                  <th className="px-2 py-1.5 text-right">{t("procurement.receivedQty")}</th>
                  <th className="px-2 py-1.5 text-right">{t("procurement.receiveNow")}</th>
                </tr>
              </thead>
              <tbody>
                {lines.map((line) => {
                  const received = receivedByLine[line.id] || 0;
                  const pending = Math.max(0, Number(line.quantity) - received);
                  return (
                    <tr key={line.id} className="border-t border-border/40">
                      <td className="px-2 py-1.5">
                        <div className="font-medium">
                          {line.line_no}. {line.description || t("procurement.lineNoDesc", { n: line.line_no })}
                        </div>
                        <div className="text-[10.5px] text-muted-foreground">
                          {fmtMoney(line.unit_price)} · {fmtMoney(line.amount)}
                        </div>
                      </td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{line.quantity}</td>
                      <td className="px-2 py-1.5 text-right tabular-nums">{received}</td>
                      <td className="px-2 py-1.5 text-right">
                        <input
                          className={`${inputCls} ml-auto w-24 text-right`}
                          aria-label={t("procurement.receiveNowFor", { n: line.line_no })}
                          inputMode="decimal"
                          placeholder={`${t("procurement.pending")} ${pending}`}
                          value={qty[line.id] || ""}
                          disabled={pending <= 0}
                          onChange={(e) => setQty((prev) => ({ ...prev, [line.id]: e.target.value }))}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="mt-2 flex flex-wrap items-end gap-2">
            <div className="w-36">
              <label className={labelCls} htmlFor={`grn-date-${po.id}`}>{t("procurement.receiptDate")}</label>
              <input
                id={`grn-date-${po.id}`}
                type="date"
                className={inputCls}
                value={receiptDate}
                onChange={(e) => setReceiptDate(e.target.value)}
              />
            </div>
            <div className="min-w-[160px] flex-1">
              <label className={labelCls} htmlFor={`grn-note-${po.id}`}>{t("procurement.receiptNote")}</label>
              <input
                id={`grn-note-${po.id}`}
                className={inputCls}
                value={note}
                maxLength={200}
                onChange={(e) => setNote(e.target.value)}
              />
            </div>
            <Button size="sm" onClick={() => void submit()} disabled={busy || !filled.length}>
              {t("procurement.receiveSubmit")}
            </Button>
          </div>

          {receipts.length > 0 ? (
            <div className="mt-3 border-t border-border/40 pt-2">
              <div className="mb-1 text-[11px] font-medium text-muted-foreground">{t("procurement.receiptHistory")}</div>
              <div className="space-y-1">
                {receipts.map((r) => (
                  <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <span className="font-mono text-muted-foreground">{r.grn_no}</span>
                    <span>{fmtDay(r.receipt_date)}{r.note ? ` · ${r.note}` : ""}</span>
                    <span className="tabular-nums">{fmtMoney(r.total_amount)}</span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
