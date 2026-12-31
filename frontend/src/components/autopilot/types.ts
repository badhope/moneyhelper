import { AlertTriangle, CheckCircle2, Clock3, ShieldCheck, XCircle } from "lucide-react";

/** 托管台共享类型与展示映射（R9-07 从 AutopilotPage 拆出）。 */

export type Mode = "manual" | "assist" | "auto";
export type Decision = "manual" | "awaiting" | "executed" | "blocked" | "failed";

export interface PolicyConfig {
  channel_id?: string;
  max_amount?: number;
  min_confidence?: number;
  debit_code?: string;
  tax_code?: string;
  credit_code?: string;
  [key: string]: unknown;
}

export interface Policy {
  action_key: string;
  name: string;
  scope: string;
  description: string;
  boundary: string;
  mode: Mode;
  enabled: boolean;
  config: PolicyConfig;
  updated_at: string;
}

export interface Channel {
  channel_id: string;
  label: string;
  kinds: string[];
}

export interface DecisionRow {
  id: number;
  action_key: string;
  mode: Mode;
  decision: Decision;
  summary: Record<string, unknown>;
  created_at: string;
}

export interface Overview {
  period: string;
  policies: Policy[];
  ready_channels: Channel[];
  stats: { total: number; executed: number; awaiting: number; blocked: number; manual: number };
  mode_counts: Record<Mode, number>;
  recent: DecisionRow[];
}

export interface RunResult {
  action_key: string;
  mode: Mode;
  decision: Decision;
  reason?: string;
  period?: string;
  channel_id?: string;
  channel_label?: string;
  packet_id?: string;
  amount?: number;
  max_amount?: number;
  count?: number;
  pending?: number;
  skipped?: number;
  ambiguous?: number;
  window_days?: number;
  min_confidence?: number;
  requires_confirmation?: boolean;
  confirm_reason?: string;
  dry_run?: boolean;
  outcome?: {
    duplicate?: boolean;
    confirmed?: number;
    matched?: number;
    posted?: number;
    delivery?: {
      status?: string;
      receipt?: Record<string, unknown>;
    };
    run?: { status?: string; id?: number; [key: string]: unknown };
    status?: string;
    [key: string]: unknown;
  };
}

export const MODE_STYLE: Record<Mode, string> = {
  manual: "border-border bg-muted/50 text-foreground",
  assist: "border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  auto: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
};

export const DECISION_STYLE: Record<Decision, string> = {
  manual: "border-border bg-muted/50 text-muted-foreground",
  awaiting: "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  executed: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  blocked: "border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300",
  failed: "border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300",
};

export const DECISION_ICON: Record<Decision, typeof CheckCircle2> = {
  manual: Clock3,
  awaiting: AlertTriangle,
  executed: CheckCircle2,
  blocked: ShieldCheck,
  failed: XCircle,
};

export const ACTION_LABEL: Record<string, string> = {
  invoice_post: "invoiceName",
  bank_match: "bankName",
  attribution_confirm: "attributionName",
  tax_deliver: "taxName",
  month_end_close: "monthName",
};

export const ACTION_DESC: Record<string, string> = {
  invoice_post: "invoiceDesc",
  bank_match: "bankDesc",
  attribution_confirm: "attributionDesc",
  tax_deliver: "taxDesc",
  month_end_close: "monthDesc",
};

export function actionLabel(t: (key: string) => string, key: string): string {
  const labelKey = ACTION_LABEL[key];
  return labelKey ? t(`autopilot.${labelKey}`) : key;
}

export function actionDesc(t: (key: string) => string, key: string): string {
  const descKey = ACTION_DESC[key];
  return descKey ? t(`autopilot.${descKey}`) : "";
}
