from app.schemas.script import GeneratedScript, ScriptSection
from app.services.scenes import BULLET_MAX_CHARS, build_scene_plan


def _script(sections: list[ScriptSection]) -> GeneratedScript:
    return GeneratedScript(title="Vaccines", sections=sections)


def test_plan_has_title_card_then_one_scene_per_section():
    script = _script(
        [
            ScriptSection(title="Threat", narration="A virus enters.", on_screen_points=["Virus"]),
            ScriptSection(title="Memory", narration="Cells remember.", on_screen_points=["Memory"]),
        ]
    )
    plan = build_scene_plan(script)
    assert [s.kind for s in plan.scenes] == ["title", "bullets", "bullets"]
    assert plan.scenes[0].title == "Vaccines"
    assert plan.scenes[1].bullets == ["Virus"]


def test_section_without_points_uses_clipped_narration():
    long_narration = "word " * 100
    plan = build_scene_plan(
        _script([ScriptSection(title="Only", narration=long_narration, on_screen_points=[])])
    )
    bullet = plan.scenes[1].bullets[0]
    assert len(bullet) <= BULLET_MAX_CHARS
    assert bullet.endswith("…")


def test_long_points_are_clipped():
    points = ["x" * 300] * 5
    plan = build_scene_plan(
        _script([ScriptSection(title="Many", narration="n", on_screen_points=points)])
    )
    bullets = plan.scenes[1].bullets
    assert len(bullets) == 5
    assert all(len(b) <= BULLET_MAX_CHARS for b in bullets)


def test_blank_points_are_dropped():
    plan = build_scene_plan(
        _script([ScriptSection(title="Blank", narration="Real text.", on_screen_points=["  ", "Keep"])])
    )
    assert plan.scenes[1].bullets == ["Keep"]
