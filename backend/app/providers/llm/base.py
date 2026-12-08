from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Base error for AI provider failures. The message is safe to show to users."""

    status_code: int = 502

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class LLMRateLimitedError(LLMError):
    status_code = 429


class LLMUnavailableError(LLMError):
    """The provider failed or timed out, even after retries."""

    status_code = 502


class LLMInvalidOutputError(LLMError):
    """The model replied, but not in the structure we asked for. Nothing is saved."""

    status_code = 502


class LLMProvider(Protocol):
    """Provider-neutral interface. Business logic depends only on this, never on an SDK."""

    name: str
    model: str  # preferred model
    last_model_used: str  # the model that produced the most recent successful reply

    def generate_structured(self, prompt: str, response_model: type[T]) -> T:
        """Return a validated instance of response_model, or raise an LLMError subclass."""
        ...

    def generate_json(self, prompt: str, json_schema: dict, thinking: str | None = None,
                      models: list[str] | None = None) -> dict:
        """Return the raw JSON object the model wrote for json_schema, or raise an LLMError subclass.

        thinking: optional per-call reasoning effort (minimal | low | medium | high)."""
        ...
