"use client";

import { useEffect, useState } from "react";
import { useAnimoraApi, type PronunciationRow } from "@/lib/animora-api";
import { ErrorNote, FieldLabel, Spinner } from "./ui";

const MAX = 50;
const SOURCE_LABEL: Record<PronunciationRow["source"], string> = {
  you: "Yours",
  lexicon: "Built in",
  ai: "AI suggestion",
  spelled: "Spelled out",
};

/**
 * Terms the voice will say, with the spoken form it uses. Editing a row makes it yours; yours beat the
 * built-in list and the AI. Captions always show the written term.
 */
export function PronunciationList({ projectId, text }: { projectId: string; text?: string }) {
  const api = useAnimoraApi();
  const [rows, setRows] = useState<PronunciationRow[] | null>(null);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState<null | "save" | number>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let off = false;
    api
      .detectPronunciations(projectId, text)
      .then((r) => !off && (setRows(r), setDirty(false)))
      .catch((e) => !off && setError(e instanceof Error ? e.message : "Couldn't load the terms."));
    return () => {
      off = true;
    };
  }, [api, projectId, text]);

  const update = (i: number, patch: Partial<PronunciationRow>) => {
    setRows((all) => all!.map((r, j) => (j === i ? { ...r, ...patch, source: "you" } : r)));
    setDirty(true);
    setSaved(false);
  };

  async function play(i: number) {
    setBusy(i);
    try {
      const url = await api.previewPronunciation(projectId, rows![i].spoken);
      const audio = new Audio(url);
      audio.onended = () => URL.revokeObjectURL(url);
      await audio.play();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't play the preview.");
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    setBusy("save");
    setError(null);
    try {
      const mine = rows!.filter((r) => r.source === "you" && r.term.trim() && r.spoken.trim());
      await api.savePronunciations(projectId, mine.map(({ term, spoken }) => ({ term: term.trim(), spoken: spoken.trim() })));
      setRows(await api.detectPronunciations(projectId, text));
      setDirty(false);
      setSaved(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save the list.");
    } finally {
      setBusy(null);
    }
  }

  if (!rows) return error ? <ErrorNote>{error}</ErrorNote> : <Spinner />;

  const input = "h-10 min-w-0 rounded-xl border border-line-strong bg-paper px-3 text-sm text-ink focus:outline-2 focus:outline-offset-1 focus:outline-brand";

  return (
    <div className="flex flex-col gap-2.5">
      <FieldLabel>Pronunciations (how the voice says each term; captions keep the spelling)</FieldLabel>
      {rows.length === 0 && <span className="text-sm text-muted">No acronyms or special terms found. Add one below.</span>}
      {rows.map((r, i) => (
        <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_auto_auto_auto] items-center gap-2 max-sm:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_auto_auto]">
          <input aria-label="Term" value={r.term} maxLength={40} onChange={(e) => update(i, { term: e.target.value })} className={input} />
          <input aria-label={`How to say ${r.term}`} value={r.spoken} maxLength={80} onChange={(e) => update(i, { spoken: e.target.value })} className={input} />
          <span className="w-24 text-xs text-muted max-sm:hidden">{SOURCE_LABEL[r.source]}</span>
          <button type="button" aria-label={`Play ${r.term}`} onClick={() => play(i)} disabled={busy !== null || !r.spoken.trim()}
            className="size-10 cursor-pointer rounded-full border-[1.5px] border-brand text-brand hover:bg-blush disabled:opacity-50">
            {busy === i ? "…" : "▶"}
          </button>
          <button type="button" aria-label={`Remove ${r.term}`} disabled={r.source !== "you"}
            title={r.source === "you" ? "Remove yours (the built-in or AI form comes back)" : "Edit it to override"}
            onClick={() => { setRows(rows.filter((_, j) => j !== i)); setDirty(true); setSaved(false); }}
            className="size-10 cursor-pointer rounded-full text-lg text-muted hover:text-brand disabled:invisible">
            ×
          </button>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2.5">
        <button type="button" disabled={rows.length >= MAX}
          onClick={() => { setRows([...rows, { term: "", spoken: "", source: "you" }]); setDirty(true); setSaved(false); }}
          className="h-10 cursor-pointer rounded-full border border-line-strong bg-chip px-4 text-[13px] font-semibold text-brand-dark hover:border-brand disabled:opacity-50">
          + Add a term
        </button>
        <button type="button" onClick={save} disabled={!dirty || busy !== null}
          className="flex h-10 cursor-pointer items-center gap-2 rounded-full bg-brand px-4 text-[13px] font-semibold text-on-brand hover:bg-brand-dark disabled:opacity-50">
          {busy === "save" && <Spinner size={14} className="border-on-brand/30 border-t-on-brand" />} Save list
        </button>
        {saved && <span className="text-xs text-muted">Saved. The next render uses it.</span>}
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
    </div>
  );
}
