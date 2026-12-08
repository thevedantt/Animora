import pytest
from google.genai import errors as genai_errors

from app.providers.llm.base import (
    LLMInvalidOutputError,
    LLMRateLimitedError,
    LLMUnavailableError,
)
from app.providers.llm import gemini
from app.providers.llm.gemini import GeminiProvider
from app.schemas.script import GeneratedScript

VALID_JSON = (
    '{"title": "RAG", "sections": [{"title": "Intro", "narration": "Hello.", '
    '"on_screen_points": ["RAG"]}]}'
)
MAIN, FALLBACK_1, FALLBACK_2 = "main-model", "fallback-1", "fallback-2"


class _Response:
    def __init__(self, text):
        self.text = text


class _FakeModels:
    """Replays outcomes in order: a reply text, or an exception to raise. Records model names."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.models_used: list[str] = []

    def generate_content(self, model, **kwargs):
        self.models_used.append(model)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return _Response(outcome)


class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make_provider(outcomes, models=(MAIN, FALLBACK_1, FALLBACK_2)):
    clock = _Clock()
    provider = GeminiProvider(
        api_key="test-key",
        models=list(models),
        timeout_seconds=5,
        sleep=lambda s: None,
        clock=clock,
        state=gemini.MemoryState(clock),
    )
    fake_models = _FakeModels(outcomes)
    provider._client = type("FakeClient", (), {"models": fake_models})()
    return provider, fake_models


def server_error(code=500):
    return genai_errors.ServerError(code, {"error": {"message": "busy", "status": "UNAVAILABLE"}}, None)


def client_error(code):
    return genai_errors.ClientError(code, {"error": {"message": "limit", "status": "X"}}, None)


def test_valid_reply_is_parsed_into_model():
    provider, models = make_provider([VALID_JSON])

    result = provider.generate_structured("prompt", GeneratedScript)

    assert isinstance(result, GeneratedScript)
    assert result.title == "RAG"
    assert models.models_used == [MAIN]


def test_malformed_reply_is_rejected_without_retry():
    provider, models = make_provider(['{"title": "missing sections"}'])

    with pytest.raises(LLMInvalidOutputError):
        provider.generate_structured("prompt", GeneratedScript)

    assert len(models.models_used) == 1


def test_empty_reply_is_rejected():
    provider, _ = make_provider([""])

    with pytest.raises(LLMInvalidOutputError):
        provider.generate_structured("prompt", GeneratedScript)


def test_overload_is_retried_on_same_model_then_succeeds():
    provider, models = make_provider([server_error(), VALID_JSON])

    result = provider.generate_structured("prompt", GeneratedScript)

    assert result.title == "RAG"
    assert models.models_used == [MAIN, MAIN]


def test_overloaded_main_model_falls_back_to_next_model():
    provider, models = make_provider([server_error(503), server_error(504), VALID_JSON])

    result = provider.generate_structured("prompt", GeneratedScript)

    assert result.title == "RAG"
    assert models.models_used == [MAIN, FALLBACK_1, FALLBACK_2]


def test_model_not_found_skips_straight_to_fallback():
    provider, models = make_provider([client_error(404), VALID_JSON])

    provider.generate_structured("prompt", GeneratedScript)

    assert models.models_used == [MAIN, FALLBACK_1]


def test_quota_exhausted_on_main_model_falls_back_immediately():
    provider, models = make_provider([client_error(429), VALID_JSON])

    provider.generate_structured("prompt", GeneratedScript)

    assert models.models_used == [MAIN, FALLBACK_1]


def test_all_models_overloaded_becomes_unavailable_with_clear_message():
    provider, models = make_provider([server_error()] * 6)

    with pytest.raises(LLMUnavailableError) as info:
        provider.generate_structured("prompt", GeneratedScript)

    assert "try again" in info.value.message
    assert len(models.models_used) == 6  # 2 attempts on each of 3 models


def test_rate_limit_everywhere_becomes_rate_limited_error():
    provider, _ = make_provider([client_error(429)] * 3)

    with pytest.raises(LLMRateLimitedError):
        provider.generate_structured("prompt", GeneratedScript)


def test_bad_request_is_not_retried_on_any_model():
    provider, models = make_provider([client_error(400)])

    with pytest.raises(LLMUnavailableError):
        provider.generate_structured("prompt", GeneratedScript)

    assert len(models.models_used) == 1


def test_network_timeout_falls_back_at_once():
    provider, models = make_provider([TimeoutError("slow"), VALID_JSON])

    result = provider.generate_structured("prompt", GeneratedScript)

    assert result.title == "RAG"
    assert models.models_used == [MAIN, FALLBACK_1]


def test_circuit_breaker_skips_unhealthy_model_until_it_expires():
    provider, models = make_provider([server_error(503), VALID_JSON, VALID_JSON, VALID_JSON])
    provider.generate_structured("prompt", GeneratedScript)
    provider.generate_structured("prompt", GeneratedScript)  # main is still unhealthy
    provider._clock.now += gemini.UNHEALTHY_SECONDS + 1
    provider.generate_structured("prompt", GeneratedScript)  # five minutes later main is tried again
    assert models.models_used == [MAIN, FALLBACK_1, FALLBACK_1, MAIN]


def test_total_time_budget_stops_further_attempts():
    provider, models = make_provider([server_error()] * 6)
    provider._clock.now = 0.0

    original_sleep = provider._sleep

    def jump_past_budget(seconds):
        provider._clock.now += 1000  # simulate a long wait
        original_sleep(seconds)

    provider._sleep = jump_past_budget

    with pytest.raises(LLMUnavailableError):
        provider.generate_structured("prompt", GeneratedScript)

    assert len(models.models_used) < 6  # stopped early instead of trying every model


def test_provider_requires_at_least_one_model():
    with pytest.raises(ValueError):
        GeminiProvider(api_key="k", models=[], timeout_seconds=5)


def test_rate_limiter_waits_for_a_free_slot_instead_of_hitting_429():
    provider, models = make_provider([VALID_JSON] * 3)
    provider._rpm = 2
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        provider._clock.now += seconds

    provider._sleep = sleep
    for _ in range(3):
        provider._clock.now += 1
        provider.generate_structured("prompt", GeneratedScript)
    assert models.models_used == [MAIN, MAIN, MAIN]
    assert waits == [58]  # the third call (at t=3) waits until the first (t=1) is a minute old; waited for the first one to leave the one-minute window
