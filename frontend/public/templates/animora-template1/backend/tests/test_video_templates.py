import json
import shutil
from pathlib import Path

import pytest

from app.video_templates import (
    ScriptValidationError,
    TemplateError,
    build_prompt,
    build_response_schema,
    load_all,
    load_template,
    validate_script,
)

ROOT = Path(__file__).resolve().parents[2] / "templates"
T1 = ROOT / "template1"


@pytest.fixture(scope="module")
def t1():
    return load_template(T1)


@pytest.fixture(scope="module")
def sample():
    return json.loads((T1 / "sample-content.json").read_text())


def test_template1_loads(t1):
    assert t1.id == "template1"
    assert list(t1.scenes) == ["cover", "point", "stat", "outro"]
    names = [s.name for s in t1.slots("cover")]
    assert names == ["headline", "visual", "caption", "captionHighlight"]


def test_load_all_finds_template1():
    assert "template1" in load_all(ROOT)


def test_sample_content_is_valid(t1, sample):
    clean, warnings = validate_script(t1, sample)
    assert warnings == []
    assert clean["templateId"] == "template1"
    assert len(clean["scenes"]) == 5


def test_schema_and_prompt_cover_every_slot(t1):
    schema = build_response_schema(t1)
    props = schema["properties"]["scenes"]["items"]["properties"]
    assert props["type"]["enum"] == ["cover", "point", "stat", "outro"]
    for slot in ("headline", "visual", "caption", "captionHighlight", "tag", "body", "number", "label", "source"):
        assert slot in props["slots"]["properties"]
    prompt = build_prompt(t1, "black holes")
    assert "black holes" in prompt and "max 22 chars" in prompt and "first scene must be 'cover'" in prompt


def test_long_text_is_trimmed_at_a_word(t1, sample):
    data = json.loads(json.dumps(sample))
    data["scenes"][1]["slots"]["headline"] = "word " * 30
    clean, warnings = validate_script(t1, data)
    assert len(clean["scenes"][1]["slots"]["headline"]) <= 48
    assert not clean["scenes"][1]["slots"]["headline"].endswith(" ")
    assert any("trimmed" in w for w in warnings)


def test_highlight_not_in_caption_is_dropped(t1, sample):
    data = json.loads(json.dumps(sample))
    data["scenes"][0]["slots"]["captionHighlight"] = "something else"
    clean, warnings = validate_script(t1, data)
    assert "captionHighlight" not in clean["scenes"][0]["slots"]


def test_missing_slot_and_wrong_order_are_errors(t1, sample):
    data = json.loads(json.dumps(sample))
    del data["scenes"][2]["slots"]["number"]
    data["scenes"] = data["scenes"][1:]  # no cover first
    with pytest.raises(ScriptValidationError) as e:
        validate_script(t1, data)
    msg = str(e.value)
    assert "missing 'number'" in msg and "first scene must be 'cover'" in msg


def test_broken_pack_reports_problems(tmp_path):
    bad = tmp_path / "template1"
    shutil.copytree(T1, bad)
    scene = json.loads((bad / "scenes/cover.json").read_text())
    scene["layers"][0]["src"] = "backgrounds/missing.svg"
    scene["layers"][2]["box"] = [0, 0, 5000, 100]
    (bad / "scenes/cover.json").write_text(json.dumps(scene))
    with pytest.raises(TemplateError) as e:
        load_template(bad)
    text = " ".join(e.value.problems)
    assert "missing.svg" in text and "outside" in text
    assert load_all(tmp_path) == {}  # skipped, not crashed
