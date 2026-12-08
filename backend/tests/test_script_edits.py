"""Chat edits applied to a script (no AI, no database): only the named scenes change."""

import copy
import json

import pytest

from app.services import script_edits, segments
from app.services.script_edits import EditError, apply_edits
from app.video_templates import registry, validate_script

T = registry.get("template2")


def script():
    raw = {"title": "RAG", "scenes": [
        {"type": "intro", "narration": "Chatbots invent answers when they do not know.", "slots": {"tag": "AI answers", "headline": "It's guessing", "pose": "think"}},
        {"type": "explain", "narration": "A model only knows what it saw in training.", "slots": {"tag": "Why", "board": "Old training data\nNo live facts"}},
        {"type": "flow", "narration": "First, your question goes to a search step.", "slots": {"tag": "Step 1", "node1": "Ask", "node2": "Search", "node3": "Answer"}},
        {"type": "flow", "narration": "Then it pulls the matching documents.", "slots": {"tag": "Step 2", "node1": "Ask", "node2": "Search", "node3": "Answer"}},
        {"type": "flow", "narration": "Finally the model answers from those pages.", "slots": {"tag": "Step 3", "node1": "Ask", "node2": "Search", "node3": "Answer"}},
        {"type": "fact", "narration": "Grounded answers cut made-up facts by 40 percent.", "slots": {"tag": "Result", "number": "40%", "label": "fewer made-up facts"}},
        {"type": "recap", "narration": "So RAG lets the bot look it up first.", "slots": {"tag": "Recap", "headline": "Look it up first"}},
    ]}
    clean, _ = validate_script(T, raw)
    return script_edits.with_ids(clean)


def run(content, edits, prons=None):
    return apply_edits(T, content, edits, prons or [], "en")


def ids(c):
    return [sc["id"] for sc in c["scenes"]]


def same(a, b, sid):
    pick = lambda c: next(sc for sc in c["scenes"] if sc["id"] == sid)  # noqa: E731
    return json.dumps(pick(a), sort_keys=True) == json.dumps(pick(b), sort_keys=True)


def test_1_an_edit_changes_only_its_scene():
    c = script()
    target = ids(c)[1]
    out = run(c, [{"op": "edit", "id": target, "narration": "A model only knows its old training data."}])
    assert out.dirty == [target]
    for sid in ids(c):
        if sid != target:
            assert same(c, out.content, sid)


def test_2_slots_merge_and_null_removes_an_optional_slot():
    c = script()
    sid = ids(c)[0]
    c = run(c, [{"op": "edit", "id": sid, "slots": {"headlineHighlight": "guessing"}}]).content
    out = run(c, [{"op": "edit", "id": sid, "slots": {"headline": "Pure guessing", "headlineHighlight": None}}])
    slots = out.content["scenes"][0]["slots"]
    assert slots["tag"] == "AI answers" and slots["headline"] == "Pure guessing" and "headlineHighlight" not in slots
    with pytest.raises(EditError, match="required"):
        run(c, [{"op": "edit", "id": sid, "slots": {"headline": None}}])


def test_3_type_change_needs_the_new_types_slots():
    c = script()
    with pytest.raises(EditError, match="needs the slots"):
        run(c, [{"op": "edit", "id": ids(c)[1], "type": "fact", "slots": {"tag": "Why"}}])


def test_4_insert_start_middle_end_gets_unique_ids():
    c = script()
    first, last = ids(c)[0], ids(c)[-2]
    new = {"type": "explain", "narration": "Here is a quick example.", "slots": {"tag": "Example", "board": "Ask about exams\nGet the real date"}}
    out = run(c, [{"op": "insert", "after": first, **new}, {"op": "insert", "after": last, **new},
                  {"op": "insert", "after": first, **new, "narration": "And a second one."}])
    got = ids(out.content)
    assert len(got) == len(set(got)) == len(ids(c)) + 3
    assert got[0] == first and out.content["scenes"][2]["narration"] == "And a second one."  # in order after the same scene
    with pytest.raises(EditError):  # inserting before the intro breaks "first scene must be intro"
        run(c, [{"op": "insert", "after": "start", **new}])


def test_5_delete_and_edit_of_the_same_id_applies_nothing():
    c = script()
    sid = ids(c)[1]
    with pytest.raises(EditError, match="deleted in the same batch"):
        run(c, [{"op": "delete", "id": sid}, {"op": "edit", "id": sid, "narration": "x"}])


def test_6_stable_ids_land_on_the_right_scenes():
    c = script()
    a, b, fact = ids(c)[1], ids(c)[0], ids(c)[5]
    out = run(c, [
        {"op": "insert", "after": b, "type": "explain", "narration": "A new scene up front.", "slots": {"tag": "New", "board": "One thing\nAnother thing"}},
        {"op": "delete", "id": a},
        {"op": "edit", "id": fact, "slots": {"label": "fewer invented facts"}},
    ])
    by_id = {sc["id"]: sc for sc in out.content["scenes"]}
    assert a not in by_id and by_id[fact]["slots"]["label"] == "fewer invented facts"
    assert out.content["scenes"][1]["narration"] == "A new scene up front."


def test_7_move_reorders_and_step_tags_follow_the_run():
    c = script()
    steps = ids(c)[2:5]
    out = run(c, [{"op": "move", "id": steps[2], "after": ids(c)[1]}])  # step 3 now first in the run
    flow = [sc for sc in out.content["scenes"] if sc["type"] == "flow"]
    assert [sc["id"] for sc in flow] == [steps[2], steps[0], steps[1]]
    assert [sc["slots"]["tag"] for sc in flow] == ["Step 1", "Step 2", "Step 3"]
    assert [sc["slots"]["nodeActive"] for sc in flow] == ["1", "2", "3"]
    out = run(c, [{"op": "delete", "id": steps[0]}])
    assert [sc["slots"]["tag"] for sc in out.content["scenes"] if sc["type"] == "flow"] == ["Step 1", "Step 2"]


def test_8_a_flow_edit_keeps_the_shared_diagram():
    c = script()
    mid = ids(c)[3]
    out = run(c, [{"op": "edit", "id": mid, "slots": {"node2": "Retrieve"}}])
    flow = [sc for sc in out.content["scenes"] if sc["type"] == "flow"]
    assert {sc["slots"]["node2"] for sc in flow} == {"Retrieve"}
    assert sorted(out.dirty) == sorted(sc["id"] for sc in flow)


def test_9_required_first_and_last_scenes_and_everything_cannot_go():
    c = script()
    with pytest.raises(EditError, match="first scene"):
        run(c, [{"op": "delete", "id": ids(c)[0]}])
    with pytest.raises(EditError, match="last scene"):
        run(c, [{"op": "delete", "id": ids(c)[-1]}])
    with pytest.raises(EditError):
        run(c, [{"op": "delete", "id": sid} for sid in ids(c)])


def test_10_dirty_set():
    c = script()
    assert len(run(c, [{"op": "edit", "id": ids(c)[0], "narration": "Chatbots make things up when unsure."}]).dirty) == 1
    out = run(c, [{"op": "pronunciation", "term": "RAG", "spoken": "rag"}])
    assert out.dirty == [ids(c)[-1]] and out.pronunciations == [{"term": "RAG", "spoken": "rag"}]
    out = run(c, [{"op": "settings", "duration_seconds": 90}])
    assert out.dirty == [] and out.settings == {"duration_seconds": 90}
    assert out.content == c


def test_numbers_must_be_known():
    c = script()
    out = run(c, [{"op": "edit", "id": ids(c)[1], "narration": "It saw 7 trillion words in training."}])
    problems = script_edits.issues(T, out, script_edits.known_text(c, "make it punchier"), "en")
    assert any("7" in p for p in problems)
    assert not script_edits.issues(T, out, script_edits.known_text(c, "say it saw 7 trillion words"), "en")


def test_21_a_one_scene_edit_re_renders_one_scene_and_its_two_cuts():
    c = script()
    for sc in c["scenes"]:
        sc["duration"] = 5.0
    out = run(c, [{"op": "edit", "id": ids(c)[1], "slots": {"board": "Frozen training data\nNo live facts"}}])
    edited = copy.deepcopy(out.content)
    before = {s.key for s in segments.plan(c, version="v1").segments}
    new = [s for s in segments.plan(edited, version="v1").segments if s.key not in before]
    assert sorted((s.kind, s.units) for s in new) == [("body", (1,)), ("cut", (0, 1)), ("cut", (1, 2))]
