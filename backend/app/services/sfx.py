"""Where the sound effects go: a whoosh on each cut, a pop when a flow diagram moves to its next step, and a
ding after the last line. All of them sit in the silence around the voice (each clip ends at least 80 ms
before a scene's first word), so no sound lands on a spoken syllable.

The sounds (app/assets/sfx) were made with ffmpeg, so there is no licence to track:
  whoosh: anoisesrc=color=pink:d=0.35:a=0.6:seed=7, bandpass=f=900:width_type=o:w=2, fades in 0.22 s / out 0.13 s
  pop:    sine=f=880:d=0.09, volume=0.6, exponential fade out
  ding:   sine 1318.5 Hz + 0.3 x 2637 Hz, 0.9 s, exponential fade out
"""

from pathlib import Path

DIR = Path(__file__).resolve().parents[1] / "assets" / "sfx"
SECONDS = {"whoosh": 0.35, "pop": 0.09, "ding": 0.9}
GAP = 0.08  # silence kept before a scene's first word
VOLUME = 0.2  # about 14 dB under full scale; the loudness pass evens out the mix afterwards


def placements(content: dict, scene_starts: list[float], cuts: set[int]) -> list[tuple[str, float]]:
    """(sound, start second) pairs. scene_starts: when each scene's voice starts; cuts: indexes of scenes that
    open with a transition (the others continue a flow diagram)."""
    if content.get("soundEffects") is False:
        return []
    out: list[tuple[str, float]] = []
    for i, start in enumerate(scene_starts):
        if i == 0:
            continue
        sound = "whoosh" if i in cuts else "pop"
        # After the previous line ends (transitions overlap scenes) and before this one starts; no room, no sound.
        prev_end = scene_starts[i - 1] + float(content["scenes"][i - 1].get("speechSeconds") or 0)
        at = max(0.0, prev_end, start - GAP - SECONDS[sound])
        if at + SECONDS[sound] <= start:
            out.append((sound, at))
    if content["scenes"]:
        last = content["scenes"][-1]
        speech = float(last.get("speechSeconds") or 0)
        if speech:
            out.append(("ding", scene_starts[-1] + speech + 0.15))
    return out


def path(sound: str) -> Path:
    return DIR / f"{sound}.wav"
