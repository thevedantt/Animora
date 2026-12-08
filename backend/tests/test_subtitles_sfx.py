from app.services import sfx, subtitles


def _content(*narrations, speech=3.0):
    scenes = []
    for text in narrations:
        words = text.split()
        scenes.append({"narration": text, "wordStarts": [round(i * speech / len(words), 3) for i in range(len(words))],
                       "speechSeconds": speech, "duration": speech + 0.5})
    return {"scenes": scenes}


def test_subtitle_cues_follow_scene_starts_and_line_limits():
    long = " ".join(["word"] * 40)  # 199 characters: needs several cues of at most 2 x 42
    items = subtitles.cues(_content("RAG finds facts first.", long), [0.0, 4.0])
    assert items[0] == {"start": 0.0, "end": 3.0, "text": "RAG finds facts first."}  # written form, not "rag"
    later = items[1:]
    assert later[0]["start"] == 4.0
    for c in later:
        lines = c["text"].split("\n")
        assert len(lines) <= 2 and all(len(line) <= 42 for line in lines)
    assert all(a["end"] <= b["start"] + 1e-9 for a, b in zip(later, later[1:]))  # no overlaps
    assert later[-1]["end"] == 7.0  # the last cue ends where the speech ends


def test_devanagari_lines_are_measured_in_characters_not_bytes():
    text = " ".join(["नमस्ते"] * 12)  # 6 characters, 18 bytes each
    lines = subtitles.cues(_content(text), [0.0])[0]["text"].split("\n")
    assert all(len(line) <= 42 for line in lines) and len(lines[0]) > 30


def test_srt_and_vtt_formats():
    items = [{"start": 1.5, "end": 3.25, "text": "Hello"}]
    assert subtitles.srt(items) == "1\n00:00:01,500 --> 00:00:03,250\nHello\n"
    assert subtitles.vtt(items).startswith("WEBVTT\n\n00:00:01.500 --> 00:00:03.250\nHello")


def test_sounds_never_land_on_a_first_word_and_respect_the_toggle():
    content = _content("One.", "Two.", "Three.")
    starts = [0.0, 4.0, 8.0]
    placed = sfx.placements(content, starts, cuts={1})  # scene 2 continues a flow diagram
    assert [s for s, _ in placed] == ["whoosh", "pop", "ding"]
    for sound, at in placed[:2]:
        voice = starts[[s for s, _ in placed].index(sound) + 1]
        assert at + sfx.SECONDS[sound] <= voice - sfx.GAP + 1e-9  # ends 80 ms before the scene's first word
    assert placed[2][1] > starts[2] + 3.0  # the ding comes after the last line
    assert all(sfx.path(s).is_file() for s, _ in placed)
    assert sfx.placements({**content, "soundEffects": False}, starts, {1}) == []
