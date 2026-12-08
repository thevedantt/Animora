"""Scene-level rendering: the video is cut into clips that are cached, so an edit re-renders only what
it touches.

Timeline (mirrors renderer/src/TemplateVideo.tsx). A unit is one scene, or a run of flow scenes played
as one clip. Units overlap by one transition (T frames) at each cut:

    unit 0 body | cut 0>1 | unit 1 body | cut 1>2 | unit 2 body ...

Each body and each cut is a frame range of the full composition, rendered muted and cached by a hash of
what it shows. An edit to scene i re-renders its unit's body and the two cuts next to it; a changed
duration only moves later clips, whose keys do not depend on where they start. The clips are joined
with ffmpeg, and the audio (voice clips, ducked music, loudness) is rebuilt for the whole video.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings
from app.services import sfx
from app.services.narration import PAD_SECONDS, TRANSITION_SECONDS
from app.video_templates import registry

logger = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parents[3]
MUSIC_UNDER_SPEECH = 0.12  # renderer/src/TemplateVideo.tsx MusicBed
MUSIC_BETWEEN = 0.3
TIMEOUT_SECONDS = 900


@dataclass
class Segment:
    kind: str  # "body" or "cut"
    start: int  # first frame in the full video
    end: int  # last frame + 1
    key: str  # cache key: a hash of everything the frames show
    units: tuple[int, ...]  # the units it shows (one body, or the two sides of a cut)


@dataclass
class Plan:
    fps: int
    scene_frames: list[int]
    scene_starts: list[int]
    total_frames: int
    segments: list[Segment]
    cuts: frozenset[int] = frozenset()  # scenes that open with a transition (not a flow continuation)


def _js_round(x: float) -> int:
    return math.floor(x + 0.5)  # Math.round, not Python's round-half-to-even


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.is_file() else ""


def code_version(template_id: str) -> str:
    """Everything that draws a frame: the renderer, the shared scene renderer and the template pack. Any
    change makes new keys (the same files the renderer's bundle hash covers)."""
    h = hashlib.sha256()
    for root in (REPO / "renderer" / "src", REPO / "frontend" / "src" / "features" / "video-templates",
                 Path(registry.get(template_id).root)):
        for f in sorted(p for p in root.rglob("*") if p.is_file()):
            h.update(str(f.relative_to(root)).encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:16]


def plan(content: dict, audio_dir: Path | None = None, version: str | None = None) -> Plan:
    template = registry.get(content["templateId"])
    fps = template.manifest.canvas.fps
    t = _js_round(TRANSITION_SECONDS * fps)
    scenes = content["scenes"]
    frames = [max(t + 1, _js_round(float(s["duration"]) * fps)) for s in scenes]
    flow = {name for name, sc in template.scenes.items() if any(layer.kind == "flow" for layer in sc.layers)}

    units: list[list[int]] = []
    for i, s in enumerate(scenes):
        if units and scenes[i - 1]["type"] == s["type"] and s["type"] in flow:
            units[-1].append(i)
        else:
            units.append([i])

    version = version or code_version(content["templateId"])

    def payload(u: int) -> dict:
        return {
            "scenes": [{
                "type": scenes[i]["type"], "narration": scenes[i].get("narration", ""), "slots": scenes[i].get("slots", {}),
                "frames": frames[i], "wordStarts": scenes[i].get("wordStarts"),
                "audio": _file_hash(audio_dir / Path(scenes[i]["audio"]).name) if audio_dir and scenes[i].get("audio") else "",
            } for i in units[u]],
            "first_scene": units[u][0],  # picks the transition style
        }

    def key(*parts) -> str:
        blob = json.dumps([version, content.get("language", "en"), t, *parts], sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24]

    unit_frames = [sum(frames[i] for i in u) for u in units]
    unit_starts = [0]
    for f in unit_frames[:-1]:
        unit_starts.append(unit_starts[-1] + f - t)
    last = len(units) - 1
    segments: list[Segment] = []
    for u in range(len(units)):
        cut_in, cut_out = (t if u > 0 else 0), (t if u < last else 0)
        start, end = unit_starts[u] + cut_in, unit_starts[u] + unit_frames[u] - cut_out
        segments.append(Segment("body", start, end, key("body", payload(u), cut_in, cut_out), (u,)))
        if u < last:
            s = unit_starts[u + 1]
            segments.append(Segment("cut", s, s + t, key("cut", payload(u), payload(u + 1)), (u, u + 1)))

    scene_starts = []
    for u, members in enumerate(units):
        offset = unit_starts[u]
        for i in members:
            scene_starts.append(offset)
            offset += frames[i]
    return Plan(fps, frames, scene_starts, unit_starts[-1] + unit_frames[-1], segments,
                frozenset(u[0] for u in units[1:]))


def cache_dir() -> Path:
    # The worker deletes clips unused for 14 days (app/worker.py); render() touches the ones it reuses.
    path = (Path(get_settings().media_dir) / "segment-cache").resolve()  # absolute: node runs in renderer/
    path.mkdir(parents=True, exist_ok=True)
    return path


def render_ranges(script_path: Path, jobs: list[dict]) -> None:
    """Renders frame ranges with Remotion, in one process (one bundle, one browser)."""
    if not jobs:
        return
    jobs_path = script_path.with_name("segment-jobs.json")
    jobs_path.write_text(json.dumps(jobs), encoding="utf-8")
    # Absolute paths: node runs in renderer/, and MEDIA_DIR may be relative ("media").
    result = subprocess.run(["node", "render.mjs", "--segments", str(script_path.resolve()), str(jobs_path.resolve())],
                            cwd=REPO / "renderer", capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    jobs_path.unlink(missing_ok=True)
    if result.returncode != 0:
        raise RuntimeError(f"Remotion segment render failed: {(result.stderr or result.stdout).strip()[-400:]}")


def concat(clips: list[Path], out: Path) -> None:
    """Joins clips with the same codec settings without re-encoding (each starts on a keyframe)."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        for clip in clips:
            f.write(f"file '{clip.resolve().as_posix()}'\n")
        listing = f.name
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy",
                        "-an", str(out)], check=True, timeout=TIMEOUT_SECONDS)
    finally:
        Path(listing).unlink(missing_ok=True)


def build_audio(content: dict, p: Plan, audio_dir: Path | None, out: Path) -> None:
    """Voice clips at their scene starts plus the template's music: quiet under speech, louder between,
    faded in and out. Same levels as the renderer's MusicBed."""
    template = registry.get(content["templateId"])
    total = p.total_frames / p.fps
    pad = _js_round(PAD_SECONDS * p.fps)
    inputs: list[str] = []
    parts: list[str] = []
    labels: list[str] = []
    for i, scene in enumerate(content["scenes"]):
        clip = audio_dir / Path(scene["audio"]).name if audio_dir and scene.get("audio") else None
        if not clip or not clip.is_file():
            continue
        n = len(inputs) // 2
        inputs += ["-i", str(clip)]
        ms = round(p.scene_starts[i] / p.fps * 1000)
        parts.append(f"[{n}:a]aresample=48000,adelay={ms}:all=1[v{n}]")
        labels.append(f"[v{n}]")
    # Sound effects before the music: input numbers are counted as 2 arguments each, and the looped music takes 4.
    for sound, at in sfx.placements(content, [s / p.fps for s in p.scene_starts], set(p.cuts)):
        if at >= total:
            continue
        n = len(inputs) // 2
        inputs += ["-i", str(sfx.path(sound))]
        parts.append(f"[{n}:a]aresample=48000,volume={sfx.VOLUME},adelay={round(at * 1000)}:all=1[x{n}]")
        labels.append(f"[x{n}]")
    music = Path(template.root) / template.manifest.music if template.manifest.music else None
    if music and music.is_file():
        n = len(inputs) // 2
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        speaking = "+".join(f"between(t,{s / p.fps:.3f},{(s + f - pad) / p.fps:.3f})"
                            for s, f, sc in zip(p.scene_starts, p.scene_frames, content["scenes"]) if sc.get("audio"))
        level = f"if({speaking},{MUSIC_UNDER_SPEECH},{MUSIC_BETWEEN})" if speaking else str(MUSIC_BETWEEN)
        parts.append(f"[{n}:a]aresample=48000,atrim=0:{total:.3f},volume='{level}':eval=frame,"
                     f"afade=t=in:d=1,afade=t=out:st={max(0, total - 1.5):.3f}:d=1.5[m]")
        labels.append("[m]")
    if not labels:  # a silent video still needs an audio track to mux
        inputs += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        labels.append(f"[{len(inputs) // 2 - 1}:a]")
    parts.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,"
                 f"apad,atrim=0:{total:.3f}[out]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(parts), "-map", "[out]",
                    "-c:a", "aac", "-b:a", "192k", str(out)], check=True, timeout=TIMEOUT_SECONDS)


def mux(video: Path, audio: Path, out: Path) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a",
                    "-c", "copy", "-shortest", str(out)], check=True, timeout=TIMEOUT_SECONDS)


def render(content: dict, output_dir: Path, name: str, audio_dir: Path | None) -> tuple[Path, list[Segment]]:
    """The video from cached clips, rendering only the missing ones. Returns the MP4 and the segments
    that were rendered this time."""
    from app.services.render import normalize_loudness

    output_dir.mkdir(parents=True, exist_ok=True)
    p = plan(content, audio_dir)
    cache = cache_dir()
    missing = [s for s in p.segments if not (cache / f"{s.key}.mp4").is_file()]
    for s in p.segments:
        if s not in missing:
            (cache / f"{s.key}.mp4").touch()  # still in use: keeps it from being pruned
    logger.info("Segments: %d of %d to render (%s)", len(missing), len(p.segments),
                ", ".join(f"{s.kind} {s.units}" for s in missing) or "all cached")

    script_path = output_dir / f"{name}-script.json"
    script_path.write_text(json.dumps(content), encoding="utf-8")
    try:
        # Rendered next to the cache, then moved in, so an interrupted render never leaves a broken clip.
        render_ranges(script_path, [{"start": s.start, "end": s.end, "out": str(cache / f"{s.key}.part.mp4")} for s in missing])
        for s in missing:
            (cache / f"{s.key}.part.mp4").replace(cache / f"{s.key}.mp4")
    finally:
        script_path.unlink(missing_ok=True)

    video, audio, out = output_dir / f"{name}.video.mp4", output_dir / f"{name}.audio.m4a", output_dir / f"{name}.mp4"
    concat([cache / f"{s.key}.mp4" for s in p.segments], video)
    build_audio(content, p, audio_dir, audio)
    mux(video, audio, out)
    video.unlink(missing_ok=True)
    audio.unlink(missing_ok=True)
    normalize_loudness(out)
    return out, missing
