import { useCallback, useEffect, useMemo, useState } from "react";
import { Calculator, Plus, RefreshCw, Save, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { inputCls, labelCls } from "@/components/ui/field";
import {
  createFormulaReport,
  deleteFormulaReport,
  listFormulaReports,
  previewFormulaReport,
  updateFormulaReport,
  type FormulaCompare,
  type FormulaReport,
  type FormulaReportEvaluation,
  type FormulaReportRow,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type EditRow = { label: string; formula: string; unit: string };

const EMPTY_ROWS: EditRow[] = [{ label: "", formula: "", unit: "" }];

function currentPeriod(): string {
  return new Date().toISOString().slice(0, 7);
}

function parseVariables(raw: string): Record<string, number> {
  const text = raw.trim();
  if (!text) return {};
  const obj = JSON.parse(text) as Record<string, unknown>;
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) throw new Error("variables must be an object");
  const out: Record<string, number> = {};
  for (const [k, v] of Object.entries(obj)) {
    const n = Number(v);
    if (!Number.isFinite(n)) throw new Error(`variable ${k} is not a number`);
    out[k] = n;
  }
  return out;
}

function fmtNum(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  return Number(value).toLocaleString("zh-CN", { maximumFractionDigits: 4 });
}

/** 公式报表设计器：模板 CRUD + 期间取数预览 + 同比/环比对比（ERP #4 前端入口）。 */
export function FormulaReportPanel() {
  const { t } = useI18n();
  const [reports, setReports] = useState<FormulaReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [period, setPeriod] = useState(currentPeriod);
  const [compare, setCompare] = useState<"none" | FormulaCompare>("none");
  const [rows, setRows] = useState<EditRow[]>(EMPTY_ROWS);
  const [variablesText, setVariablesText] = useState("");
  const [result, setResult] = useState<FormulaReportEvaluation | null>(null);

  const load = useCallback(async (selectId?: number | null) => {
    setLoading(true);
    setError("");
    try {
      const list = await listFormulaReports();
      setReports(list);
      if (selectId != null) {
        const found = list.find((item) => item.id === selectId);
        if (found) {
          setSelectedId(found.id);
          setName(found.name);
          setDescription(found.description || "");
          setRows(
            (found.definition.rows || []).length
              ? found.definition.rows.map((r) => ({ label: r.label, formula: r.formula, unit: r.unit || "" }))
              : EMPTY_ROWS,
          );
          const vars = found.definition.variables || {};
          setVariablesText(Object.keys(vars).length ? JSON.stringify(vars, null, 2) : "");
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const sortedReports = useMemo(
    () => [...reports].sort((a, b) => a.name.localeCompare(b.name)),
    [reports],
  );

  function resetEditor() {
    setSelectedId(null);
    setName("");
    setDescription("");
    setRows(EMPTY_ROWS);
    setVariablesText("");
    setResult(null);
    setError("");
    setNotice("");
  }

  function pick(report: FormulaReport) {
    setSelectedId(report.id);
    setName(report.name);
    setDescription(report.description || "");
    const defRows = report.definition.rows || [];
    setRows(defRows.length ? defRows.map((r) => ({ label: r.label, formula: r.formula, unit: r.unit || "" })) : EMPTY_ROWS);
    const vars = report.definition.variables || {};
    setVariablesText(Object.keys(vars).length ? JSON.stringify(vars, null, 2) : "");
    setResult(null);
    setError("");
    setNotice("");
  }

  function payloadRows(): FormulaReportRow[] {
    const cleaned = rows
      .map((r) => ({ label: r.label.trim(), formula: r.formula.trim(), unit: r.unit.trim() }))
      .filter((r) => r.label || r.formula);
    if (!cleaned.length) throw new Error(t("formula.errEmptyRows"));
    for (const [i, r] of cleaned.entries()) {
      if (!r.label || !r.formula) throw new Error(t("formula.errRowIncomplete", { n: i + 1 }));
    }
    return cleaned;
  }

  async function doPreview() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const variables = parseVariables(variablesText);
      const out = await previewFormulaReport({
        rows: payloadRows(),
        variables,
        period,
        compare: compare === "none" ? "" : compare,
      });
      setResult(out);
      setNotice(t("formula.previewDone", { period: out.period }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function doSave() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const nm = name.trim();
      if (!nm) throw new Error(t("formula.errName"));
      const body = {
        name: nm,
        description: description.trim(),
        rows: payloadRows(),
        variables: parseVariables(variablesText),
      };
      const res = selectedId
        ? await updateFormulaReport(selectedId, body)
        : await createFormulaReport(body);
      setNotice(t("formula.saved"));
      await load(res.report.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function doDelete() {
    if (selectedId == null) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await deleteFormulaReport(selectedId);
      setNotice(t("formula.deleted"));
      resetEditor();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="@container p-[var(--card-pad)]">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-1.5 text-sm font-medium">
            <Calculator className="h-4 w-4 text-muted-foreground" />
            {t("formula.title")}
          </div>
          <div className="mt-1 text-xs text-muted-foreground">{t("formula.desc")}</div>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Button size="sm" variant="outline" onClick={() => void load(selectedId)} disabled={loading || busy}>
            <RefreshCw className="mr-1 h-3.5 w-3.5" />
            {t("settings.refresh")}
          </Button>
          <Button size="sm" variant="outline" onClick={resetEditor} disabled={busy}>
            <Plus className="mr-1 h-3.5 w-3.5" />
            {t("formula.new")}
          </Button>
        </div>
      </div>

      {error ? <div className="mt-3 rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-700">{error}</div> : null}
      {notice ? <div className="mt-3 rounded-lg bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700">{notice}</div> : null}

      <div className="mt-4 grid gap-4 @2xl:grid-cols-[200px_minmax(0,1fr)]">
        <div className="grid gap-1.5 sm:grid-cols-2 @2xl:grid-cols-1">
          <div className="text-xs font-medium text-muted-foreground">{t("formula.savedReports")}</div>
          {loading ? (
            <div className="h-20 animate-pulse rounded-lg bg-muted/25" />
          ) : sortedReports.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border/70 px-3 py-4 text-xs text-muted-foreground">
              {t("formula.noReports")}
            </div>
          ) : (
            sortedReports.map((report) => (
              <button
                key={report.id}
                type="button"
                onClick={() => pick(report)}
                className={`w-full rounded-lg border px-3 py-2 text-left transition-colors ${
                  selectedId === report.id
                    ? "border-primary bg-primary/8"
                    : "border-border/70 hover:border-primary/40"
                }`}
              >
                <div className="truncate text-sm font-medium">{report.name}</div>
                {report.description ? (
                  <div className="mt-0.5 truncate text-[11px] text-muted-foreground">{report.description}</div>
                ) : null}
              </button>
            ))
          )}
        </div>

        <div className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2">
            <div>
              <label className={labelCls} htmlFor="formula-name">{t("formula.name")}</label>
              <input
                id="formula-name"
                className={inputCls}
                value={name}
                maxLength={120}
                onChange={(e) => setName(e.target.value)}
                placeholder={t("formula.namePh")}
              />
            </div>
            <div>
              <label className={labelCls} htmlFor="formula-desc">{t("formula.description")}</label>
              <input
                id="formula-desc"
                className={inputCls}
                value={description}
                maxLength={500}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>
            <div>
              <label className={labelCls} htmlFor="formula-period">{t("formula.period")}</label>
              <input
                id="formula-period"
                className={inputCls}
                value={period}
                placeholder="YYYY-MM"
                onChange={(e) => setPeriod(e.target.value)}
              />
            </div>
            <div>
              <label className={labelCls} htmlFor="formula-compare">{t("formula.compare")}</label>
              <select
                id="formula-compare"
                className={inputCls}
                value={compare}
                onChange={(e) => setCompare(e.target.value as "none" | FormulaCompare)}
              >
                <option value="none">{t("formula.compareNone")}</option>
                <option value="mom">{t("formula.compareMom")}</option>
                <option value="qoq">{t("formula.compareQoq")}</option>
                <option value="yoy">{t("formula.compareYoy")}</option>
              </select>
            </div>
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground">{t("formula.rows")}</span>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setRows((prev) => [...prev, { label: "", formula: "", unit: "" }])}
              >
                <Plus className="mr-1 h-3.5 w-3.5" />
                {t("formula.addRow")}
              </Button>
            </div>
            <div className="space-y-2">
              {rows.map((row, index) => (
                <div key={index} className="grid gap-1.5 rounded-lg border border-border/60 p-2 sm:grid-cols-[120px_minmax(0,1fr)_64px_32px]">
                  <input
                    className={inputCls}
                    aria-label={t("formula.rowLabel", { n: index + 1 })}
                    placeholder={t("formula.rowLabelPh")}
                    value={row.label}
                    onChange={(e) => setRows((prev) => prev.map((r, i) => (i === index ? { ...r, label: e.target.value } : r)))}
                  />
                  <input
                    className={`${inputCls} font-mono`}
                    aria-label={t("formula.rowFormula", { n: index + 1 })}
                    placeholder="revenue - expenses"
                    value={row.formula}
                    onChange={(e) => setRows((prev) => prev.map((r, i) => (i === index ? { ...r, formula: e.target.value } : r)))}
                  />
                  <input
                    className={inputCls}
                    aria-label={t("formula.rowUnit", { n: index + 1 })}
                    placeholder={t("formula.unitPh")}
                    value={row.unit}
                    onChange={(e) => setRows((prev) => prev.map((r, i) => (i === index ? { ...r, unit: e.target.value } : r)))}
                  />
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={t("formula.removeRow", { n: index + 1 })}
                    onClick={() => setRows((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== index) : EMPTY_ROWS))}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              ))}
            </div>
          </div>

          <div>
            <label className={labelCls} htmlFor="formula-vars">{t("formula.variables")}</label>
            <textarea
              id="formula-vars"
              className={`${inputCls} min-h-16 font-mono text-xs`}
              rows={3}
              placeholder={t("formula.variablesPh")}
              value={variablesText}
              onChange={(e) => setVariablesText(e.target.value)}
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" onClick={() => void doPreview()} disabled={busy}>
              <Calculator className="mr-1 h-3.5 w-3.5" />
              {t("formula.preview")}
            </Button>
            <Button size="sm" variant="outline" onClick={() => void doSave()} disabled={busy}>
              <Save className="mr-1 h-3.5 w-3.5" />
              {t("formula.save")}
            </Button>
            {selectedId != null ? (
              <Button size="sm" variant="ghost" onClick={() => void doDelete()} disabled={busy}>
                <Trash2 className="mr-1 h-3.5 w-3.5" />
                {t("formula.delete")}
              </Button>
            ) : null}
          </div>

          {result ? (
            <div className="overflow-x-auto rounded-xl border border-border/60">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/30 text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2">{t("formula.colLabel")}</th>
                    <th className="px-3 py-2 text-right">{t("formula.colValue")}</th>
                    <th className="px-3 py-2 text-right">{t("formula.colPrev")}</th>
                    <th className="px-3 py-2 text-right">{t("formula.colPct")}</th>
                  </tr>
                </thead>
                <tbody>
                  {result.rows.map((row) => (
                    <tr key={row.key} className="border-t border-border/40">
                      <td className="px-3 py-2">
                        <div className="font-medium">{row.label}</div>
                        <div className="font-mono text-[10.5px] text-muted-foreground">{row.formula}</div>
                      </td>
                      <td className="px-3 py-2 text-right font-semibold tabular-nums">
                        {fmtNum(row.value)}
                        {row.unit ? <span className="ml-1 text-[10.5px] text-muted-foreground">{row.unit}</span> : null}
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{fmtNum(row.previous)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {row.pct == null ? "—" : `${row.pct > 0 ? "+" : ""}${fmtNum(row.pct)}%`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="border-t border-border/40 px-3 py-2 text-[11px] text-muted-foreground">
                {result.period}
                {result.previous_period ? ` → ${result.previous_period}` : ""} · {t("formula.boundary")}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </Card>
  );
}
