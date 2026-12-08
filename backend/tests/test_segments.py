"""Scene-only re-render: an edit renders only its own clips, and the joined video has the planned length."""

import copy

from app.services import narration, segments

TYPES = ["intro", "explain", "compare", "flow", "flow", "flow", "recap"]


def content():
    return {"templateId": "template2", "language": "en", "scenes": [
        {"type": t, "duration": 5.0 + i * 0.37, "narration": f"Scene {i} line.", "slots": {"headline": f"Head {i}"}}
        for i, t in enumerate(TYPES)]}


def keys(c):
    return {s.key: s for s in segments.plan(c, version="v1").segments}


def test_an_edit_renders_its_scene_and_the_two_cuts_beside_it():
    before = keys(content())
    edited = content()
    edited["scenes"][1]["narration"] = "A new line."
    new = [keys(edited)[k] for k in keys(edited).keys() - before.keys()]
    assert sorted((s.kind, s.units) for s in new) == [("body", (1,)), ("cut", (0, 1)), ("cut", (1, 2))]


def test_a_flow_scene_edit_renders_the_whole_flow_group():
    before = keys(content())
    edited = content()
    edited["scenes"][4]["slots"]["headline"] = "Changed"  # the middle of the flow run (unit 3)
    new = [keys(edited)[k] for k in keys(edited).keys() - before.keys()]
    assert sorted((s.kind, s.units) for s in new) == [("body", (3,)), ("cut", (2, 3)), ("cut", (3, 4))]


def test_a_longer_scene_only_moves_the_later_clips():
    before = keys(content())
    edited = content()
    edited["scenes"][1]["duration"] += 2  # scene 1 is longer: its clips change, later ones only move
    after = segments.plan(edited, version="v1")
    new = {s.key for s in after.segments} - before.keys()
    assert {(s.kind, s.units) for s in after.segments if s.key in new} == {("body", (1,)), ("cut", (0, 1)), ("cut", (1, 2))}


def test_clips_tile_the_video_and_match_the_planned_length():
    c = content()
    p = segments.plan(c, version="v1")
    assert [s.start for s in p.segments[1:]] == [s.end for s in p.segments[:-1]]  # no gap, no overlap
    assert p.segments[0].start == 0 and p.segments[-1].end == p.total_frames
    # sum of scenes minus one transition per cut (none inside the flow run)
    assert abs(p.total_frames / p.fps - narration.video_seconds(c)) <= 1 / p.fps * len(TYPES)


def test_render_draws_only_missing_clips(tmp_path, monkeypatch):
    rendered = []
    monkeypatch.setattr(segments, "cache_dir", lambda: tmp_path / "cache")
    (tmp_path / "cache").mkdir()
    monkeypatch.setattr(segments, "code_version", lambda template_id: "v1")

    def fake_render(script_path, jobs):
        for job in jobs:
            rendered.append(job["out"])
            open(job["out"], "wb").close()

    monkeypatch.setattr(segments, "render_ranges", fake_render)
    monkeypatch.setattr(segments, "concat", lambda clips, out: out.write_bytes(b"v"))
    monkeypatch.setattr(segments, "build_audio", lambda c, p, a, out: out.write_bytes(b"a"))
    monkeypatch.setattr(segments, "mux", lambda v, a, out: out.write_bytes(b"mp4"))
    monkeypatch.setattr("app.services.render.normalize_loudness", lambda path: None)

    first = content()
    _, missing = segments.render(first, tmp_path / "out", "video", None)
    assert len(missing) == len(segments.plan(first, version="v1").segments)  # first render: everything

    edited = copy.deepcopy(first)
    edited["scenes"][5]["narration"] = "The last step, said again."  # flow group: unit 3
    rendered.clear()
    _, missing = segments.render(edited, tmp_path / "out", "video", None)
    assert sorted((s.kind, s.units) for s in missing) == [("body", (3,)), ("cut", (2, 3)), ("cut", (3, 4))]
    assert len(rendered) == 3
