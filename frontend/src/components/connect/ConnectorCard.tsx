import { ExternalLink, Globe2, Link2, Plug, RefreshCw, ShieldCheck, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type { Connection, Connector } from "@/lib/use-connect";
import { CATEGORY_ICON, CONTROL_STYLE, KIND_ICON, STATUS_STYLE } from "./ConnectShared";

export function ConnectorCard({
  item,
  onCreate,
  onSync,
  onDelete,
  onPair,
  busy,
}: {
  item: Connector;
  onCreate: (item: Connector) => void;
  onSync: (conn: Connection) => void;
  onDelete: (conn: Connection) => void;
  onPair: (item: Connector) => void;
  busy: boolean;
}) {
  const { t } = useI18n();
  const Icon = CATEGORY_ICON[item.category] ?? Plug;
  const Kind = KIND_ICON[item.kind] ?? Globe2;
  const auto = item.automation === "auto";

  return (
    <div className="flex h-full flex-col rounded-[var(--radius)] border border-border/70 bg-card p-3">
      <div className="flex items-start gap-2">
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
          <Icon className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <span className="truncate text-[13.5px] font-semibold">{item.name}</span>
            <Badge variant={auto ? "ok" : item.automation === "semi" ? "warn" : "muted"} className="shrink-0 px-1.5 py-0 text-[10px]">
              {t(`connect.auto.${item.automation}`)}
            </Badge>
            <span
              className={cn(
                "shrink-0 rounded-full border px-1.5 py-0 text-[10px]",
                CONTROL_STYLE[item.control],
              )}
              title={t(`connect.controlHint.${item.control}`)}
            >
              {t(`connect.control.${item.control}`)}
            </span>
          </div>
          <div className="mt-0.5 flex items-center gap-1 text-[11px] text-muted-foreground">
            <Kind className="h-3 w-3" />
            {t(`connect.kind.${item.kind}`)}
            {item.supports_trade ? (
              <span className="ml-1 inline-flex items-center gap-0.5 text-amber-600 dark:text-amber-400">
                <ShieldCheck className="h-3 w-3" />
                {t("connect.tradeCapable")}
              </span>
            ) : null}
          </div>
        </div>
      </div>

      <p className="mt-2 line-clamp-2 text-[11.5px] leading-relaxed text-muted-foreground">{item.note}</p>

      <div className="mt-2 flex flex-wrap gap-1">
        {item.capabilities.map((c) => (
          <span key={c} className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t(`connect.cap.${c}`)}
          </span>
        ))}
      </div>

      {item.connections.length > 0 && (
        <div className="mt-2 space-y-1.5 border-t border-border/60 pt-2">
          {item.connections.map((conn) => (
            <div key={conn.id} className="flex items-center gap-1.5 text-[11.5px]">
              <span className="min-w-0 flex-1 truncate">
                {conn.label}
                {conn.account_ref ? <span className="text-muted-foreground"> · {conn.account_ref}</span> : null}
              </span>
              <Badge variant={STATUS_STYLE[conn.status] as "ok" | "muted" | "warn" | "danger"} className="px-1.5 py-0 text-[10px]">
                {t(`connect.status.${conn.status}`)}
              </Badge>
              <button
                type="button"
                aria-label={t("connect.sync")}
                disabled={busy}
                onClick={() => onSync(conn)}
                className="rounded p-1 text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-50"
              >
                <RefreshCw className={cn("h-3.5 w-3.5", busy && "animate-spin")} />
              </button>
              <button
                type="button"
                aria-label={t("connect.remove")}
                onClick={() => onDelete(conn)}
                className="rounded p-1 text-muted-foreground hover:bg-accent hover:text-down"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
          {item.connections.some((c) => c.last_error) && (
            <div className="truncate text-[10.5px] text-down">
              {item.connections.find((c) => c.last_error)?.last_error}
            </div>
          )}
        </div>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-1.5 pt-1">
        <Button size="sm" variant={auto ? "default" : "outline"} disabled={busy} onClick={() => onCreate(item)}>
          {auto ? t("connect.connect") : t("connect.addAccount")}
        </Button>
        {item.kind === "browser_login" && (
          <Button size="sm" variant="ghost" onClick={() => onPair(item)}>
            <Link2 className="mr-1 h-3.5 w-3.5" />
            {t("connect.pair")}
          </Button>
        )}
        {(item.login_url || item.data_url) && (
          <a
            href={item.login_url || item.data_url}
            target="_blank"
            rel="noreferrer noopener"
            className="inline-flex items-center gap-0.5 text-[11.5px] text-primary hover:underline"
          >
            {t("connect.openSite")}
            <ExternalLink className="h-3 w-3" />
          </a>
        )}
      </div>
    </div>
  );
}
