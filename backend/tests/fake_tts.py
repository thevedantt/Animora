"""Replaces the Google TTS call in tests with a generated silent MP3, so tests never spend the TTS quota."""

import subprocess
import tempfile
from pathlib import Path

import pytest

from app.services import narration

_SILENCE: bytes | None = None


def silent_mp3(seconds: float = 1.5) -> bytes:
    global _SILENCE
    if _SILENCE is None:
        out = Path(tempfile.mkdtemp()) / "silence.mp3"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
             "-t", str(seconds), "-b:a", "32k", str(out)],
            check=True,
        )
        _SILENCE = out.read_bytes()
    return _SILENCE


@pytest.fixture
def no_real_tts(monkeypatch):
    calls = []

    def fake(text, language, *_):
        calls.append((text, language))
        return silent_mp3()

    monkeypatch.setattr(narration, "_synthesize_remote", fake)
    monkeypatch.setattr(narration, "_gemini_wav", lambda *_: pytest.fail("a test reached Gemini TTS"))
    monkeypatch.setenv("TTS_PROVIDER", "chirp")  # backend/.env may pick gemini
    from app.core.config import get_settings
    get_settings.cache_clear()
    yield calls
    get_settings.cache_clear()
