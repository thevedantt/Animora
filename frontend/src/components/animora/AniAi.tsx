"use client";

import Link from "next/link";
import { notFound, useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  DEFAULT_TEMPLATE,
  toScenes,
  useAnimoraApi,
  type ChatState,
  type Project,
  type SceneDiff,
  type ScriptVersion,
  type UiScene,
} from "@/lib/animora-api";
import type { ScriptContent } from "@/features/video-templates/types";
import { ChatPanel } from "./ChatPanel";
import { ErrorNote, Spinner } from "./ui";

const asTemplateScript = (content: unknown) =>
  content && typeof content === "object" && "templateId" in content ? (content as ScriptContent) : null;

/**
 * Ani-AI: the chat on its own page. Left, every video as a chat; middle, the conversation; right, the
 * script it is writing, with links to the Studio to preview and render. /ani-ai alone starts a new chat.
 */
export function AniAi() {
  const id = useParams<{ id?: string }>()?.id;
  const api = useAnimoraApi();
  const router = useRouter();
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadProjects = useCallback(() => {
    setError(null);
    api.listProjects().then(setProjects, (e) => setError(e instanceof Error ? e.message : "Couldn't load your videos."));
  }, [api]);
  useEffect(() => {
    api.listProjects().then(setProjects, (e) => setError(e instanceof Error ? e.message : "Couldn't load your videos."));
  }, [api, id]);

  async function newChat() {
    // An untitled video has had no message yet (the first one names it): reuse it instead of piling up empties.
    const unused = projects?.find((p) => p.title === "Untitled video" && !p.topic);
    if (unused) return router.push(`/ani-ai/${unused.id}`);
    setCreating(true);
    setError(null);
    try {
      const project = await api.createProject({
        title: "Untitled video",
        topic: "",
        settings: { language: "English", length: "60 seconds", audience: "Everyone", level: "Beginner", templateId: DEFAULT_TEMPLATE },
      });
      router.push(`/ani-ai/${project.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't start a chat.");
      setCreating(false);
    }
  }

  return (
    <main className="grid w-full flex-1 gap-6 px-6 pt-6 pb-6 sm:px-10 lg:grid-cols-[280px_minmax(0,1fr)] xl:px-16 2xl:grid-cols-[280px_minmax(0,1fr)_380px]">
      <nav aria-label="Chats" className="flex min-w-0 flex-col overflow-hidden rounded-3xl border border-line bg-card lg:h-[calc(100vh-9rem)]">
        <div className="flex flex-col gap-3 border-b border-line p-4">
          <button type="button" onClick={newChat} disabled={creating}
            className="flex h-11 cursor-pointer items-center justify-center gap-2 rounded-full bg-brand text-sm font-semibold text-on-brand transition-colors hover:bg-brand-dark disabled:opacity-60">
            {creating ? <Spinner size={14} className="border-on-brand/30 border-t-on-brand" /> : <span aria-hidden="true" className="text-lg leading-none">+</span>} New chat
          </button>
        </div>
        <span className="px-5 pt-4 pb-2 text-[11px] font-bold tracking-[0.12em] text-muted uppercase">Recent videos</span>
        <ul className="m-0 flex flex-1 list-none flex-col gap-0.5 overflow-y-auto px-3 pb-3">
          {projects === null && !error && <li className="flex justify-center py-6"><Spinner /></li>}
          {projects?.length === 0 && <li className="px-2 text-sm text-muted">No videos yet. Start a new chat.</li>}
          {projects?.map((p) => (
            <ChatItem key={p.id} project={p} on={String(p.id) === id}
              onRename={async (title) => {
                const saved = await api.updateProject(String(p.id), { title });
                setProjects((list) => list?.map((x) => (x.id === p.id ? { ...x, title: saved.title } : x)) ?? null);
              }} />
          ))}
        </ul>
        {error && (
          <div className="flex flex-col gap-2 p-4">
            <ErrorNote>{error}</ErrorNote>
            <button type="button" onClick={loadProjects}
              className="h-9 cursor-pointer rounded-full border-[1.5px] border-brand text-[13px] font-semibold text-brand hover:bg-blush">
              Try again
            </button>
          </div>
        )}
      </nav>

      {id ? <Conversation key={id} id={id} onActivity={loadProjects} /> : <Welcome onStart={newChat} creating={creating} />}
    </main>
  );
}

/** One chat in the sidebar. The pencil renames it (the video's title, saved in the database). */
function ChatItem({ project, on, onRename }: { project: Project; on: boolean; onRename: (title: string) => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const title = project.title || "Untitled video";
  const when = project.updated_at ?? project.created_at;

  async function save() {
    if (saving) return; // Enter and the blur that follows both call save
    const next = draft.trim().slice(0, 120);
    if (!next || next === project.title) return setEditing(false);
    setSaving(true);
    setError(null);
    try {
      await onRename(next);
      setEditing(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't rename.");
    } finally {
      setSaving(false);
    }
  }

  if (editing) {
    return (
      <li className="flex flex-col gap-1 rounded-xl bg-blush-pale px-2 py-2">
        <input
          autoFocus
          aria-label="Chat name"
          value={draft}
          maxLength={120}
          disabled={saving}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={save}
          onKeyDown={(e) => {
            if (e.key === "Enter") save();
            if (e.key === "Escape") setEditing(false);
          }}
          className="w-full rounded-lg border-[1.5px] border-brand bg-card px-2 py-1.5 text-sm text-ink focus:outline-none"
        />
        {error ? <span className="px-1 text-[11px] text-brand">{error}</span>
          : <span className="px-1 text-[11px] text-muted">Enter to save · Esc to cancel</span>}
      </li>
    );
  }

  return (
    <li className="group relative">
      <Link href={`/ani-ai/${project.id}`} aria-current={on ? "page" : undefined}
        className={`flex flex-col gap-0.5 rounded-xl py-2.5 pr-10 pl-3 no-underline transition-colors ${on ? "bg-blush-pale" : "hover:bg-chip"}`}>
        <span className={`truncate text-sm ${on ? "font-semibold text-brand" : "font-medium text-ink"}`}>{title}</span>
        {when && (
          <span className="text-[11px] text-muted">{new Date(when).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</span>
        )}
      </Link>
      <button type="button" aria-label={`Rename ${title}`} title="Rename"
        onClick={() => { setDraft(project.title ?? ""); setEditing(true); }}
        className="absolute top-1/2 right-2 flex size-7 -translate-y-1/2 cursor-pointer items-center justify-center rounded-lg text-muted opacity-0 transition-opacity group-hover:opacity-100 hover:bg-card hover:text-brand focus-visible:opacity-100">
        <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
        </svg>
      </button>
    </li>
  );
}

function Welcome({ onStart, creating }: { onStart: () => void; creating: boolean }) {
  return (
    <section className="flex flex-col items-center justify-center gap-4 rounded-3xl border border-line bg-card p-10 text-center lg:h-[calc(100vh-9rem)] 2xl:col-span-2">
      <span aria-hidden="true" className="flex size-16 items-center justify-center rounded-2xl bg-brand text-xl font-extrabold text-on-brand">AI</span>
      <h1 className="m-0 text-4xl font-extrabold tracking-tight text-brand">Ani-AI</h1>
      <p className="m-0 max-w-lg text-[15px] leading-relaxed text-muted">
        Your video assistant. In <strong className="text-ink">General</strong> mode, brainstorm the topic, the angle and the
        hook. In <strong className="text-ink">Script</strong> mode, it writes the script from a topic or your pasted text,
        then changes only the scenes you ask about.
      </p>
      <button type="button" onClick={onStart} disabled={creating}
        className="flex h-12 cursor-pointer items-center gap-2 rounded-full bg-brand px-6 text-sm font-semibold text-on-brand hover:bg-brand-dark disabled:opacity-60">
        {creating && <Spinner size={14} className="border-on-brand/30 border-t-on-brand" />} Start a new chat
      </button>
      <span className="text-xs text-muted">Or pick one of your videos on the left to keep working on it.</span>
    </section>
  );
}

/** onActivity: after each message, so the sidebar picks up the title the first message gave. */
function Conversation({ id, onActivity }: { id: string; onActivity: () => void }) {
  const api = useAnimoraApi();
  const [versionId, setVersionId] = useState<string | null>(null);
  const [script, setScript] = useState<ScriptContent | null>(null);
  const [scenes, setScenes] = useState<UiScene[]>([]);
  const [chat, setChat] = useState<ChatState | null | undefined>(undefined); // undefined while loading
  const [diffs, setDiffs] = useState<Record<string, SceneDiff>>({});
  const [missing, setMissing] = useState(false);

  const show = useCallback((v: ScriptVersion | null) => {
    setVersionId(v ? String(v.id) : null);
    setScript(v ? asTemplateScript(v.content) : null);
    setScenes(v ? toScenes(v.content) : []);
  }, []);
  const refreshChat = useCallback(() => api.chatState(id).then(setChat, () => setChat(null)), [api, id]);
  const reload = useCallback(async () => {
    show(await api.getScript(id));
    await refreshChat();
  }, [api, id, refreshChat, show]);

  useEffect(() => {
    Promise.all([api.getScript(id), api.chatState(id)]).then(
      ([v, c]) => {
        show(v);
        setChat(c);
      },
      (e) => (e instanceof ApiError && (e.status === 404 || e.status === 422) ? setMissing(true) : setChat(null)),
    );
  }, [api, id, show]);

  if (missing) notFound();

  if (chat === undefined) {
    return (
      <div className="flex items-center justify-center rounded-3xl border border-line bg-card 2xl:col-span-2">
        <Spinner />
      </div>
    );
  }

  return (
    <>
      <ChatPanel
        full
        projectId={id}
        versionId={versionId}
        state={chat ?? null}
        onConflict={reload}
        onRefresh={async () => {
          await refreshChat();
          onActivity();
        }}
        onTurn={async (turn) => {
          onActivity();
          if (!turn.version_id) return void (await refreshChat());
          await reload();
          setDiffs(turn.path == null ? Object.fromEntries(turn.diff.filter((d) => d.after).map((d) => [d.id, d])) : {});
        }}
      />

      <aside className="flex min-w-0 flex-col gap-3 overflow-hidden rounded-3xl border border-line bg-card lg:col-span-2 2xl:col-span-1 2xl:h-[calc(100vh-9rem)]">
        <div className="flex items-center justify-between gap-2 border-b border-line px-5 py-[22px]">
          <span className="text-[15px] font-bold text-ink">Script</span>
          {scenes.length > 0 && <span className="rounded-full bg-chip px-2.5 py-0.5 text-xs font-semibold text-muted-strong">{scenes.length} scenes</span>}
        </div>
        <div className="flex min-h-0 flex-1 flex-col gap-3 px-5 pb-5">
        {scenes.length === 0 ? (
          <p className="m-0 text-sm text-muted">
            No script yet. Switch Ani-AI to Script mode and send a topic, or paste your script.
          </p>
        ) : (
          <ol className="m-0 flex list-none flex-col gap-2 overflow-y-auto p-0">
            {scenes.map((s, i) => {
              const changed = !!diffs[script?.scenes[i]?.id ?? ""];
              return (
                <li key={script?.scenes[i]?.id ?? i}
                  className={`flex items-start gap-3 rounded-2xl border-[1.5px] px-3 py-2.5 ${changed ? "border-brand bg-blush-pale" : "border-line bg-paper"}`}>
                  <span className="flex size-8 flex-none items-center justify-center rounded-lg bg-brand text-xs font-extrabold text-on-brand">
                    {String(i + 1).padStart(2, "0")}
                  </span>
                  <span className="min-w-0 text-xs leading-snug">
                    <strong className="block truncate text-sm text-ink">{s.title}</strong>
                    <span className="line-clamp-2 text-muted">{s.narration}</span>
                    {changed && <span className="mt-1 inline-block rounded-full bg-brand px-2 py-0.5 text-[10px] font-bold text-on-brand">Changed</span>}
                  </span>
                </li>
              );
            })}
          </ol>
        )}
        <div className="mt-auto flex flex-col gap-2 pt-2">
          <Link href={`/videos/${id}`}
            className="flex h-11 items-center justify-center rounded-full border-[1.5px] border-brand text-sm font-semibold text-brand no-underline hover:bg-blush">
            Open in Studio
          </Link>
          {scenes.length > 0 && (
            <Link href={`/videos/${id}`}
              className="flex h-11 items-center justify-center rounded-full bg-brand text-sm font-semibold text-on-brand no-underline hover:bg-brand-dark">
              {chat?.changed_since_render ? `Render changes (${chat.changed_since_render})` : "Preview and render"}
            </Link>
          )}
        </div>
        </div>
      </aside>
    </>
  );
}
