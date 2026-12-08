"""Bring your own script: the user's words reach the voice unchanged, spec errors name scene and slot,
a script in another language asks first, and the length estimate matches the narrated length."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import narration, template_scripts, user_scripts
from app.video_templates import registry

TEMPLATE = registry.get("template2")

SCRIPT = """Title: Why your chatbot guesses

Your chatbot isn't lying. It's guessing, with total confidence.

Ask it your exam date and it may invent one that sounds certain.

[compare]
RAG turns a closed-book exam into an open-book one.

[flow]
First, your question goes in, exactly as you typed it.

[flow]
Then a search finds the pages with the closest meaning.

[flow]
Finally, the model answers from those pages, like reading the open book.

So next time, ask for the open book, not the memory. 90% of the work is finding the right page."""


class DirectorProvider:
    """Stands in for Gemini: stages every scene and, against the rules, 'improves' the narration."""

    last_model_used = "fake"

    def generate_json(self, prompt, schema, thinking=None, models=None):
        assert "<user_script>" in prompt and "THE NARRATION IS FIXED" in prompt
        scenes = []
        for line in prompt.rsplit("<user_script>", 1)[1].split("</user_script>")[0].strip().splitlines():
            row = json.loads(line)
            stype = row["type"] if row["type"] != "choose" else "explain"
            slots = {"tag": "Idea", "headline": "Short headline", "pose": "explaining", "board": "Two short lines\nNo full stops",
                     "visual": "bot", "leftTitle": "Closed book", "leftPoints": "Memory only\nGuesses gaps",
                     "rightTitle": "Open book", "rightPoints": "Looks it up\nShows sources", "verdict": "Open book wins",
                     "node1": "Ask", "node2": "Search", "node3": "Answer"}
            scenes.append({"scene": row["scene"], "type": stype, "slots": slots,
                           "narration": "A completely rewritten line."})  # must be ignored
        return {"unsafe": "", "scenes": scenes, "pronunciations": [{"term": "RAG", "spoken": "rag"}]}


def project(language="en"):
    return SimpleNamespace(id="00000000-0000-0000-0000-000000000001", topic="", language=language, audience="general",
                           explanation_level="beginner", duration_seconds=60, template_id="template2")


def test_script_mode_keeps_the_narration_word_for_word(tmp_path):
    parsed = user_scripts.parse_script(user_scripts.clean_text(SCRIPT), TEMPLATE, "en")
    assert parsed["title"] == "Why your chatbot guesses"
    assert [s["hint"] for s in parsed["scenes"]][2:6] == ["compare", "flow", "flow", "flow"]

    script = user_scripts.direct(DirectorProvider(), project(), TEMPLATE, parsed, tmp_path)
    assert [s["narration"] for s in script["scenes"]] == [s["narration"] for s in parsed["scenes"]]
    assert [s["type"] for s in script["scenes"]] == ["intro", "explain", "compare", "flow", "flow", "flow", "recap"]
    assert [s["slots"]["nodeActive"] for s in script["scenes"][3:6]] == ["1", "2", "3"]
    # and the check itself catches a changed word
    changed = {"scenes": [{"narration": n} for n in [s["narration"] for s in parsed["scenes"]]]}
    changed["scenes"][1]["narration"] += " Really."
    assert user_scripts.narration_issues([s["narration"] for s in parsed["scenes"]], changed) == ["scene 2: narration changed"]


def test_pasted_html_and_limits():
    assert user_scripts.clean_text("<b>Hello</b> &amp; <script>x</script>bye") == "Hello & xbye"
    with pytest.raises(user_scripts.UserScriptError, match="1500"):
        user_scripts.clean_text("word " * 1501)
    with pytest.raises(user_scripts.UserScriptError, match="KB"):
        user_scripts.clean_text("x" * 50_001)


def test_spec_errors_name_the_scene_and_slot():
    sample = json.loads((Path(TEMPLATE.root) / "sample-content.json").read_text(encoding="utf-8"))
    sample["scenes"][2]["slots"]["headline"] = "x" * 60
    sample["scenes"][1]["slots"]["nope"] = "y"
    with pytest.raises(user_scripts.UserScriptError) as exc:
        user_scripts.parse_spec(json.dumps(sample), TEMPLATE)
    errors = exc.value.errors
    limit = next(s.maxChars for s in TEMPLATE.slots(sample["scenes"][2]["type"]) if s.name == "headline")
    assert f"Scene 3 headline: 60 characters, limit {limit}" in errors
    assert any(e.startswith("Scene 2 nope: not a slot") for e in errors)
    assert not any("trimmed" in e for e in errors)  # nothing is cut silently


def test_a_script_in_another_language_asks_first(tmp_path, monkeypatch):
    monkeypatch.setattr(template_scripts.generation_log, "new_run_dir", lambda *a: tmp_path)
    hindi = "\n\n".join(["आपका चैटबॉट झूठ नहीं बोलता। वह अंदाज़ा लगाता है।"] * 5)
    assert user_scripts.detect_language(hindi) == "hi"
    assert user_scripts.detect_language("तुम्ही हे पाहिले आहे आणि ते नाही") == "mr"
    assert user_scripts.detect_language(SCRIPT) == "en"
    with pytest.raises(template_scripts.LanguageMismatch) as exc:
        template_scripts.create_from_user_text(None, DirectorProvider(), project("en"), hindi, "script", keep_language=False)
    assert (exc.value.detected, exc.value.selected) == ("hi", "en")


def test_length_estimate_matches_the_narrated_length(tmp_path, monkeypatch):
    # The voice speaks at the calibrated pace; the estimate must land within 10% of what narration builds.
    wps = user_scripts.WORDS_PER_SECOND["en"]
    clips: dict[str, float] = {}

    def fake_synthesize(text, language, rate=1.0, *_):
        clips[text] = len(text.split()) / wps
        return text.encode()

    monkeypatch.setattr(narration, "synthesize", fake_synthesize)
    monkeypatch.setattr(narration, "audio_seconds", lambda path: clips[Path(path).read_bytes().decode()])
    parsed = user_scripts.parse_script(user_scripts.clean_text(SCRIPT), TEMPLATE, "en")
    script = user_scripts.direct(DirectorProvider(), project(), TEMPLATE, parsed, tmp_path)
    estimate = user_scripts.estimate_seconds([s["narration"] for s in parsed["scenes"]], "en", TEMPLATE)
    narrated = narration.video_seconds(narration.narrate_template_script(script, "en", tmp_path / "audio"))
    assert abs(estimate - narrated) <= 0.1 * narrated


def test_stated_numbers():
    assert user_scripts.stated_numbers("90% of 2,000 pages since 2020, and 90% again.") == ["90%", "2,000", "2020"]


def test_roman_hindi_is_detected_as_hinglish_and_plain_english_is_not():
    hinglish = "Socho, tumhara phone ek second mein photo kaise bhejta hai? Data chhote packets mein toot jaata hai."
    assert user_scripts.detect_language(hinglish) == "hinglish"
    assert user_scripts.detect_language("The data is split into small packets and sent over the internet.") == "en"


def test_hinglish_narration_must_stay_in_roman_letters():
    from app.pipeline import gates
    beats = [{"beat_id": "b1", "narration": "{{c1}} Data छोटे packets mein toot jaata hai."}]
    issues = gates.script_issues(beats, [{"beat_id": "b1"}], {"facts": []}, "hinglish")
    assert any("Roman letters" in text for _, text in issues)
