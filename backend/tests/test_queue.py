"""The job queue under concurrency: many workers claiming at once never take the same job."""

import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import update

from app.db.session import SessionLocal
from app.models.project import Project
from app.models.script_job import ScriptJob
from app.models.user import User
from app.services import jobs


def test_parallel_workers_split_the_jobs_without_overlap():
    with SessionLocal() as db:
        # Start from an empty queue: other tests may have left jobs waiting.
        db.execute(update(ScriptJob).where(ScriptJob.status == "queued").values(status="failed"))
        user = User(clerk_user_id=f"user_{uuid.uuid4().hex}")
        db.add(user)
        db.flush()
        project = Project(owner_id=user.id, title="Queue", topic="t", audience="general", explanation_level="beginner",
                          duration_seconds=60, language="en", aspect_ratio="16:9", visual_style="clean")
        db.add(project)
        db.flush()
        made = {uuid.uuid4() for _ in range(30)}
        db.add_all(ScriptJob(id=job_id, project_id=project.id) for job_id in made)
        db.commit()

    def worker(_):
        taken = []
        with SessionLocal() as db:
            while (job := jobs.claim(db, ScriptJob, "running")) is not None:
                taken.append(job.id)
        return taken

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(worker, range(6)))
    claimed = [job_id for taken in results for job_id in taken]
    assert sorted(claimed) == sorted(made)  # every job once, none twice
    assert sum(1 for taken in results if taken) > 1  # and the work was actually shared
