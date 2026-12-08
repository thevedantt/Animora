"""Narration, one clip per scene: Gemini TTS (more natural delivery) or Google Cloud
Text-to-Speech Chirp 3 HD. A video whose Gemini voice fails is voiced again, whole, with Chirp.

Clips are cached by engine, voice, rate and text, so re-rendering a video does not use the free quota again.
"""

import hashlib
import itertools
import json
import logging
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from typing import get_args

from app.core.config import get_settings
from app.schemas.project import Voice

# Voices checked against the GCP voice list. Chirp 3 HD is on the free tier. VOICES is also the list of
# supported languages, and the voice whose measured speech rate plans each language's word budget.
VOICES = {
    "en": "en-IN-Chirp3-HD-Charon",
    "hi": "hi-IN-Chirp3-HD-Achernar",
    "mr": "mr-IN-Chirp3-HD-Schedar",
    "hinglish": "hi-IN-Chirp3-HD-Kore",  # Roman Hinglish, spoken by the Hindi voices (picked by ear, 2026-12-05)
}
LANGUAGE_CODES = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN", "hinglish": "hi-IN"}
TTS_WORKERS = 8
PAD_SECONDS = 0.5  # silence after each clip, so scenes don't end mid-word
GEMINI_TTS_WORKERS = 3  # the free tier allows only a few requests a minute
# The voice picker: Chirp 3 HD and Gemini TTS share these voice names, in every language. The project stores
# the name ("" = the language's classic voice above); TTS_PROVIDER decides which service speaks it.
VOICE_CHOICES = [
    {"id": "", "label": "Classic", "description": "The original voice"},
    {"id": "Achird", "label": "Achird", "description": "Friendly, male"},
    {"id": "Sulafat", "label": "Sulafat", "description": "Warm, female"},
    {"id": "Puck", "label": "Puck", "description": "Upbeat, male"},
    {"id": "Aoede", "label": "Aoede", "description": "Breezy, female"},
    {"id": "Charon", "label": "Charon", "description": "Clear and informative, male"},
    {"id": "Kore", "label": "Kore", "description": "Confident, female"},
]
VOICE_IDS = {v["id"] for v in VOICE_CHOICES}
assert VOICE_IDS == set(get_args(Voice)), "keep app/schemas/project.py Voice in step"
PREVIEW_TEXT = {
    "en": "Hi! In the next minute, I'll show you how this works, one simple step at a time.",
    "hi": "नमस्ते! अगले एक मिनट में, मैं आपको एक-एक आसान कदम में दिखाऊँगा कि यह कैसे काम करता है।",
    "hinglish": "Hi! Agle ek minute mein, main aapko dikhaungi ki yeh kaise kaam karta hai, ek-ek simple step mein.",
    "mr": "नमस्कार! पुढच्या एका मिनिटात, मी तुम्हाला एक-एक सोप्या पायरीने दाखवतो की हे कसे काम करते.",
}


class VoiceError(RuntimeError):
    """Gemini TTS could not voice a clip (quota, overload, or an empty reply)."""


def voice_name(voice: str | None, language: str) -> str:
    """A picker id to the voice name; unknown or "" is the language's classic voice."""
    return voice if voice in VOICE_IDS and voice else VOICES[language].rsplit("-", 1)[-1]


def chirp_voice(name: str, language: str) -> str:
    return f"{LANGUAGE_CODES[language]}-Chirp3-HD-{name}"


def _write_atomic(path: Path, data: bytes) -> None:
    """Scenes are voiced in parallel and two can share a text (and a cache file): write to a temporary name and
    rename, so a reader never sees a half-written clip."""
    tmp = path.with_name(f"{path.name}.{threading.get_ident()}.part")
    tmp.write_bytes(data)
    try:
        tmp.replace(path)
    except PermissionError:  # Windows: another thread has the same clip open; it holds the same bytes
        tmp.unlink(missing_ok=True)
        if not path.is_file():
            raise


def _cache_dir() -> Path:
    path = Path(get_settings().media_dir) / "tts-cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


# The renderer's cut (renderer/src/TemplateVideo.tsx TRANSITION_FRAMES = 10 at 30 fps). Scenes overlap
# by this much, and it must fit inside the silence after each clip or two voices overlap.
TRANSITION_SECONDS = 10 / 30
assert TRANSITION_SECONDS < PAD_SECONDS
LENGTH_TOLERANCE = 0.10  # the finished video must be within 10% of the requested length
MIN_RATE, MAX_RATE = 0.9, 1.2  # speaking rates that still sound natural
MAX_EXTRA_HOLD = 1.5  # seconds a short video may hold each scene after its line


def cuts(content: dict) -> int:
    """Transitions in the video: one per scene change, except inside a run of flow scenes, which the
    renderer plays as one clip (renderer/src/TemplateVideo.tsx, groups())."""
    from app.video_templates import registry

    try:
        template = registry.get(content.get("templateId", ""))
        flow = {t for t, sc in template.scenes.items() if any(layer.kind == "flow" for layer in sc.layers)}
    except Exception:  # unknown template (tests): every scene change is a cut
        flow = set()
    types = [s.get("type") for s in content["scenes"]]
    return sum(1 for a, b in zip(types, types[1:]) if not (a == b and a in flow))


def video_seconds(content: dict) -> float:
    """Length of the rendered file: the scenes overlap by one transition at each cut."""
    return sum(float(s["duration"]) for s in content["scenes"]) - TRANSITION_SECONDS * cuts(content)


def _synthesize_remote(text: str, language: str, rate: float = 1.0, name: str | None = None) -> bytes:
    from google.cloud import texttospeech as tts

    client = tts.TextToSpeechClient()
    response = client.synthesize_speech(
        input=tts.SynthesisInput(text=text),
        voice=tts.VoiceSelectionParams(language_code=LANGUAGE_CODES[language],
                                       name=chirp_voice(name, language) if name else VOICES[language]),
        audio_config=tts.AudioConfig(audio_encoding=tts.AudioEncoding.MP3, speaking_rate=rate),
    )
    return response.audio_content


def _plausible(text: str, wav: bytes) -> bool:
    """Gemini TTS now and then says more than the text (tested: about 1 clip in 5 with a style prompt; the text
    is now sent alone). A clip much longer than the words need is one of those, so it is asked for again."""
    import io
    import wave

    with wave.open(io.BytesIO(wav)) as w:
        seconds = w.getnframes() / w.getframerate()
    return seconds <= len(text.split()) / 2 + 2  # 2 words a second is slow speech; +2 s for pauses


SPENT_FOR = timedelta(hours=1)  # a key out of its daily quota is skipped this long, then tried again


def _spent_id(key: str) -> str:
    # The key itself is never stored, only a hash of it.
    return "tts-spent:" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _spent_keys(keys: list[str]) -> set[str]:
    """Keys whose daily free TTS quota ran out (429), as seen by any process (kept in Postgres)."""
    from app.services import cache
    out = cache.live([_spent_id(k) for k in keys])
    return {k for k in keys if _spent_id(k) in out}


def _mark_spent(key: str) -> None:
    from app.services import cache
    cache.put(_spent_id(key), {}, SPENT_FOR)


_next_key = itertools.count()  # clips start on different keys, so parallel clips share the per-minute limits


def _gemini_wav(text: str, voice_name: str) -> bytes:
    """One clip from Gemini TTS as WAV, spread over GEMINI_API_KEY, 2 and 3. A key out of daily quota is dropped;
    a key over its per-minute limit passes to the next, and when all are, it waits as long as Google says.
    A busy model or a padded clip is tried again. Raises VoiceError when nothing works."""
    from google import genai
    from google.genai import errors, types

    settings = get_settings()
    config = types.GenerateContentConfig(response_modalities=["AUDIO"], speech_config=types.SpeechConfig(
        voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name))))
    error: Exception | None = None
    throttled: set[str] = set()
    start = next(_next_key)
    spent = _spent_keys(settings.gemini_tts_keys)
    for attempt in range(10):
        live = [k for k in settings.gemini_tts_keys if k not in spent]
        if not live:
            break
        key = live[(start + attempt) % len(live)]
        try:
            client = genai.Client(api_key=key, http_options=types.HttpOptions(api_version="v1beta"))
            reply = client.models.generate_content(model=settings.gemini_tts_model, contents=text, config=config)
            data = reply.candidates[0].content.parts[0].inline_data
            if data and data.data:
                rate = re.search(r"rate=(\d+)", data.mime_type or "")
                wav = data.data if "wav" in (data.mime_type or "") else _pcm_to_wav(data.data, int(rate.group(1)) if rate else 24000)
                if _plausible(text, wav):
                    return wav
                error = VoiceError("Gemini TTS clip far longer than the text (it added words)")
            else:
                error = VoiceError("Gemini TTS returned no audio")
        except errors.ClientError as exc:
            error = exc
            message = str(exc).lower()
            if exc.code == 429 and "per day" in message:
                spent.add(key)
                _mark_spent(key)
                continue
            if exc.code == 429:
                throttled.add(key)
                if not set(live) <= throttled:
                    continue  # another key may still have room this minute
                throttled.clear()
                wait = re.search(r"retry in ([\d.]+)s", message)
                time.sleep(min(float(wait.group(1)) + 1, 40) if wait else 20)
                continue
            if exc.code != 429 and 400 <= exc.code < 500:
                break  # a bad request will not get better
        except Exception as exc:  # overloaded, timeout: try again
            error = exc
        time.sleep(2)
    raise VoiceError(f"Gemini TTS failed: {error}") from error


def _pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    import io
    import wave

    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return out.getvalue()


def _to_mp3(wav: bytes, rate: float) -> bytes:
    """WAV to MP3, sped up or slowed down by rate without changing the pitch (Gemini TTS has no rate setting)."""
    tempo = ["-filter:a", f"atempo={rate:.3f}"] if rate != 1.0 else []
    out = subprocess.run(["ffmpeg", "-v", "error", "-f", "wav", "-i", "pipe:0", *tempo, "-codec:a", "libmp3lame",
                          "-q:a", "3", "-f", "mp3", "pipe:1"], input=wav, capture_output=True, check=True)
    return out.stdout


def synthesize(text: str, language: str, rate: float = 1.0, voice: str | None = None, engine: str | None = None) -> bytes:
    """One clip as MP3. voice is a picker id ("" = classic); engine is "gemini" or "chirp" (default: TTS_PROVIDER)."""
    settings = get_settings()
    name = voice_name(voice, language)
    provider = engine or settings.tts_provider
    if provider == "gemini":
        key_name = f"gemini|{name}|{settings.gemini_tts_model}|plain"
    else:
        key_name = chirp_voice(name, language)  # the classic voice keeps its old cache key
    key_name = key_name if rate == 1.0 else f"{key_name}@{rate:.3f}"
    key = hashlib.sha256(f"{key_name}\n{text}".encode("utf-8")).hexdigest()
    cached = _cache_dir() / f"{key}.mp3"
    if cached.exists():
        cached.touch()  # in use: the worker prunes clips unused for 30 days
        return cached.read_bytes()
    if provider == "gemini":
        # The voice is fetched once; other speaking rates are made locally from it (no extra Gemini calls).
        base_key = f"gemini|{name}|{settings.gemini_tts_model}|plain\n{text}"
        base = _cache_dir() / (hashlib.sha256(base_key.encode("utf-8")).hexdigest() + ".wav")
        if base.exists():
            base.touch()
        else:
            _write_atomic(base, _gemini_wav(text, name))
        audio = _to_mp3(base.read_bytes(), rate)
    else:
        audio = _synthesize_remote(text, language, rate, name)
    _write_atomic(cached, audio)
    return audio


def audio_seconds(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(json.loads(out.stdout)["format"]["duration"])


def word_starts(text: str, seconds: float) -> list[float]:
    """Start time of each word, spread over the clip by word length.

    shortcut: Chirp 3 HD returns no word timepoints (tested), so timing is estimated from word
    length; upgrade if a voice with timepoints is adopted.
    """
    words = text.split()
    weights = [len(w) + 1 for w in words]  # +1 for the gap after each word
    total = sum(weights) or 1
    starts, t = [], 0.0
    for w in weights:
        starts.append(round(t, 3))
        t += seconds * w / total
    return starts


LEXICON_DIR = Path(__file__).resolve().parents[1] / "pipeline" / "lexicon"


def lexicon(language: str) -> dict[str, str]:
    path = LEXICON_DIR / f"{'en' if language == 'hinglish' else language}.json"  # Hinglish is in Roman letters
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def pronunciations(language: str, from_script: list[dict] | None = None, from_user: list[dict] | None = None) -> dict[str, str]:
    """Term -> spoken form. Priority: the project's own entries > the language lexicon > the AI's
    suggestions, so a fix made once in lexicon/{language}.json beats the AI, and the user beats both."""
    def table_of(entries):
        return {p["term"]: p["spoken"] for p in entries or [] if p.get("term") and p.get("spoken")}

    return {**table_of(from_script), **lexicon(language), **table_of(from_user)}


def spoken_text(text: str, table: dict[str, str]) -> str:
    """The TTS input: whole-word, case-sensitive replacements ("RAG" -> "rag"). Captions keep the
    written text, and word timings are computed from the written words."""
    if not table:
        return text
    pattern = re.compile(r"(?<![\w-])(" + "|".join(re.escape(t) for t in sorted(table, key=len, reverse=True)) + r")(?![\w-])")
    return pattern.sub(lambda m: table[m.group(1)], text)


def _voice_scenes(content: dict, planned: list[float], texts: list[str], spoken: list[str], language: str,
                  audio_dir: Path, rate: float) -> list[float]:
    """Synthesizes every scene at one speaking rate in content["voice"] by content["voiceEngine"]; returns each
    clip's seconds (0 for silent scenes). If Gemini fails, the whole video is voiced by Chirp: one engine per video."""
    voice, engine = content["voice"], content["voiceEngine"]

    def run(engine: str) -> list[bytes | None]:
        # All scenes at once: one Text-to-Speech call takes a few seconds, so doing them in turn adds up.
        # Each distinct line once: two scenes with the same words would race on one cache file (and pay twice).
        unique = list(dict.fromkeys(t for t in spoken if t))
        with ThreadPoolExecutor(max_workers=GEMINI_TTS_WORKERS if engine == "gemini" else TTS_WORKERS) as pool:
            audio = dict(zip(unique, pool.map(lambda t: synthesize(t, language, rate, voice, engine), unique)))
        return [audio[t] if t else None for t in spoken]

    try:
        clips = run(engine)
    except VoiceError as exc:
        logging.getLogger(__name__).warning("Gemini TTS failed, voicing with Chirp: %s", exc)
        content["voiceEngine"] = "chirp"
        clips = run("chirp")
    lengths = []
    for i, (scene, text, audio) in enumerate(zip(content["scenes"], texts, clips)):
        scene["duration"] = planned[i]
        if not text:
            lengths.append(0.0)
            continue
        path = audio_dir / f"scene-{i}.mp3"
        path.write_bytes(audio)
        seconds = audio_seconds(path)
        lengths.append(seconds)
        scene["audio"] = f"audio/{path.name}"
        scene["wordStarts"] = word_starts(text, seconds)
        scene["speechSeconds"] = round(seconds, 3)  # subtitles end and the closing ding start here
        scene["duration"] = max(planned[i], seconds + PAD_SECONDS)
    return lengths


def narrate_template_script(content: dict, language: str, audio_dir: Path, target_seconds: float | None = None) -> dict:
    """Adds an audio clip to each scene and stretches the scene to fit it.

    With target_seconds, the length gate: a video more than 10% off target is voiced again at a
    speaking rate that brings it back (0.9 to 1.2), and a video still short holds each scene a little
    longer after its line. content["lengthCheck"] records the result.
    """
    audio_dir.mkdir(parents=True, exist_ok=True)
    content["language"] = language  # the renderer picks the template's fixed strings by it
    content["voice"] = content.get("voice") if content.get("voice") in VOICE_IDS else ""
    content["voiceEngine"] = get_settings().tts_provider
    texts = [scene.get("narration", "").strip() for scene in content["scenes"]]
    table = pronunciations(language, content.get("pronunciations"), content.get("userPronunciations"))
    spoken = [spoken_text(t, table) for t in texts]
    planned = [float(scene["duration"]) for scene in content["scenes"]]
    # A script voiced before keeps its rate, so an edit re-voices only the changed scene (the rest are cached).
    rate = float(content.get("voiceRate") or 1.0)
    lengths = _voice_scenes(content, planned, texts, spoken, language, audio_dir, rate)
    if not target_seconds or content.get("voiceRate"):
        content["voiceRate"] = rate
        return content

    total = video_seconds(content)
    if abs(total - target_seconds) > LENGTH_TOLERANCE * target_seconds and sum(lengths):
        # Speech time must change by (total - target); aim at the target itself, not the edge of the band.
        speech = sum(lengths)
        rate = min(MAX_RATE, max(MIN_RATE, speech / max(1.0, speech - (total - target_seconds))))
        rate = round(rate, 3)
        if rate != 1.0:
            lengths = _voice_scenes(content, planned, texts, spoken, language, audio_dir, rate)
            total = video_seconds(content)
    short = target_seconds * (1 - LENGTH_TOLERANCE / 2) - total
    if short > 0:
        extra = min(MAX_EXTRA_HOLD, short / len(content["scenes"]))
        for scene in content["scenes"]:
            scene["duration"] = float(scene["duration"]) + extra
        total = video_seconds(content)
    content["voiceRate"] = rate
    content["lengthCheck"] = {
        "target": target_seconds, "seconds": round(total, 2), "rate": rate,
        "ok": abs(total - target_seconds) <= LENGTH_TOLERANCE * target_seconds,
    }
    log = logging.getLogger(__name__)
    (log.info if content["lengthCheck"]["ok"] else log.warning)("Length gate: %s", content["lengthCheck"])
    return content
