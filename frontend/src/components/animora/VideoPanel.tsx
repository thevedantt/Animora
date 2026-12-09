"use client";

import { useEffect, useState } from "react";
import { useAnimoraApi, type VideoJob } from "@/lib/animora-api";
import { Card, DuoHeading, ErrorNote, Spinner } from "./ui";

const POLL_MS = 2000;

/** Renders the latest script into an MP4 and shows it once ready. */
export function VideoPanel({ projectId, onDone }: { projectId: string; onDone?: () => void }) {
  const api = useAnimoraApi();
  const [job, setJob] = useState<VideoJob | null>(null);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rendering = job?.status === "queued" || job?.status === "rendering";

  useEffect(() => {
    if (!job || !rendering) return;
    const timer = setTimeout(() => {
      api.getVideo(projectId, job.id).then(setJob, (e) => setError(e instanceof Error ? e.message : "Something went wrong."));
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [api, job, rendering, projectId]);

  useEffect(() => {
    if (job?.status !== "done") return;
    let cancelled = false;
    api.videoFile(projectId, job.id).then(
      (url) => {
        if (cancelled) return URL.revokeObjectURL(url);
        setVideoUrl(url);
        onDone?.();
      },
      (e) => !cancelled && setError(e instanceof Error ? e.message : "Couldn't load the video."),
    );
    return () => {
      cancelled = true;
    };
  }, [api, job, projectId, onDone]);

  useEffect(() => () => void (videoUrl && URL.revokeObjectURL(videoUrl)), [videoUrl]);

  async function make() {
    setBusy(true);
    setError(null);
    setVideoUrl(null);
    try {
      setJob(await api.makeVideo(projectId));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <DuoHeading script="Your" title="Video" size="sm" />
        <button type="button" onClick={make} disabled={busy || rendering}
          className="flex h-11 cursor-pointer items-center gap-2 rounded-full bg-brand px-5 text-sm font-semibold text-on-brand hover:bg-brand-dark disabled:opacity-50">
          {(busy || rendering) && <Spinner size={14} className="border-on-brand/30 border-t-on-brand" />}
          {rendering ? "Rendering…" : job?.status === "done" ? "Make again" : "Make video"}
        </button>
      </div>
      {rendering && <p className="m-0 text-sm text-muted">Rendering your video. This can take a few minutes.</p>}
      {job?.status === "failed" && <ErrorNote>The video could not be made: {job.error ?? "unknown error"}</ErrorNote>}
      {error && <ErrorNote>{error}</ErrorNote>}
      {job?.status === "done" && !videoUrl && !error && <Spinner />}
      {videoUrl && (
        <>
          <video src={videoUrl} controls className="aspect-video w-full max-w-2xl rounded-2xl bg-ink object-contain" />
          <div className="flex flex-wrap gap-2.5">
            <a href={videoUrl} download="animora-video.mp4"
              className="flex h-11 w-fit items-center rounded-full border-[1.5px] border-brand px-5 text-sm font-semibold text-brand no-underline hover:bg-blush">
              Download MP4
            </a>
            {(["srt", "vtt"] as const).map((fmt) => (
              <button key={fmt} type="button" title="Subtitles to upload with the video (YouTube, LinkedIn)"
                onClick={() => api.downloadSubtitles(projectId, job!.id, fmt).catch((e) => setError(e instanceof Error ? e.message : "Couldn't download the subtitles."))}
                className="flex h-11 cursor-pointer items-center rounded-full border border-line-strong px-4 text-sm font-semibold text-brand-dark hover:border-brand">
                Subtitles .{fmt}
              </button>
            ))}
          </div>
        </>
      )}
      {!job && !error && <p className="m-0 text-sm text-muted">Turns the latest script into an MP4.</p>}
    </Card>
  );
}
