"""Rate limits and the AI budget, against the real test database (they are shared across processes)."""

import uuid

import pytest

from app.db.session import SessionLocal
from app.models.user import User
from app.providers.llm.base import LLMUnavailableError
from app.providers.llm.openrouter import RoutedProvider
from app.services import limits


def new_user(db) -> uuid.UUID:
    user = User(clerk_user_id=f"user_{uuid.uuid4().hex}")
    db.add(user)
    db.commit()
    return user.id


def test_a_limit_stops_the_action_and_says_when_to_come_back(monkeypatch):
    monkeypatch.setitem(limits.LIMITS, "render", [(2, limits.HOUR)])
    with SessionLocal() as db:
        me, other = new_user(db), new_user(db)
        limits.hit(db, me, "render")
        limits.hit(db, me, "render")
        with pytest.raises(limits.RateLimited) as caught:
            limits.hit(db, me, "render")
        assert 3500 <= caught.value.retry_after <= 3601 and "2 per hour" in str(caught.value)
        limits.hit(db, other, "render")  # per user
        limits.hit(db, me, "generate")  # per action


class Paid:
    last_model_used, last_usage, last_cost = "", {}, 0.05

    def __init__(self):
        self.calls = []

    def generate_json(self, prompt, schema, thinking=None, model=""):
        self.calls.append(model)
        return {"from": model}


class Free:
    model, last_model_used, last_usage = "gemini-x", "gemini-x", {}

    def generate_json(self, prompt, schema, thinking=None, models=None):
        return {"from": models[0]}


def test_paid_models_stop_at_the_daily_budget_and_free_ones_answer(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("USER_DAILY_AI_BUDGET_USD", "0.08")
    monkeypatch.setenv("DAILY_AI_BUDGET_USD", "1000")
    get_settings.cache_clear()
    try:
        with SessionLocal() as db:
            me = new_user(db)
        paid = Paid()
        provider = RoutedProvider(Free(), paid, ["openai/luna", "gemini-x"], user_id=me)
        assert provider.generate_json("p", {}) == {"from": "openai/luna"}  # spends 0.05
        assert provider.generate_json("p", {}) == {"from": "openai/luna"}  # 0.05 < 0.08: allowed, now 0.10
        assert provider.generate_json("p", {}) == {"from": "gemini-x"}  # over budget: the free model answers
        assert paid.calls == ["openai/luna", "openai/luna"]
        with SessionLocal() as db:
            assert limits.spent_today(db, me) == pytest.approx(0.10)
        with pytest.raises(LLMUnavailableError):
            RoutedProvider(Free(), paid, ["openai/luna"], user_id=me).generate_json("p", {})  # nothing free to fall back to
    finally:
        get_settings.cache_clear()


def test_per_minute_slots_are_shared_by_every_process():
    # Two providers stand in for two processes: they share one quota through Postgres.
    import uuid as _uuid

    from app.providers.llm.gemini import SharedState
    model = f"test-model-{_uuid.uuid4().hex[:8]}"
    a, b = SharedState(), SharedState()
    assert a.take_slot(model, 2) == 0
    assert b.take_slot(model, 2) == 0
    assert 1 <= a.take_slot(model, 2) <= 61  # third request in the minute must wait, whichever process asks


def test_a_benched_model_is_skipped_by_every_process_until_cleared():
    import uuid as _uuid

    from app.providers.llm.gemini import SharedState
    model = f"test-model-{_uuid.uuid4().hex[:8]}"
    SharedState().bench(model, 300)
    assert SharedState().benched([model, "other"]) == {model}
    SharedState().clear(model)
    assert SharedState().benched([model]) == set()


def test_worker_prunes_unused_media_files_but_not_videos(monkeypatch, tmp_path):
    import os
    import time

    from app import worker
    from app.core.config import get_settings
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    get_settings.cache_clear()
    old, fresh = tmp_path / "segment-cache" / "old.mp4", tmp_path / "segment-cache" / "fresh.mp4"
    run = tmp_path / "generations" / "p1" / "run" / "brief.json"
    video = tmp_path / "job1" / "video.mp4"
    for f in (old, fresh, run, video):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    month_ago = time.time() - 31 * 86400
    for f in (old, run, video):
        os.utime(f, (month_ago, month_ago))
    try:
        assert worker.prune_files() == 2
    finally:
        get_settings.cache_clear()
    assert fresh.exists() and video.exists()
    assert not old.exists() and not (tmp_path / "generations" / "p1").exists()
