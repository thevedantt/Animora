import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Backend configuration, read from environment variables or backend/.env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_version: str = "0.1.0"
    # Comma-separated list of frontend origins allowed by CORS.
    frontend_origin: str = "http://localhost:3000"
    # SQLAlchemy URL. Local default uses the local PostgreSQL server (no password).
    # Set DATABASE_URL in backend/.env to point at Neon or another database.
    database_url: str = "postgresql+psycopg://localhost:5432/animora_dev"
    # Clerk frontend API domain, e.g. https://<name>.clerk.accounts.dev. Public, not a secret.
    # Used to find Clerk's public signing keys and to check the token issuer.
    clerk_frontend_api_url: str = ""
    # AI provider settings. The API key is server-only and must never use a NEXT_PUBLIC_ name.
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    # More Gemini keys (other projects): Gemini TTS moves to the next when one runs out of daily free quota.
    gemini_api_key2: str = ""
    gemini_api_key3: str = ""
    # Narration: "gemini" (Gemini TTS, more natural, falls back to Chirp) or "chirp" (Cloud TTS).
    tts_provider: str = "chirp"
    # Free tier: about 10 requests a day per TTS model (one video). Needs billing for real use.
    gemini_tts_model: str = "gemini-3.8-flash-tts"
    # OpenRouter (OpenAI-compatible): used by stages whose STAGE_MODELS entry names a model like "openai/gpt-6-luna".
    openrouter_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    # Used in order if the main model is overloaded or unavailable. Comma-separated.
    gemini_fallback_models: str = "gemini-3.7-flash,gemini-3.6-flash,gemini-3.5-flash-lite"
    llm_timeout_seconds: int = 25  # per attempt; a stuck model trips the circuit breaker and the next one is tried
    # minimal | low | medium | high. Gemini's default thinks for a long time; low is enough for scripts.
    gemini_thinking_level: str = "low"
    gemini_requests_per_minute: int = 5
    # Models per chain stage, each with its own fallback list, as JSON, e.g.
    # STAGE_MODELS='{"story": ["gemini-3.8-pro", "gemini-3.8-flash"], "script": ["gemini-3.8-pro"]}'.
    # "default": every AI call that names no models (chat edits, social posts, topic ideas, and stages not listed).
    # Stages: research, story, script, director, critic, repair. A stage not listed uses GEMINI_MODEL and
    # its fallbacks. The circuit breaker stays per model, so a model that is down is skipped in every stage.
    stage_models: dict[str, list[str]] = {}
    # USD per million tokens, [input, output] (thinking counts as output), for the cost in usage.json.
    # e.g. MODEL_PRICES='{"gemini-3.8-flash": [0.3, 2.5]}'. A model not listed gets no cost.
    model_prices: dict[str, list[float]] = {}  # client-side limit per model (free tier: 5); 0 turns it off
    # Spending cap for paid AI (OpenRouter). Past it, paid models are skipped and free Gemini answers.
    sentry_dsn: str = ""  # error tracking; empty turns it off
    daily_ai_budget_usd: float = 1.0  # all users together, per rolling 24 hours
    user_daily_ai_budget_usd: float = 0.2  # one user, per rolling 24 hours (about 30 scripts on Luna)
    # Spoken words per second for each TTS voice (not per language: a new voice needs its own number).
    # Measured with scripts/measure_speech_rate.py: the median of words / clip seconds over real clips.
    # Override with SPEECH_RATES='{"<voice>": 2.6}' after re-measuring.
    # 4 Dec: medians of 8 clips per voice from the RAG fixture renders, normalised to speaking rate 1.0.
    speech_rates: dict[str, float] = {
        "en-IN-Chirp3-HD-Charon": 2.84,
        "hi-IN-Chirp3-HD-Achernar": 2.79,
        "mr-IN-Chirp3-HD-Schedar": 2.43,
    }
    # "chain": research, story, script, visual and critic stages (v2). "single": one prompt (v1), for comparison.
    script_pipeline: str = "chain"
    # Where rendered MP4 files are written. Git-ignored; use object storage in production.
    media_dir: str = "media"
    # GCS bucket for finished MP4s. Empty means keep files locally (tests and offline dev).
    gcs_bucket: str = ""
    # Service account / ADC JSON for Google Cloud clients (TTS, Storage).
    google_application_credentials: str = ""
    google_cloud_project: str = ""

    @property
    def gemini_tts_keys(self) -> list[str]:
        return [k for k in (self.gemini_api_key, self.gemini_api_key2, self.gemini_api_key3) if k]

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origin.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    # Google client libraries read this from os.environ, not from backend/.env.
    for name in ("google_application_credentials", "google_cloud_project"):
        if value := getattr(settings, name):
            os.environ.setdefault(name.upper(), value)
    return settings
