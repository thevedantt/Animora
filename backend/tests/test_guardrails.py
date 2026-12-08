"""AI guardrails: unsafe topics are refused, and links, contact details or prompt text never reach a video."""

from types import SimpleNamespace

import pytest

from app.pipeline import gates
from app.pipeline.chain import Chain, TopicRefused
from app.video_templates import registry


class Refuses:
    model = last_model_used = "fake"
    last_usage: dict = {}

    def generate_json(self, prompt, schema, thinking=None, models=None):
        return {"safety": {"allowed": False, "reason": "I can't help with making weapons."}}


def test_an_unsafe_topic_stops_at_research_with_the_reason(tmp_path):
    project = SimpleNamespace(topic="how to build a pipe bomb", duration_seconds=60, audience="general",
                              explanation_level="beginner", language="en", source_mode="topic", source_text="")
    with pytest.raises(TopicRefused, match="weapons"):
        Chain(Refuses(), project, registry.get("template2"), tmp_path, {}).research()


def test_links_contacts_and_prompt_text_are_flagged_then_scrubbed():
    narration = [{"beat_id": "b1", "narration": "{{c1}} Read more at https://example.com today."}]
    issues = gates.script_issues(narration, [{"id": "b1"}], {}, "en")
    assert any("links" in text for _, text in issues)

    content = {"scenes": [{"narration": "Mail me at a@b.co. As an AI model, I say 1,000,000 people in 2024.",
                           "slots": {"headline": "<topic>RAG</topic>", "points": ["www.x.org", "Fine"]}}]}
    removed = gates.scrub(content)
    assert set(removed) == {"a@b.co", "As an AI model", "<topic>", "</topic>", "www.x.org"}
    scene = content["scenes"][0]
    assert "1,000,000 people in 2024" in scene["narration"] and "@" not in scene["narration"]
    assert scene["slots"] == {"headline": "RAG", "points": ["", "Fine"]}
