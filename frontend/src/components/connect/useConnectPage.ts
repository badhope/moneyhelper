/** 连接中心的数据编排与动作：查询、mutation、弹窗状态与配对流程。
 *  从 1094 行 ConnectPage 入口抽出；页面只负责布局与各 Tab 组合。
 */
import { useMemo, useState } from "react";
import { fmtMoney } from "@/lib/format";
import { useToast } from "@/lib/toast";
import { useI18n } from "@/lib/i18n";
import { errMsg } from "@/lib/utils";
import {
  useBookmarklet,
  useCatalog,
  useCreateConnection,
  useCreateIntent,
  useDeleteConnection,
  useExecuteIntent,
  useFundNav,
  useIndices,
  useInboxInfo,
  useIntents,
  useMovers,
  useRejectIntent,
  useScanInbox,
  useSourceStatus,
  useSyncAll,
  useSyncConnection,
  type Connector,
  type Connection,
  type TradeIntent,
} from "@/lib/use-connect";

export type ConnectTab = "sources" | "connectors" | "inbox" | "orders" | "research" | "trade" | "invoice";

export type PairInfo = {
  title: string;
  code?: string;
  bookmarklet?: string;
  login_url?: string;
  how_to?: string;
};

export type IntentDraft = {
  symbol: string;
  name: string;
  side: "buy" | "sell";
  price: string;
  shares: string;
  mode: "paper" | "live";
  connector_id: string;
};

export function useConnectPage() {
  const { t, lang } = useI18n();
  const { toast } = useToast();
  const catalogQuery = useCatalog();
  const statusQuery = useSourceStatus();
  const inboxQuery = useInboxInfo();
  const intentsQuery = useIntents();
  const indicesQuery = useIndices();

  const [tab, setTab] = useState<ConnectTab>("sources");
  const [moverKind, setMoverKind] = useState<"gainers" | "losers" | "turnover">("gainers");
  const moversQuery = useMovers(moverKind);
  const [fundCodes, setFundCodes] = useState("110011");
  const fundQuery = useFundNav(fundCodes);

  const [pendingDeleteConn, setPendingDeleteConn] = useState<Connection | null>(null);
  const [pairInfo, setPairInfo] = useState<PairInfo | null>(null);
  const [draft, setDraft] = useState({
    symbol: "",
    name: "",
    side: "buy" as "buy" | "sell",
    price: "",
    shares: "",
    mode: "paper" as "paper" | "live",
    connector_id: "",
  });

  const createConn = useCreateConnection();
  const deleteConn = useDeleteConnection();
  const syncConn = useSyncConnection();
  const syncAll = useSyncAll();
  const scanInbox = useScanInbox();
  const createIntent = useCreateIntent();
  const executeIntent = useExecuteIntent();
  const rejectIntent = useRejectIntent();
  const bookmarklet = useBookmarklet();

  const catalog = catalogQuery.data;
  const busy = createConn.isPending || syncConn.isPending || syncAll.isPending || deleteConn.isPending;

  const connectedCount = catalog?.connections.length ?? 0;
  const autoCount = catalog?.counts.auto ?? 0;
  const total = catalog?.counts.total ?? 0;

  const sourceStatus = statusQuery.data?.items ?? [];
  const sourceOk = sourceStatus.filter((s) => s.ok).length;

  const openIntents = useMemo(
    () => (intentsQuery.data ?? []).filter((i) => i.status !== "executed" && i.status !== "rejected"),
    [intentsQuery.data],
  );

  const doCreate = async (item: Connector) => {
    try {
      await createConn.mutateAsync({ connector_id: item.id, label: item.name });
      toast(t("connect.created", { name: item.name }), "ok");
      if (item.automation === "auto") {
        // 公开源建好即同步一次，用户不用再点
        void syncAll.mutateAsync().catch(() => undefined);
      }
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const doSync = async (conn: Connection) => {
    try {
      const res = await syncConn.mutateAsync(conn.id);
      if (res?.pairing) {
        setPairInfo({
          title: conn.label,
          code: res.pairing.code,
          bookmarklet: res.bookmarklet,
          login_url: res.login_url || res.pairing.login_url,
          how_to: String(res.message ?? ""),
        });
        toast(t("connect.pairReady"), "ok");
      } else if (res?.ok === false) {
        toast(String(res.message ?? t("connect.syncFail")), "error");
      } else {
        toast(t("connect.syncOk"), "ok");
      }
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const doPair = async (item: Connector) => {
    try {
      const res = await bookmarklet.mutateAsync({ cid: item.id, lang });
      setPairInfo({
        title: item.name,
        code: res.pairing.code,
        bookmarklet: res.bookmarklet,
        login_url: res.pairing.login_url,
        how_to: res.how_to,
      });
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const doDelete = async (conn: Connection) => {
    try {
      await deleteConn.mutateAsync(conn.id);
      toast(t("connect.removed"), "ok");
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const doScan = async () => {
    try {
      const res = await scanInbox.mutateAsync();
      toast(res.message || t("connect.inboxScanned", { n: res.imported }), res.imported > 0 ? "ok" : "info");
      void inboxQuery.refetch();
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const doCreateIntent = async () => {
    const price = Number(draft.price);
    const shares = Number(draft.shares);
    if (!draft.symbol.trim() || !price || !shares) {
      toast(t("connect.fillRequired"), "error");
      return;
    }
    try {
      await createIntent.mutateAsync({
        connector_id: draft.connector_id || undefined,
        symbol: draft.symbol.trim(),
        name: draft.name.trim(),
        side: draft.side,
        price,
        shares,
        mode: draft.mode,
      });
      toast(t("connect.intentCreated"), "ok");
      setDraft({ ...draft, symbol: "", name: "", price: "", shares: "" });
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const doExecute = async (intent: TradeIntent) => {
    try {
      const res = await executeIntent.mutateAsync({ id: intent.id });
      if (!res.ok) {
        toast(res.error || t("connect.execFail"), "error");
        return;
      }
      if (res.handoff) {
        toast(t("connect.handoffReady"), "ok");
        const url = String(res.handoff.handoff_url || "");
        if (url) window.open(url, "_blank", "noopener,noreferrer");
      } else {
        toast(t("connect.execOk", { fee: res.fee != null ? fmtMoney(res.fee) : "-" }), "ok");
      }
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const doReject = async (intent: TradeIntent) => {
    try {
      await rejectIntent.mutateAsync(intent.id);
      toast(t("connect.intentRejected"), "info");
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  return {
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
  };
}
