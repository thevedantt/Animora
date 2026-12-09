"use client";

import Link from "next/link";
import { useState } from "react";
import { useAnimoraApi, type SocialPost, type TopicIdea } from "@/lib/animora-api";
import { CopyButton } from "./ChatPanel";
import { ErrorNote, Spinner } from "./ui";

const PLATFORM: Record<SocialPost["platform"], string> = {
  youtube: "YouTube Shorts",
  instagram: "Instagram Reels",
  linkedin: "LinkedIn",
};

/** The full text to paste: title (YouTube), post, hashtags. */
const pasteText = (p: SocialPost) => [p.title, p.text, p.hashtags.join(" ")].filter(Boolean).join("\n\n");

/** Studio: posts to share the finished video with, one per platform. */
export function SharePanel({ projectId }: { projectId: string }) {
  const api = useAnimoraApi();
  const [posts, setPosts] = useState<SocialPost[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function write() {
    setBusy(true);
    setError(null);
    try {
      setPosts(await api.socialPosts(projectId));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't write the posts. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="flex flex-col gap-4 rounded-3xl border border-line bg-card p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-0.5">
          <span className="text-[15px] font-bold text-ink">Share it</span>
          <span className="text-xs text-muted">Captions and hashtags for each platform, written from your script. Copy and paste.</span>
        </div>
        <button type="button" onClick={write} disabled={busy}
          className="flex h-10 cursor-pointer items-center gap-2 rounded-full border-[1.5px] border-brand px-5 text-[13px] font-semibold text-brand hover:bg-blush disabled:cursor-wait disabled:opacity-60">
          {busy && <Spinner size={14} />} {posts ? "Write new posts" : "Write posts"}
        </button>
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      {posts && (
        <div className="grid gap-4 lg:grid-cols-3">
          {posts.map((p) => (
            <article key={p.platform} className="flex flex-col gap-2.5 rounded-2xl border border-line bg-paper p-4">
              <span className="text-[11px] font-bold tracking-[0.12em] text-brand uppercase">{PLATFORM[p.platform]}</span>
              {p.title && <strong className="text-sm text-ink">{p.title}</strong>}
              <p className="m-0 flex-1 text-sm leading-relaxed whitespace-pre-wrap text-ink">{p.text}</p>
              {p.hashtags.length > 0 && <p className="m-0 text-xs font-medium text-brand-dark">{p.hashtags.join(" ")}</p>}
              <CopyButton text={pasteText(p)} />
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

/** My videos: topic ideas built on what the user has made. Each one opens New video with the topic filled in. */
export function IdeasCard() {
  const api = useAnimoraApi();
  const [ideas, setIdeas] = useState<TopicIdea[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setBusy(true);
    setError(null);
    try {
      setIdeas(await api.topicIdeas());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't get ideas. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="flex flex-col gap-4 rounded-3xl border border-line bg-card p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-0.5">
          <span className="text-[15px] font-bold text-ink">What to make next</span>
          <span className="text-xs text-muted">Ideas that build on the videos you have made.</span>
        </div>
        <button type="button" onClick={load} disabled={busy}
          className="flex h-10 cursor-pointer items-center gap-2 rounded-full bg-brand px-5 text-[13px] font-semibold text-on-brand hover:bg-brand-dark disabled:cursor-wait disabled:opacity-60">
          {busy && <Spinner size={14} className="border-on-brand/30 border-t-on-brand" />} {ideas ? "More ideas" : "Suggest topics"}
        </button>
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      {ideas && ideas.length === 0 && <span className="text-sm text-muted">No new ideas this time. Try again.</span>}
      {ideas && ideas.length > 0 && (
        <ul className="m-0 grid list-none gap-3 p-0 sm:grid-cols-2 xl:grid-cols-3">
          {ideas.map((idea) => (
            <li key={idea.topic}>
              <Link href={`/new?topic=${encodeURIComponent(idea.topic)}`}
                className="flex h-full flex-col gap-1 rounded-2xl border-[1.5px] border-line bg-paper px-4 py-3 no-underline transition-colors hover:border-brand">
                <strong className="text-sm text-ink">{idea.topic}</strong>
                <span className="text-xs text-muted">{idea.why}</span>
                <span className="mt-1 text-xs font-semibold text-brand">Make this video →</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
