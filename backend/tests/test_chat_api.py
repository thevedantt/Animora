"""The chat endpoints with the database: versions, undo/redo, conflicts and limits. Needs the test Postgres."""

import json
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.providers.llm.factory import get_llm_provider
from app.services import chat
from tests.queue_helpers import generate, make_video  # noqa: F401
from tests.auth_helpers import auth_header, make_token
from tests.fake_tts import no_real_tts  # noqa: F401
from tests.test_chat import Scripted, reply
from tests.test_script_edits import script

client = TestClient(app)
PROJECTS = "/api/v1/projects"


def project_with_script():
    headers = auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))
    project = client.post(PROJECTS, json={"title": "RAG", "topic": "How RAG works", "template_id": "template2"},
                          headers=headers).json()
    content = script()
    app.dependency_overrides[get_llm_provider] = lambda: Scripted(content)
    try:
        version = generate(client, f"{PROJECTS}/{project['id']}/script/generate", headers=headers).json()
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)
    return headers, project["id"], version


def say(headers, pid, base, message, *replies):
    app.dependency_overrides[get_llm_provider] = lambda: Scripted(*replies)
    try:
        return client.post(f"{PROJECTS}/{pid}/chat", json={"mode": "script", "message": message, "base_version_id": base}, headers=headers)
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)


def scene_ids(version):
    return [sc["id"] for sc in version["content"]["scenes"]]


def test_17_undo_undo_redo_and_a_new_edit_branches():
    headers, pid, v1 = project_with_script()
    sid = scene_ids(v1)[-1]
    v2 = say(headers, pid, v1["id"], "reword scene 7", reply([{"op": "edit", "id": sid, "narration": "Check first, then talk."}])).json()
    v3 = say(headers, pid, v2["version_id"], "reword scene 7", reply([{"op": "edit", "id": sid, "narration": "Look it up, then answer."}])).json()
    assert v3["status"] == "applied"
    assert client.post(f"{PROJECTS}/{pid}/script/undo", headers=headers).json()["id"] == v2["version_id"]
    assert client.post(f"{PROJECTS}/{pid}/script/undo", headers=headers).json()["id"] == v1["id"]
    assert client.post(f"{PROJECTS}/{pid}/script/redo", headers=headers).json()["id"] == v2["version_id"]
    assert client.get(f"{PROJECTS}/{pid}/script", headers=headers).json()["id"] == v2["version_id"]
    v4 = say(headers, pid, v2["version_id"], "reword scene 7", reply([{"op": "edit", "id": sid, "narration": "A new branch."}])).json()
    client.post(f"{PROJECTS}/{pid}/script/undo", headers=headers)
    assert client.post(f"{PROJECTS}/{pid}/script/redo", headers=headers).json()["id"] == v4["version_id"]  # not v3
    state = client.get(f"{PROJECTS}/{pid}/chat", headers=headers).json()
    assert state["can_undo"] and not state["can_redo"] and len(state["messages"]) == 6


def test_18_a_stale_base_version_is_409_and_changes_nothing():
    headers, pid, v1 = project_with_script()
    sid = scene_ids(v1)[-1]
    say(headers, pid, v1["id"], "reword scene 7", reply([{"op": "edit", "id": sid, "narration": "Check first, then talk."}]))
    stale = say(headers, pid, v1["id"], "reword scene 7", reply([{"op": "edit", "id": sid, "narration": "Never applied."}]))
    assert stale.status_code == 409
    assert "Never applied" not in str(client.get(f"{PROJECTS}/{pid}/script", headers=headers).json())


def test_16_confirm_applies_a_pending_proposal_and_a_stale_confirm_is_409():
    headers, pid, v1 = project_with_script()
    pending = say(headers, pid, v1["id"], "make it 90 seconds",
                  reply([{"op": "settings", "duration_seconds": 90}], scope="global")).json()
    assert pending["status"] == "pending" and pending["version_id"] is None
    url = f"{PROJECTS}/{pid}/chat/{pending['message_id']}/confirm"
    done = client.post(url, json={"base_version_id": v1["id"]}, headers=headers).json()
    assert done["status"] == "applied"
    assert client.get(f"{PROJECTS}/{pid}", headers=headers).json()["duration_seconds"] == 90

    pending = say(headers, pid, done["version_id"], "make it 30 seconds",
                  reply([{"op": "settings", "duration_seconds": 30}], scope="global")).json()
    client.post(f"{PROJECTS}/{pid}/script/undo", headers=headers)
    stale = client.post(f"{PROJECTS}/{pid}/chat/{pending['message_id']}/confirm",
                        json={"base_version_id": done["version_id"]}, headers=headers)
    assert stale.status_code == 409


def test_20_limits_and_ownership(monkeypatch):
    headers, pid, v1 = project_with_script()
    too_long = client.post(f"{PROJECTS}/{pid}/chat", json={"message": "x" * 1001, "base_version_id": v1["id"]},
                           headers=headers)
    assert too_long.status_code == 422
    other = auth_header(make_token(sub=f"user_{uuid.uuid4().hex}"))
    assert say(other, pid, v1["id"], "hi", reply([])).status_code == 404
    monkeypatch.setattr(chat, "MESSAGES_PER_HOUR", 1)
    question = reply([], question="Which scene?")
    assert say(headers, pid, v1["id"], "change that", question).status_code == 200
    assert say(headers, pid, v1["id"], "change that", question).status_code == 429


class Streaming(Scripted):
    def stream_text(self, prompt, thinking=None):
        self.prompts.append(prompt)
        yield "Script mode can do that. "
        yield "Switch to it and ask again."


def general(headers, pid, message, provider):
    app.dependency_overrides[get_llm_provider] = lambda: provider
    try:
        return client.post(f"{PROJECTS}/{pid}/chat", json={"mode": "general", "message": message}, headers=headers)
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)


def test_extra_1_general_never_creates_a_version_and_offers_the_chip():
    headers, pid, v1 = project_with_script()
    provider = Streaming()
    response = general(headers, pid, "change scene 3 to be funnier", provider)
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert events[-1]["type"] == "done" and events[-1]["suggest_script"] is True
    assert "".join(e.get("text", "") for e in events).startswith("Script mode")
    assert client.get(f"{PROJECTS}/{pid}/script", headers=headers).json()["id"] == v1["id"]
    assert len(provider.prompts) == 1


def test_extra_2_switching_to_script_carries_the_summary():
    headers, pid, v1 = project_with_script()
    general(headers, pid, "what angle should I use?", Streaming())
    sid = v1["content"]["scenes"][-1]["id"]
    provider = Scripted({"summary": "Angle: UPI as three quick hops."},
                        reply([{"op": "edit", "id": sid, "narration": "Three hops and done."}]))
    app.dependency_overrides[get_llm_provider] = lambda: provider
    try:
        turn = client.post(f"{PROJECTS}/{pid}/chat", json={"mode": "script", "message": "reword scene 7",
                                                            "base_version_id": v1["id"]}, headers=headers).json()
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)
    assert turn["status"] == "applied" and "three quick hops" in provider.prompts[1]


def test_extra_5_the_rate_limit_counts_both_modes(monkeypatch):
    headers, pid, v1 = project_with_script()
    monkeypatch.setattr(chat, "MESSAGES_PER_HOUR", 1)
    assert general(headers, pid, "hi", Streaming()).status_code == 200
    assert say(headers, pid, v1["id"], "change that", reply([], question="Which?")).status_code == 429
