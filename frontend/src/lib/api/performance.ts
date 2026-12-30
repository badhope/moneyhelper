/** 组合绩效 API（C3-05，对标 Ghostfolio TWR / MWR）。 */

import { api } from "./client";

export interface PerformancePoint {
  date: string;
  value: number;
  flow: number;
  period_return: number;
  twr: number;
  index: number;
}

export interface PerformanceResult {
  available: boolean;
  reason?: string;
  start?: string;
  end?: string;
  days?: number;
  count?: number;
  start_value?: number;
  end_value?: number;
  flow_total?: number;
  twr?: number;
  twr_pct?: number;
  mwr?: number | null;
  mwr_pct?: number | null;
  max_drawdown?: number;
  max_drawdown_pct?: number;
  annualized_return?: number | null;
  annualized_pct?: number | null;
  points?: PerformancePoint[];
}

export interface PerformanceFlow {
  date: string;
  amount: number;
}

/** GET /api/portfolio/performance：基于净资产快照的 TWR / MWR(XIRR) / 最大回撤 / 年化 */
export function getPortfolioPerformance(days = 365): Promise<PerformanceResult> {
  return api<PerformanceResult>(`/api/portfolio/performance?days=${days}`);
}

/** POST /api/calculations/performance：任意估值快照 + 外部现金流 → 绩效指标 */
export function calcPerformance(
  snapshots: { date: string; value: number }[],
  flows?: PerformanceFlow[],
): Promise<PerformanceResult & { ok: boolean }> {
  return api<PerformanceResult & { ok: boolean }>("/api/calculations/performance", {
    method: "POST",
    body: JSON.stringify({ snapshots, flows: flows ?? [] }),
  });
}
