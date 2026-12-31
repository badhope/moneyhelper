/** API 域：公式报表设计器（ERP #4）——模板 CRUD、变量查看、预览与按期间/同比环比求值。 */

import { api } from "./client";
import { orgQuery } from "./family";

export interface FormulaReportRow {
  key?: string;
  label: string;
  formula: string;
  unit?: string;
}

export interface FormulaReportDefinition {
  rows: FormulaReportRow[];
  variables: Record<string, number>;
}

export interface FormulaReport {
  id: number;
  tenant_id: number;
  name: string;
  description: string;
  definition: FormulaReportDefinition;
  created_by: number | null;
  created_at: string;
  updated_at: string;
}

export interface FormulaReportInput {
  name: string;
  description?: string;
  rows: FormulaReportRow[];
  variables?: Record<string, number>;
}

export interface FormulaReportEvaluationRow extends FormulaReportRow {
  key: string;
  unit: string;
  value: number;
  previous: number | null;
  delta: number | null;
  pct: number | null;
}

export type FormulaCompare = "yoy" | "mom" | "qoq";

export interface FormulaReportEvaluation {
  ok?: boolean;
  report_id: number | null;
  report_name: string;
  period: string;
  previous_period: string | null;
  compare: FormulaCompare | null;
  variables: Record<string, number>;
  previous_variables: Record<string, number> | null;
  rows: FormulaReportEvaluationRow[];
}

function formulaQuery(params: Record<string, string | number | undefined | null>, tenantId?: number) {
  const q = new URLSearchParams();
  if (tenantId != null) q.set("tenant_id", String(tenantId));
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  }
  const text = q.toString();
  return text ? `?${text}` : "";
}

export const listFormulaReports = (tenantId?: number) =>
  api<{ reports: FormulaReport[] }>(
    `/api/reports/formulas${orgQuery(tenantId)}`,
  ).then((r) => r.reports);

export const getFormulaReport = (id: number, tenantId?: number) =>
  api<FormulaReport>(`/api/reports/formulas/${id}${orgQuery(tenantId)}`);

export const createFormulaReport = (body: FormulaReportInput, tenantId?: number) =>
  api<{ ok: boolean; report: FormulaReport }>(
    `/api/reports/formulas${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const updateFormulaReport = (
  id: number,
  patch: Partial<FormulaReportInput>,
  tenantId?: number,
) =>
  api<{ ok: boolean; report: FormulaReport }>(
    `/api/reports/formulas/${id}${orgQuery(tenantId)}`,
    { method: "PATCH", body: JSON.stringify(patch) },
  );

export const deleteFormulaReport = (id: number, tenantId?: number) =>
  api<{ ok: boolean }>(`/api/reports/formulas/${id}${orgQuery(tenantId)}`, { method: "DELETE" });

export const previewFormulaReport = (
  body: {
    rows: FormulaReportRow[];
    variables?: Record<string, number>;
    period?: string;
    compare?: FormulaCompare | "";
  },
  tenantId?: number,
) =>
  api<FormulaReportEvaluation>(
    `/api/reports/formulas/preview${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );

export const listFormulaVariables = (period: string, tenantId?: number) =>
  api<{ period: string; variables: Record<string, number> }>(
    `/api/reports/formulas/variables${formulaQuery({ period }, tenantId)}`,
  );

export const evaluateFormulaReport = (
  id: number,
  body: { variables?: Record<string, number>; period?: string; compare?: FormulaCompare | "" } = {},
  tenantId?: number,
) =>
  api<FormulaReportEvaluation>(
    `/api/reports/formulas/${id}/evaluate${orgQuery(tenantId)}`,
    { method: "POST", body: JSON.stringify(body) },
  );
