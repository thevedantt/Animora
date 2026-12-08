import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.auth_helpers import auth_header, make_token

client = TestClient(app)
PROJECTS = "/api/v1/projects"


def new_user_headers() -> dict:
    """Each call is a different signed-in user, so tests don't see each other's data."""
    return auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))


def create(headers, **overrides):
    body = {"title": "How LLMs work", "topic": "Explain transformers simply"}
    body.update(overrides)
    return client.post(PROJECTS, json=body, headers=headers)


# --- create -----------------------------------------------------------------

def test_create_project_uses_defaults():
    headers = new_user_headers()

    response = create(headers)

    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "How LLMs work"
    assert body["status"] == "draft"
    assert body["language"] == "en"
    assert body["duration_seconds"] == 90
    assert body["aspect_ratio"] == "16:9"
    assert body["visual_style"] == "clean"
    assert body["audience"] == "general"
    assert body["explanation_level"] == "beginner"


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_create_project_accepts_supported_languages(language):
    response = create(new_user_headers(), language=language)

    assert response.status_code == 201
    assert response.json()["language"] == language


@pytest.mark.parametrize("duration", [30, 180])
def test_create_project_accepts_duration_limits(duration):
    response = create(new_user_headers(), duration_seconds=duration)

    assert response.status_code == 201


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": ""},
        {"title": "x" * 121},
        {"topic": "x" * 2001},
        {"duration_seconds": 29},
        {"duration_seconds": 181},
        {"language": "fr"},
        {"aspect_ratio": "9:16"},
        {"visual_style": "neon"},
        {"audience": "everyone"},
        {"unknown_field": "nope"},
    ],
)
def test_create_project_rejects_invalid_input(overrides):
    response = create(new_user_headers(), **overrides)

    assert response.status_code == 422


def test_create_project_requires_sign_in():
    response = client.post(PROJECTS, json={"title": "No auth"})

    assert response.status_code == 401


# --- read and list ----------------------------------------------------------

def test_list_and_get_return_created_project():
    headers = new_user_headers()
    project_id = create(headers).json()["id"]

    listing = client.get(PROJECTS, headers=headers)
    single = client.get(f"{PROJECTS}/{project_id}", headers=headers)

    assert listing.status_code == 200
    assert [p["id"] for p in listing.json()] == [project_id]
    assert single.status_code == 200
    assert single.json()["id"] == project_id


def test_get_unknown_project_returns_404():
    response = client.get(f"{PROJECTS}/{uuid.uuid4()}", headers=new_user_headers())

    assert response.status_code == 404


def test_list_requires_sign_in():
    assert client.get(PROJECTS).status_code == 401


# --- update -----------------------------------------------------------------

def test_patch_renames_and_changes_settings_only_for_sent_fields():
    headers = new_user_headers()
    project = create(headers).json()

    response = client.patch(
        f"{PROJECTS}/{project['id']}",
        json={"title": "Renamed", "language": "hi"},
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Renamed"
    assert body["language"] == "hi"
    assert body["topic"] == project["topic"]  # untouched
    assert body["duration_seconds"] == project["duration_seconds"]  # untouched


def test_patch_rejects_invalid_values():
    headers = new_user_headers()
    project_id = create(headers).json()["id"]

    response = client.patch(
        f"{PROJECTS}/{project_id}", json={"duration_seconds": 500}, headers=headers
    )

    assert response.status_code == 422


def test_archived_projects_hidden_from_default_list():
    headers = new_user_headers()
    project_id = create(headers).json()["id"]

    client.patch(f"{PROJECTS}/{project_id}", json={"status": "archived"}, headers=headers)

    default_list = client.get(PROJECTS, headers=headers).json()
    full_list = client.get(f"{PROJECTS}?include_archived=true", headers=headers).json()
    assert project_id not in [p["id"] for p in default_list]
    assert project_id in [p["id"] for p in full_list]


# --- delete -----------------------------------------------------------------

def test_delete_removes_project():
    headers = new_user_headers()
    project_id = create(headers).json()["id"]

    deleted = client.delete(f"{PROJECTS}/{project_id}", headers=headers)
    after = client.get(f"{PROJECTS}/{project_id}", headers=headers)

    assert deleted.status_code == 204
    assert after.status_code == 404


# --- ownership (no cross-user access) ---------------------------------------

def test_other_users_cannot_read_update_or_delete_project():
    owner = new_user_headers()
    intruder = new_user_headers()
    project_id = create(owner).json()["id"]

    assert client.get(f"{PROJECTS}/{project_id}", headers=intruder).status_code == 404
    assert (
        client.patch(f"{PROJECTS}/{project_id}", json={"title": "Hacked"}, headers=intruder).status_code
        == 404
    )
    assert client.delete(f"{PROJECTS}/{project_id}", headers=intruder).status_code == 404

    # The owner's project is still intact.
    still_there = client.get(f"{PROJECTS}/{project_id}", headers=owner).json()
    assert still_there["title"] == "How LLMs work"


def test_other_users_projects_not_in_list():
    owner = new_user_headers()
    intruder = new_user_headers()
    project_id = create(owner).json()["id"]

    intruder_list = client.get(PROJECTS, headers=intruder).json()

    assert project_id not in [p["id"] for p in intruder_list]


def test_cors_preflight_allows_project_write_methods():
    # The browser asks permission before PATCH/DELETE; without this, edits fail silently in the UI.
    response = client.options(
        f"{PROJECTS}/{uuid.uuid4()}",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    allowed = response.headers.get("access-control-allow-methods", "")
    assert "PATCH" in allowed
    assert "DELETE" in allowed


def test_voice_is_chosen_at_creation_and_previewed_without_a_project(monkeypatch):
    from app.services import narration
    headers = auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))
    created = client.post("/api/v1/projects", json={"title": "T", "topic": "x", "language": "hinglish", "voice": "Puck"},
                          headers=headers).json()
    assert created["voice"] == "Puck" and created["language"] == "hinglish"
    spoken = []
    monkeypatch.setattr(narration, "synthesize", lambda text, language, voice=None, **_: spoken.append((language, voice)) or b"mp3")
    response = client.post("/api/v1/projects/voice/preview", json={"voice": "Kore", "language": "hinglish"}, headers=headers)
    assert response.status_code == 200 and response.content == b"mp3"
    assert spoken == [("hinglish", "Kore")]
