"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  ApiError,
  LANGUAGE_LABEL,
  languageCode,
  useAnimoraApi,
  type PolishSuggestion,
  type TextCheck,
  type VideoSettings,
} from "@/lib/animora-api";
import { PronunciationList } from "./PronunciationList";
import { ArrowIcon, ErrorNote, Spinner } from "./ui";

const MAX_CHARS = 50_000; // the backend also caps 1,500 words and 50 KB after stripping HTML
const MAX_WORDS = 1500;
const SCRIPT_PLACEHOLDER = `Title: Why your chatbot guesses

Your chatbot isn't lying. It's guessing.

[compare]
RAG turns a closed-book exam into an open-book one.

[flow]
First, your question goes in, exactly as you typed it.`;

type Mode = "script" | "spec";

const titleOf = (text: string) => {
  const m = text.match(/^\s*title\s*:\s*(.+)$/im);
  const first = (m?.[1] ?? text.trim().split("\n")[0]).trim();
  return (first.length > 80 ? `${first.slice(0, 77).trimEnd()}…` : first) || "My script";
};

const seconds = (s: number) => (s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${Math.round(s)} s`);

/**
 * "Paste a script": the user's narration (the AI only stages it) or a scene spec (no AI). Nothing is made
 * until the user has seen the errors, the estimated length and the numbers the script states.
 */
export function PasteScript({
  settings,
  onLanguage,
}: {
  settings: VideoSettings & { templateId?: string };
  onLanguage: (label: string) => void;
}) {
  const api = useAnimoraApi();
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("script");
  const [text, setText] = useState("");
  const [projectId, setProjectId] = useState<string | null>(null);
  const [check, setCheck] = useState<TextCheck | null>(null);
  const [checkedText, setCheckedText] = useState("");
  const [numbersOk, setNumbersOk] = useState(false);
  const [keepLanguage, setKeepLanguage] = useState(false);
  const [suggestions, setSuggestions] = useState<(PolishSuggestion & { state: "open" | "accepted" | "rejected" })[]>([]);
  const [busy, setBusy] = useState<null | "check" | "make" | "polish" | "prompt">(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const language = languageCode(settings.language ?? "English");
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  const tooLong = words > MAX_WORDS;
  const stale = !check || checkedText !== text;
  const mismatch = check?.detected_language && check.detected_language !== language && !keepLanguage ? check.detected_language : null;
  const canMake = !stale && !!check && check.errors.length === 0 && !mismatch && (numbersOk || !check.numbers.length);

  /** The project is made on the first check and follows the settings afterwards. */
  async function ensureProject() {
    const patch = { language, template_id: settings.templateId ?? "template2", title: titleOf(text), source_mode: mode, voice: settings.voice ?? "" };
    if (projectId) {
      await api.updateProject(projectId, patch);
      return projectId;
    }
    const p = await api.createProject({ title: patch.title, topic: patch.title, settings, sourceMode: mode });
    setProjectId(String(p.id));
    return String(p.id);
  }

  async function runCheck() {
    setBusy("check");
    setError(null);
    try {
      const id = await ensureProject();
      setCheck(await api.checkText(id, text, mode));
      setCheckedText(text);
      setNumbersOk(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't check the script.");
    } finally {
      setBusy(null);
    }
  }

  async function make() {
    if (!projectId) return;
    setBusy("make");
    setError(null);
    try {
      await api.fromText(projectId, text, mode, keepLanguage);
      router.push(`/videos/${projectId}`);
    } catch (e) {
      if (e instanceof ApiError && e.detail?.code === "language_mismatch") setKeepLanguage(false);
      setError(e instanceof Error ? e.message : "Couldn't make the video.");
      setBusy(null);
    }
  }

  async function pickDetected(code: string) {
    onLanguage(LANGUAGE_LABEL[code]);
    if (projectId) await api.updateProject(projectId, { language: code });
    setKeepLanguage(true); // the project now matches the script
  }

  async function polish() {
    if (!projectId) return;
    setBusy("polish");
    setError(null);
    try {
      setSuggestions((await api.suggestPolish(projectId, text)).map((s) => ({ ...s, state: "open" as const })));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't get suggestions.");
    } finally {
      setBusy(null);
    }
  }

  function decide(i: number, accept: boolean) {
    const s = suggestions[i];
    if (accept) setText((t) => t.replace(s.before, s.after));
    setSuggestions((all) => all.map((x, j) => (j === i ? { ...x, state: accept ? "accepted" : "rejected" } : x)));
  }

  async function copyPrompt() {
    setBusy("prompt");
    try {
      await navigator.clipboard.writeText(await api.specPrompt(settings.templateId ?? "template2", language));
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't copy the prompt.");
    } finally {
      setBusy(null);
    }
  }

  const pill = (on: boolean) =>
    `min-h-10 cursor-pointer rounded-full border-[1.5px] px-4 text-[13px] font-semibold transition-colors ${
      on ? "border-brand bg-brand text-on-brand" : "border-line-strong bg-paper text-muted-strong hover:border-brand"
    }`;
  const action =
    "flex h-12 cursor-pointer items-center justify-center gap-2 rounded-full px-6 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-55";

  return (
    <div className="flex flex-col gap-4">
      <div role="group" aria-label="Script format" className="flex flex-wrap items-center gap-2">
        <button type="button" aria-pressed={mode === "script"} className={pill(mode === "script")} onClick={() => setMode("script")}>
          Plain script
        </button>
        <button type="button" aria-pressed={mode === "spec"} className={pill(mode === "spec")} onClick={() => setMode("spec")}>
          Scene JSON (advanced)
        </button>
        {mode === "spec" && (
          <button type="button" onClick={copyPrompt} disabled={busy === "prompt"}
            className="ml-auto min-h-10 cursor-pointer rounded-full border border-line-strong bg-chip px-3.5 text-[13px] font-medium text-brand-dark hover:border-brand">
            {copied ? "Copied" : "Copy a prompt for your AI"}
          </button>
        )}
      </div>

      <label htmlFor="script" className="text-sm text-muted-strong">
        {mode === "script"
          ? "One paragraph per scene, with a blank line between them. Optional: a first line \"Title: …\", and [compare] or [flow] on its own line before a paragraph. Your words are spoken exactly as written."
          : "Paste the scene JSON. Every problem is listed with its scene and slot; nothing is cut to fit."}
      </label>
      <textarea
        id="script"
        value={text}
        maxLength={MAX_CHARS}
        onChange={(e) => {
          setText(e.target.value);
          if (error) setError(null);
        }}
        placeholder={mode === "script" ? SCRIPT_PLACEHOLDER : '{ "title": "…", "scenes": [ … ] }'}
        spellCheck={mode === "script"}
        className={`min-h-72 w-full resize-y rounded-2xl border-[1.5px] border-line bg-paper p-[18px] text-ink placeholder:text-muted/70 focus:border-brand focus:shadow-[0_0_0_3px_rgba(179,25,31,.15)] focus:outline-none ${
          mode === "spec" ? "font-mono text-[13px] leading-normal" : "text-[16px] leading-[1.6]"
        }`}
      />
      <span aria-live="polite" className={`self-end text-[13px] tabular-nums ${tooLong ? "font-semibold text-brand" : "text-muted"}`}>
        {words}/{MAX_WORDS} words{tooLong && ` · ${words - MAX_WORDS} over the limit`}
      </span>

      {check && !stale && check.errors.length > 0 && (
        <div role="alert" className="flex flex-col gap-1.5 rounded-xl border border-brand/30 bg-blush-pale px-4 py-3 text-sm text-brand-dark">
          <strong>Fix these and check again:</strong>
          <ul className="m-0 flex list-disc flex-col gap-1 pl-5">
            {check.errors.map((e) => <li key={e}>{e}</li>)}
          </ul>
        </div>
      )}

      {check && !stale && check.errors.length === 0 && (
        <div className="flex flex-col gap-3 rounded-2xl border border-line bg-card px-5 py-4 text-sm">
          <span>
            <strong>{check.scenes.length} scenes</strong>
            {check.estimated_seconds != null && <> · about <strong>{seconds(check.estimated_seconds)}</strong> long (the length follows your script)</>}
          </span>
          {mismatch && (
            <div className="flex flex-col gap-2 rounded-xl bg-blush-pale px-4 py-3">
              <span>
                Your script looks like <strong>{LANGUAGE_LABEL[mismatch]}</strong>, but the language is set to{" "}
                <strong>{LANGUAGE_LABEL[language]}</strong>. Which should the voice use?
              </span>
              <div className="flex flex-wrap gap-2">
                <button type="button" className={pill(true)} onClick={() => pickDetected(mismatch)}>
                  {LANGUAGE_LABEL[mismatch]}
                </button>
                <button type="button" className={pill(false)} onClick={() => setKeepLanguage(true)}>
                  Keep {LANGUAGE_LABEL[language]}
                </button>
              </div>
            </div>
          )}
          {check.numbers.length > 0 && (
            <label className="flex items-start gap-2.5">
              <input type="checkbox" checked={numbersOk} onChange={(e) => setNumbersOk(e.target.checked)} className="mt-1 size-4 accent-brand" />
              <span>
                Your script states: <strong>{check.numbers.join(", ")}</strong>. These are correct (Animora can&apos;t check numbers
                in a pasted script).
              </span>
            </label>
          )}
        </div>
      )}

      {projectId && check && !stale && check.errors.length === 0 && (
        <div className="rounded-2xl border border-line bg-card px-5 py-4">
          <PronunciationList projectId={projectId} text={checkedText} />
        </div>
      )}

      {suggestions.length > 0 && (
        <div className="flex flex-col gap-2">
          <strong className="text-sm">Suggestions: accept or reject each one</strong>
          {suggestions.map((s, i) => (
            <div key={i} className={`flex flex-col gap-1.5 rounded-xl border border-line bg-card px-4 py-3 text-sm ${s.state !== "open" ? "opacity-60" : ""}`}>
              <span className="text-xs text-muted">Scene {s.scene} · {s.why}</span>
              <span><del className="text-brand-dark">{s.before}</del></span>
              <span><ins className="no-underline font-semibold">{s.after}</ins></span>
              {s.state === "open" ? (
                <div className="flex gap-2">
                  <button type="button" className={pill(true)} onClick={() => decide(i, true)}>Accept</button>
                  <button type="button" className={pill(false)} onClick={() => decide(i, false)}>Reject</button>
                </div>
              ) : (
                <span className="text-xs font-semibold">{s.state === "accepted" ? "Accepted" : "Rejected"}</span>
              )}
            </div>
          ))}
        </div>
      )}

      {error && <ErrorNote>{error}</ErrorNote>}

      <div className="flex flex-wrap gap-2.5">
        <button type="button" onClick={runCheck} disabled={!text.trim() || tooLong || !!busy}
          className={`${action} ${stale ? "bg-brand text-on-brand hover:bg-brand-dark" : "border-[1.5px] border-brand text-brand hover:bg-blush"}`}>
          {busy === "check" ? <><Spinner size={16} /> Checking…</> : check && stale ? "Check again" : "Check script"}
        </button>
        {mode === "script" && check && !stale && check.errors.length === 0 && (
          <button type="button" onClick={polish} disabled={!!busy}
            className={`${action} border-[1.5px] border-brand text-brand hover:bg-blush`}>
            {busy === "polish" ? <><Spinner size={16} /> Reading…</> : "Polish my script (optional)"}
          </button>
        )}
        <button type="button" onClick={make} disabled={!canMake || !!busy}
          className={`${action} bg-brand text-on-brand hover:bg-brand-dark`}>
          {busy === "make" ? <><Spinner size={16} className="border-on-brand/30 border-t-on-brand" /> {mode === "script" ? "Staging your script…" : "Saving…"}</> : <>Make scenes <ArrowIcon /></>}
        </button>
      </div>
    </div>
  );
}
