"""Measures spoken words per second for each TTS voice from real narration clips.

    uv run python scripts/measure_speech_rate.py [dir ...]

Looks for scenes.json files (written by every render) under the given folders (default: media/), finds
each scene's clip, and prints the median of words / clip seconds per voice, normalised to speaking
rate 1.0. Paste the result into SPEECH_RATES (backend/.env) or Settings.speech_rates.
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.pipeline import gates  # noqa: E402
from app.services.narration import VOICES, audio_seconds  # noqa: E402
from app.services.user_scripts import detect_language  # noqa: E402


def clip_path(scenes_json: Path, audio: str) -> Path | None:
    """The clip next to scenes.json (scratch renders), or under media/<job id>/ for app renders, whose
    generation folder is named video-<job id>."""
    for base in (scenes_json.parent, Path(get_settings().media_dir) / scenes_json.parent.name.removeprefix("video-")):
        if (base / audio).is_file():
            return base / audio
    return None


def measure(roots: list[Path]) -> dict[str, list[float]]:
    rates: dict[str, list[float]] = defaultdict(list)
    for path in (p for root in roots for p in root.rglob("scenes.json")):
        content = json.loads(path.read_text(encoding="utf-8"))
        scenes = content.get("scenes") or []
        language = content.get("language") or detect_language(" ".join(s.get("narration", "") for s in scenes))
        speed = float(content.get("voiceRate") or (content.get("lengthCheck") or {}).get("rate") or 1.0)
        for scene in scenes:
            clip = clip_path(path, scene.get("audio") or "")
            words = gates.word_count(scene.get("narration") or "")
            if clip and words >= 4:  # very short lines are mostly the silence around them
                rates[VOICES[language]].append(words / audio_seconds(clip) / speed)
    return rates


if __name__ == "__main__":
    roots = [Path(a) for a in sys.argv[1:]] or [Path(get_settings().media_dir)]
    result = {}
    for voice, values in sorted(measure(roots).items()):
        result[voice] = round(statistics.median(values), 2)
        print(f"{voice}: median {result[voice]} words/s over {len(values)} clips "
              f"(min {min(values):.2f}, max {max(values):.2f})")
    print("SPEECH_RATES=" + json.dumps(result))
