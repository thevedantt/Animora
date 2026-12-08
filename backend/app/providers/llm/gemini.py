import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from datetime import timedelta

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import ValidationError

from app.providers.llm.base import (
    LLMInvalidOutputError,
    LLMRateLimitedError,
    LLMUnavailableError,
    T,
)

logger = logging.getLogger(__name__)

ATTEMPTS_PER_MODEL = 2  # first try plus one retry for overload or timeouts
TOTAL_BUDGET_SECONDS = 120  # hard cap so one click never waits for minutes
RETRY_WAIT_SECONDS = 2
UNHEALTHY_SECONDS = 300  # circuit breaker: an overloaded or timed-out model is skipped this long
PER_MINUTE_SECONDS = 60  # ...or this long after a requests-per-minute quota error
PER_DAY_SECONDS = 3600  # ...or this long after the daily quota ran out (it resets at midnight Pacific)

class SharedState:
    """The circuit breaker and the per-minute limiter, in Postgres, so every API and worker process sees the
    same quota: a model one process found overloaded is skipped by all, and 5 requests a minute means 5 in all."""

    def benched(self, models: list[str]) -> set[str]:
        from app.services import cache
        return {k.removeprefix("gemini-bench:") for k in cache.live([f"gemini-bench:{m}" for m in models])}

    def bench(self, model: str, seconds: int) -> None:
        from app.services import cache
        cache.put(f"gemini-bench:{model}", {}, timedelta(seconds=seconds))

    def clear(self, model: str) -> None:
        from app.services import cache
        cache.drop(f"gemini-bench:{model}")

    def take_slot(self, model: str, per_minute: int) -> float:
        from app.services import limits
        return limits.take_slot(f"rpm:{model}", per_minute)


class MemoryState:
    """The same in one process, on the provider's clock (tests drive that clock)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._until: dict[str, float] = {}  # model -> clock time until which it is skipped
        self._recent: dict[str, deque] = {}  # model -> times of its requests in the last minute
        self._lock = threading.Lock()

    def benched(self, models: list[str]) -> set[str]:
        now = self._clock()
        return {m for m in models if self._until.get(m, now) > now}

    def bench(self, model: str, seconds: int) -> None:
        self._until[model] = self._clock() + seconds

    def clear(self, model: str) -> None:
        self._until.pop(model, None)

    def take_slot(self, model: str, per_minute: int) -> float:
        with self._lock:
            now = self._clock()
            window = self._recent.setdefault(model, deque())
            while window and window[0] <= now - 60:
                window.popleft()
            if len(window) < per_minute:
                window.append(now)
                return 0
            return window[0] + 60 - now


def _parse_json(text: str | None) -> dict:
    if not text:
        raise LLMInvalidOutputError("The AI service returned an empty reply.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMInvalidOutputError("The AI service returned a reply in an unexpected format. Please try again.") from exc
    if not isinstance(data, dict):
        raise LLMInvalidOutputError("The AI service returned a reply in an unexpected format. Please try again.")
    return data


class GeminiProvider:
    """Gemini Developer API adapter. All Google SDK details stay in this file.

    Tries the main model first. If it is overloaded or unavailable, it tries the
    fallback models in order, within a total time budget.
    """

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        models: Sequence[str],
        timeout_seconds: int,
        thinking_level: str | None = None,
        requests_per_minute: int = 0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        state: SharedState | MemoryState | None = None,
    ):
        if not models:
            raise ValueError("At least one Gemini model name is required")
        self._models = list(models)
        self.model = self._models[0]  # the model we prefer; fallbacks are used only if needed
        self.last_model_used = self.model  # set after each successful call
        self.last_usage: dict[str, int] = {}  # tokens of the last successful call
        self._client = genai.Client(
            api_key=api_key,
            # The SDK expects milliseconds.
            http_options=types.HttpOptions(timeout=timeout_seconds * 1000),
        )
        self._thinking = types.ThinkingConfig(thinking_level=thinking_level.upper()) if thinking_level else None
        self._sleep = sleep
        self._rpm = requests_per_minute  # 0: no client-side limit (paid tier)
        self._clock = clock
        self._state = state or SharedState()

    def generate_structured(self, prompt: str, response_model: type[T]) -> T:
        return self._call(prompt, response_model)

    def generate_json(self, prompt: str, json_schema: dict, thinking: str | None = None,
                      models: list[str] | None = None) -> dict:
        """thinking overrides the provider's thinking level for this call (minimal | low | medium | high);
        models overrides the model list (with its fallbacks) for this call."""
        return self._call(prompt, json_schema, parse=lambda text: _parse_json(text), thinking=thinking, models=models)

    def stream_text(self, prompt: str, thinking: str | None = "low"):
        """Plain text, chunk by chunk. A model that fails before its first chunk is benched and the next one
        is tried; once text has been sent, an error ends the stream."""
        thinking_config = types.ThinkingConfig(thinking_level=thinking.upper()) if thinking else self._thinking
        benched = self._state.benched(self._models)
        healthy = [m for m in self._models if m not in benched]
        last_error: Exception | None = None
        for model in healthy + [m for m in self._models if m not in healthy]:
            if not self._take_slot(model, self._clock() + TOTAL_BUDGET_SECONDS):
                continue
            sent = False
            try:
                for chunk in self._client.models.generate_content_stream(
                        model=model, contents=prompt, config=types.GenerateContentConfig(thinking_config=thinking_config)):
                    if chunk.text:
                        sent = True
                        self.last_model_used = model
                        yield chunk.text
                if model in benched:
                    self._state.clear(model)
                return
            except Exception as exc:
                if sent:
                    raise LLMUnavailableError("The AI service stopped mid-answer. Please try again.") from exc
                logger.warning("Gemini %s stream failed: %r", model, exc)
                last_error = exc
                self._trip(model, self._bench_seconds(str(exc)) if isinstance(exc, genai_errors.APIError) else UNHEALTHY_SECONDS)
        self._give_up(last_error)

    def _call(self, prompt: str, schema, parse=None, thinking: str | None = None, models: list[str] | None = None):
        deadline = self._clock() + TOTAL_BUDGET_SECONDS
        last_error: Exception | None = None
        thinking_config = types.ThinkingConfig(thinking_level=thinking.upper()) if thinking else self._thinking
        # Unhealthy models (overloaded, out of quota or timed out recently) go last, as a last resort.
        wanted = list(models or self._models)
        benched = self._state.benched(wanted)
        healthy = [m for m in wanted if m not in benched]
        models = healthy + [m for m in wanted if m not in healthy]

        for model in models:
            for attempt in range(1, ATTEMPTS_PER_MODEL + 1):
                if self._clock() > deadline:
                    return self._give_up(last_error)
                if not self._take_slot(model, deadline):
                    break  # this model's per-minute budget would outlast the deadline; try the next one
                started = self._clock()
                try:
                    response = self._client.models.generate_content(
                        model=model,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_json_schema=schema if isinstance(schema, dict) else None,
                            response_schema=None if isinstance(schema, dict) else schema,
                            thinking_config=thinking_config,
                        ),
                    )
                    if model != wanted[0]:
                        logger.info("Script generated with fallback model %s", model)
                    result = parse(response.text) if parse else self._parse(response.text, schema)
                    self.last_model_used = model
                    usage = getattr(response, "usage_metadata", None)
                    self.last_usage = {
                        "input": getattr(usage, "prompt_token_count", None) or 0,
                        "output": getattr(usage, "candidates_token_count", None) or 0,
                        "thinking": getattr(usage, "thoughts_token_count", None) or 0,
                    }
                    if model in benched:
                        self._state.clear(model)
                    logger.info("Gemini %s answered in %.1fs", model, self._clock() - started)
                    return result
                except LLMInvalidOutputError:
                    raise  # a bad reply is not retried; the same prompt would likely fail again
                except genai_errors.APIError as exc:
                    logger.warning("Gemini %s error (attempt %s): %s", model, attempt, exc)
                    last_error = exc
                    if exc.code in (404, 429, 503, 504):
                        # Not available, out of quota, overloaded or timed out. Retrying the same
                        # model rarely helps and costs up to a full timeout, so try the next model.
                        # A per-minute quota frees up within a minute; the others last longer.
                        self._trip(model, self._bench_seconds(str(exc)))
                        break
                    if not self._is_transient(exc):
                        # Bad request or auth problem: the same request fails everywhere.
                        return self._give_up(exc)
                except Exception as exc:  # network errors, timeouts
                    logger.warning("Gemini %s request failed (attempt %s, %.1fs): %r", model, attempt, self._clock() - started, exc)
                    last_error = exc
                    if "timeout" in type(exc).__name__.lower():
                        self._trip(model)  # a retry would wait out the same timeout again
                        break

                if attempt < ATTEMPTS_PER_MODEL:
                    self._sleep(RETRY_WAIT_SECONDS)
            # move on to the next model

        return self._give_up(last_error)

    def _take_slot(self, model: str, deadline: float) -> bool:
        """Waits until the model has a free request in its one-minute window, then claims it. False if
        that wait would run past the deadline."""
        if not self._rpm:
            return True
        while wait := self._state.take_slot(model, self._rpm):
            if self._clock() + wait > deadline:
                return False
            logger.info("Gemini %s: %d requests in the last minute, waiting %.1fs", model, self._rpm, wait)
            self._sleep(wait)
        return True

    @staticmethod
    def _bench_seconds(error: str) -> int:
        """A per-minute quota frees up within a minute, a daily one not for hours; overloads in between."""
        if "PerMinute" in error:
            return PER_MINUTE_SECONDS
        if "PerDay" in error or "per day" in error:
            return PER_DAY_SECONDS
        return UNHEALTHY_SECONDS

    def _trip(self, model: str, seconds: int = UNHEALTHY_SECONDS) -> None:
        self._state.bench(model, seconds)
        logger.warning("Gemini %s marked unhealthy for %ds", model, seconds)

    @staticmethod
    def _is_transient(exc: genai_errors.APIError) -> bool:
        return exc.code == 429 or (exc.code is not None and exc.code >= 500)

    @staticmethod
    def _give_up(last_error: Exception | None):
        if isinstance(last_error, genai_errors.APIError) and last_error.code == 429:
            raise LLMRateLimitedError("The AI service is busy. Please try again in a minute.")
        raise LLMUnavailableError(
            "The AI service is busy right now. Please wait a minute and try again."
        )

    @staticmethod
    def _parse(text: str | None, response_model: type[T]) -> T:
        if not text:
            raise LLMInvalidOutputError("The AI service returned an empty reply.")
        try:
            return response_model.model_validate_json(text)
        except ValidationError as exc:
            raise LLMInvalidOutputError(
                "The AI service returned a reply in an unexpected format. Please try again."
            ) from exc
