/** 连接中心：把「外部平台」变成「一条连接」。
 *
 * 入口只做布局与 Tab 组合；数据编排在 `connect/useConnectPage`，卡片与 Tab 子模块在
 * `components/connect/`（ConnectorCard / AccountGatewayCard / SourcesTab / OrdersTab 等）。
 *
 * 页面结构（按用户实际动手顺序）：
 *   1. 顶部：能自动接的（公开源）直接连；需要登录的给配对码与官方入口
 *   2. 行情直连：指数 / 涨跌榜 / 基金净值，全部免登录实时拉
 *   3. 连接器目录：按分类分组，每个平台标明「怎么连、你能少做多少事」
 *   4. 账单收件箱：官方导出 CSV 丢进去，自动解析入账
 *   5. 交易指令：模拟盘直接成交；实盘生成交接单跳券商
 *
 * 设计原则：所有外部失败都显示原因与替代路径，不显示 0 也不留空白。
 */

import {
  ArrowRight,
  CheckCircle2,
  ClipboardCopy,
  ExternalLink,
  FileSpreadsheet,
  FolderOpen,
  Inbox,
  Link2,
  Loader2,
  Plug,
  RefreshCw,
  ScanLine,
  ShieldCheck,
  Unplug,
} from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm";
import { Skeleton } from "@/components/ui/skeleton";
import { PillTabs } from "@/components/ui/pill-tabs";
import {
  BreadthCard,
  BrokerConfigCard,
  ConditionalCard,
  ExecuteStatusCard,
  HoldingsImportCard,
  InvoiceCard,
  PdfStatementCard,
  PretradeCard,
  RecategorizeCard,
  RiskSettingsCard,
  StockProfileCard,
} from "@/components/ConnectDeepPanels";
import { copyText } from "@/lib/clipboard";
import { cn, errMsg } from "@/lib/utils";
import { AccountGatewayCard } from "./connect/AccountGatewayCard";
import { ConnectorCard } from "./connect/ConnectorCard";
import { OrdersTab } from "./connect/OrdersTab";
import { SourcesTab } from "./connect/SourcesTab";
import { useConnectPage } from "./connect/useConnectPage";

export function ConnectPage() {
  const {
    t,
    lang,
    toast,
    catalogQuery,
    statusQuery,
    inboxQuery,
    intentsQuery,
    indicesQuery,
    moversQuery,
    fundQuery,
    tab,
    setTab,
    moverKind,
    setMoverKind,
    fundCodes,
    setFundCodes,
    pendingDeleteConn,
    setPendingDeleteConn,
    pairInfo,
    setPairInfo,
    draft,
    setDraft,
    scanInbox,
    createIntent,
    executeIntent,
    rejectIntent,
    syncAll,
    catalog,
    busy,
    connectedCount,
    autoCount,
    total,
    sourceStatus,
    sourceOk,
    openIntents,
    doCreate,
    doSync,
    doPair,
    doDelete,
    doScan,
    doCreateIntent,
    doExecute,
    doReject,
  } = useConnectPage();

  if (catalogQuery.isPending) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-20 w-full rounded-[var(--radius)]" />
        <Skeleton className="h-40 w-full rounded-[var(--radius)]" />
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* 顶部：一句话说明能自动到什么程度 */}
      <Card className="p-[var(--card-pad)]">
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5 text-[13.5px] font-semibold">
              <Plug className="h-4 w-4 text-primary" />
              {t("connect.title")}
            </div>
            <p className="mt-1 max-w-3xl text-[12px] leading-relaxed text-muted-foreground">
              {t("connect.intro")}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="rounded-lg bg-muted/40 px-2.5 py-1.5 text-[11px]">
              <span className="text-muted-foreground">{t("connect.statSources")}</span>{" "}
              <span className="font-semibold tabular-nums">{sourceOk}/{sourceStatus.length || 3}</span>
            </div>
            <div className="rounded-lg bg-muted/40 px-2.5 py-1.5 text-[11px]">
              <span className="text-muted-foreground">{t("connect.statConnected")}</span>{" "}
              <span className="font-semibold tabular-nums">{connectedCount}/{total}</span>
            </div>
            <div className="rounded-lg bg-muted/40 px-2.5 py-1.5 text-[11px]">
              <span className="text-muted-foreground">{t("connect.statAuto")}</span>{" "}
              <span className="font-semibold tabular-nums">{autoCount}</span>
            </div>
            <Button size="sm" variant="outline" onClick={() => setTab("connectors")}>
              <Plug className="mr-1 h-3.5 w-3.5" />
              {t("connect.openAccounts")}
            </Button>
            <Button size="sm" variant="outline" disabled={syncAll.isPending} onClick={() => void syncAll.mutateAsync().then(() => toast(t("connect.syncOk"), "ok")).catch((e) => toast(errMsg(e), "error"))}>
              <RefreshCw className={cn("mr-1 h-3.5 w-3.5", syncAll.isPending && "animate-spin")} />
              {t("connect.syncAll")}
            </Button>
          </div>
        </div>

        <div className="mt-3">
          <PillTabs
            value={tab}
            onChange={setTab}
            size="sm"
            options={[
              { value: "sources", label: t("connect.tabSources") },
              { value: "connectors", label: t("connect.tabConnectors") },
              { value: "inbox", label: t("connect.tabInbox") },
              { value: "orders", label: t("connect.tabOrders") },
              { value: "research", label: t("connect.tabResearch") },
              { value: "trade", label: t("connect.tabTrade") },
              { value: "invoice", label: t("connect.tabInvoice") },
            ]}
          />
        </div>
      </Card>

      {/* 配对码面板：需要登录的平台在这里一次拿走入口 + 回传手段 */}
      {pairInfo && (
        <Card className="border-primary/30 bg-primary/[0.04] p-[var(--card-pad)]">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-[13px] font-semibold">
                <ShieldCheck className="h-4 w-4 text-primary" />
                {t("connect.pairTitle", { name: pairInfo.title })}
              </div>
              <p className="mt-1 text-[11.5px] leading-relaxed text-muted-foreground">{pairInfo.how_to || t("connect.pairHint")}</p>
            </div>
            <Button size="sm" variant="ghost" onClick={() => setPairInfo(null)}>
              {t("connect.close")}
            </Button>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {pairInfo.code && (
              <span className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-2.5 py-1.5 font-mono text-[13px] tracking-wider">
                {pairInfo.code}
                <button
                  type="button"
                  aria-label={t("connect.copy")}
                  onClick={() => {
                    if (copyText(pairInfo.code ?? "")) toast(t("connect.copied"), "ok");
                  }}
                  className="text-muted-foreground hover:text-foreground"
                >
                  <ClipboardCopy className="h-3.5 w-3.5" />
                </button>
              </span>
            )}
            {pairInfo.login_url && (
              <a
                href={pairInfo.login_url}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-1 rounded-md border border-border px-2.5 py-1.5 text-[12px] hover:bg-accent"
              >
                {t("connect.openLogin")}
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
            {pairInfo.bookmarklet && (
              <button
                type="button"
                onClick={() => {
                  if (copyText(pairInfo.bookmarklet ?? "")) toast(t("connect.bookmarkletCopied"), "ok");
                }}
                className="inline-flex items-center gap-1 rounded-md border border-border px-2.5 py-1.5 text-[12px] hover:bg-accent"
              >
                <Link2 className="h-3.5 w-3.5" />
                {t("connect.copyBookmarklet")}
              </button>
            )}
          </div>
          <p className="mt-2 text-[10.5px] leading-relaxed text-muted-foreground/80">{t("connect.pairSafety")}</p>
        </Card>
      )}

      {/* 1. 行情直连 */}
      {tab === "sources" && (
        <SourcesTab
          lang={lang}
          sourceStatus={sourceStatus}
          statusFetching={statusQuery.isFetching}
          onRefreshStatus={() => void statusQuery.refetch()}
          indices={indicesQuery.data}
          movers={moversQuery.data}
          moversPending={moversQuery.isPending}
          moverKind={moverKind}
          onMoverKindChange={setMoverKind}
          fundCodes={fundCodes}
          onFundCodesChange={setFundCodes}
          fund={fundQuery.data}
          fundFetching={fundQuery.isFetching}
        />
      )}

      {/* 2. 连接器目录 */}
      {tab === "connectors" && (
        <div className="space-y-4">
          <AccountGatewayCard counts={catalog?.counts.control} total={total} />
          {(catalog?.groups ?? []).map((g) => (
            <div key={g.key}>
              <div className="mb-1.5 flex items-center gap-1.5 text-[12.5px] font-semibold text-foreground/85">
                {t(`connect.cat.${g.key}`)}
                <span className="text-[11px] font-normal text-muted-foreground">{g.items.length}</span>
              </div>
              <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
                {g.items.map((item) => (
                  <ConnectorCard
                    key={item.id}
                    item={item}
                    busy={busy}
                    onCreate={(x) => void doCreate(x)}
                    onSync={(c) => void doSync(c)}
                    onDelete={(c) => setPendingDeleteConn(c)}
                    onPair={(x) => void doPair(x)}
                  />
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 3. 收件箱 */}
      {tab === "inbox" && (
        <div className="grid gap-3 lg:grid-cols-2">
          <Card className="p-[var(--card-pad)]">
            <div className="flex items-center gap-1.5 text-[13px] font-semibold">
              <FolderOpen className="h-4 w-4 text-primary" />
              {t("connect.inboxTitle")}
            </div>
            <p className="mt-1 text-[11.5px] leading-relaxed text-muted-foreground">{t("connect.inboxDesc")}</p>
            <div className="mt-2 rounded-lg bg-muted/40 px-2.5 py-2 font-mono text-[11px] break-all">
              {inboxQuery.data?.path ?? "backend/data/import-inbox"}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Button size="sm" disabled={scanInbox.isPending} onClick={() => void doScan()}>
                {scanInbox.isPending ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" /> : <ScanLine className="mr-1 h-3.5 w-3.5" />}
                {t("connect.scanNow")}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => void inboxQuery.refetch()}>
                <RefreshCw className="mr-1 h-3.5 w-3.5" />
                {t("connect.refresh")}
              </Button>
            </div>
            <div className="mt-3 text-[11.5px]">
              <div className="mb-1 text-muted-foreground">{t("connect.inboxPending", { n: inboxQuery.data?.pending.length ?? 0 })}</div>
              {(inboxQuery.data?.pending ?? []).map((f) => (
                <div key={f.name} className="flex items-center gap-2 border-t border-border/40 py-1">
                  <FileSpreadsheet className="h-3.5 w-3.5 text-muted-foreground" />
                  <span className="min-w-0 flex-1 truncate">{f.name}</span>
                  <span className="text-[10.5px] text-muted-foreground">{(f.size / 1024).toFixed(1)} KB</span>
                </div>
              ))}
              {(inboxQuery.data?.pending.length ?? 0) === 0 && (
                <div className="text-[11px] text-muted-foreground">{t("connect.inboxEmpty")}</div>
              )}
            </div>
          </Card>

          <Card className="p-[var(--card-pad)]">
            <div className="flex items-center gap-1.5 text-[13px] font-semibold">
              <Inbox className="h-4 w-4 text-primary" />
              {t("connect.inboxDoneTitle")}
            </div>
            <p className="mt-1 text-[11.5px] leading-relaxed text-muted-foreground">{t("connect.inboxDoneDesc")}</p>
            <div className="mt-2 space-y-1">
              {(inboxQuery.data?.done ?? []).slice().reverse().map((f) => (
                <div key={f} className="flex items-center gap-2 border-b border-border/40 py-1 text-[11.5px] last:border-0">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                  <span className="min-w-0 flex-1 truncate">{f}</span>
                </div>
              ))}
              {(inboxQuery.data?.done.length ?? 0) === 0 && (
                <div className="text-[11px] text-muted-foreground">{t("connect.inboxDoneEmpty")}</div>
              )}
            </div>
          </Card>
        </div>
      )}

      {/* 4. 交易指令 */}
      {tab === "orders" && (
        <OrdersTab
          draft={draft}
          onDraftChange={setDraft}
          intents={intentsQuery.data ?? []}
          openIntents={openIntents}
          createPending={createIntent.isPending}
          actionPending={executeIntent.isPending || rejectIntent.isPending}
          onCreateIntent={() => void doCreateIntent()}
          onExecute={(x) => void doExecute(x)}
          onReject={(x) => void doReject(x)}
        />
      )}

      {/* 5. 投研深化：市场温度 + 个股档案 */}
      {tab === "research" && (
        <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <div className="min-w-0 space-y-3">
            <BreadthCard />
            <StockProfileCard defaultSymbol="600519" />
          </div>
          <Card className="h-fit p-[var(--card-pad)]">
            <div className="text-[13px] font-semibold">{t("connect.researchHintTitle")}</div>
            <p className="mt-1 text-[11.5px] leading-relaxed text-muted-foreground">
              {t("connect.researchHint")}
            </p>
            <div className="mt-2 space-y-1.5 text-[11.5px] text-muted-foreground">
              <div>· {t("connect.researchTip1")}</div>
              <div>· {t("connect.researchTip2")}</div>
              <div>· {t("connect.researchTip3")}</div>
            </div>
          </Card>
        </div>
      )}

      {/* 6. 交易深化：预交易检查 + 条件单 + 风控设置 */}
      {tab === "trade" && (
        <div className="grid gap-3 lg:grid-cols-[22rem_minmax(0,1fr)]">
          <div className="min-w-0 space-y-3">
            <PretradeCard />
            <RiskSettingsCard />
          </div>
          <ConditionalCard />
        </div>
      )}

      {/* 7. 发票与对账 */}
      {tab === "invoice" && (
        <div className="grid gap-3 lg:grid-cols-2">
          <InvoiceCard />
          <PdfStatementCard />
          <HoldingsImportCard />
          <div className="min-w-0 space-y-3">
            <BrokerConfigCard />
            <ExecuteStatusCard />
            <RecategorizeCard />
          </div>
        </div>
      )}

      {/* 底部：连接器目录统计 */}
      <div className="flex flex-wrap items-center gap-3 px-1 text-[10.5px] text-muted-foreground">
        <span>{t("connect.footKinds")}</span>
        <span>·</span>
        <span>{t("connect.footAuto", { n: catalog?.counts.auto ?? 0 })}</span>
        <span>·</span>
        <span>{t("connect.footSemi", { n: catalog?.counts.semi ?? 0 })}</span>
        <span>·</span>
        <span>{t("connect.footManual", { n: catalog?.counts.manual ?? 0 })}</span>
        <span className="ml-auto inline-flex items-center gap-1">
          <Unplug className="h-3 w-3" />
          {t("connect.footSafety")}
          <ArrowRight className="h-3 w-3" />
        </span>
      </div>

      <ConfirmDialog
        open={pendingDeleteConn !== null}
        onOpenChange={(v) => { if (!v) setPendingDeleteConn(null); }}
        title={t("connect.removeTitle", { name: pendingDeleteConn?.label ?? "" })}
        description={t("connect.removeDesc")}
        confirmText={t("connect.removeConfirm")}
        danger
        onConfirm={async () => {
          const target = pendingDeleteConn;
          setPendingDeleteConn(null);
          if (target) await doDelete(target);
        }}
      />
    </div>
  );
}
