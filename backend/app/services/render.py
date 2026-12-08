import threading
import json
import subprocess
from pathlib import Path

from manim import config

from app.render.manim_scenes import PlanScene
from app.schemas.scene import ScenePlan


_render_lock = threading.Lock()  # Manim's config is global, so set it and render under one lock


def render_plan(plan: ScenePlan, output_dir: Path, name: str) -> Path:
    """Render a scene plan to an MP4 in output_dir and return the file path.

    shortcut: fixed 720p/30fps, one render at a time (global Manim config and lock);
    upgrade to a per-job config and a worker queue when load grows.
    """
    with _render_lock:
        config.pixel_width = 1280
        config.pixel_height = 720
        config.frame_rate = 30
        config.media_dir = str(output_dir / "media")
        config.output_file = name
        config.disable_caching = True
        scene = PlanScene(plan)
        scene.render()
        return Path(scene.renderer.file_writer.movie_file_path)


# Repo root is four levels up from this file: backend/app/services/render.py
RENDERER_DIR = Path(__file__).resolve().parents[3] / "renderer"
REMOTION_TIMEOUT_SECONDS = 900


def render_template_script(content: dict, output_dir: Path, name: str, audio_dir: Path | None = None) -> Path:
    """Render a template script (templateId + scenes) to MP4 from cached scene clips: only scenes that
    changed since a previous render are drawn again (see app/services/segments.py)."""
    from app.services import segments

    return segments.render(content, output_dir, name, audio_dir)[0]


def render_template_script_full(content: dict, output_dir: Path, name: str, audio_dir: Path | None = None) -> Path:
    """The whole video in one Remotion render, no cache. For comparing against the segmented path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    script_path = output_dir / f"{name}-script.json"
    script_path.write_text(json.dumps(content), encoding="utf-8")
    out = output_dir / f"{name}.mp4"
    args = ["node", "render.mjs", str(script_path.resolve()), str(out.resolve())]  # node runs in renderer/
    if audio_dir is not None:
        args.append(str(audio_dir.resolve()))
    result = subprocess.run(
        args,
        cwd=RENDERER_DIR,
        capture_output=True,
        text=True,
        timeout=REMOTION_TIMEOUT_SECONDS,
    )
    script_path.unlink(missing_ok=True)
    if result.returncode != 0 or not out.exists():
        raise RuntimeError(f"Remotion render failed: {(result.stderr or result.stdout).strip()[-400:]}")
    normalize_loudness(out)
    return out


# Shorts and Reels play at about -14 LUFS; quieter videos sound weak next to others in the feed.
TARGET_LUFS = -14
TRUE_PEAK = -1.5  # aims under the -1 dBTP limit: AAC encoding overshoots by a few tenths


def _integrated_lufs(path: Path) -> float:
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", f"loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK}:print_format=json",
         "-f", "null", "-"],
        capture_output=True, text=True, timeout=REMOTION_TIMEOUT_SECONDS,
    ).stderr
    return float(json.loads(out[out.rindex("{"):out.rindex("}") + 1])["input_i"])


LOUDNESS_TOLERANCE = 0.5  # LU


def normalize_loudness(path: Path) -> None:
    """A fixed gain to TARGET_LUFS with a peak limiter after it, measured again and corrected (at most
    twice, always from the original audio). loudnorm's own second pass falls back to dynamic mode, and
    stops short of the target, whenever the loudness range is over its limit, which a voice with music
    between lines often is; the limiter also takes back a little, which the correction makes up for.
    The video stream is copied."""
    gain = TARGET_LUFS - _integrated_lufs(path)
    limit = 10 ** (TRUE_PEAK / 20)
    loud = path.with_suffix(".loud.mp4")
    for _ in range(3):
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
             "-af", f"volume={gain:.2f}dB,alimiter=limit={limit:.4f}:attack=5:release=50:level=false", str(loud)],
            check=True, timeout=REMOTION_TIMEOUT_SECONDS,
        )
        miss = TARGET_LUFS - _integrated_lufs(loud)
        if abs(miss) <= LOUDNESS_TOLERANCE:
            break
        gain += miss
    loud.replace(path)
