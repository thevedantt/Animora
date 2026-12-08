"""The worker: runs queued script generations and video renders, one at a time, until stopped.

    uv run python -m app.worker

Run as many as the machine has cores for rendering; they share the queue in Postgres (app/services/jobs.py).
Ctrl+C or SIGTERM lets the current job finish first."""

import logging
import signal
import time
from pathlib import Path

from app.main import request_id  # also sets up logging and puts every model on the metadata
from app.db.session import SessionLocal
from app.models.script_job import ScriptJob
from app.models.video_job import VideoJob
from app.core.config import get_settings
from app.services import cache, jobs, limits, script_jobs
from app.services import videos as video_service

logger = logging.getLogger("app.worker")
POLL_SECONDS = 1.0
_stopping = False


def run_once() -> bool:
    """Runs one job if there is one. Scripts first: a person is waiting on the screen for those."""
    for model, running, run in ((ScriptJob, "running", script_jobs.run),
                                (VideoJob, "rendering", video_service.run_video_job)):
        with SessionLocal() as db:
            job = jobs.claim(db, model, running)
        if job:
            token = request_id.set(f"job-{str(job.id)[:8]}")  # every log line of this job carries its id
            try:
                run(job.id)
            finally:
                request_id.reset(token)
            return True
    return False


# media/ folders of reusable files, and how many days an unused file is kept. Caches are touched when reused,
# so only files nobody needed for that long go. Finished videos (media/<job id>/) are never touched here.
PRUNE_DAYS = {"generations": 14, "segment-cache": 14, "tts-cache": 30}


def prune_files() -> int:
    media = Path(get_settings().media_dir)
    removed = 0
    for folder, days in PRUNE_DAYS.items():
        cutoff = time.time() - 86400 * days
        for path in sorted((media / folder).rglob("*"), reverse=True):  # files before their folders
            try:
                if path.is_file() and path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
                elif path.is_dir() and not any(path.iterdir()):
                    path.rmdir()  # an emptied generation run
            except OSError:  # another worker removed it first
                pass
    return removed


def housekeeping() -> None:
    logger.info("Purged %s expired cache entries, %s old rate-limit rows, %s unused media files",
                cache.purge(), limits.purge_slots(), prune_files())


def _stop(*_):
    global _stopping
    _stopping = True
    logger.info("Worker stopping after the current job")


def main() -> None:
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    logger.info("Worker started")
    next_purge = 0.0
    while not _stopping:
        try:
            if time.monotonic() > next_purge:  # housekeeping, hourly
                housekeeping()
                next_purge = time.monotonic() + 3600
            if not run_once():
                time.sleep(POLL_SECONDS)
        except Exception:  # the database went away: wait and carry on
            logger.exception("Worker loop error")
            time.sleep(5)


if __name__ == "__main__":
    main()
