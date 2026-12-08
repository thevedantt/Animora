import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.providers.llm.factory import get_llm_provider
from tests.queue_helpers import generate, make_video  # noqa: F401
from tests.auth_helpers import auth_header, make_token
from tests.fake_tts import no_real_tts  # noqa: F401  (autouse-style fixture: stops real TTS calls)

client = TestClient(app)
PROJECTS = "/api/v1/projects"


class FakeJsonProvider:
    name = "fake"
    model = "fake-model"
    last_model_used = "fake-model"

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def generate_json(self, prompt, json_schema, thinking=None, models=None):
        self.prompts.append(prompt)
        return self.replies.pop(0)


def valid_reply(template_id="template1"):
    from app.video_templates import registry
    t = registry.get(template_id)
    scenes = []
    for name in t.manifest.scenes:
        slots = {}
        for s in t.slots(name):
            if s.kind == "choice":
                slots[s.name] = s.options[0]
            elif not s.optional:  # data visuals need real-looking data: numbers, years, places, arrows
                slots[s.name] = ("12" if s.name.endswith("Value") else "2020" if s.name.endswith("Date")
                                 else "1>2, 2>3" if s.name.endswith("Edges") else "Mumbai" if s.name.startswith("place") else "x")
        scenes.append({"type": name, "duration": t.scenes[name].duration.min, "narration": "Words.", "slots": slots})
    return {"title": "Vaccines", "scenes": scenes}


def test_template_project_generates_validated_script():
    headers = auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))
    project = client.post(PROJECTS, json={"title": "Vaccines", "topic": "How vaccines work", "template_id": "template1"}, headers=headers).json()
    fake = FakeJsonProvider([valid_reply()])
    app.dependency_overrides[get_llm_provider] = lambda: fake
    try:
        response = generate(client, f"{PROJECTS}/{project['id']}/script/generate", headers=headers)
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)
    assert response.status_code == 201
    assert response.json()["content"]["templateId"] == "template1"
    assert len(fake.prompts) == 1


def test_bad_template_reply_is_retried_once_with_the_problems():
    headers = auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))
    project = client.post(PROJECTS, json={"title": "Vaccines", "topic": "How vaccines work", "template_id": "template1"}, headers=headers).json()
    fake = FakeJsonProvider([{"title": "Vaccines", "scenes": []}, valid_reply()])
    app.dependency_overrides[get_llm_provider] = lambda: fake
    try:
        response = generate(client, f"{PROJECTS}/{project['id']}/script/generate", headers=headers)
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)
    assert response.status_code == 201
    assert len(fake.prompts) == 2
    assert "Fix these problems" in fake.prompts[1]


def test_two_bad_replies_return_502_and_save_nothing():
    headers = auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))
    project = client.post(PROJECTS, json={"title": "Vaccines", "topic": "How vaccines work", "template_id": "template1"}, headers=headers).json()
    fake = FakeJsonProvider([{"scenes": []}, {"scenes": []}])
    app.dependency_overrides[get_llm_provider] = lambda: fake
    try:
        response = generate(client, f"{PROJECTS}/{project['id']}/script/generate", headers=headers)
        assert response.status_code == 502
        assert client.get(f"{PROJECTS}/{project['id']}/script", headers=headers).status_code == 404
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)


def test_unknown_template_is_rejected_on_create():
    headers = auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))
    response = client.post(PROJECTS, json={"title": "X", "topic": "Y", "template_id": "nope"}, headers=headers)
    assert response.status_code == 422


def test_video_for_template_script_renders_with_remotion(monkeypatch, tmp_path, no_real_tts):
    # Regression: template scripts used to fail the job because Manim only understood generic scripts.
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("GCS_BUCKET", "")
    from app.core.config import get_settings
    get_settings.cache_clear()
    headers = auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))
    project = client.post(PROJECTS, json={"title": "Vaccines", "topic": "How vaccines work", "template_id": "template1"}, headers=headers).json()
    fake = FakeJsonProvider([valid_reply()])
    app.dependency_overrides[get_llm_provider] = lambda: fake
    try:
        generate(client, f"{PROJECTS}/{project['id']}/script/generate", headers=headers)
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)
    job = make_video(client, f"{PROJECTS}/{project['id']}/videos", headers=headers).json()
    status = client.get(f"{PROJECTS}/{project['id']}/videos/{job['id']}", headers=headers).json()
    get_settings.cache_clear()
    assert status["status"] == "done", status["error"]
    assert status["error"] is None
    mp4 = tmp_path / job["id"] / "video.mp4"
    assert mp4.exists() and mp4.stat().st_size > 10_000
