import { fmtMoney, fmtPct, pnlClass } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type { MoverItem } from "@/lib/use-connect";

/** 涨跌幅可视化：以 0 为中心向两侧生长的横条，长度按当前榜单最大绝对值归一。
 *  表格只给数字，扫不出"谁强谁弱"；横条能让人在几秒内完成强弱排序感知。 */
export function MoverBars({ items }: { items: MoverItem[] }) {
  const { t } = useI18n();
  const maxAbs = Math.max(1, ...items.map((m) => Math.abs(m.change_pct ?? 0)));
  return (
    <div className="space-y-1">
      {items.map((m) => {
        const pct = m.change_pct ?? 0;
        const width = Math.min(50, (Math.abs(pct) / maxAbs) * 50);
        return (
          <div
            key={m.symbol}
            className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 rounded-md px-1.5 py-1.5 transition-colors hover:bg-muted/30"
          >
            <div className="flex min-w-0 items-center gap-2">
              <span className={cn("h-7 w-1 shrink-0 rounded-full bg-current", pnlClass(pct))} />
              <div className="min-w-0">
                <div className="flex min-w-0 items-baseline gap-1.5">
                  <span className="truncate text-[12.5px] font-medium">{m.name}</span>
                  <span className="shrink-0 text-[10px] tabular-nums text-muted-foreground">{m.symbol}</span>
                </div>
                <div className="truncate text-[10.5px] text-muted-foreground">
                  {t("connect.colPrice")} <span className="tabular-nums text-foreground/80">{m.price ?? "-"}</span>
                  {m.amount != null && (
                    <> · {t("connect.colAmount")} <span className="tabular-nums">{fmtMoney(m.amount, false, true)}</span></>
                  )}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <div className="relative h-2 w-16 overflow-hidden rounded-full bg-muted sm:w-32">
                <span className="absolute inset-y-0 left-1/2 w-px bg-border" />
                <span
                  className={cn("absolute inset-y-0 rounded-full bg-current", pnlClass(pct))}
                  style={{ left: pct >= 0 ? "50%" : undefined, right: pct < 0 ? "50%" : undefined, width: `${width}%` }}
                />
              </div>
              <span className={cn("w-14 text-right text-[11.5px] tabular-nums", pnlClass(pct))}>{fmtPct(pct, true)}</span>
            </div>
          </div>
        );
      })}
    </div>
  );
}
