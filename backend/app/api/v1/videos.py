import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi import Response
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.video import VideoJobRead
from app.services import projects as project_service
from app.services import scripts as script_service
from app.services import limits, storage, subtitles
from app.services import videos as video_service

router = APIRouter(prefix="/projects/{project_id}/videos", tags=["videos"])


def _owned_project(db: Session, user: User, project_id: uuid.UUID):
    project = project_service.get_project(db, user.id, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


def _owned_job(db: Session, user: User, project_id: uuid.UUID, job_id: uuid.UUID):
    _owned_project(db, user, project_id)
    job = video_service.get_video_job(db, project_id, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    return job


@router.get("", response_model=list[VideoJobRead])
def list_videos(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_project(db, user, project_id)
    return video_service.list_video_jobs(db, project_id)


@router.post("", response_model=VideoJobRead, status_code=status.HTTP_202_ACCEPTED)
def create_video(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _owned_project(db, user, project_id)
    script = script_service.latest_script(db, project_id)
    if script is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Generate a script first")
    limits.hit(db, user.id, "render")
    return video_service.create_video_job(db, project, script)  # the worker renders it (app/worker.py)


@router.get("/{job_id}", response_model=VideoJobRead)
def get_video(
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _owned_job(db, user, project_id, job_id)


@router.get("/{job_id}/file")
def download_video(
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _owned_job(db, user, project_id, job_id)
    if job.status != "done" or not job.output_path:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Video is not ready")
    # A finished video never changes: the browser may keep it (private: it is this user's).
    headers = {"Content-Disposition": f'attachment; filename="{job.id}.mp4"',
               "Cache-Control": "private, max-age=31536000, immutable"}
    if not job.output_path.startswith("gs://"):
        return FileResponse(job.output_path, media_type="video/mp4", headers=headers)  # streamed, with range requests
    url = storage.signed_url(job.output_path)
    if url:
        return RedirectResponse(url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    return Response(content=storage.read_video(job.output_path), media_type="video/mp4", headers=headers)


@router.get("/{job_id}/subtitles.{fmt}")
def download_subtitles(
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    fmt: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The video's captions as an .srt or .vtt file, for uploading next to the MP4 (YouTube, LinkedIn)."""
    if fmt not in ("srt", "vtt"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Use .srt or .vtt")
    job = _owned_job(db, user, project_id, job_id)
    if job.status != "done" or not job.captions:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Subtitles are made with the video; render it again.")
    body = subtitles.srt(job.captions) if fmt == "srt" else subtitles.vtt(job.captions)
    return Response(content=body, media_type="text/vtt" if fmt == "vtt" else "application/x-subrip",
                    headers={"Content-Disposition": f'attachment; filename="{job.id}.{fmt}"'})
