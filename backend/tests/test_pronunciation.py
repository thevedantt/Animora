"""Pronunciation layer: the voice gets the spoken form, the captions keep the written term."""

from pathlib import Path

from app.services import narration


def test_rag_is_said_as_a_word_but_captioned_as_rag(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(narration, "synthesize", lambda text, language, rate=1.0, *_: sent.append(text) or b"mp3")
    monkeypatch.setattr(narration, "audio_seconds", lambda path: 2.0)
    content = {"scenes": [{"narration": "RAG gives the model an open book. DRAGON stays.", "duration": 3}],
               "pronunciations": [{"term": "RAG", "spoken": "R A G"}, {"term": "DRAGON", "spoken": "dragon"}]}

    out = narration.narrate_template_script(content, "en", Path(tmp_path))

    assert sent == ["rag gives the model an open book. dragon stays."]  # the lexicon beats the script's "R A G"
    assert out["scenes"][0]["narration"].startswith("RAG gives")  # captions unchanged
    assert len(out["scenes"][0]["wordStarts"]) == len(content["scenes"][0]["narration"].split())


def test_hindi_lexicon_and_whole_words_only():
    table = narration.pronunciations("hi")
    assert narration.spoken_text("RAG और RAGS", table) == "रैग और RAGS"


def test_length_gate_speeds_up_a_long_video_and_holds_a_short_one(tmp_path, monkeypatch):
    rates = []

    def fake_tts(text, language, rate=1.0, *_):
        rates.append(rate)
        return str(rate).encode()

    monkeypatch.setattr(narration, "synthesize", fake_tts)
    # A clip lasts 10 s at rate 1.0 and gets shorter as the rate goes up.
    monkeypatch.setattr(narration, "audio_seconds", lambda path: 10.0 / float(Path(path).read_bytes()))
    long = {"scenes": [{"narration": "words here", "duration": 4} for _ in range(8)]}  # ~84 s for a 60 s target
    out = narration.narrate_template_script(long, "en", Path(tmp_path), target_seconds=60)
    assert out["lengthCheck"]["rate"] == narration.MAX_RATE and max(rates) == narration.MAX_RATE
    assert narration.video_seconds(out) < 84

    short = {"scenes": [{"narration": "words", "duration": 3} for _ in range(4)]}  # 4 x 10.5 s - cuts = ~41 s
    monkeypatch.setattr(narration, "audio_seconds", lambda path: 5.0)
    out = narration.narrate_template_script(short, "en", Path(tmp_path), target_seconds=30)
    assert out["lengthCheck"]["ok"], out["lengthCheck"]


def test_flow_runs_have_no_cut_between_steps():
    # The renderer plays consecutive flow scenes as one clip, so only real scene changes overlap.
    types = ["intro", "compare", "flow", "flow", "flow", "recap"]
    content = {"templateId": "template2", "scenes": [{"type": t, "duration": 5} for t in types]}
    assert narration.cuts(content) == 3
    assert abs(narration.video_seconds(content) - (30 - 3 * narration.TRANSITION_SECONDS)) < 1e-9


def test_user_entry_beats_lexicon_and_ai_but_captions_keep_the_term(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(narration, "synthesize", lambda text, language, rate=1.0, *_: sent.append(text) or b"mp3")
    monkeypatch.setattr(narration, "audio_seconds", lambda path: 2.0)
    content = {
        "scenes": [{"type": "explain", "duration": 3, "narration": "RAG and SQL help.", "slots": {}}],
        "pronunciations": [{"term": "RAG", "spoken": "R A G"}, {"term": "SQL", "spoken": "S Q L"}],  # the AI's
        "userPronunciations": [{"term": "RAG", "spoken": "raag"}],  # the user's
    }
    out = narration.narrate_template_script(content, "en", tmp_path)
    assert sent == ["raag and sequel help."]  # user > lexicon (SQL -> sequel) > AI
    assert out["scenes"][0]["narration"] == "RAG and SQL help."  # captions show the written terms


def test_detected_terms_show_their_source():
    from app.services.pronunciation_list import detect

    found = detect("UPI and RAG use SQL, says NASA.", "en", [{"term": "UPI", "spoken": "you pee eye"}],
                   [{"term": "NASA", "spoken": "naasa"}])
    assert [(f["term"], f["source"]) for f in found] == [("NASA", "you"), ("UPI", "ai"), ("RAG", "lexicon"), ("SQL", "lexicon")]
