import { useState } from "react";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/lib/toast";
import { useI18n } from "@/lib/i18n";
import { api } from "@/lib/api";
import { useMutate } from "@/lib/use-mutate";
import { fmtMoney } from "@/lib/format";
import { inputCls } from "@/components/ui/field";

/** 一句话记账：规则解析秒回，复杂句自动升级 AI；成功直接入账。 */
export function NlForm({ onDone }: { onDone: () => void }) {
  const { toast } = useToast();
  const { t: tt } = useI18n();
  const [text, setText] = useState("");
  const samples = [tt("entry.sample1"), tt("entry.sample2"), tt("entry.sample3")];

  const nl = useMutate<{ text: string }, { source: string; transaction: { item: string; category: string; amount: number; date: string } }>({
    fn: (a) =>
      api<{ source: string; transaction: { item: string; category: string; amount: number; date: string } }>("/api/nl-add", {
        method: "POST",
        body: JSON.stringify({ text: a.text }),
      }),
    key: undefined,
    onSettled: (res, e) => {
      if (e || !res) return;
      const t = res.transaction;
      toast(
        tt("entry.recorded", { cat: t.category, amt: fmtMoney(t.amount, true), item: t.item, date: t.date }) + (res.source === "ai" ? tt("entry.aiSuffix") : ""),
        "ok",
      );
      setText("");
      onDone();
    },
  });

  const submit = (s?: string) => {
    const q = (s ?? text).trim();
    if (!q || nl.isPending) return;
    void nl.mutateAsync({ text: q });
  };

  return (
    <div className="mb-3 rounded-[var(--radius)] border border-primary/20 bg-primary/5 p-3">
      <div className="flex items-center gap-1.5 text-xs font-medium mb-1.5">
        <Sparkles className="w-3.5 h-3.5 text-primary" />
        {tt("entry.nlLedger")}
      </div>
      <div className="flex gap-2">
        <input
          className={inputCls}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && submit()}
          placeholder={tt("entry.nlPh")}
        />
        <Button size="sm" onClick={() => submit()} disabled={nl.isPending || !text.trim()}>
          {nl.isPending ? tt("entry.parsing") : tt("entry.addOne")}
        </Button>
      </div>
      <div className="mt-1.5 flex gap-1.5 flex-wrap">
        {samples.map((s) => (
          <button
            key={s}
            className="rounded-full bg-background border border-border px-2 py-0.5 text-[11px] text-muted-foreground hover:text-primary hover:border-primary/40"
            onClick={() => submit(s)}
          >
            {s}
          </button>
        ))}
      </div>
    </div>
  );
}

