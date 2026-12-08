"""Routing: OpenRouter ids go to OpenRouter, Gemini names to Gemini, and a failure falls through to the next model."""

from app.providers.llm.base import LLMUnavailableError
from app.providers.llm.openrouter import RoutedProvider


class Fake:
    def __init__(self, name, fail=False):
        self.name, self.fail, self.calls = name, fail, []
        self.model = self.last_model_used = name
        self.last_usage = {"input": 1}

    def generate_json(self, prompt, schema, thinking=None, models=None, model=""):
        self.calls.append(model or models)
        if self.fail:
            raise LLMUnavailableError("down")
        self.last_model_used = model or (models or [self.name])[0]
        return {"from": self.name}


def test_openrouter_first_then_gemini_fallback():
    gemini, router = Fake("gemini"), Fake("openrouter", fail=True)
    p = RoutedProvider(gemini, router)
    assert p.generate_json("x", {}, "low", models=["openai/gpt-6-luna", "gemini-3.8-flash"]) == {"from": "gemini"}
    assert router.calls == ["openai/gpt-6-luna"] and gemini.calls == [["gemini-3.8-flash"]]
    assert p.last_model_used == "gemini-3.8-flash"


def test_no_stage_models_stays_on_gemini():
    gemini, router = Fake("gemini"), Fake("openrouter")
    p = RoutedProvider(gemini, router)
    assert p.generate_json("x", {}) == {"from": "gemini"} and router.calls == []
    assert p.generate_json("x", {}, models=["openai/gpt-6-luna"]) == {"from": "openrouter"}
    assert p.last_model_used == "openai/gpt-6-luna"


def test_default_models_cover_calls_that_name_none():
    gemini, router = Fake("gemini"), Fake("openrouter")
    p = RoutedProvider(gemini, router, default_models=["openai/gpt-6-luna", "gemini-3.8-flash"])
    assert p.generate_json("chat edit", {}) == {"from": "openrouter"} and router.calls == ["openai/gpt-6-luna"]
    assert p.generate_json("stage", {}, models=["gemini-3.7-flash"]) == {"from": "gemini"}  # a stage list still wins
