"use client";

import Link from "next/link";
import { IdeasCard } from "./Growth";
import { useEffect, useMemo, useState } from "react";
import { toScenes, useAnimoraApi, type Project } from "@/lib/animora-api";
import { ErrorNote, Spinner } from "./ui";

type Status = "Ready" | "Draft" | "Archived";
type Video = Project & { uiStatus: Status; sceneCount: number | null };
const FILTERS = ["All", "Ready", "Archived"] as const;
type Filter = (typeof FILTERS)[number];

// The list endpoint doesn't say whether a project has a script, so we ask for
// each project's latest script (capped). Adding `scene_count` to GET /projects
// would remove these extra requests.
const SCRIPT_LOOKUP_LIMIT = 30;

export function MyVideos() {
  const api = useAnimoraApi();
  const [videos, setVideos] = useState<Video[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("All");

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const projects = await api.listProjects(true);
        const counts = await Promise.all(
          projects.map((p, i) =>
            i < SCRIPT_LOOKUP_LIMIT && p.status !== "archived"
              ? api.getScript(String(p.id)).then((s) => (s ? toScenes(s.content).length : 0)).catch(() => null)
              : Promise.resolve(null),
          ),
        );
        if (cancelled) return;
        setVideos(
          projects.map((p, i) => ({
            ...p,
            sceneCount: counts[i],
            uiStatus: p.status === "archived" ? "Archived" : counts[i] ? "Ready" : "Draft",
          })),
        );
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Couldn't load your videos.");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [api]);

  const shown = useMemo(
    () =>
      (videos ?? []).filter((v) =>
        filter === "All" ? v.uiStatus !== "Archived" : filter === "Archived" ? v.uiStatus === "Archived" : v.uiStatus === "Ready",
      ),
    [videos, filter],
  );

  return (
    <main className="flex w-full px-6 sm:px-10 xl:px-16 flex-1 flex-col gap-7 pt-10 pb-12">
      <div className="flex flex-wrap items-end justify-between gap-5">
        <div className="flex flex-col gap-0.5">
          <span className="ml-1 font-medium italic text-4xl leading-none text-brand">My</span>
          <h1 className="m-0 font-extrabold tracking-tight text-[64px] leading-[0.95] text-brand uppercase max-sm:text-5xl">Videos</h1>
          <p className="mt-2.5 mb-0 text-[15px] text-muted">Every idea you have turned into a script, in one place.</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <div role="group" aria-label="Filter" className="flex gap-1 rounded-full border border-line bg-card p-1">
            {FILTERS.map((f) => (
              <button
                key={f}
                type="button"
                aria-pressed={filter === f}
                onClick={() => setFilter(f)}
                className={`h-[38px] cursor-pointer rounded-full px-4 text-[13px] font-semibold transition-colors ${
                  filter === f ? "bg-brand text-on-brand" : "bg-transparent text-muted-strong hover:text-brand"
                }`}
              >
                {f}
              </button>
            ))}
          </div>
          <Link
            href="/new"
            className="flex h-[46px] items-center gap-2 rounded-full bg-brand px-5 text-sm font-semibold text-on-brand no-underline transition-colors hover:bg-brand-dark"
          >
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
              <path d="M12 5v14M5 12h14" />
            </svg>
            New video
          </Link>
        </div>
      </div>

      {error && <ErrorNote>{error}</ErrorNote>}

      {!videos && !error && (
        <div className="flex items-center gap-3 text-sm text-muted">
          <Spinner /> Loading your videos…
        </div>
      )}

      {shown.length > 0 && (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(280px,100%),1fr))] gap-5 xl:gap-6">
          {shown.map((v, i) => (
            <VideoCard key={v.id} video={v} red={i % 2 === 0} />
          ))}
        </div>
      )}

      {videos && filter === "All" && <IdeasCard />}

      {videos && shown.length === 0 && (
        <div className="flex min-h-[320px] flex-1 flex-col items-center justify-center gap-2.5 rounded-3xl border-[1.5px] border-dashed border-line-strong bg-card px-6 py-12 text-center">
          <span className="font-medium italic text-[30px] leading-none text-brand">Nothing here yet</span>
          <span className="text-sm text-muted">
            {filter === "Archived"
              ? "Archived videos will show up here."
              : filter === "Ready"
                ? "Videos with a finished script will show up here."
                : "Start with an idea and Animora turns it into a video."}
          </span>
          {filter === "All" && (
            <Link href="/new" className="mt-2 rounded-full bg-brand px-5 py-3 text-sm font-semibold text-on-brand no-underline hover:bg-brand-dark">
              Create your first video
            </Link>
          )}
        </div>
      )}
    </main>
  );
}

function VideoCard({ video, red }: { video: Video; red: boolean }) {
  const initial = video.title.replace(/^(how|what is|what are|why|when|who)\s+/i, "").replace(/^(the|a|an)\s+/i, "").charAt(0).toUpperCase() || "A";
  const meta = [
    video.settings?.length,
    video.settings?.language,
    video.sceneCount ? `${video.sceneCount} scenes` : video.uiStatus === "Draft" ? "No script yet" : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <Link
      href={`/videos/${video.id}`}
      className="flex flex-col overflow-hidden rounded-3xl border border-line bg-card text-ink no-underline transition-[transform,box-shadow] duration-200 hover:-translate-y-1 hover:shadow-[0_16px_36px_rgba(122,12,16,.14)]"
    >
      <div className={`relative flex aspect-[16/10] items-center justify-center overflow-hidden ${red ? "bg-brand" : "bg-blush"}`}>
        <span className={`font-extrabold tracking-tight text-[96px] leading-none opacity-95 ${red ? "text-on-brand" : "text-brand"}`}>{initial}</span>
        <span className={`absolute -right-[30px] -bottom-[30px] size-[110px] rounded-full opacity-90 ${red ? "bg-brand-dark" : "bg-brand"}`} />
        <span
          className={`absolute top-3 left-3 rounded-full px-2.5 py-1.5 text-xs font-bold ${
            red ? "bg-on-brand text-brand" : "bg-brand text-on-brand"
          }`}
        >
          {video.uiStatus}
        </span>
      </div>
      <div className="flex flex-col gap-1.5 px-[18px] pt-4 pb-[18px]">
        <strong className="text-base">{video.title}</strong>
        <span className="text-[13px] text-muted">{meta}</span>
      </div>
    </Link>
  );
}
