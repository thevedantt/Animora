import copy
import logging
import time
import shutil
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.project import Project
from app.models.script_version import ScriptVersion
from app.models.video_job import VideoJob
from app.schemas.script import GeneratedScript
from app.schemas.scene import ScenePlan
from app.services import segments, storage, subtitles
from app.services import narration
from app.services import generation_log
from app.services.render import render_plan, render_template_script
from app.services.scenes import build_scene_plan

logger = logging.getLogger(__name__)
ERROR_MAX_CHARS = 500


def create_video_job(db: Session, project: Project, script: ScriptVersion) -> VideoJob:
    job = VideoJob(project_id=project.id, script_version_id=script.id)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def list_video_jobs(db: Session, project_id: uuid.UUID) -> list[VideoJob]:
    return list(
        db.execute(
            select(VideoJob).where(VideoJob.project_id == project_id).order_by(VideoJob.created_at.desc())
        ).scalars()
    )


def remove_project_media(db: Session, project_id: uuid.UUID) -> None:
    """Delete the MP4 folders of a project. Call before the project row is deleted, while job ids still exist."""
    media_dir = Path(get_settings().media_dir)
    for job in list_video_jobs(db, project_id):
        shutil.rmtree(media_dir / str(job.id), ignore_errors=True)
        if job.output_path:
            storage.delete_video(job.output_path)


def get_video_job(db: Session, project_id: uuid.UUID, job_id: uuid.UUID) -> VideoJob | None:
    return db.execute(
        select(VideoJob).where(VideoJob.id == job_id, VideoJob.project_id == project_id)
    ).scalar_one_or_none()


def run_video_job(job_id: uuid.UUID) -> None:
    """Renders one job the worker claimed (app/worker.py). Every failure is stored on the job."""
    db = SessionLocal()
    try:
        job = db.get(VideoJob, job_id)
        script = db.get(ScriptVersion, job.script_version_id)
        job.status = "rendering"
        db.commit()

        output_dir = Path(get_settings().media_dir) / str(job.id)
        run_dir = generation_log.new_run_dir(job.project_id, f"video-{job.id}")
        logger.info("Video job %s: rendering script v%s, saving to %s", job_id, script.version, run_dir)
        started = time.monotonic()
        if "templateId" in script.content:  # template scripts are drawn by the Remotion renderer
            project = db.get(Project, job.project_id)
            audio_dir = output_dir / "audio"
            # Only AI scripts are held to the target length; a user's script is as long as its words.
            target = project.duration_seconds if script.origin == "ai" else None
            content = copy.deepcopy(script.content)
            content["userPronunciations"] = project.pronunciations or []  # the user's list beats lexicon and AI
            # The saved rate belongs to one voice and engine; another voice is measured again.
            spoken_by = f"{get_settings().tts_provider}:{project.voice}"
            if content.get("voicedBy") != spoken_by:
                content.pop("voiceRate", None)
            content["voice"] = project.voice
            content["soundEffects"] = project.sound_effects
            content = narration.narrate_template_script(content, project.language, audio_dir, target)
            spoken_by = f"{content['voiceEngine']}:{project.voice}"  # Chirp, if Gemini failed and it stood in
            if script.content.get("voiceRate") != content["voiceRate"] or script.content.get("voicedBy") != spoken_by:
                # later edits of this script reuse the rate (and the cached clips)
                script.content = {**script.content, "voiceRate": content["voiceRate"], "voicedBy": spoken_by}
                db.commit()
            logger.info("Video job %s: narration took %.1fs", job_id, time.monotonic() - started)
            generation_log.save(run_dir, "scenes.json", content)  # with audio paths, word timings and final durations
            step = time.monotonic()
            path = render_template_script(content, output_dir, "video", audio_dir)
            timing = segments.plan(content, audio_dir)
            job.captions = subtitles.cues(content, [f / timing.fps for f in timing.scene_starts])
            logger.info("Video job %s: render took %.1fs; file is %.1fs (planned %.1fs, target %ss)", job_id,
                        time.monotonic() - step, narration.audio_seconds(path), narration.video_seconds(content),
                        project.duration_seconds)
        else:
            plan: ScenePlan = build_scene_plan(GeneratedScript.model_validate(script.content))
            generation_log.save(run_dir, "scenes.json", plan.model_dump())
            path = render_plan(plan, output_dir, "video")

        job.output_path = storage.store_video(path, job.id)
        if job.output_path.startswith("gs://"):
            shutil.rmtree(output_dir, ignore_errors=True)  # the copy in GCS is the one we keep
        job.status = "done"
        db.commit()
        logger.info("Video job %s done in %.1fs: %s", job_id, time.monotonic() - started, job.output_path)
    except Exception as exc:  # any render failure is stored on the job, not raised into the request
        logger.exception("Video job %s failed", job_id)
        db.rollback()
        job = db.get(VideoJob, job_id)
        if job is not None:
            job.status = "failed"
            job.error = str(exc)[:ERROR_MAX_CHARS]
            db.commit()
    finally:
        db.close()
