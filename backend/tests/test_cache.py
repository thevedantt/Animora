"""The research cache: the same prompt reuses the reply; a different one makes a new call."""

import uuid
from types import SimpleNamespace

from app.pipeline.chain import Chain
from app.services import cache
from app.video_templates import registry


class Fake:
    model = last_model_used = "fake"
    last_usage: dict = {}

    def __init__(self):
        self.prompts = []

    def generate_json(self, prompt, schema, thinking=None, models=None):
        self.prompts.append(prompt)
        return {"answer": len(self.prompts)}


def test_the_same_prompt_is_answered_from_the_cache(tmp_path):
    project = SimpleNamespace(topic="Why is the sky blue", duration_seconds=60, audience="general",
                              explanation_level="beginner", language="en", source_mode="topic", source_text="")
    fake = Fake()
    chain = Chain(fake, project, registry.get("template2"), tmp_path, {}, cache)
    unique = f"prompt {uuid.uuid4()}"
    assert chain.ask("1-research", unique, {}, cache_days=1) == {"answer": 1}
    assert chain.ask("1-research", unique, {}, cache_days=1) == {"answer": 1}  # no second call
    assert chain.timings["1-research"] == "cached"
    assert chain.ask("1-research", unique + "!", {}, cache_days=1) == {"answer": 2}
    assert chain.ask("2-story", unique, {}) == {"answer": 3}  # no cache_days: always asked
    assert len(fake.prompts) == 3
