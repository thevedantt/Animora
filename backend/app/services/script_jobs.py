"""AI script generation as a queued job: the API answers at once, the worker (app/worker.py) writes the script.
A chain run takes about a minute, longer than proxies and browsers like to hold a request open."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.project import Project
from app.models.script_job import ScriptJob
from app.pipeline.chain import TopicRefused
from app.providers.llm.base import LLMError
from app.providers.llm.factory import build_llm_provider
from app.services import limits
from app.services import scripts as script_service
from app.services import template_scripts
from app.video_templates import ScriptValidationError

logger = logging.getLogger(__name__)
ERROR_MAX_CHARS = 500
make_provider = build_llm_provider  # tests swap in a fake


def create(db: Session, project: Project) -> ScriptJob:
    """A new job, or the project's job already waiting or running: a double click doesn't pay for two scripts.
    A new job counts against the owner's "generate" limit (limits.RateLimited past it)."""
    busy = db.scalars(select(ScriptJob).where(ScriptJob.project_id == project.id,
                                              ScriptJob.status.in_(["queued", "running"]))).first()
    if busy:
        return busy
    limits.hit(db, project.owner_id, "generate")
    job = ScriptJob(project_id=project.id)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def get(db: Session, project_id: uuid.UUID, job_id: uuid.UUID) -> ScriptJob | None:
    return db.scalars(select(ScriptJob).where(ScriptJob.id == job_id, ScriptJob.project_id == project_id)).first()


def _error(exc: Exception) -> tuple[int, str]:
    """The HTTP status and message the old synchronous endpoint gave for each failure."""
    if isinstance(exc, (script_service.MissingTopicError, template_scripts.UnknownTemplateError, TopicRefused)):
        return 422, str(exc)
    if isinstance(exc, ScriptValidationError):
        return 502, "The AI script did not fit the template. Please try again."
    if isinstance(exc, LLMError):
        return exc.status_code, exc.message
    return 500, "Something went wrong while writing the script. Please try again."


def run(job_id: uuid.UUID) -> None:
    """Writes the script for one claimed job. Every failure is stored on the job, never raised."""
    db = SessionLocal()
    try:
        job = db.get(ScriptJob, job_id)
        project = db.get(Project, job.project_id)
        provider = make_provider(project.owner_id)
        if project.template_id:
            version = template_scripts.generate_template_script(db, provider, project)
        else:
            version = script_service.generate_script(db, provider, project)
        job.script_version_id = version.id
        job.status = "done"
        db.commit()
        logger.info("Script job %s done: version %s", job_id, version.version)
    except Exception as exc:
        known = _error(exc)[0] != 500  # expected failures need no traceback
        (logger.warning if known else logger.exception)("Script job %s failed: %s", job_id, exc)
        db.rollback()
        job = db.get(ScriptJob, job_id)
        if job is not None:
            job.error_status, message = _error(exc)
            job.error = message[:ERROR_MAX_CHARS]
            job.status = "failed"
            db.commit()
    finally:
        db.close()
