"""The v2 prompt chain with a fake LLM: stage order, gates, the repair round, polish and flow diagrams.
No database needed."""

import json

import copy
import uuid
from types import SimpleNamespace

from app.pipeline.chain import run_chain
from app.providers.llm.base import LLMUnavailableError
from app.video_templates import registry, validate_script

STAGES = (("Final polish", "polish"), ("REVISION.", "repair"), ("research desk", "research"),
          ("story architect", "story"), ("You write the whole video", "write"), ("strict editor", "critic"))


class StageProvider:
    """Replies by stage, recognised from the prompt text. A reply may be an exception to raise."""

    name = "fake"
    model = "fake-model"
    last_model_used = "fake-model"

    def __init__(self, replies):
        self.replies = replies
        self.calls = []

    def generate_json(self, prompt, json_schema, thinking=None, models=None):
        for marker, stage in STAGES:
            if marker in prompt:
                self.calls.append((stage, thinking, prompt))
                reply = self.replies[stage]
                if isinstance(reply, Exception):
                    raise reply
                return copy.deepcopy(reply)
        raise AssertionError("unknown stage")

    def stages(self):
        return [c[0] for c in self.calls]


BRIEF = {
    "core_idea": "Ozone is healing", "why_it_matters": "Skin cancer risk falls",
    "topic_term": {"term": "ozone", "expansion": ""},
    "key_facts": [
        {"id": "f1", "fact": "Montreal Protocol signed in 1987", "number": "1987", "source": "UNEP", "confidence": "high"},
        {"id": "f2", "fact": "Made-up stat", "number": "90%", "source": "", "confidence": "high"},
    ],
    "misconceptions": [], "mechanism_steps": ["ban the chemicals"], "terms": [],
}
BEATS = [
    {"id": "b1", "role": "hook", "goal": "g", "scene_type": "cover", "visual_idea": "v", "seconds": 15, "word_budget": 8},
    {"id": "b2", "role": "mechanism", "step": 1, "goal": "g", "scene_type": "point", "visual_idea": "v", "seconds": 15, "word_budget": 8},
    {"id": "b3", "role": "reveal", "fact_ids": ["f1"], "goal": "g", "scene_type": "stat", "visual_idea": "v", "seconds": 15, "word_budget": 8},
    {"id": "b4", "role": "takeaway", "goal": "g", "scene_type": "outro", "visual_idea": "v", "seconds": 15, "word_budget": 8},
]
WRITTEN = [
    {"beat_id": "b1", "narration": "{{c1}} The ozone hole above Antarctica is finally closing.",
     "slots": {"headline": "Finally healing", "visual": "earth from space", "caption": "Ozone recovery on track"}},
    {"beat_id": "b2", "narration": "{{c1}} In 1987, nearly every nation banned those chemicals.",
     "slots": {"tag": "Step 1", "headline": "A global ban", "body": "CFCs phased out"}},
    {"beat_id": "b3", "narration": "{{c1}} Almost all banned substances are now gone for good.",
     "slots": {"number": "1987", "label": "Montreal Protocol signed"}},
    {"beat_id": "b4", "narration": "{{c1}} So yes, global cooperation can actually fix things.",
     "slots": {"headline": "It worked"}},
]


def replies(critic_issues=(), hooks=(), best_hook=None, written=WRITTEN, beats=BEATS, brief=BRIEF):
    return {
        "research": brief,
        "story": {"title": "Ozone", "beats": beats, "callback": "c", "analogy": "a"},
        "write": {"beats": written, "hook_options": list(hooks), "pronunciations": [{"term": "CFCs", "spoken": "C F Cs"}]},
        "critic": {"scores": {"hook": 8, "clarity": 9}, "issues": list(critic_issues), "best_hook": best_hook},
        "repair": {"beats": [{"beat_id": "b1", "narration": "{{c1}} Scientists now have a date for the cure.",
                              "slots": {"headline": "Fixed by 2066"}}]},
        "polish": {"fixes": []},
    }


def project(language="en"):
    return SimpleNamespace(id=uuid.uuid4(), topic="ozone layer", language=language, audience="general",
                           explanation_level="beginner", duration_seconds=60)


def test_clean_draft_takes_four_calls_and_validates(tmp_path):
    provider = StageProvider(replies())
    t = registry.get("template1")
    raw = run_chain(provider, project(), t, tmp_path)
    assert provider.stages() == ["research", "story", "write", "critic"]
    assert all(c[1] == "low" for c in provider.calls)
    clean, _ = validate_script(t, raw)
    assert clean["scenes"][0]["narration"] == "The ozone hole above Antarctica is finally closing."  # cue markers removed
    assert clean["scenes"][0]["slots"]["visual"] == "components/icons/earth.svg"  # keyword mapped to a bundled icon
    assert clean["pronunciations"] == [{"term": "CFCs", "spoken": "C F Cs"}]
    # The unsourced fact never reaches the writers.
    story_prompt = provider.calls[1][2]
    assert "Made-up stat" not in story_prompt and "Montreal" in story_prompt
    assert (tmp_path / "brief.json").exists() and (tmp_path / "summary.json").exists()


def test_critic_issue_repairs_only_that_beat_keeping_its_other_slots(tmp_path):
    issue = {"beat_id": "b1", "stage": "visual", "problem": "Generic headline", "fix": "Lead with the 2066 date"}
    provider = StageProvider(replies([issue]))
    raw = run_chain(provider, project(), registry.get("template1"), tmp_path)
    assert provider.stages()[:5] == ["research", "story", "write", "critic", "repair"]
    assert "Rewrite ONLY these beats: b1." in provider.calls[4][2]
    assert raw["scenes"][0]["narration"] == "Scientists now have a date for the cure."
    assert raw["scenes"][0]["slots"]["headline"] == "Fixed by 2066"
    assert raw["scenes"][0]["slots"]["caption"] == "Ozone recovery on track"  # a slot the fix left out survives
    assert raw["scenes"][1]["slots"]["headline"] == "A global ban"  # untouched beats stay as they were


def test_critic_picks_hook_with_its_headline(tmp_path):
    hooks = [{"narration": "{{c1}} The ozone hole is closing, slowly.", "headline": "Slowly closing"},
             {"narration": "{{c1}} Absolutely everyone completely forgot the ozone hole.", "headline": "Forgotten"}]
    provider = StageProvider(replies(hooks=hooks, best_hook=0))
    raw = run_chain(provider, project(), registry.get("template1"), tmp_path)
    critic_prompt = provider.calls[3][2]
    assert "slowly" in critic_prompt and "Absolutely" not in critic_prompt.split("hook_options:")[1]
    assert raw["scenes"][0]["narration"] == "The ozone hole is closing, slowly."
    assert raw["scenes"][0]["slots"]["headline"] == "Slowly closing"


def test_banned_word_left_after_repair_gets_one_polish_call(tmp_path):
    written = copy.deepcopy(WRITTEN)
    written[3]["narration"] = "{{c1}} Cooperation fixed it. It worked completely, and fast."
    r = replies(written=written)
    r["repair"] = {"beats": []}  # the repair changes nothing
    r["polish"] = {"fixes": [{"id": "b4.narration.1", "text": "It mostly worked, and fast."}]}
    provider = StageProvider(r)
    raw = run_chain(provider, project(), registry.get("template1"), tmp_path)
    assert provider.stages() == ["research", "story", "write", "critic", "repair", "polish"]
    assert '"text": "It worked completely, and fast."' in provider.calls[5][2]  # only that sentence
    assert raw["scenes"][3]["narration"] == "Cooperation fixed it. It mostly worked, and fast."


def test_story_gate_retries_when_mechanism_is_split(tmp_path):
    bad = [dict(b) for b in BEATS]
    bad[2] = {**bad[2], "role": "example"}
    bad.insert(3, {"id": "b5", "role": "mechanism", "step": 2, "goal": "g", "scene_type": "point", "visual_idea": "v",
                   "seconds": 1, "word_budget": 3})
    r = replies(beats=bad)
    provider = StageProvider(r)
    original = provider.generate_json
    stories = []

    def spy(prompt, schema, thinking=None, models=None):
        out = original(prompt, schema, thinking)
        if "story architect" in prompt:
            stories.append(prompt)
            r["story"] = {"title": "Ozone", "beats": BEATS, "callback": "c"}  # the retry fixes it
        return out

    provider.generate_json = spy
    run_chain(provider, project(), registry.get("template1"), tmp_path)
    assert len(stories) == 2 and "back to back" in stories[1]


def test_failed_repair_keeps_the_draft(tmp_path):
    issue = {"beat_id": "b1", "stage": "visual", "problem": "Weak headline", "fix": "Name the date"}
    r = replies([issue])
    r["repair"] = LLMUnavailableError("busy")
    raw = run_chain(StageProvider(r), project(), registry.get("template1"), tmp_path)
    assert raw["scenes"][0]["slots"]["headline"] == "Finally healing"  # the draft, unrepaired


def test_number_scene_without_an_exact_number_becomes_plain(tmp_path):
    brief = copy.deepcopy(BRIEF)
    brief["key_facts"].append({"id": "f3", "fact": "Hole shrank 15-30%", "number": "15-30%", "source": "NASA", "confidence": "high"})
    beats = [dict(b) for b in BEATS]
    beats[1] = {**beats[1], "scene_type": "stat"}  # a mechanism step on a number scene
    beats[2] = {**beats[2], "fact_ids": ["f3"]}  # a range is not one exact value
    raw = run_chain(StageProvider(replies(beats=beats, brief=brief)), project(), registry.get("template1"), tmp_path)
    assert [s["type"] for s in raw["scenes"]] == ["cover", "point", "point", "outro"]


# Template2: the mechanism as one flow diagram ---------------------------------------------------------

FLOW_BRIEF = {**BRIEF, "mechanism_steps": ["ask", "search", "answer"]}
FLOW_BEATS = [
    {"id": "b1", "role": "hook", "scene_type": "intro", "seconds": 8, "word_budget": 8},
    {"id": "b2", "role": "tension", "scene_type": "compare", "seconds": 10, "word_budget": 8},
    {"id": "b3", "role": "mechanism", "step": 1, "scene_type": "flow", "seconds": 10, "word_budget": 8},
    {"id": "b4", "role": "mechanism", "step": 2, "scene_type": "explain", "seconds": 10, "word_budget": 8},  # wrong type
    {"id": "b5", "role": "mechanism", "step": 3, "scene_type": "flow", "seconds": 10, "word_budget": 8},
    {"id": "b6", "role": "takeaway", "scene_type": "recap", "seconds": 12, "word_budget": 8},
]
NODES = {"node1": "Your question", "node1Icon": "message-square", "node2": "Vector search", "node2Icon": "database",
         "node3": "Grounded answer", "node3Icon": "bot"}
FLOW_WRITTEN = [
    {"beat_id": "b1", "narration": "{{c1}} The ozone layer is quietly healing itself.", "slots": {"tag": "Good news", "headline": "Quietly healing"}},
    {"beat_id": "b2", "narration": "{{c1}} Then versus now looks like night and day.",
     "slots": {"tag": "Then and now", "leftTitle": "1980s", "leftPoints": "Growing hole\nMore UV",
               "rightTitle": "Today", "rightPoints": "Shrinking hole\nLess UV", "verdict": "Recovery"}},
    {"beat_id": "b3", "narration": "{{c1}} First, countries agreed to stop the damage.", "slots": {"tag": "Step 1", **NODES}},
    {"beat_id": "b4", "narration": "{{c1}} Next, factories switched to safer gases.", "slots": {"tag": "Step 2", "node1": "Other"}},
    {"beat_id": "b5", "narration": "{{c1}} Finally, the atmosphere slowly repaired itself.", "slots": {"tag": "Step 3"}},
    {"beat_id": "b6", "narration": "{{c1}} Global cooperation can fix real problems.", "slots": {"tag": "Takeaway", "headline": "It worked"}},
]


def test_mechanism_runs_as_one_flow_diagram(tmp_path):
    r = replies(written=FLOW_WRITTEN, beats=FLOW_BEATS, brief=FLOW_BRIEF)
    t = registry.get("template2")
    raw = run_chain(StageProvider(r), project(), t, tmp_path)
    clean, _ = validate_script(t, raw)
    flows = clean["scenes"][2:5]
    assert [s["type"] for s in flows] == ["flow", "flow", "flow"]  # the stray explain step moved onto the diagram
    assert [s["slots"]["nodeActive"] for s in flows] == ["1", "2", "3"]
    assert all(s["slots"]["node2"] == "Vector search" for s in flows)  # one shared diagram
    assert flows[1]["slots"]["node1"] == "Your question"  # the odd node label was replaced
    assert flows[0]["slots"]["node2Icon"] == "components/icons/database.svg"
    assert clean["scenes"][1]["slots"]["verdict"] == "Recovery"


def test_hindi_step_tags_and_devanagari_text_are_not_all_caps():
    from app.pipeline import gates
    beats = [{"id": "b1", "role": "mechanism", "step": 1, "scene_type": "flow"}]
    scenes = [{"beat_id": "b1", "slots": {"tag": "स्टेप 1", "headline": "सवाल बनता है संख्या"}}]
    assert gates.visual_issues(scenes, [], beats, None, registry.get("template2"), "hi") == []
    scenes[0]["slots"]["tag"] = "Step 2"
    assert "स्टेप 1" in gates.visual_issues(scenes, [], beats, None, registry.get("template2"), "hi")[0][1]


def test_pose_never_three_times_in_a_row_in_the_renderer_input():
    t = registry.get("template2")
    scene = {"type": "explain", "duration": 5, "narration": "x",
             "slots": {"tag": "Idea", "board": "One idea\nTwo words", "pose": "pointing"}}
    raw = {"title": "t", "scenes": [{"type": "intro", "duration": 4, "narration": "x",
                                     "slots": {"tag": "Hi", "headline": "Hello there"}}]
           + [copy.deepcopy(scene) for _ in range(7)]
           + [{"type": "recap", "duration": 4, "narration": "x", "slots": {"tag": "End", "headline": "Bye now"}}]}
    clean, warnings = validate_script(t, raw)
    poses = [s["slots"].get("pose") for s in clean["scenes"]]
    assert all(not (poses[i] == poses[i - 1] == poses[i - 2]) for i in range(2, len(poses))), poses
    assert any("three times in a row" in w for w in warnings)


def test_each_stage_uses_its_own_models_and_logs_usage(tmp_path, monkeypatch):
    class Priced(StageProvider):
        last_usage = {"input": 1000, "output": 200, "thinking": 300}

        def generate_json(self, prompt, json_schema, thinking=None, models=None):
            reply = super().generate_json(prompt, json_schema, thinking)
            self.calls[-1] = (*self.calls[-1], models)
            return reply

    from app.core.config import get_settings
    monkeypatch.setitem(get_settings().model_prices, "fake-model", [1.0, 4.0])
    provider = Priced(replies())
    run_chain(provider, project(), registry.get("template1"), tmp_path,
              {"story": ["strong", "flash"], "critic": ["judge"]})
    assert {c[0]: c[3] for c in provider.calls} == {"research": None, "story": ["strong", "flash"], "write": None,
                                                    "critic": ["judge"]}
    usage = json.loads((tmp_path / "usage.json").read_text(encoding="utf-8"))
    assert [u["setting"] for u in usage] == ["research", "story", "script", "critic"]
    assert usage[0]["cost_usd"] == (1000 * 1.0 + 500 * 4.0) / 1e6
