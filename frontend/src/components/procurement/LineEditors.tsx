import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { inputCls } from "@/components/ui/field";
import type { PurchaseOrderLine } from "@/lib/api";
import { fmtMoney } from "@/lib/format";
import { useI18n } from "@/lib/i18n";

export type OrderLineDraft = { description: string; quantity: string; unit_price: string };
export type PayableLineDraft = { po_line_id: number; description: string; quantity: string; unit_price: string };

/** 采购单明细行编辑（创建采购单时可选，不填则退回整单金额）。 */
export function OrderLinesEditor({
  rows,
  onChange,
}: {
  rows: OrderLineDraft[];
  onChange: (rows: OrderLineDraft[]) => void;
}) {
  const { t } = useI18n();
  const subtotal = rows.reduce((sum, r) => {
    const q = Number(r.quantity);
    const p = Number(r.unit_price);
    return sum + (Number.isFinite(q) && Number.isFinite(p) && q > 0 && p >= 0 ? q * p : 0);
  }, 0);
  return (
    <div className="mt-2 rounded-xl border border-border/60 p-2">
      <div className="mb-1.5 flex items-center justify-between">
        <span className="text-xs font-medium text-muted-foreground">{t("procurement.linesTitle")}</span>
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => onChange([...rows, { description: "", quantity: "", unit_price: "" }])}
        >
          <Plus className="mr-1 h-3 w-3" />
          {t("procurement.addLine")}
        </Button>
      </div>
      <div className="space-y-1.5">
        {rows.map((row, index) => (
          <div key={index} className="grid gap-1.5 sm:grid-cols-[minmax(0,1fr)_90px_110px_110px_32px]">
            <input
              className={inputCls}
              aria-label={t("procurement.lineDesc", { n: index + 1 })}
              placeholder={t("procurement.lineDescPh")}
              value={row.description}
              onChange={(e) => onChange(rows.map((r, i) => (i === index ? { ...r, description: e.target.value } : r)))}
            />
            <input
              className={inputCls}
              aria-label={t("procurement.lineQty", { n: index + 1 })}
              inputMode="decimal"
              placeholder={t("procurement.qtyPh")}
              value={row.quantity}
              onChange={(e) => onChange(rows.map((r, i) => (i === index ? { ...r, quantity: e.target.value } : r)))}
            />
            <input
              className={inputCls}
              aria-label={t("procurement.lineUnitPrice", { n: index + 1 })}
              inputMode="decimal"
              placeholder={t("procurement.unitPricePh")}
              value={row.unit_price}
              onChange={(e) => onChange(rows.map((r, i) => (i === index ? { ...r, unit_price: e.target.value } : r)))}
            />
            <div className="flex items-center justify-end px-1 text-xs tabular-nums text-muted-foreground">
              {fmtMoney(Number(row.quantity || 0) * Number(row.unit_price || 0))}
            </div>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              aria-label={t("procurement.removeLine", { n: index + 1 })}
              onClick={() => onChange(rows.length > 1 ? rows.filter((_, i) => i !== index) : [{ description: "", quantity: "", unit_price: "" }])}
            >
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          </div>
        ))}
      </div>
      <div className="mt-2 text-right text-[11px] text-muted-foreground">
        {t("procurement.linesSubtotal")}: <span className="font-medium tabular-nums text-foreground">{fmtMoney(subtotal)}</span>
      </div>
    </div>
  );
}

/** 应付单明细行（关联采购单后按到货行开票，支持改单价用于三单匹配）。 */
export function PayableLinesEditor({
  poLines,
  rows,
  onChange,
}: {
  poLines: PurchaseOrderLine[];
  rows: PayableLineDraft[];
  onChange: (rows: PayableLineDraft[]) => void;
}) {
  const { t } = useI18n();
  if (!poLines.length) return null;
  return (
    <div className="mt-2 rounded-xl border border-border/60 p-2">
      <div className="mb-1.5 text-xs font-medium text-muted-foreground">
        {t("procurement.payableLinesHint")}
      </div>
      <div className="space-y-1.5">
        {poLines.map((line) => {
          const row = rows.find((r) => r.po_line_id === line.id) || {
            po_line_id: line.id,
            description: line.description,
            quantity: "",
            unit_price: String(line.unit_price),
          };
          const update = (patch: Partial<PayableLineDraft>) =>
            onChange(
              rows.some((r) => r.po_line_id === line.id)
                ? rows.map((r) => (r.po_line_id === line.id ? { ...r, ...patch } : r))
                : [...rows, { ...row, ...patch }],
            );
          const amount = Number(row.quantity || 0) * Number(row.unit_price || 0);
          return (
            <div
              key={line.id}
              className="grid items-end gap-1.5 rounded-lg border border-border/50 p-2 sm:grid-cols-[minmax(0,1fr)_90px_100px_90px_100px]"
            >
              <div className="min-w-0">
                <div className="truncate text-xs font-medium">
                  {line.line_no}. {line.description || t("procurement.lineNoDesc", { n: line.line_no })}
                </div>
                <div className="text-[10.5px] text-muted-foreground">
                  {t("procurement.orderedQty")} {line.quantity} · {t("procurement.poUnitPrice")} {fmtMoney(line.unit_price)}
                </div>
              </div>
              <input
                className={inputCls}
                aria-label={t("procurement.billQtyFor", { n: line.line_no })}
                inputMode="decimal"
                placeholder={t("procurement.billQtyPh")}
                value={row.quantity}
                onChange={(e) => update({ quantity: e.target.value })}
              />
              <input
                className={inputCls}
                aria-label={t("procurement.billPriceFor", { n: line.line_no })}
                inputMode="decimal"
                placeholder={String(line.unit_price)}
                value={row.unit_price}
                onChange={(e) => update({ unit_price: e.target.value })}
              />
              <div className="px-1 text-right text-xs tabular-nums text-muted-foreground">
                {fmtMoney(Number.isFinite(amount) ? amount : 0)}
              </div>
              <div className="text-right text-[10.5px] text-muted-foreground">
                {row.quantity && Number(row.quantity) > 0 ? t("procurement.lineIncluded") : t("procurement.lineSkipped")}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
