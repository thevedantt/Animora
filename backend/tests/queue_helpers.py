"""Run the job queue inside a test, as the worker process would (app/worker.py)."""

import httpx

from app import worker
from app.main import app
from app.providers.llm.factory import get_llm_provider
from app.services import script_jobs


def drain() -> None:
    """Runs every queued job now. Script jobs use the fake LLM the test put on the app."""
    original = script_jobs.make_provider
    fake = app.dependency_overrides.get(get_llm_provider)
    if fake:
        script_jobs.make_provider = lambda user_id: fake()
    try:
        while worker.run_once():
            pass
    finally:
        script_jobs.make_provider = original


def generate(client, url: str, headers=None) -> httpx.Response:
    """POST {url} (…/script/generate), run the worker, and answer as the endpoint did before the queue:
    201 with the new script, or the job's error status with {"detail": message}."""
    queued = client.post(url, headers=headers)
    if queued.status_code != 202:
        return queued
    drain()
    base = url.rsplit("/generate", 1)[0]
    job = client.get(f"{base}/jobs/{queued.json()['id']}", headers=headers).json()
    if job["status"] == "failed":
        return httpx.Response(job["error_status"], json={"detail": job["error"]})
    return httpx.Response(201, json=client.get(base, headers=headers).json())


def make_video(client, url: str, headers=None) -> httpx.Response:
    """POST {url} (…/videos) and render it now."""
    created = client.post(url, headers=headers)
    drain()
    return created
