"use client";

import Link from "next/link";
import { notFound, useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  expectedScenes,
  formatTime,
  settingsLine,
  sourceOf,
  toScenes,
  useAnimoraApi,
  type ChatState,
  type Project,
  type SceneDiff,
  type ScriptVersion,
  type UiScene,
} from "@/lib/animora-api";
import { SceneRenderer } from "@/features/video-templates/SceneRenderer";
import { getTemplate, templateAssetUrl } from "@/features/video-templates/api";
import type { ScriptContent, TemplateData } from "@/features/video-templates/types";
import { VideoPanel } from "./VideoPanel";
import { SharePanel } from "./Growth";
import { speechLang } from "./MicButton";
import { ChatPanel } from "./ChatPanel";
import { SceneDiffView } from "./SceneDiffView";
import { PronunciationList } from "./PronunciationList";
import { SceneEditor } from "./SceneEditor";
import { ArrowIcon, CheckIcon, ErrorNote, Spinner } from "./ui";

const PREVIEW_WIDTH = 288; // 9:16 frame, 512 px tall

/** The raw template script, when the content is one (generic scripts have no templateId). */
const asTemplateScript = (content: unknown) =>
  content && typeof content === "object" && "templateId" in content ? (content as ScriptContent) : null;

type Phase = "loading" | "generating" | "ready" | "empty" | "error";

/**
 * Studio for one project. The backend writes the whole script in one request
 * (up to ~90 s), so while it runs the progress bar eases toward 92% and the
 * scene list shows placeholders. When the script arrives every scene is Ready.
 */
export function Studio() {
  const { id } = useParams<{ id: string }>();
  const search = useSearchParams();
  const router = useRouter();
  const api = useAnimoraApi();

  const [project, setProject] = useState<Project | null>(null);
  const [scenes, setScenes] = useState<UiScene[]>([]);
  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState<string | null>(null);
  const [missing, setMissing] = useState(false); // no such video, or not this user's
  const [selected, setSelected] = useState(0);
  const [script, setScript] = useState<ScriptContent | null>(null);
  const [template, setTemplate] = useState<TemplateData | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [editing, setEditing] = useState(false);
  const [versionId, setVersionId] = useState<string | null>(null);
  const [chat, setChat] = useState<ChatState | null>(null);
  const [diffs, setDiffs] = useState<Record<string, SceneDiff>>({});
  const started = useRef(false);

  const showVersion = useCallback((v: ScriptVersion) => {
    const s = toScenes(v.content);
    setScript(asTemplateScript(v.content));
    setScenes(s);
    setVersionId(String(v.id));
    setSelected((i) => (i < s.length ? i : 0));
  }, []);
  const refreshChat = useCallback(() => api.chatState(id).then(setChat, () => setChat(null)), [api, id]);
  const reload = useCallback(async () => {
    const v = await api.getScript(id);
    if (v) showVersion(v);
    await refreshChat();
  }, [api, id, refreshChat, showVersion]);

  const step = useCallback(async (direction: "undo" | "redo") => {
    try {
      showVersion(await (direction === "undo" ? api.undo(id) : api.redo(id)));
      setDiffs({});
      setEditing(false);
      await refreshChat();
    } catch (e) {
      setError(e instanceof Error ? e.message : `Couldn't ${direction}.`);
    }
  }, [api, id, refreshChat, showVersion]);

  // Ctrl+Z / Ctrl+Shift+Z (or Ctrl+Y), unless the cursor is in a text field.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (!(e.ctrlKey || e.metaKey) || el.closest("input, textarea, select, [contenteditable]")) return;
      const key = e.key.toLowerCase();
      if (key === "z" && !e.shiftKey && chat?.can_undo) { e.preventDefault(); step("undo"); }
      if (((key === "z" && e.shiftKey) || key === "y") && chat?.can_redo) { e.preventDefault(); step("redo"); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [chat, step]);

  const generate = useCallback(async () => {
    setPhase("generating");
    setError(null);
    setElapsed(0);
    try {
      const generated = await api.generateScript(id);
      const s = toScenes(generated.content);
      showVersion(generated);
      setSelected(0);
      setDiffs({});
      refreshChat();
      setPhase(s.length ? "ready" : "empty");
      if (!s.length) setError("The script came back without scenes. Try generating again.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "The AI service failed. Try again.");
      setPhase("error");
    }
  }, [api, id, refreshChat, showVersion]);

  // Load the project and its latest script; start generating if asked to.
  useEffect(() => {
    if (started.current) return; // React strict mode runs effects twice in dev
    started.current = true;
    const wantsGenerate = search.get("generate") === "1";
    if (wantsGenerate) router.replace(`/videos/${id}`); // a refresh must not generate again
    (async () => {
      try {
        const [p, script] = await Promise.all([api.getProject(id), api.getScript(id)]);
        setProject(p);
        const s = script ? toScenes(script.content) : [];
        if (s.length) {
          showVersion(script!);
          refreshChat();
          setPhase("ready");
        } else if (wantsGenerate) {
          await generate();
        } else {
          setPhase("empty");
          refreshChat();
        }
      } catch (e) {
        if (e instanceof ApiError && (e.status === 404 || e.status === 422)) return setMissing(true); // 422: not a valid id
        setError(e instanceof Error ? e.message : "Couldn't load this video.");
        setPhase("error");
      }
    })();
  }, [api, generate, id, refreshChat, router, search, showVersion]);

  // The template's layouts, so the preview shows the real scene instead of a placeholder drawing.
  const templateId = script?.templateId ?? (project?.settings?.templateId || undefined);
  useEffect(() => {
    if (!templateId) return;
    getTemplate(templateId).then(setTemplate).catch(() => setTemplate(null));
  }, [templateId]);

  useEffect(() => {
    if (phase !== "generating") return;
    const t = setInterval(() => setElapsed((x) => x + 0.4), 400);
    return () => clearInterval(t);
  }, [phase]);

  if (missing) notFound();
  const generating = phase === "generating";
  const ready = phase === "ready";
  const pct = ready ? 100 : generating ? Math.round(92 * (1 - Math.exp(-elapsed / 18))) : 0;
  const placeholderCount = expectedScenes(project?.settings?.length);
  const cur = scenes[selected];
  const sceneId = (i: number) => script?.scenes[i]?.id ?? "";
  const curDiff = diffs[sceneId(selected)];
  const toRender = chat?.changed_since_render;

  const chatPanel = (
    <ChatPanel
      projectId={id}
      versionId={versionId}
      state={chat}
      onConflict={reload}
      onRefresh={refreshChat}
      expandHref={`/ani-ai/${id}`}
      lang={speechLang(project?.settings?.language)}
      onTurn={async (turn) => {
        if (!turn.version_id) return void (await refreshChat());
        await reload();
        setPhase("ready");
        setError(null);
        setDiffs(Object.fromEntries(turn.diff.filter((d) => d.after && turn.path == null).map((d) => [d.id, d])));
        const first = turn.diff.find((d) => d.number)?.number;
        setSelected(first && turn.path == null ? first - 1 : 0);
        setEditing(false);
      }}
    />
  );

  const phaseWord = ready ? "Ready to watch" : generating ? "Now generating" : phase === "loading" ? "Loading" : phase === "error" ? "Couldn't finish" : "Not started";
  const statusText = ready
    ? `All ${scenes.length} scenes ready`
    : generating
      ? elapsed < 6
        ? "Writing the script…"
        : elapsed < 20
          ? "Splitting it into scenes…"
          : "Still working: the AI is busy, hang on…"
      : phase === "loading"
        ? "Loading…"
        : "No script yet";

  return (
    <main className="flex w-full px-6 sm:px-10 xl:px-16 flex-1 flex-col gap-7 pt-9 pb-16">
      {/* Title row */}
      <div className="flex flex-wrap items-end justify-between gap-5">
        <div className="flex min-w-0 flex-col gap-1">
          <Link href="/videos" className="flex items-center gap-1.5 text-[13px] font-semibold text-brand no-underline hover:text-brand-dark">
            <ArrowIcon dir="left" size={14} /> My videos
          </Link>
          <span className="mt-2 font-medium italic text-[34px] leading-none text-brand">{phaseWord}</span>
          <h1 className="m-0 font-extrabold tracking-tight text-[52px] leading-[0.95] break-words text-brand uppercase max-sm:text-4xl">
            {project?.title ?? (phase === "loading" ? " " : "Untitled")}
          </h1>
          <p className="mt-2 mb-0 text-sm text-muted">{settingsLine(project?.settings, template?.manifest.name)}</p>
          {sourceOf(project) && (
            <p className="mt-1.5 mb-0 flex items-center gap-1.5 text-xs text-muted">
              <span className="rounded-full bg-blush-pale px-2 py-0.5 font-semibold text-brand">Source</span>
              <span className="truncate">Built from {sourceOf(project)}</span>
            </p>
          )}
        </div>
        <div className="flex flex-col items-end gap-2">
          <div className="flex flex-wrap gap-2.5">
            {ready && (
              <>
                <button type="button" onClick={() => step("undo")} disabled={!chat?.can_undo} title="Undo (Ctrl+Z)"
                  className="h-12 cursor-pointer rounded-full border-[1.5px] border-brand px-5 text-sm font-semibold text-brand hover:bg-blush disabled:cursor-default disabled:opacity-40">
                  Undo
                </button>
                <button type="button" onClick={() => step("redo")} disabled={!chat?.can_redo} title="Redo (Ctrl+Shift+Z)"
                  className="h-12 cursor-pointer rounded-full border-[1.5px] border-brand px-5 text-sm font-semibold text-brand hover:bg-blush disabled:cursor-default disabled:opacity-40">
                  Redo
                </button>
              </>
            )}
            <a
              href="#render"
              aria-disabled={!ready}
              className={`flex h-12 items-center rounded-full bg-brand px-[22px] text-sm font-semibold text-on-brand no-underline transition-colors hover:bg-brand-dark ${ready ? "" : "pointer-events-none opacity-55"}`}
            >
              {!ready ? "Render when ready" : toRender
                ? `Render changes (${toRender} scene${toRender > 1 ? "s" : ""}, about ${toRender * 20 + 10} s)`
                : "Render video"}
            </a>
          </div>
        </div>
      </div>

      {/* Progress */}
      <div className="flex flex-wrap items-center gap-[18px] rounded-3xl border border-line bg-card px-6 py-5">
        <div className="flex min-w-[210px] items-center gap-2.5">
          {ready ? (
            <span className="flex size-[22px] items-center justify-center rounded-full bg-brand text-on-brand">
              <CheckIcon size={13} strokeWidth={3} />
            </span>
          ) : generating || phase === "loading" ? (
            <Spinner />
          ) : null}
          <strong className="text-sm" aria-live="polite">{statusText}</strong>
        </div>
        <div
          role="progressbar"
          aria-label="Generation progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
          className="h-2.5 flex-[1_1_300px] overflow-hidden rounded-full bg-blush-soft"
        >
          <div className="h-full rounded-full bg-brand transition-[width] duration-400 ease-out" style={{ width: `${pct}%` }} />
        </div>
        <span className="min-w-11 text-right text-sm font-bold text-brand tabular-nums">{pct}%</span>
      </div>

      {error && (
        <div className="flex flex-wrap items-center gap-3">
          <ErrorNote>{error}</ErrorNote>
          <button type="button" onClick={project ? generate : () => window.location.reload()}
            className="h-11 cursor-pointer rounded-full bg-brand px-5 text-sm font-semibold text-on-brand hover:bg-brand-dark">
            {project ? "Try again" : "Reload"}
          </button>
        </div>
      )}

      {phase === "empty" && !error && (
        <div className="grid items-stretch gap-6 lg:grid-cols-[minmax(0,1fr)_420px]">
        <StartCard
          topic={project?.topic ?? ""}
          onStart={async (topic) => {
            if (topic !== project?.topic) {
              const named = project?.title === "Untitled video" ? { title: topic.split("\n")[0].slice(0, 60) } : {};
              setProject(await api.updateProject(id, { topic, ...named }));
            }
            await generate();
          }}
        />
        {chatPanel}
        </div>
      )}

      {(ready || generating) && (
        <div className="grid items-start gap-6 lg:grid-cols-[300px_minmax(0,1fr)] 2xl:grid-cols-[300px_minmax(0,1fr)_420px]">
          {/* Scene list */}
          <aside className="flex min-w-0 flex-col gap-2.5">
            <div className="flex items-baseline justify-between">
              <h2 className="m-0 font-extrabold tracking-tight text-[24px] text-brand uppercase">Scenes</h2>
              <span className="text-[13px] text-muted">
                {ready ? `${scenes.length} of ${scenes.length} ready` : `0 of ~${placeholderCount} ready`}
              </span>
            </div>
            {ready
              ? scenes.map((s, i) => (
                  <SceneRow key={sceneId(i) || i} index={i} scene={s} selected={i === selected} changed={!!diffs[sceneId(i)]}
                    onSelect={() => { setSelected(i); setEditing(false); }} />
                ))
              : Array.from({ length: placeholderCount }, (_, i) => <PlaceholderRow key={i} index={i} active={i === 0} />)}
          </aside>

          {/* Preview + narration */}
          <section className="flex min-w-0 flex-col gap-4">
            <div className={`relative overflow-hidden rounded-3xl bg-brand text-on-brand ${template && script ? "h-[620px]" : "aspect-video max-sm:aspect-[4/5]"}`}>
              <div className="absolute top-5 right-6 left-6 z-[2] flex items-center justify-between">
                <span className="text-xs font-bold tracking-[0.14em] text-on-brand-muted uppercase">
                  Scene {String((ready ? selected : 0) + 1).padStart(2, "0")}
                </span>
                <span className="rounded-full bg-on-brand/15 px-2.5 py-1.5 text-xs font-semibold">
                  {ready ? "Ready" : "Writing"}
                </span>
              </div>
              {ready && cur && script && template && script.scenes[selected] ? (
                <div key={selected} className="absolute inset-0 flex items-center justify-center">
                  <div className="overflow-hidden rounded-2xl shadow-lg">
                    <SceneRenderer
                      template={template}
                      scene={script.scenes[selected]}
                      assetUrl={templateAssetUrl(template.manifest.id)}
                      width={PREVIEW_WIDTH}
                    />
                  </div>
                </div>
              ) : ready && cur ? (
                <div key={selected} className="absolute inset-0">
                  <SceneVisual variant={selected % 3} label={cur.visual} />
                  <div className="absolute right-0 bottom-[26px] left-0 flex animate-rise justify-center px-6">
                    <span className="max-w-[620px] rounded-xl bg-ink/55 px-4 py-2.5 text-center text-[15px] leading-snug">
                      {cur.caption}
                    </span>
                  </div>
                </div>
              ) : (
                <WaitingVisual />
              )}
            </div>

            <div className="flex flex-col gap-2.5 rounded-3xl border border-line bg-card p-6">
              <div className="flex items-baseline gap-2">
                <span className="font-medium italic text-[24px] leading-none text-brand">Narration</span>
                {ready && cur && (
                  <span className="text-xs text-muted">
                    Scene {String(selected + 1).padStart(2, "0")} · {formatTime(cur.start)}–{formatTime(cur.end)}
                  </span>
                )}
                {ready && script && template && !editing && (
                  <button type="button" onClick={() => setEditing(true)}
                    className="ml-auto h-9 cursor-pointer rounded-full border-[1.5px] border-brand px-4 text-[13px] font-semibold text-brand hover:bg-blush">
                    Edit scene
                  </button>
                )}
              </div>
              {editing && script && template && script.scenes[selected] ? (
                <SceneEditor
                  key={selected}
                  template={template}
                  scene={script.scenes[selected]}
                  onCancel={() => setEditing(false)}
                  onSave={async (body) => {
                    showVersion(await api.editScene(id, selected, body));
                    setEditing(false);
                    refreshChat();
                  }}
                />
              ) : curDiff ? (
                <SceneDiffView diff={curDiff} />
              ) : (
              <p className="m-0 text-base leading-[1.65] text-ink-soft">
                {ready && cur ? cur.narration || "No narration for this scene." : "The narration appears here once the script is written."}
              </p>
              )}
            </div>
          </section>

          {ready && <div className="flex lg:col-span-2 2xl:col-span-1">{chatPanel}</div>}
        </div>
      )}

      {ready && (
        <section className="rounded-3xl border border-line bg-card p-6">
          {/* Re-detect after a scene edit changes the narration. */}
          <PronunciationList key={`${versionId}|${scenes.map((s) => s.narration).join("|")}`} projectId={id} />
        </section>
      )}

      {ready && (
        <section id="render" className="scroll-mt-6">
          <VideoPanel projectId={id} onDone={refreshChat} />
        </section>
      )}
      {ready && (
        <SharePanel projectId={id} />
      )}
    </main>
  );
}

function SceneRow({ index, scene, selected, changed, onSelect }: { index: number; scene: UiScene; selected: boolean; changed: boolean; onSelect: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      className={`flex min-h-16 w-full cursor-pointer items-center gap-3.5 rounded-2xl border-[1.5px] px-4 py-3.5 text-ink transition-colors hover:border-brand ${
        selected ? "border-brand bg-blush-pale" : "border-line bg-card"
      }`}
    >
      <span className="flex size-10 flex-none items-center justify-center rounded-xl bg-brand font-extrabold tracking-tight text-lg text-on-brand">
        {String(index + 1).padStart(2, "0")}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-[3px] text-left">
        <strong className="truncate text-sm">{scene.title}</strong>
        <span className="text-xs text-muted">
          {formatTime(scene.start)}–{formatTime(scene.end)} · Ready
        </span>
      </span>
      {changed ? (
        <span className="flex-none rounded-full bg-brand px-2.5 py-1 text-[11px] font-bold text-on-brand">Changed</span>
      ) : (
        <CheckIcon className="flex-none text-brand" />
      )}
    </button>
  );
}

function PlaceholderRow({ index, active }: { index: number; active: boolean }) {
  return (
    <div className={`flex min-h-16 w-full items-center gap-3.5 rounded-2xl border-[1.5px] border-line bg-card px-4 py-3.5 ${active ? "" : "opacity-70"}`}>
      <span className="flex size-10 flex-none items-center justify-center rounded-xl bg-blush-soft font-extrabold tracking-tight text-lg text-brand-dark">
        {String(index + 1).padStart(2, "0")}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-1.5">
        <span className="h-3 w-3/5 animate-blink rounded bg-blush-soft" />
        <span className="text-xs text-muted">{active ? "Writing" : "Queued"}</span>
      </span>
      {active && <Spinner size={16} />}
    </div>
  );
}

const sheen =
  "h-[18px] rounded-lg bg-[linear-gradient(90deg,rgba(255,247,238,.12),rgba(255,247,238,.3),rgba(255,247,238,.12))] bg-[length:400px_18px] animate-sheen";

function WaitingVisual() {
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center gap-3">
      <div className={`w-[64%] ${sheen}`} />
      <div className={`w-[44%] ${sheen}`} />
      <span className="mt-2.5 text-sm text-on-brand-muted">Writing your script…</span>
    </div>
  );
}

/** The three animated looks from the design; the label comes from the scene. */
function SceneVisual({ variant, label }: { variant: number; label: string }) {
  const fit = label.length > 4 ? "text-[22px]" : "text-[30px]";
  if (variant === 0) {
    return (
      <div className="absolute inset-0 flex items-center justify-center">
        <div className="relative flex size-[300px] items-center justify-center max-sm:scale-75">
          <div className="absolute size-60 animate-spin-slower rounded-full border-2 border-dashed border-on-brand/45" />
          <div className={`flex size-24 animate-pulse-slow items-center justify-center rounded-3xl bg-on-brand font-extrabold tracking-tight text-brand ${fit}`}>
            {label}
          </div>
          <div className="absolute size-11 animate-orbit rounded-xl bg-brand-dark" />
          <div className="absolute size-[30px] animate-orbit-2 rounded-full bg-blush" />
        </div>
      </div>
    );
  }
  if (variant === 1) {
    return (
      <div className="absolute inset-0 flex items-center justify-center gap-10 max-sm:scale-75">
        <div className="flex h-[150px] w-[120px] flex-col gap-2.5 rounded-[14px] bg-on-brand p-4">
          <div className="h-2 rounded bg-line-strong" />
          <div className="h-2 w-[70%] rounded bg-line-strong" />
          <div className="h-2 animate-blink rounded bg-brand" />
          <div className="h-2 w-4/5 rounded bg-line-strong" />
        </div>
        <div className="relative h-5 w-40">
          {["bg-on-brand", "bg-blush", "bg-on-brand"].map((c, i) => (
            <div key={i} className={`absolute top-0 left-1/2 -ml-2.5 size-5 animate-slide rounded-md ${c}`} style={{ animationDelay: `${i * 0.6}s` }} />
          ))}
        </div>
        <div className={`flex size-[110px] animate-pulse-quick items-center justify-center rounded-full border-[3px] border-on-brand bg-brand-dark font-extrabold tracking-tight ${fit}`}>
          {label}
        </div>
      </div>
    );
  }
  return (
    <div className="absolute inset-0 flex items-end justify-center gap-[18px] pt-[90px] pb-[100px]">
      {["bg-on-brand", "bg-blush", "bg-on-brand", "bg-brand-dark", "bg-on-brand"].map((c, i) => (
        <div key={i} className={`h-full w-[46px] origin-bottom animate-grow-y rounded-t-[10px] rounded-b ${c}`} style={{ animationDelay: `${i * 0.3}s` }} />
      ))}
    </div>
  );
}

const START_STEPS = [
  { n: "1", title: "Script", body: "Ani-AI writes it from your topic, or uses the script you paste." },
  { n: "2", title: "Scenes", body: "Check every scene, change words, ask Ani-AI for edits." },
  { n: "3", title: "Video", body: "Render the voiced, animated video and download it." },
];

/** A project with no script yet: type the topic and generate, or work it out in the chat beside it. */
function StartCard({ topic, onStart }: { topic: string; onStart: (topic: string) => Promise<void> }) {
  const [text, setText] = useState(topic);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    const t = text.trim();
    if (!t) return setError("Write what the video should explain first.");
    setBusy(true);
    setError(null);
    try {
      await onStart(t.slice(0, 2000));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't start. Try again.");
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col justify-center gap-6 rounded-3xl border border-line bg-card p-6 xl:p-10">
      <div className="flex flex-col gap-1.5">
        <span className="font-medium italic text-[30px] leading-none text-brand">Start this video</span>
        <span className="text-sm text-muted">Tell Animora what to explain. It writes the script, splits it into scenes and voices it.</span>
      </div>
      <ol className="m-0 grid list-none gap-3 p-0 sm:grid-cols-3">
        {START_STEPS.map((s, i) => (
          <li key={s.n} className={`flex flex-col gap-1 rounded-2xl border px-4 py-3 ${i === 0 ? "border-brand bg-blush-pale" : "border-line bg-paper"}`}>
            <span className="flex items-center gap-2">
              <span className={`flex size-6 items-center justify-center rounded-full text-xs font-bold ${i === 0 ? "bg-brand text-on-brand" : "bg-chip text-muted-strong"}`}>{s.n}</span>
              <strong className="text-sm text-ink">{s.title}</strong>
            </span>
            <span className="text-xs leading-snug text-muted">{s.body}</span>
          </li>
        ))}
      </ol>
      <form onSubmit={(e) => { e.preventDefault(); start(); }} className="flex flex-col gap-3">
        <label htmlFor="start-topic" className="text-[11px] font-bold tracking-[0.12em] text-muted uppercase">What should the video explain?</label>
        <textarea
          id="start-topic"
          value={text}
          maxLength={2000}
          rows={3}
          disabled={busy}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) start();
          }}
          placeholder="For example: How does RAG stop a chatbot from guessing?"
          className="w-full resize-y rounded-2xl border-[1.5px] border-line bg-paper p-4 text-[15px] leading-relaxed text-ink placeholder:text-muted/70 focus:border-brand focus:shadow-[0_0_0_3px_rgba(179,25,31,.15)] focus:outline-none"
        />
        {error && <ErrorNote>{error}</ErrorNote>}
        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" disabled={busy}
            className="flex h-12 cursor-pointer items-center gap-2 rounded-full bg-brand px-6 text-sm font-semibold text-on-brand hover:bg-brand-dark disabled:cursor-wait disabled:opacity-70">
            {busy ? <><Spinner size={14} className="border-on-brand/30 border-t-on-brand" /> Starting…</> : <>Generate scenes <ArrowIcon /></>}
          </button>
          <span className="text-xs text-muted">Have your own script? Switch Ani-AI to <strong className="text-ink">Script</strong> and paste it.</span>
        </div>
      </form>
    </div>
  );
}
