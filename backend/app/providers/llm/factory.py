import uuid

from fastapi import Depends

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.providers.llm.base import LLMProvider
from app.providers.llm.gemini import GeminiProvider
from app.models.user import User
from app.providers.llm.openrouter import OpenRouterProvider, RoutedProvider

OPENROUTER_TIMEOUT_SECONDS = 60  # a whole script in one reply takes longer than a Gemini attempt


def get_llm_provider(user: User = Depends(get_current_user)) -> LLMProvider:
    """FastAPI dependency: the provider for this request, with paid AI spend charged to the signed-in user."""
    return build_llm_provider(user.id)


def build_llm_provider(user_id: uuid.UUID | None = None) -> LLMProvider:
    """Builds the configured provider. Built per request so per-call state is never shared."""
    settings = get_settings()
    if settings.llm_provider == "gemini":
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not set in backend/.env")
        fallbacks = [m.strip() for m in settings.gemini_fallback_models.split(",") if m.strip()]
        gemini = GeminiProvider(
            api_key=settings.gemini_api_key,
            models=[settings.gemini_model, *fallbacks],
            timeout_seconds=settings.llm_timeout_seconds,
            thinking_level=settings.gemini_thinking_level,
            requests_per_minute=settings.gemini_requests_per_minute,
        )
        if not settings.openrouter_api_key:
            return gemini
        openrouter = OpenRouterProvider(settings.openrouter_api_key,
                                        max(settings.llm_timeout_seconds, OPENROUTER_TIMEOUT_SECONDS))
        return RoutedProvider(gemini, openrouter, settings.stage_models.get("default"), user_id=user_id)
    raise RuntimeError(f"Unknown LLM_PROVIDER: {settings.llm_provider!r}")
