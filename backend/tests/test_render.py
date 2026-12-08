from app.schemas.scene import BulletScene, ScenePlan, TitleScene
from app.services.render import render_plan


def test_plan_renders_to_mp4(tmp_path):
    plan = ScenePlan(
        scenes=[
            TitleScene(kind="title", title="Vaccines"),
            BulletScene(kind="bullets", title="Threat", bullets=["A virus enters", "Cells react"]),
        ]
    )
    path = render_plan(plan, tmp_path, "test_plan")
    assert path.suffix == ".mp4"
    assert path.exists()
    assert path.stat().st_size > 1000
