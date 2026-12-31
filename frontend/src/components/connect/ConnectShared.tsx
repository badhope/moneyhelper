import {
  Banknote,
  Cloud,
  ExternalLink,
  FileSpreadsheet,
  Globe2,
  Landmark,
  Link2,
  ShoppingBag,
  Sparkles,
  TrendingUp,
  Wallet,
} from "lucide-react";
import type { ControlTier } from "@/lib/use-connect";

export const KIND_ICON: Record<string, typeof Globe2> = {
  public_api: Globe2,
  deep_link: ExternalLink,
  browser_login: Link2,
  file_import: FileSpreadsheet,
};

export const CATEGORY_ICON: Record<string, typeof Wallet> = {
  market: TrendingUp,
  broker: Banknote,
  fund: Sparkles,
  bank: Landmark,
  pay: Wallet,
  invoice: FileSpreadsheet,
  company: Cloud,
  commerce: ShoppingBag,
};

export const STATUS_STYLE: Record<string, string> = {
  connected: "ok",
  unconfigured: "muted",
  expiring: "warn",
  error: "danger",
  disabled: "muted",
};

/** 控制级别的视觉语义：只读是中性，导入/回传是蓝色，逐笔确认是琥珀色。
 *  没有任何“全自动转账”级别——不存在的权限不画成绿色。 */
export const CONTROL_STYLE: Record<ControlTier, string> = {
  read: "border-border bg-muted/40 text-muted-foreground",
  import: "border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  handoff: "border-indigo-500/30 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300",
  manual: "border-border bg-muted/40 text-muted-foreground",
  confirm: "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300",
};
