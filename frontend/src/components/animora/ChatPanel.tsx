"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ApiError, useAnimoraApi, type ChatMode, type ChatState, type ChatTurn } from "@/lib/animora-api";
import { MicButton } from "./MicButton";
import { ErrorNote, Spinner } from "./ui";

const MAX_CHARS = 1000;
const MAX_PASTE_CHARS = 12000; // a script pasted as the first Script message
const MODES: { id: ChatMode; label: string }[] = [
  { id: "general", label: "General" },
  { id: "script", label: "Script" },
];
const PLACEHOLDER: Record<ChatMode, (hasScript: boolean) => string> = {
  general: () => "Ask about the topic, hooks, examples or how Animora works",
  script: (hasScript) => (hasScript ? "e.g. Make scene 3 more visual" : "A topic, or paste your script"),
};
const EXAMPLES: Record<ChatMode, (hasScript: boolean) => string[]> = {
  general: () => ["Suggest three hooks", "What angle works for beginners?"],
  script: (hasScript) => (hasScript ? ["Make scene 3 more visual", "Use simpler words", "Add an example after scene 2"] : []),
};
const PATH_LABEL = { topic: "From your topic", script: "From your pasted script", spec: "From your scene JSON" };

/**
 * One chat, two modes. General answers questions and brainstorms (streamed, never changes the video).
 * Script writes the first draft and then edits it; onTurn hands each result to the Studio.
 */
export function ChatPanel({
  projectId,
  versionId,
  state,
  onTurn,
  onConflict,
  onRefresh,
  full = false,
  expandHref,
  lang = "en-IN",
}: {
  projectId: string;
  versionId: string | null;
  state: ChatState | null;
  onTurn: (turn: ChatTurn) => Promise<void>;
  onConflict: () => Promise<void>;
  onRefresh: () => Promise<unknown>;
  /** Fill the page (the Ani-AI page) instead of a Studio column. */
  full?: boolean;
  /** Link to open this chat on the Ani-AI page. */
  expandHref?: string;
  /** Speech recognition language for the mic, e.g. hi-IN. */
  lang?: string;
}) {
  const api = useAnimoraApi();
  const hasScript = versionId !== null;
  const [mode, setMode] = useState<ChatMode>(hasScript ? "script" : "general");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [streamed, setStreamed] = useState<{ ask: string; answer: string } | null>(null);
  const [chip, setChip] = useState<string | null>(null); // a General message that reads like a script request
  const [error, setError] = useState<string | null>(null);
  const [last, setLast] = useState<ChatTurn | null>(null);
  const list = useRef<HTMLDivElement>(null);

  const messages = state?.messages ?? [];
  const pending = last?.status === "pending" ? last : null;
  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [messages.length, busy, streamed?.answer]);

  function fail(e: unknown) {
    if (e instanceof ApiError && e.status === 409 && typeof e.message === "string" && !e.message.includes("looks like")) {
      setError("The script changed in another tab, so it was reloaded. Send your message again.");
      return onConflict();
    }
    setError(e instanceof Error ? e.message : "The AI service failed. Try again.");
  }

  async function runScript(call: () => Promise<ChatTurn>) {
    setBusy(true);
    setError(null);
    setChip(null);
    try {
      const turn = await call();
      setLast(turn);
      await onTurn(turn);
    } catch (e) {
      await fail(e);
    } finally {
      setBusy(false);
    }
  }

  async function runGeneral(message: string) {
    setBusy(true);
    setError(null);
    setChip(null);
    setStreamed({ ask: message, answer: "" });
    try {
      const { suggestScript } = await api.chatGeneral(projectId, message, (t) =>
        setStreamed((s) => (s ? { ...s, answer: s.answer + t } : s)),
      );
      await onRefresh();
      if (suggestScript) setChip(message);
    } catch (e) {
      await fail(e);
      await onRefresh();
    } finally {
      setStreamed(null);
      setBusy(false);
    }
  }

  const send = (message: string, as: ChatMode = mode) => {
    const m = message.trim();
    if (!m || busy) return;
    setText("");
    return as === "general" ? runGeneral(m) : runScript(() => api.chatSend(projectId, m, versionId));
  };

  const limit = mode === "script" && !hasScript ? MAX_PASTE_CHARS : MAX_CHARS;
  const examples = last?.status === "question" ? last.options : messages.length === 0 ? EXAMPLES[mode](hasScript) : [];
  const cards = last?.status === "applied" ? last.diff.filter((d) => d.after) : [];

  const hint =
    mode === "general"
      ? "Questions and ideas. Nothing in your video changes."
      : hasScript
        ? "Each message edits the script. Only the scenes you mention change."
        : "Send a topic, or paste your script, and Ani-AI writes the scenes.";
  const empty = messages.length === 0 && !streamed && !busy;

  return (
    <aside className={`flex w-full min-w-0 flex-col self-stretch overflow-hidden rounded-3xl border border-line bg-card ${full ? "h-[calc(100dvh-9rem)] max-lg:h-[80dvh]" : "max-h-[760px]"}`}>
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
        <div className="flex min-w-0 items-center gap-3">
          <Avatar size="md" />
          <div className="flex min-w-0 flex-col">
            <span className="flex items-center gap-2 text-[15px] font-bold text-ink">
              Ani-AI
              {expandHref && (
                <Link href={expandHref} className="text-xs font-medium text-muted no-underline hover:text-brand">Open full screen ↗</Link>
              )}
            </span>
            <span className="truncate text-xs text-muted">{hint}</span>
          </div>
        </div>
        <div role="tablist" aria-label="Chat mode" className="flex gap-1 rounded-full border border-line bg-paper p-1">
          {MODES.map((m) => (
            <button key={m.id} type="button" role="tab" aria-selected={mode === m.id} onClick={() => setMode(m.id)}
              className={`h-8 cursor-pointer rounded-full px-4 text-[13px] font-semibold transition-colors ${
                mode === m.id ? "bg-brand text-on-brand" : "text-muted-strong hover:text-brand"
              }`}>
              {m.label}
            </button>
          ))}
        </div>
      </header>

      <div ref={list} className="flex min-h-48 flex-1 flex-col overflow-y-auto px-5 py-5">
        <ol aria-live="polite" className={`m-0 flex w-full list-none flex-col gap-5 p-0 ${full ? "mx-auto max-w-5xl" : ""} ${empty ? "my-auto" : ""}`}>
          {empty && (
            <li className="flex flex-col items-center gap-3 py-6 text-center">
              <Avatar size="lg" />
              <strong className="text-lg text-ink">{mode === "general" ? "What are we explaining today?" : hasScript ? "What should change?" : "Let's write your script"}</strong>
              <span className="max-w-sm text-sm text-muted">{PLACEHOLDER[mode](hasScript)}.</span>
            </li>
          )}
          {messages.map((m) =>
            m.role === "summary" ? (
              <li key={m.id} className="rounded-xl border border-dashed border-line-strong px-3.5 py-2.5 text-xs text-muted">
                <strong className="text-muted-strong">Carried over from General:</strong> {m.content}
              </li>
            ) : m.role === "user" ? (
              <UserMessage key={m.id} text={m.content} />
            ) : (
              <AssistantMessage key={m.id} text={m.content} tag={m.mode === "general" ? "General" : "Script"}
                tone={m.status === "error" || m.status === "rejected" ? "error" : "normal"}
                note={m.status === "discarded" ? "Discarded" : undefined} />
            ),
          )}
          {streamed && (
            <>
              <UserMessage text={streamed.ask} />
              {streamed.answer ? (
                <AssistantMessage text={streamed.answer} tag="General" streaming />
              ) : (
                <Thinking label="Thinking…" />
              )}
            </>
          )}
          {busy && !streamed && <Thinking label={hasScript ? "Working on your script…" : "Writing your script (up to a minute)…"} />}
        </ol>
      </div>

      <div className={"flex flex-col gap-2.5 border-t border-line px-5 pt-3 pb-2.5"}>
        <div className={`flex flex-col gap-3 ${full ? "mx-auto w-full max-w-5xl" : ""}`}>
          {cards.length > 0 && !busy && (
            <div className="flex flex-col gap-1.5">
              {last?.path && <span className="text-xs font-semibold text-muted">{PATH_LABEL[last.path]}</span>}
              {cards.slice(0, 4).map((d) => (
                <div key={d.id} className="flex items-start gap-2.5 rounded-xl border border-line bg-paper px-3 py-2">
                  <span className="flex size-7 flex-none items-center justify-center rounded-lg bg-brand text-xs font-extrabold text-on-brand">
                    {String(d.number ?? 0).padStart(2, "0")}
                  </span>
                  <span className="min-w-0 text-xs leading-snug text-ink">
                    <strong className="block capitalize">{d.before ? "Changed" : "New"} · {d.after!.type}</strong>
                    <span className="line-clamp-1 text-muted">{d.after!.narration}</span>
                  </span>
                </div>
              ))}
              {cards.length > 4 && <span className="text-xs text-muted">and {cards.length - 4} more</span>}
            </div>
          )}

          {pending && !busy && versionId && (
            <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-2xl border-[1.5px] border-brand bg-blush-pale px-4 py-3">
              <span className="text-sm font-medium text-ink">This is a big change. Apply it?</span>
              <div className="flex gap-2">
                <button type="button" onClick={() => runScript(() => api.chatConfirm(projectId, pending.message_id, versionId, true))}
                  className="h-9 cursor-pointer rounded-full bg-brand px-4 text-[13px] font-semibold text-on-brand hover:bg-brand-dark">
                  Confirm
                </button>
                <button type="button" onClick={() => runScript(() => api.chatConfirm(projectId, pending.message_id, versionId, false))}
                  className="h-9 cursor-pointer rounded-full border-[1.5px] border-brand px-4 text-[13px] font-semibold text-brand hover:bg-blush">
                  Discard
                </button>
              </div>
            </div>
          )}

          {(chip || examples.length > 0) && !busy && (
            <div className="flex flex-wrap gap-2">
              {chip && (
                <button type="button" onClick={() => { setMode("script"); send(chip, "script"); }}
                  className="h-8 cursor-pointer rounded-full border-[1.5px] border-brand bg-blush-pale px-3.5 text-xs font-semibold text-brand hover:bg-blush">
                  Write a script for this →
                </button>
              )}
              {examples.map((o) => (
                <button key={o} type="button" onClick={() => send(o)}
                  className="h-8 cursor-pointer rounded-full border border-line-strong bg-paper px-3.5 text-xs font-medium text-muted-strong hover:border-brand hover:text-brand">
                  {o}
                </button>
              ))}
            </div>
          )}

          {error && <ErrorNote>{error}</ErrorNote>}

          <form onSubmit={(e) => { e.preventDefault(); send(text); }}
            className="flex items-end gap-2 rounded-2xl border-[1.5px] border-line-strong bg-paper py-1.5 pr-1.5 pl-4 transition-colors focus-within:border-brand focus-within:shadow-[0_0_0_3px_rgba(179,25,31,.12)]">
            <textarea
              aria-label={`Message (${mode} mode)`}
              value={text}
              maxLength={limit}
              rows={1}
              placeholder={PLACEHOLDER[mode](hasScript)}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send(text);
                }
              }}
              className="field-sizing-content max-h-48 min-h-9 flex-1 resize-none border-0 bg-transparent py-1.5 text-[15px] leading-relaxed text-ink placeholder:text-muted/70 focus:outline-none"
            />
            <MicButton lang={lang} disabled={busy} onText={(t) => setText((v) => (v ? `${v} ${t}` : t).slice(0, limit))} />
            {text.length > limit * 0.8 && (
              <span className="self-center text-[11px] text-muted tabular-nums">{text.length}/{limit}</span>
            )}
            <button type="submit" aria-label="Send" disabled={busy || !text.trim() || (mode === "script" && !!pending)}
              className="flex size-9 flex-none cursor-pointer items-center justify-center rounded-xl bg-brand text-on-brand transition-colors hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-40">
              <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 19V5M5 12l7-7 7 7" />
              </svg>
            </button>
          </form>
          <span className="-mt-1 text-center text-[11px] text-muted">Enter to send · Shift+Enter for a new line</span>
        </div>
      </div>
    </aside>
  );
}

function Avatar({ size }: { size: "sm" | "md" | "lg" }) {
  const cls = { sm: "size-7 rounded-lg text-[10px]", md: "size-9 rounded-xl text-xs", lg: "size-14 rounded-2xl text-base" }[size];
  return (
    <span aria-hidden="true" className={`flex flex-none items-center justify-center bg-brand font-extrabold text-on-brand ${cls}`}>AI</span>
  );
}

function UserMessage({ text }: { text: string }) {
  return (
    <li className="flex justify-end">
      <div className="max-w-[80%] rounded-2xl rounded-br-md bg-brand px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap text-on-brand">
        {text}
      </div>
    </li>
  );
}

function AssistantMessage({ text, tag, tone = "normal", note, streaming = false }: {
  text: string; tag: string; tone?: "normal" | "error"; note?: string; streaming?: boolean;
}) {
  return (
    <li className="group flex items-start gap-3">
      <Avatar size="sm" />
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <span className="flex items-center gap-2 text-xs">
          <strong className="text-ink">Ani-AI</strong>
          <span className="rounded-full bg-chip px-2 py-0.5 text-[10px] font-semibold text-muted-strong">{tag}</span>
        </span>
        <div className={`text-[15px] leading-relaxed ${tone === "error" ? "rounded-xl border border-brand/30 bg-blush-pale px-3.5 py-2.5 text-brand-dark" : "text-ink"}`}>
          <Rich text={text} />
          {note && <span className="mt-1 block text-xs text-muted">{note}</span>}
        </div>
        {!streaming && <CopyButton text={text} />}
      </div>
    </li>
  );
}

function Thinking({ label }: { label: string }) {
  return (
    <li className="flex items-center gap-3">
      <Avatar size="sm" />
      <span className="flex items-center gap-2 text-sm text-muted"><Spinner size={14} /> {label}</span>
    </li>
  );
}

export function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        } catch {
          /* clipboard blocked: nothing to do */
        }
      }}
      aria-label={copied ? "Copied" : "Copy message"}
      className="flex h-7 w-fit cursor-pointer items-center gap-1.5 rounded-lg px-2 text-xs font-medium text-muted transition-colors hover:bg-chip hover:text-brand"
    >
      {copied ? (
        <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12l5 5L20 7" /></svg>
      ) : (
        <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V5a2 2 0 0 1 2-2h10" />
        </svg>
      )}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

const BULLET = /^\s*(?:[-*•]|\d+[.)])\s+/;

/** Plain-text answers with light structure: paragraphs, "- " lists and **bold**. */
function Rich({ text }: { text: string }) {
  return (
    <div className="flex flex-col gap-2.5">
      {text.trim().split(/\n{2,}/).map((block, i) => {
        const lines = block.split("\n");
        const groups: { list: boolean; lines: string[] }[] = [];
        for (const line of lines) {
          const list = BULLET.test(line);
          const g = groups[groups.length - 1];
          if (g && g.list === list) g.lines.push(line);
          else groups.push({ list, lines: [line] });
        }
        return groups.map((g, j) =>
          g.list ? (
            <ul key={`${i}-${j}`} className="m-0 flex list-disc flex-col gap-1.5 pl-5 marker:text-brand">
              {g.lines.map((l, k) => <li key={k}><Inline text={l.replace(BULLET, "")} /></li>)}
            </ul>
          ) : (
            <p key={`${i}-${j}`} className="m-0 whitespace-pre-wrap"><Inline text={g.lines.join("\n")} /></p>
          ),
        );
      })}
    </div>
  );
}

function Inline({ text }: { text: string }) {
  return <>{text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part))}</>;
}
