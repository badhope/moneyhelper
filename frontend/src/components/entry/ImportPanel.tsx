import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Table } from "@/components/ui/table";
import { useToast } from "@/lib/toast";
import { useI18n } from "@/lib/i18n";
import { api } from "@/lib/api";
import { useMutate } from "@/lib/use-mutate";
import { errMsg } from "@/lib/utils";
import { fmtMoney } from "@/lib/format";
import { inputCls, inputClsCompact } from "@/components/ui/field";

interface ImportMapping {
  date: number;
  amount: number;
  type: number;
  desc: number;
  debit?: number;
  credit?: number;
  currency?: number;
}
interface ImportRow {
  date: string;
  item: string;
  category: string;
  amount: number;
  currency?: string;
  duplicate?: boolean;
}
interface ImportPreview {
  columns: string[];
  delimiter?: string;
  mapping: ImportMapping;
  preview: ImportRow[];
  rows: ImportRow[];
  total: number;
  skipped: number;
  skip_reasons?: string[];
  duplicates?: number;
  source_format?: "csv" | "xlsx";
  sheet?: string | null;
}
type ImportPreset = { id: number; name: string; payload: { mapping?: ImportMapping; delimiter?: string } };

/** 账单 CSV 导入：粘贴 → 解析预览（自动识别列/分类）→ 确认批量入账。 */
export function ImportPanel({ onDone }: { onDone: () => void }) {
  const { toast } = useToast();
  const { t: tt } = useI18n();
  const [content, setContent] = useState("");
  const [xlsxB64, setXlsxB64] = useState("");
  const [xlsxName, setXlsxName] = useState("");
  const [parsed, setParsed] = useState<ImportPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [presets, setPresets] = useState<ImportPreset[]>([]);
  const [presetId, setPresetId] = useState("");
  const [presetName, setPresetName] = useState("");

  const loadPresets = () =>
    api<{ presets: ImportPreset[] }>("/api/import/presets")
      .then((d) => setPresets(d.presets ?? []))
      .catch(() => {
        /* 取不到预设置不影响导入 */
      });
  useEffect(() => {
    void loadPresets();
  }, []);

  const savePreset = async () => {
    if (!parsed || !presetName.trim()) return;
    try {
      await api("/api/import/presets", {
        method: "POST",
        body: JSON.stringify({
          name: presetName.trim(),
          payload: { mapping: parsed.mapping, delimiter: parsed.delimiter ?? "," },
        }),
      });
      toast(tt("entry.presetSaved"), "ok");
      setPresetName("");
      await loadPresets();
    } catch (e) {
      toast(errMsg(e), "error");
    }
  };

  const doCommit = useMutate<ImportPreview, { imported: number; failed: string[] }>({
    fn: (rows) =>
      api<{ imported: number; failed: string[] }>("/api/import/commit", {
        method: "POST",
        body: JSON.stringify({ rows: rows.rows }),
      }),
    key: undefined,
    onSettled: (res, e) => {
      if (e || !res) return;
      const failed = res.failed.length > 0;
      toast(failed ? tt("entry.importPartial", { n: res.imported, m: res.failed.length }) : tt("entry.importOk", { n: res.imported }), failed ? "error" : "ok");
      setContent("");
      setXlsxB64("");
      setXlsxName("");
      setParsed(null);
      onDone();
    },
  });

  const parse = async () => {
    if (!content.trim() && !xlsxB64) return;
    setBusy(true);
    try {
      const preset = presets.find((x) => String(x.id) === presetId);
      const body: Record<string, unknown> = xlsxB64 ? { content_base64: xlsxB64 } : { content };
      if (preset?.payload?.mapping) body.mapping = preset.payload.mapping;
      const r = await api<ImportPreview>(xlsxB64 ? "/api/import/xlsx" : "/api/import/generic", {
        method: "POST",
        body: JSON.stringify(body),
      });
      setParsed(r);
    } catch (e) {
      setParsed(null);
      toast(errMsg(e), "error");
    } finally {
      setBusy(false);
    }
  };

  const commit = () => {
    if (!parsed) return;
    void doCommit.mutateAsync(parsed);
  };

  const readFile = (file: File) => {
    if (/\.xlsx$/i.test(file.name)) {
      if (file.size > 10 * 1024 * 1024) {
        toast(tt("entry.fileReadFail"), "error");
        return;
      }
      file
        .arrayBuffer()
        .then((buf) => {
          const bytes = new Uint8Array(buf);
          let bin = "";
          for (let i = 0; i < bytes.length; i += 0x8000) {
            bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
          }
          setContent("");
          setXlsxB64(btoa(bin));
          setXlsxName(file.name);
          setParsed(null);
        })
        .catch(() => toast(tt("entry.fileReadFail"), "error"));
      return;
    }
    setXlsxB64("");
    setXlsxName("");
    // 支付宝/部分银行导出的 CSV 是 GBK：先按 UTF-8 读，出现替换符再按 GBK 重读
    file
      .text()
      .then((text) => {
        if (!text.includes("\uFFFD")) return text;
        return file.arrayBuffer().then((buf) => new TextDecoder("gbk").decode(buf));
      })
      .then((text) => setContent(text))
      .catch(() => toast(tt("entry.fileReadFail"), "error"));
  };

  return (
    <div className="mb-3 rounded-[var(--radius)] border border-border/70 p-3">
      <div className="text-xs font-medium mb-1.5">{tt("entry.importCsv")}</div>
      <div className="text-[11px] text-muted-foreground mb-2">
        {tt("entry.importDesc")}
      </div>
      <textarea
        className={`${inputCls} min-h-16`}
        value={content}
        onChange={(e) => {
          setContent(e.target.value);
          if (e.target.value) {
            setXlsxB64("");
            setXlsxName("");
          }
        }}
        placeholder={tt("entry.csvPh")}
      />
      {xlsxName ? (
        <div className="mt-1 text-[11px] text-primary">
          {tt("entry.xlsxSelected", { name: xlsxName })}
        </div>
      ) : null}
      {presets.length > 0 && (
        <div className="mt-1.5 flex items-center gap-1.5 text-xs">
          <span className="text-muted-foreground shrink-0">{tt("entry.preset")}</span>
          <select
            className={`${inputClsCompact} w-44 text-xs`}
            value={presetId}
            onChange={(e) => setPresetId(e.target.value)}
            aria-label={tt("entry.preset")}
          >
            <option value="">{tt("entry.presetNone")}</option>
            {presets.map((p) => (
              <option key={p.id} value={String(p.id)}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="mt-2 flex gap-2">
        <Button size="sm" variant="outline" onClick={() => void parse()} disabled={busy || (!content.trim() && !xlsxB64)}>
          {busy ? tt("entry.parsing") : tt("entry.preview")}
        </Button>
        <label className="inline-flex items-center text-xs text-muted-foreground cursor-pointer hover:text-primary">
          {tt("entry.upload")}
          <input
            type="file"
            accept=".csv,.txt,.xlsx,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) readFile(f);
              e.target.value = "";
            }}
          />
        </label>
      </div>

      {parsed && (
        <div className="mt-3 border-t border-border/60 pt-3">
          <div className="text-xs mb-2">
            {tt("entry.recognized", { n: parsed.total })}
            {parsed.source_format === "xlsx" && (
              <span className="ml-1 text-muted-foreground">
                {tt("entry.xlsxSheet", { sheet: parsed.sheet || "Sheet1" })}
              </span>
            )}
            {parsed.skipped > 0 && <span className="text-muted-foreground">{tt("entry.skipped", { n: parsed.skipped })}</span>}
            {parsed.duplicates ? (
              <span className="text-amber-600"> · {tt("entry.dupHint", { n: parsed.duplicates })}</span>
            ) : null}
          </div>
          <div className="overflow-x-auto scroll-thin">
            <Table size="xs">
              <thead>
                <tr className="text-muted-foreground text-left">
                  <th className="py-1 pr-3">{tt("entry.date")}</th>
                  <th className="py-1 pr-3">{tt("entry.name")}</th>
                  <th className="py-1 pr-3">{tt("entry.category")}</th>
                  <th className="py-1 text-right">{tt("entry.amount")}</th>
                </tr>
              </thead>
              <tbody>
                {parsed.preview.map((p, i) => (
                  <tr key={i} className="border-t border-border/40">
                    <td className="py-1 pr-3 tabular-nums">{p.date}</td>
                    <td className="py-1 pr-3 truncate max-w-32">
                      {p.item}
                      {p.currency && p.currency !== "CNY" ? (
                        <span className="ml-1 text-[10px] text-muted-foreground">{p.currency}</span>
                      ) : null}
                      {p.duplicate ? (
                        <span className="ml-1 rounded bg-amber-500/15 px-1 text-[10px] text-amber-600">
                          {tt("entry.dupTag")}
                        </span>
                      ) : null}
                    </td>
                    <td className="py-1 pr-3">{p.category}</td>
                    <td className={`py-1 text-right tabular-nums ${p.amount > 0 ? "text-up" : "text-down"}`}>{fmtMoney(p.amount, true)}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Button size="sm" onClick={commit} disabled={doCommit.isPending || parsed.total === 0}>
              {doCommit.isPending ? tt("entry.importing") : tt("entry.confirmImport", { n: parsed.total })}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setParsed(null);
              }}
            >
              {tt("entry.cancel")}
            </Button>
            <span className="ml-auto inline-flex items-center gap-1">
              <input
                className={`${inputClsCompact} w-36 text-xs`}
                value={presetName}
                onChange={(e) => setPresetName(e.target.value)}
                placeholder={tt("entry.presetNamePh")}
                aria-label={tt("entry.presetNamePh")}
              />
              <Button size="sm" variant="outline" onClick={() => void savePreset()} disabled={!presetName.trim()}>
                {tt("entry.presetSave")}
              </Button>
            </span>
          </div>
        </div>
      )}
    </div>
  );
}

