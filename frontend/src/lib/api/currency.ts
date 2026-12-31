/** API 域：外币应收敞口与未实现汇兑损益（ERP #24）。 */

import { api } from "./client";

export interface FxExposureInvoice {
  invoice_id: number;
  invoice_no: string;
  customer_name: string;
  status: string;
  currency: string;
  book_fx_rate: number;
  orig_amount_cents: number;
  outstanding_orig_cents: number;
  outstanding_orig: number;
  carrying_cents: number;
  carrying: number;
  as_of_rate: number | null;
  revalued_base_cents: number | null;
  unrealized_gain_cents: number | null;
  unrealized_gain: number | null;
}

export interface FxExposureSummary {
  currency: string;
  invoice_count: number;
  outstanding_orig_cents: number;
  outstanding_orig: number;
  carrying_cents: number;
  carrying: number;
  revalued_base_cents: number;
  revalued_base: number;
  unrealized_gain_cents: number;
  unrealized_gain: number;
  missing_rate_count: number;
}

export interface FxExposure {
  as_of: string;
  base_currency: string;
  invoices: FxExposureInvoice[];
  by_currency: FxExposureSummary[];
  totals: {
    carrying_cents: number;
    revalued_base_cents: number;
    unrealized_gain_cents: number;
    missing_rate_count: number;
  };
}

export interface CurrencyInfo {
  code: string;
  name?: string;
  symbol?: string;
  minor_unit?: number;
  enabled?: number | boolean;
}

export interface CurrencyOverview {
  base: string;
  currencies: CurrencyInfo[];
  latest_rates?: Record<string, unknown>;
  rates?: unknown[];
}

/** 基准币种 + 币种字典（销售发票等外币单据选择用）。 */
export const getCurrencyOverview = () => api<CurrencyOverview>("/api/currency");

export const getFxExposure = (asOf?: string) =>
  api<FxExposure>(`/api/currency/fx-exposure${asOf ? `?as_of=${encodeURIComponent(asOf)}` : ""}`);
