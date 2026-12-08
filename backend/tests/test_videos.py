import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func as sa_func
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app
from app.models.script_version import ScriptVersion
from app.models.video_job import VideoJob
from app.services import storage
from app.services import videos as video_service
from tests.queue_helpers import generate, make_video  # noqa: F401
from tests.auth_helpers import auth_header, make_token

client = TestClient(app)
PROJECTS = "/api/v1/projects"

PROJECT = {
    "title": "Vaccines",
    "topic": "How vaccines work",
    "language": "en",
    "duration_seconds": 60,
    "audience": "general",
    "explanation_level": "beginner",
}
CONTENT = {
    "title": "Vaccines",
    "sections": [{"title": "Threat", "narration": "A virus enters.", "on_screen_points": ["Virus"]}],
}


@pytest.fixture
def media_dir(tmp_path, monkeypatch):
    # Local storage only: an empty bucket stops the tests from uploading to the real GCS bucket.
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("GCS_BUCKET", "")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def new_user_headers():
    return auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))


def project_with_script(headers) -> str:
    project_id = client.post(PROJECTS, json=PROJECT, headers=headers).json()["id"]
    with SessionLocal() as db:
        db.add(ScriptVersion(project_id=uuid.UUID(project_id), version=1, content=CONTENT, model="test"))
        db.commit()
    return project_id


def test_create_without_script_is_rejected():
    headers = new_user_headers()
    project_id = client.post(PROJECTS, json=PROJECT, headers=headers).json()["id"]
    response = make_video(client, f"{PROJECTS}/{project_id}/videos", headers=headers)
    assert response.status_code == 409


def test_video_renders_in_background_and_downloads(media_dir):
    headers = new_user_headers()
    project_id = project_with_script(headers)

    created = make_video(client, f"{PROJECTS}/{project_id}/videos", headers=headers)
    assert created.status_code == 202
    job_id = created.json()["id"]

    # TestClient runs background tasks before returning, so the render has finished here.
    job = client.get(f"{PROJECTS}/{project_id}/videos/{job_id}", headers=headers).json()
    assert job["status"] == "done"
    assert job["error"] is None

    file = client.get(f"{PROJECTS}/{project_id}/videos/{job_id}/file", headers=headers)
    assert file.status_code == 200
    assert file.headers["content-type"] == "video/mp4"
    assert len(file.content) > 1000


def test_failed_render_is_stored_on_the_job(media_dir, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("renderer exploded")

    monkeypatch.setattr(video_service, "render_plan", boom)
    headers = new_user_headers()
    project_id = project_with_script(headers)

    job_id = make_video(client, f"{PROJECTS}/{project_id}/videos", headers=headers).json()["id"]
    job = client.get(f"{PROJECTS}/{project_id}/videos/{job_id}", headers=headers).json()
    assert job["status"] == "failed"
    assert "renderer exploded" in job["error"]

    file = client.get(f"{PROJECTS}/{project_id}/videos/{job_id}/file", headers=headers)
    assert file.status_code == 409


def test_other_user_cannot_see_or_download_a_video(media_dir):
    owner = new_user_headers()
    project_id = project_with_script(owner)
    job_id = make_video(client, f"{PROJECTS}/{project_id}/videos", headers=owner).json()["id"]

    intruder = new_user_headers()
    assert client.get(f"{PROJECTS}/{project_id}/videos/{job_id}", headers=intruder).status_code == 404
    assert client.get(f"{PROJECTS}/{project_id}/videos/{job_id}/file", headers=intruder).status_code == 404


def test_list_returns_the_projects_videos_only_to_owner(media_dir):
    owner = new_user_headers()
    project_id = project_with_script(owner)
    job_id = make_video(client, f"{PROJECTS}/{project_id}/videos", headers=owner).json()["id"]

    listed = client.get(f"{PROJECTS}/{project_id}/videos", headers=owner)
    assert listed.status_code == 200
    assert [j["id"] for j in listed.json()] == [job_id]

    intruder = new_user_headers()
    assert client.get(f"{PROJECTS}/{project_id}/videos", headers=intruder).status_code == 404


def test_deleting_project_removes_its_mp4_folders(media_dir):
    headers = new_user_headers()
    project_id = project_with_script(headers)
    job_id = make_video(client, f"{PROJECTS}/{project_id}/videos", headers=headers).json()["id"]
    assert (media_dir / job_id).exists()

    assert client.delete(f"{PROJECTS}/{project_id}", headers=headers).status_code == 204
    assert not (media_dir / job_id).exists()


def test_a_job_whose_worker_died_is_taken_again_then_failed(media_dir):
    from app.services import jobs

    headers = new_user_headers()
    project_id = project_with_script(headers)
    job_id = uuid.UUID(client.post(f"{PROJECTS}/{project_id}/videos", headers=headers).json()["id"])
    with SessionLocal() as db:
        claimed = jobs.claim(db, VideoJob, "rendering")
        assert claimed.id == job_id and claimed.attempts == 1
        assert jobs.claim(db, VideoJob, "rendering") is None  # a live claim is not taken twice

        # The worker died: its claim is older than the lease.
        db.execute(VideoJob.__table__.update().where(VideoJob.id == job_id)
                   .values(updated_at=sa_func.now() - jobs.LEASE - timedelta(minutes=1)))
        db.commit()
        assert jobs.claim(db, VideoJob, "rendering").attempts == 2

        db.execute(VideoJob.__table__.update().where(VideoJob.id == job_id)
                   .values(updated_at=sa_func.now() - jobs.LEASE - timedelta(minutes=1)))
        db.commit()
        assert jobs.claim(db, VideoJob, "rendering") is None  # two tries used: failed, not retried forever

    job = client.get(f"{PROJECTS}/{project_id}/videos/{job_id}", headers=headers).json()
    assert job["status"] == "failed" and "twice" in job["error"]

class FakeBlob:
    store: dict = {}

    def __init__(self, name):
        self.name = name

    def upload_from_filename(self, path, content_type=None):
        FakeBlob.store[self.name] = Path(path).read_bytes()

    def download_as_bytes(self):
        return FakeBlob.store[self.name]

    def delete(self):
        FakeBlob.store.pop(self.name)


class FakeBucket:
    def blob(self, name):
        return FakeBlob(name)


def test_gcs_storage_uploads_serves_and_deletes(media_dir, monkeypatch):
    FakeBlob.store.clear()
    monkeypatch.setenv("GCS_BUCKET", "fake-bucket")
    get_settings.cache_clear()
    monkeypatch.setattr(storage, "_bucket", lambda name: FakeBucket())
    headers = new_user_headers()
    project_id = project_with_script(headers)

    job = make_video(client, f"{PROJECTS}/{project_id}/videos", headers=headers).json()
    status = client.get(f"{PROJECTS}/{project_id}/videos/{job['id']}", headers=headers).json()
    assert status["status"] == "done"
    assert len(FakeBlob.store) == 1
    assert not (media_dir / job["id"]).exists()  # local copy removed after upload

    file = client.get(f"{PROJECTS}/{project_id}/videos/{job['id']}/file", headers=headers)
    assert file.content.startswith(b"") and len(file.content) > 1000

    assert client.delete(f"{PROJECTS}/{project_id}", headers=headers).status_code == 204
    assert FakeBlob.store == {}
