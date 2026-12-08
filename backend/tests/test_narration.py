from app.services import narration
from tests.fake_tts import no_real_tts, silent_mp3  # noqa: F401


def _content(*narrations):
    return {
        "templateId": "template1",
        "scenes": [{"type": "point", "duration": 3, "narration": n, "slots": {}} for n in narrations],
    }


def test_each_scene_gets_audio_and_stretches_to_fit(monkeypatch, tmp_path, no_real_tts):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        out = narration.narrate_template_script(_content("A long narration.", ""), "en", tmp_path / "audio")
    finally:
        get_settings.cache_clear()
    first, second = out["scenes"]
    assert first["audio"] == "audio/scene-0.mp3"
    assert (tmp_path / "audio" / "scene-0.mp3").exists()
    assert first["duration"] >= 1.5  # clip is 1.5 s; scene grows to fit
    assert "audio" not in second  # empty narration gets no clip
    assert no_real_tts == [("A long narration.", "en")]


def test_repeat_text_is_served_from_cache(monkeypatch, tmp_path, no_real_tts):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        narration.narrate_template_script(_content("Same words."), "hi", tmp_path / "a")
        narration.narrate_template_script(_content("Same words."), "hi", tmp_path / "b")
    finally:
        get_settings.cache_clear()
    assert len(no_real_tts) == 1  # second call did not reach the TTS API
    assert (tmp_path / "b" / "scene-0.mp3").exists()


def test_each_language_uses_its_own_voice():
    assert narration.VOICES["mr"].startswith("mr-IN-Chirp3-HD-")
    assert narration.VOICES["hi"].startswith("hi-IN-Chirp3-HD-")
    assert narration.VOICES["en"].startswith("en-IN-Chirp3-HD-")


def test_word_starts_follow_word_length_and_stay_inside_the_clip():
    starts = narration.word_starts("a extraordinary day", 4.0)
    assert len(starts) == 3
    assert starts[0] == 0
    assert starts == sorted(starts)
    assert starts[-1] < 4.0
    # the long word takes more time than the short one before it
    assert starts[2] - starts[1] > starts[1] - starts[0]


def test_narrated_scene_carries_word_starts(monkeypatch, tmp_path, no_real_tts):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        out = narration.narrate_template_script(_content("One two three."), "en", tmp_path / "audio")
    finally:
        get_settings.cache_clear()
    assert len(out["scenes"][0]["wordStarts"]) == 3


def test_a_picked_voice_is_sent_to_chirp_and_cached_apart(monkeypatch, tmp_path):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("TTS_PROVIDER", "chirp")
    from app.core.config import get_settings
    get_settings.cache_clear()
    names = []
    monkeypatch.setattr(narration, "_synthesize_remote", lambda text, language, rate, name: names.append(name) or silent_mp3())
    try:
        narration.synthesize("Hello.", "hi")
        narration.synthesize("Hello.", "hi", voice="Kore")
        narration.synthesize("Hello.", "hi", voice="Kore")  # cached
    finally:
        get_settings.cache_clear()
    assert names == ["Achernar", "Kore"]
    assert narration.chirp_voice("Kore", "hi") == "hi-IN-Chirp3-HD-Kore"


def test_a_failed_gemini_voice_falls_back_to_chirp_for_the_whole_video(monkeypatch, tmp_path):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("TTS_PROVIDER", "gemini")
    from app.core.config import get_settings
    get_settings.cache_clear()

    def no_gemini(*_):
        raise narration.VoiceError("quota")

    monkeypatch.setattr(narration, "_gemini_wav", no_gemini)
    monkeypatch.setattr(narration, "_synthesize_remote", lambda *_: silent_mp3())
    try:
        content = narration.narrate_template_script({**_content("Some words."), "voice": "Puck"}, "en", tmp_path / "a")
    finally:
        get_settings.cache_clear()
    assert content["voiceEngine"] == "chirp" and content["voice"] == "Puck"
    assert content["scenes"][0]["audio"]


def _wav(seconds: float) -> bytes:
    return narration._pcm_to_wav(b"\0\0" * int(24000 * seconds), 24000)


def test_gemini_moves_to_the_next_key_when_one_is_out_of_quota_and_rejects_padded_clips(monkeypatch):
    from types import SimpleNamespace

    from google import genai
    from google.genai import errors

    from app.core.config import get_settings

    monkeypatch.setenv("GEMINI_API_KEY", "k1")
    monkeypatch.setenv("GEMINI_API_KEY2", "k2")
    monkeypatch.setenv("GEMINI_API_KEY3", "k3")
    monkeypatch.setattr(narration.time, "sleep", lambda s: None)
    from app.services import cache
    for k in ("k1", "k2", "k3"):
        cache.drop(narration._spent_id(k))
    monkeypatch.setattr(narration, "_next_key", iter(range(100)))
    get_settings.cache_clear()
    # padded clips (far longer than the text) first, then a good one
    replies = {"k2": [_wav(20.0)], "k3": [_wav(20.0), _wav(2.0)]}
    used = []

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            self.models = SimpleNamespace(generate_content=lambda **kw: self.reply(api_key))

        def reply(self, key):
            used.append(key)
            if key == "k1":
                raise errors.ClientError(429, {"error": {"message": "Generate content requests per day limit exceeded"}})
            data = SimpleNamespace(data=replies[key].pop(0), mime_type="audio/wav")
            return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(inline_data=data)]))])

    monkeypatch.setattr(genai, "Client", FakeClient)
    try:
        wav = narration._gemini_wav("Four short words here.", "Achird")
    finally:
        get_settings.cache_clear()
    assert used == ["k1", "k3", "k2", "k3"]  # k1 out for the day; the rest take turns
    assert narration._spent_keys(["k1", "k2", "k3"]) == {"k1"}  # shared with every process, for an hour
    cache.drop(narration._spent_id("k1"))
    assert len(wav) == len(_wav(2.0))
