"""Subtitle files (.srt and .vtt) from the word timings the narration step already computes.

Each scene's words start at the scene's start in the final video (where its voice clip is placed, see
segments.build_audio) plus the word's estimated start. Lines are at most 42 characters, at most 2 lines per
cue, cut at word boundaries, using the written text (RAG, not "rag"). Lengths count characters, not bytes,
so Devanagari lines are measured correctly."""

MAX_LINE = 42
MAX_LINES = 2


def _lines(words: list[str]) -> list[str]:
    lines: list[str] = []
    for w in words:
        if lines and len(lines[-1]) + 1 + len(w) <= MAX_LINE:
            lines[-1] += " " + w
        else:
            lines.append(w)
    return lines


def cues(content: dict, scene_starts: list[float]) -> list[dict]:
    """[{start, end, text}] in seconds for the whole video. scene_starts: each scene's start in seconds."""
    out: list[dict] = []
    for scene, start in zip(content["scenes"], scene_starts):
        words = (scene.get("narration") or "").split()
        times = scene.get("wordStarts") or []
        if not words or len(times) != len(words):
            continue
        speech_end = start + float(scene.get("speechSeconds") or scene.get("duration") or 0)
        i = 0
        while i < len(words):
            # Take words while they fit in MAX_LINES lines of MAX_LINE characters.
            j = i + 1
            while j < len(words) and len(_lines(words[i:j + 1])) <= MAX_LINES:
                j += 1
            end = start + times[j] if j < len(words) else speech_end
            out.append({"start": round(start + times[i], 3), "end": round(max(end, start + times[i] + 0.3), 3),
                        "text": "\n".join(_lines(words[i:j]))})
            i = j
    return out


def _stamp(seconds: float, sep: str) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def srt(items: list[dict]) -> str:
    return "\n".join(f"{n}\n{_stamp(c['start'], ',')} --> {_stamp(c['end'], ',')}\n{c['text']}\n"
                     for n, c in enumerate(items, 1))


def vtt(items: list[dict]) -> str:
    return "WEBVTT\n\n" + "\n".join(f"{_stamp(c['start'], '.')} --> {_stamp(c['end'], '.')}\n{c['text']}\n" for c in items)
