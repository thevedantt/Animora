import contextvars
import logging
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.chat import router as chat_router
from app.api.v1.health import router as health_router
from app.api.v1.library import router as library_router
from app.api.v1.me import router as me_router
from app.api.v1.projects import router as projects_router
from app.api.v1.scripts import router as scripts_router
from app.api.v1.videos import router as videos_router
from app.video_templates.router import router as templates_router
from app.core.config import get_settings
from app.services import limits

settings = get_settings()

# App logs go to the console and to media/logs/animora.log. Uvicorn keeps its own access logs.
_log_dir = Path(settings.media_dir) / "logs"
_log_dir.mkdir(parents=True, exist_ok=True)
# Every log line carries the id of the request (or job) it belongs to, so one user's problem can be followed
# across processes. The id comes from the proxy's X-Request-ID header or is made here, and is sent back.
request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


class _RequestId(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get()
        return True


_handlers: list[logging.Handler] = [logging.StreamHandler(), logging.FileHandler(_log_dir / "animora.log", encoding="utf-8")]
for _h in _handlers:
    _h.addFilter(_RequestId())
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s",
    handlers=_handlers,
    force=True,  # an imported library (Manim) installs its own root handler first; ours must win
)

if settings.sentry_dsn:  # error tracking: every unhandled exception, with its request, goes to Sentry
    import sentry_sdk

    sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.app_env, release=settings.app_version,
                    traces_sample_rate=0.05, send_default_pii=False)

app = FastAPI(title="Animora API", version=settings.app_version)
access_log = logging.getLogger("app.access")


@app.middleware("http")
async def tag_and_time(request: Request, call_next):
    rid = (request.headers.get("x-request-id") or uuid.uuid4().hex[:12])[:64]
    token = request_id.set(rid)
    started = time.perf_counter()
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        if not request.url.path.endswith("/health"):  # the load balancer asks every 10 s
            ms = (time.perf_counter() - started) * 1000
            (access_log.warning if ms > 5000 else access_log.info)(  # slow requests stand out
                "%s %s -> %s in %.0f ms", request.method, request.url.path, response.status_code, ms)
        return response
    finally:
        request_id.reset(token)

# Narrow CORS: only the configured frontend origin(s) may call the API from a browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],  # PUT: PDF/link source, pronunciation list
    allow_headers=["*"],
)



@app.exception_handler(limits.RateLimited)
def rate_limited(_request: Request, exc: limits.RateLimited) -> JSONResponse:
    return JSONResponse(status_code=429, content={"detail": str(exc)}, headers={"Retry-After": str(exc.retry_after)})


app.include_router(health_router, prefix="/api/v1")
app.include_router(me_router, prefix="/api/v1")
app.include_router(projects_router, prefix="/api/v1")
app.include_router(scripts_router, prefix="/api/v1")
app.include_router(chat_router, prefix="/api/v1")
app.include_router(videos_router, prefix="/api/v1")
app.include_router(library_router, prefix="/api/v1")
app.include_router(templates_router, prefix="/api/v1")
