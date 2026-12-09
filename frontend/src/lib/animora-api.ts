"use client";

// All backend calls for the Animora screens, with the Clerk token attached.
// If a field name differs in your backend, change it here only.

import { useAuth } from "@clerk/nextjs";
import { useEffect, useMemo, useRef } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export type VideoSettings = {
  language?: string;
  length?: string; // "60 seconds" | "90 seconds" | "3 minutes"
  audience?: string;
  level?: string;
  animationStyle?: string;
  templateId?: string;
  voice?: string; // narrator voice name; "" = the language's classic voice
  soundEffects?: boolean; // whoosh on cuts, pop on steps, ding at the end
  webResearch?: string; // "Auto" | "Always" | "Off": search the live web for recent facts
  useLibrary?: boolean; // research reads and cites the user's library documents
};

/** A document in the user's knowledge base. */
export type LibraryDoc = { id: string; title: string; origin: string; chars: number; created_at: string };

// The screens use display labels; the backend uses codes and integer seconds.
const LANGUAGE_CODE: Record<string, string> = { English: "en", Hindi: "hi", Hinglish: "hinglish", Marathi: "mr" };
const AUDIENCE_CODE: Record<string, string> = { Everyone: "general", Students: "students", Professionals: "professionals" };
const LEVEL_CODE: Record<string, string> = { Beginner: "beginner", Intermediate: "intermediate", Expert: "advanced" };
const LENGTH_SECONDS: Record<string, number> = { "60 seconds": 60, "90 seconds": 90, "3 minutes": 180 };

const label = (map: Record<string, string>, code: string) =>
  Object.keys(map).find((k) => map[k] === code) ?? code;

export type SourceMode = "topic" | "script" | "spec" | "document";

export type SocialPost = { platform: "youtube" | "instagram" | "linkedin"; title: string; text: string; hashtags: string[] };
export type TopicIdea = { topic: string; why: string };

/** A PDF or web page the video is built from. */
export type SourceInfo = { title: string; origin: string; chars: number; preview: string };

/** "Source: <title> (<origin>)", the first line the backend stores, or null. */
export const sourceOf = (p: { source_mode?: string; source_text?: string } | null | undefined) =>
  p?.source_mode === "document" && p.source_text?.startsWith("Source: ") ? p.source_text.split("\n", 1)[0].slice(8) : null;

/** The template a new video uses unless the user picks another: "Learning" (whiteboard explainer). */
export const DEFAULT_TEMPLATE = "template2";

function toBackendProject(body: { title: string; topic: string; settings: VideoSettings; sourceMode?: SourceMode }) {
  const s = body.settings;
  return {
    title: body.title,
    topic: body.topic,
    source_mode: body.sourceMode ?? "topic",
    template_id: s.templateId ?? DEFAULT_TEMPLATE,
    language: LANGUAGE_CODE[s.language ?? "English"] ?? "en",
    duration_seconds: LENGTH_SECONDS[s.length ?? "90 seconds"] ?? 90,
    audience: AUDIENCE_CODE[s.audience ?? "Everyone"] ?? "general",
    explanation_level: LEVEL_CODE[s.level ?? "Beginner"] ?? "beginner",
    voice: s.voice ?? "",
    sound_effects: s.soundEffects ?? true,
    use_library: s.useLibrary ?? false,
    web_research: ({ Auto: "auto", Always: "on", Off: "off" } as Record<string, string>)[s.webResearch ?? "Auto"] ?? "auto",
  };
}

// Backend projects are flat; rebuild the settings object the screens read.
function fromBackendProject(p: Record<string, unknown>): Project {
  const seconds = Number(p.duration_seconds ?? 90);
  return {
    ...(p as unknown as Project),
    settings: {
      language: label(LANGUAGE_CODE, String(p.language)),
      length: seconds === 180 ? "3 minutes" : `${seconds} seconds`,
      audience: label(AUDIENCE_CODE, String(p.audience)),
      level: label(LEVEL_CODE, String(p.explanation_level)),
      templateId: String(p.template_id ?? ""),
    },
  };
}

export type Project = {
  id: string | number;
  title: string;
  topic: string | null;
  source_mode?: SourceMode;
  source_text?: string;
  voice?: string; // narrator voice name; "" = the language's classic voice
  status: "draft" | "archived";
  settings: VideoSettings | null;
  created_at?: string;
  updated_at?: string;
};

export type ScriptJob = {
  id: string;
  status: "queued" | "running" | "done" | "failed";
  script_version_id: string | null;
  error: string | null;
  error_status: number | null;
};

export type ScriptVersion = {
  id: string | number;
  version?: number;
  origin?: "ai" | "user" | "user+ai" | "chat";
  content: unknown; // normalised by toScenes()
  created_at?: string;
};

/** What to tell the user when the server sent no message of its own (e.g. the proxy answered). */
export function statusMessage(status: number): string {
  if (status === 401) return "Please sign in to continue.";
  if (status === 403) return "You don't have access to this.";
  if (status === 404) return "This wasn't found. It may have been deleted.";
  if (status === 413) return "That file is too big.";
  if (status === 429) return "Too many requests right now. Please wait a minute and try again.";
  if (status === 502 || status === 503 || status === 504)
    return "Animora is busy or restarting. Please try again in a minute.";
  if (status >= 500) return "Something went wrong on our side. Please try again.";
  return `Something went wrong (error ${status}). Please try again.`;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    /** The backend's structured detail, e.g. { code: "language_mismatch", detected, selected } or { errors: [...] }. */
    public detail?: Record<string, unknown>,
  ) {
    super(message);
  }
}

/** What the backend found in a pasted script before anything is made. */
export type TextCheck = {
  errors: string[];
  title: string;
  scenes: { narration: string; hint: string | null }[];
  detected_language: "en" | "hi" | "mr" | "hinglish" | null;
  estimated_seconds: number | null;
  numbers: string[];
};

export type PolishSuggestion = { scene: number; before: string; after: string; why: string };

/** A term and how the voice says it. source: who decided (the user, the language lexicon, the AI, or spelled out). */
export type VideoJob = {
  id: string;
  status: "queued" | "rendering" | "done" | "failed";
  error: string | null;
};

export type SceneSnapshot = { type: string; narration: string; slots: Record<string, string> };
export type SceneDiff = { id: string; number: number | null; before: SceneSnapshot | null; after: SceneSnapshot | null };
export type ChatTurn = {
  message_id: string;
  reply: string;
  status: "applied" | "question" | "pending" | "rejected" | "discarded";
  version_id: string | null;
  changed_ids: string[];
  diff: SceneDiff[];
  question: string | null;
  options: string[];
  path?: "topic" | "script" | "spec" | null;
};
export type ChatMode = "general" | "script";
export type ChatMessage = {
  id: string;
  mode: ChatMode;
  role: "user" | "assistant" | "summary";
  content: string;
  status: string;
  created_at: string;
};
export type ChatState = {
  messages: ChatMessage[];
  version_id: string | null;
  can_undo: boolean;
  can_redo: boolean;
  changed_since_render: number | null;
};

export type PronunciationRow = { term: string; spoken: string; source: "you" | "lexicon" | "ai" | "spelled" };

export function useAnimoraApi() {
  const { getToken } = useAuth();
  // Keep the returned object stable even if getToken's identity changes between
  // renders; otherwise effects that depend on `api` would refetch in a loop.
  const tokenRef = useRef(getToken);
  useEffect(() => {
    tokenRef.current = getToken;
  }, [getToken]);

  return useMemo(() => {
    /** fetch with the Clerk token; on a 401 retry once with a freshly minted token (expired cache, clock skew). */
    async function authFetch(url: string, init: RequestInit = {}): Promise<Response> {
      for (const skipCache of [false, true]) {
        let token: string | null;
        try {
          token = await tokenRef.current(skipCache ? { skipCache } : undefined);
        } catch (e) {
          console.error("Clerk getToken failed", e);
          throw new ApiError(401, "Your sign-in session couldn't be refreshed. Reload the page, or sign in again.");
        }
        // Without a token the backend answers "Missing bearer token"; say what to do instead.
        if (!token) throw new ApiError(401, "Please sign in to continue.");
        let res: Response;
        try {
          res = await fetch(url, { ...init, headers: { ...init.headers, Authorization: `Bearer ${token}` } });
        } catch {
          throw new ApiError(0, "Couldn't reach Animora. Check your internet connection and try again.");
        }
        if (res.status !== 401 || skipCache) return res;
      }
      throw new ApiError(401, "Please sign in to continue."); // unreachable
    }

    async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
      let res: Response;
      try {
        res = await authFetch(`${API_BASE}/api/v1${path}`, {
          ...init,
          headers: {
            "Content-Type": "application/json",
            ...init.headers,
          },
        });
      } catch (e) {
        if (e instanceof ApiError) throw e;
        throw new ApiError(0, "Couldn't reach Animora. Check your internet connection and try again.");
      }
      if (!res.ok) {
        let message = statusMessage(res.status);
        let detail: Record<string, unknown> | undefined;
        try {
          const body = await res.json();
          if (typeof body?.detail === "string") message = body.detail;
          else if (body?.detail && typeof body.detail === "object") {
            detail = body.detail;
            if (Array.isArray(body.detail.errors)) message = body.detail.errors.join("\n");
            else if (typeof body.detail.message === "string") message = body.detail.message;
          }
        } catch {
          /* not JSON */
        }
        throw new ApiError(res.status, message, detail);
      }
      return (res.status === 204 ? undefined : await res.json()) as T;
    }

    return {
      listProjects: async (includeArchived = false) =>
        (await request<Record<string, unknown>[]>(`/projects${includeArchived ? "?include_archived=true" : ""}`)).map(
          fromBackendProject,
        ),
      getProject: async (id: string) =>
        fromBackendProject(await request<Record<string, unknown>>(`/projects/${encodeURIComponent(id)}`)),
      createProject: async (body: { title: string; topic: string; settings: VideoSettings; sourceMode?: SourceMode }) =>
        fromBackendProject(
          await request<Record<string, unknown>>("/projects", {
            method: "POST",
            body: JSON.stringify(toBackendProject(body)),
          }),
        ),
      updateProject: async (id: string, patch: Record<string, unknown>) =>
        fromBackendProject(
          await request<Record<string, unknown>>(`/projects/${encodeURIComponent(id)}`, {
            method: "PATCH",
            body: JSON.stringify(patch),
          }),
        ),
      /** Errors, detected language, estimated length and stated numbers for a pasted script. No AI. */
      checkText: (id: string, text: string, mode: "script" | "spec") =>
        request<TextCheck>(`/projects/${encodeURIComponent(id)}/script/check-text`, {
          method: "POST",
          body: JSON.stringify({ text, mode }),
        }),
      /** Makes the script from pasted text. 409 with detail.code "language_mismatch" asks the user first. */
      fromText: (id: string, text: string, mode: "script" | "spec", keepLanguage = false) =>
        request<ScriptVersion>(`/projects/${encodeURIComponent(id)}/script/from-text`, {
          method: "POST",
          body: JSON.stringify({ text, mode, keep_language: keepLanguage }),
        }),
      suggestPolish: (id: string, text: string) =>
        request<PolishSuggestion[]>(`/projects/${encodeURIComponent(id)}/script/suggest`, {
          method: "POST",
          body: JSON.stringify({ text, mode: "script" }),
        }),
      specPrompt: async (templateId: string, language: string) =>
        (await request<{ prompt: string }>(
          `/templates/${encodeURIComponent(templateId)}/spec-prompt?language=${encodeURIComponent(language)}`,
        )).prompt,
      /** Saves one scene's narration and slots as a new script version. */
      editScene: (id: string, index: number, body: { narration?: string; slots?: Record<string, string> }) =>
        request<ScriptVersion>(`/projects/${encodeURIComponent(id)}/script/scenes/${index}`, {
          method: "PATCH",
          body: JSON.stringify(body),
        }),
      /** Terms to check in the text (or the latest script when text is omitted). */
      detectPronunciations: (id: string, text?: string) =>
        request<PronunciationRow[]>(`/projects/${encodeURIComponent(id)}/pronunciations/detect`, {
          method: "POST",
          body: JSON.stringify({ text: text ?? null }),
        }),
      /** Replaces the project's own entries (max 50). */
      savePronunciations: (id: string, entries: { term: string; spoken: string }[]) =>
        request<{ term: string; spoken: string }[]>(`/projects/${encodeURIComponent(id)}/pronunciations`, {
          method: "PUT",
          body: JSON.stringify(entries),
        }),
      /** The voice saying one spoken form, as an object URL to play. */
      previewPronunciation: async (id: string, spoken: string) => {
        const res = await authFetch(`${API_BASE}/api/v1/projects/${encodeURIComponent(id)}/pronunciations/preview`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ spoken }),
        });
        if (!res.ok) throw new ApiError(res.status, "Couldn't play the preview.");
        return URL.createObjectURL(await res.blob());
      },
      /** One voice saying a fixed line in a language (a code: en, hi, hinglish, mr), as an object URL to play. */
      previewVoice: async (voice: string, language: string) => {
        const res = await authFetch(`${API_BASE}/api/v1/projects/voice/preview`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ voice, language }),
        });
        if (!res.ok) throw new ApiError(res.status, "Couldn't play the voice.");
        return URL.createObjectURL(await res.blob());
      },
      makeVideo: (id: string) => request<VideoJob>(`/projects/${encodeURIComponent(id)}/videos`, { method: "POST" }),
      getVideo: (id: string, jobId: string) =>
        request<VideoJob>(`/projects/${encodeURIComponent(id)}/videos/${encodeURIComponent(jobId)}`),
      /** The MP4 as an object URL: a plain <video src> can't send the auth header. */
      videoFile: async (id: string, jobId: string) => {
        const res = await authFetch(`${API_BASE}/api/v1/projects/${encodeURIComponent(id)}/videos/${encodeURIComponent(jobId)}/file`);
        if (!res.ok) throw new ApiError(res.status, "Couldn't load the video.");
        return URL.createObjectURL(await res.blob());
      },
      /** The captions as a subtitle file (srt or vtt), downloaded under the given name. */
      downloadSubtitles: async (id: string, jobId: string, fmt: "srt" | "vtt") => {
        const res = await authFetch(
          `${API_BASE}/api/v1/projects/${encodeURIComponent(id)}/videos/${encodeURIComponent(jobId)}/subtitles.${fmt}`);
        if (!res.ok) throw new ApiError(res.status, res.status === 409 ? "Make the video again to get subtitles." : "Couldn't download the subtitles.");
        const url = URL.createObjectURL(await res.blob());
        const a = Object.assign(document.createElement("a"), { href: url, download: `animora-video.${fmt}` });
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      },
      library: () => request<LibraryDoc[]>("/library"),
      libraryAddPdf: (file: File) =>
        request<LibraryDoc>(`/library/pdf?filename=${encodeURIComponent(file.name)}`, {
          method: "POST",
          body: file,
          headers: { "Content-Type": "application/pdf" },
        }),
      libraryAddUrl: (url: string) => request<LibraryDoc>("/library/url", { method: "POST", body: JSON.stringify({ url }) }),
      libraryAddText: (title: string, text: string) =>
        request<LibraryDoc>("/library/text", { method: "POST", body: JSON.stringify({ title, text }) }),
      libraryDelete: (docId: string) => request<void>(`/library/${encodeURIComponent(docId)}`, { method: "DELETE" }),
      /** Build the video from a PDF: research reads it instead of the model's memory. */
      attachPdf: (id: string, file: File) =>
        request<SourceInfo>(`/projects/${encodeURIComponent(id)}/source/pdf?filename=${encodeURIComponent(file.name)}`, {
          method: "PUT",
          body: file,
          headers: { "Content-Type": "application/pdf" },
        }),
      /** Build the video from a web page (or an online PDF). */
      attachUrl: (id: string, url: string) =>
        request<SourceInfo>(`/projects/${encodeURIComponent(id)}/source/url`, { method: "PUT", body: JSON.stringify({ url }) }),
      deleteProject: async (id: string) => {
        const res = await authFetch(`${API_BASE}/api/v1/projects/${encodeURIComponent(id)}`, { method: "DELETE" });
        if (!res.ok && res.status !== 404) throw new ApiError(res.status, "Couldn't delete the video.");
      },
      /** Ready-to-paste posts for YouTube Shorts, Instagram Reels and LinkedIn. */
      socialPosts: (id: string) => request<SocialPost[]>(`/projects/${encodeURIComponent(id)}/social`, { method: "POST" }),
      /** What to make next, from the user's past videos. */
      topicIdeas: (language = "en") => request<TopicIdea[]>(`/projects/ideas?language=${language}`, { method: "POST" }),
      chatState: (id: string) => request<ChatState>(`/projects/${encodeURIComponent(id)}/chat`),
      /** Script mode: edits (or the first draft when baseVersionId is null). */
      chatSend: (id: string, message: string, baseVersionId: string | null) =>
        request<ChatTurn>(`/projects/${encodeURIComponent(id)}/chat`, {
          method: "POST",
          body: JSON.stringify({ mode: "script", message, base_version_id: baseVersionId }),
        }),
      /** General mode: the answer streams in; onText gets each piece. Resolves with the chip flag. */
      chatGeneral: async (id: string, message: string, onText: (text: string) => void) => {
        const res = await authFetch(`${API_BASE}/api/v1/projects/${encodeURIComponent(id)}/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode: "general", message }),
        });
        if (!res.ok || !res.body) {
          let detail = statusMessage(res.status);
          try {
            const body = await res.json();
            if (typeof body?.detail === "string") detail = body.detail;
          } catch {
            /* not JSON */
          }
          throw new ApiError(res.status, detail);
        }
        const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
        let buffer = "";
        let suggest = false;
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += value;
          const events = buffer.split("\n\n");
          buffer = events.pop() ?? "";
          for (const raw of events) {
            if (!raw.startsWith("data: ")) continue;
            const event = JSON.parse(raw.slice(6));
            if (event.type === "text") onText(event.text);
            else if (event.type === "error") throw new ApiError(502, event.message);
            else if (event.type === "done") suggest = !!event.suggest_script;
          }
        }
        return { suggestScript: suggest };
      },
      chatConfirm: (id: string, messageId: string, baseVersionId: string, accept: boolean) =>
        request<ChatTurn>(`/projects/${encodeURIComponent(id)}/chat/${encodeURIComponent(messageId)}/confirm`, {
          method: "POST",
          body: JSON.stringify({ base_version_id: baseVersionId, accept }),
        }),
      undo: (id: string) => request<ScriptVersion>(`/projects/${encodeURIComponent(id)}/script/undo`, { method: "POST" }),
      redo: (id: string) => request<ScriptVersion>(`/projects/${encodeURIComponent(id)}/script/redo`, { method: "POST" }),
      /** Queues the AI script, then waits for the worker to write it (about a minute) and returns it. */
      generateScript: async (id: string) => {
        const base = `/projects/${encodeURIComponent(id)}/script`;
        let job = await request<ScriptJob>(`${base}/generate`, { method: "POST" });
        const giveUp = Date.now() + 6 * 60_000;
        while (job.status === "queued" || job.status === "running") {
          if (Date.now() > giveUp) throw new ApiError(504, "Writing the script is taking too long. Please try again.");
          await new Promise((r) => setTimeout(r, 2000));
          job = await request<ScriptJob>(`${base}/jobs/${encodeURIComponent(job.id)}`);
        }
        if (job.status === "failed") throw new ApiError(job.error_status ?? 500, job.error ?? "Couldn't write the script.");
        return request<ScriptVersion>(base);
      },
      /** Latest script, or null when the project has none yet. */
      getScript: async (id: string) => {
        try {
          return await request<ScriptVersion>(`/projects/${encodeURIComponent(id)}/script`);
        } catch (e) {
          if (e instanceof ApiError && e.status === 404) return null;
          throw e;
        }
      },
    };
  }, []);
}

/* ---------- script content → scenes for the UI ---------- */

export type UiScene = {
  title: string;
  caption: string;
  narration: string;
  start: number; // seconds
  end: number;
  visual: string; // short label shown in the animated preview
};

type RawScene = {
  type?: string;
  title?: string;
  duration?: number;
  narration?: string;
  caption?: string;
  slots?: Record<string, string>;
};

const firstSentence = (s: string) => (s.match(/^.*?[.!?](\s|$)/)?.[0] ?? s).trim();
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/**
 * Accepts the template-engine shape ({ scenes: [{ type, duration, narration, slots }] })
 * and simpler shapes ({ scenes: [{ title, narration, duration }] }). Returns [] if unknown.
 */
export function toScenes(content: unknown): UiScene[] {
  const raw = (content as { scenes?: RawScene[] } | null)?.scenes;
  if (!Array.isArray(raw)) return [];
  let t = 0;
  return raw.map((s, i) => {
    const slots = s.slots ?? {};
    const narration = (s.narration ?? "").trim();
    const duration = typeof s.duration === "number" && s.duration > 0 ? s.duration : 10;
    const stat = slots.number ? `${slots.number} ${slots.label ?? ""}`.trim() : "";
    const title = s.title || slots.tag || slots.headline || stat || (s.type ? cap(s.type) : `Scene ${i + 1}`);
    const caption = s.caption || slots.caption || slots.headline || stat || slots.board || firstSentence(narration);
    // Short word for the animated preview: the stat, else the title's first word if it fits, else the scene number.
    const word = (slots.number || title.split(/\s+/)[0] || "").replace(/[^\p{L}\p{N}%$.]/gu, "");
    const visual = (word.length && word.length <= 7 ? word : String(i + 1).padStart(2, "0")).toUpperCase();
    const niceTitle = title === title.toUpperCase() ? cap(title.toLowerCase()) : title; // "WHAT HAPPENED" → "What happened"
    const scene = { title: niceTitle, caption, narration, start: t, end: t + duration, visual };
    t += duration;
    return scene;
  });
}

export const formatTime = (sec: number) => `${Math.floor(sec / 60)}:${String(Math.round(sec % 60)).padStart(2, "0")}`;

/** Expected scene count for a length setting, used for placeholders while generating. */
export const expectedScenes = (length?: string) => (length?.startsWith("60") ? 4 : length?.startsWith("3") ? 10 : 6);

export const LANGUAGE_LABEL: Record<string, string> = { en: "English", hi: "Hindi", hinglish: "Hinglish", mr: "Marathi" };
export const languageCode = (labelText: string) => LANGUAGE_CODE[labelText] ?? "en";

export const settingsLine = (s: VideoSettings | null | undefined, templateName?: string) =>
  [s?.length, s?.language, s?.audience, s?.level, templateName, s?.voice && `${s.voice} voice`].filter(Boolean).join(" · ");
