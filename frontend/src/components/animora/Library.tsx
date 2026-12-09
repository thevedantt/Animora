"use client";

// The knowledge base: PDFs, web pages and notes that research reads and cites when "Use my library" is on.

import { useEffect, useState } from "react";
import { useAnimoraApi, type LibraryDoc } from "@/lib/animora-api";
import { ErrorNote, FieldLabel, Spinner } from "./ui";

export function Library() {
  const api = useAnimoraApi();
  const [docs, setDocs] = useState<LibraryDoc[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");

  useEffect(() => {
    api.library().then(setDocs, (e: unknown) => {
      setError(e instanceof Error ? e.message : "Couldn't load your library.");
      setDocs([]);
    });
  }, [api]);

  async function add(run: () => Promise<LibraryDoc>, done?: () => void) {
    setBusy(true);
    setError(null);
    try {
      const doc = await run();
      setDocs((d) => [doc, ...(d ?? [])]);
      done?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't add that.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    setError(null);
    try {
      await api.libraryDelete(id);
      setDocs((d) => (d ?? []).filter((x) => x.id !== id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't delete it.");
    }
  }

  const input = "w-full rounded-xl border border-line-strong bg-white px-3.5 py-2.5 text-sm text-ink outline-none focus:border-brand";
  const button = "cursor-pointer rounded-full bg-brand px-4 py-2.5 text-sm font-semibold text-on-brand hover:bg-brand-dark disabled:cursor-default disabled:opacity-50";

  return (
    <main className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-5 py-8 sm:px-8">
      <div>
        <h1 className="m-0 text-2xl font-bold tracking-tight text-ink">Library</h1>
        <p className="m-0 mt-1.5 text-sm text-muted">
          Your own documents. Tick <b>Use my library</b> on a new video and its facts come from here, with sources.
        </p>
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}

      <section className="flex flex-col gap-3 rounded-2xl border border-line bg-white p-5">
        <FieldLabel>Add a PDF</FieldLabel>
        <input type="file" accept="application/pdf" disabled={busy} className="text-sm"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void add(() => api.libraryAddPdf(file), () => (e.target.value = ""));
          }} />
        <FieldLabel>Add a web page</FieldLabel>
        <div className="flex gap-2 max-sm:flex-col">
          <input className={input} placeholder="https://..." value={url} onChange={(e) => setUrl(e.target.value)} />
          <button type="button" className={button} disabled={busy || url.trim().length < 8}
            onClick={() => void add(() => api.libraryAddUrl(url.trim()), () => setUrl(""))}>Add</button>
        </div>
        <FieldLabel>Paste notes</FieldLabel>
        <input className={input} placeholder="Title" value={title} onChange={(e) => setTitle(e.target.value)} />
        <textarea className={`${input} min-h-28`} placeholder="At least 200 characters" value={text} onChange={(e) => setText(e.target.value)} />
        <div>
          <button type="button" className={button} disabled={busy || !title.trim() || text.trim().length < 200}
            onClick={() => void add(() => api.libraryAddText(title.trim(), text), () => { setTitle(""); setText(""); })}>
            Add notes
          </button>
        </div>
        {busy && <p className="m-0 flex items-center gap-2 text-sm text-muted"><Spinner /> Reading and indexing...</p>}
      </section>

      <section className="flex flex-col gap-2">
        {docs === null && <Spinner />}
        {docs?.length === 0 && !error && <p className="m-0 text-sm text-muted">Nothing here yet.</p>}
        {docs?.map((d) => (
          <div key={d.id} className="flex items-center justify-between gap-3 rounded-xl border border-line bg-white px-4 py-3">
            <div className="min-w-0">
              <p className="m-0 truncate text-sm font-semibold text-ink">{d.title}</p>
              <p className="m-0 truncate text-xs text-muted">{d.origin} · {Math.round(d.chars / 1000)}k characters</p>
            </div>
            <button type="button" onClick={() => void remove(d.id)}
              className="cursor-pointer text-sm font-medium text-muted-strong hover:text-brand">Delete</button>
          </div>
        ))}
      </section>
    </main>
  );
}
