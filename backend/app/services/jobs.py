"""The job queue: rows in Postgres, claimed with SELECT ... FOR UPDATE SKIP LOCKED, so any number of worker
processes (app/worker.py) can pull from the same tables without taking the same job twice. No Redis needed."""

from datetime import timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

# A claimed job whose row hasn't changed for this long belongs to a worker that died (crash, deploy): it is
# taken again. ponytail: no heartbeat, so a single job running longer than this would be started twice; the
# longest render (3 minutes of video) takes about 5 minutes. Add a heartbeat if renders get that long.
LEASE = timedelta(minutes=30)
MAX_ATTEMPTS = 2  # a job that killed its worker twice is failed, not retried forever


def claim(db: Session, model, running: str):
    """The oldest waiting job of model (VideoJob or ScriptJob), switched to `running` and committed; or None.
    A job whose worker died is taken again, up to MAX_ATTEMPTS."""
    while True:
        stale = and_(model.status == running, model.updated_at < func.now() - LEASE)
        job = db.scalars(
            select(model).where(or_(model.status == "queued", stale))
            .order_by(model.created_at).limit(1).with_for_update(skip_locked=True)
        ).first()
        if job is None:
            db.rollback()
            return None
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
            job.error = "This stopped twice before finishing. Please try again."
            db.commit()
            continue
        job.status = running
        job.attempts += 1
        db.commit()
        return job
