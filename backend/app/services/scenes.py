from app.schemas.scene import BulletScene, ScenePlan, TitleScene
from app.schemas.script import GeneratedScript

BULLET_MAX_CHARS = 160


def _clip(text: str, limit: int = BULLET_MAX_CHARS) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def build_scene_plan(script: GeneratedScript) -> ScenePlan:
    """One title card, then one bullet scene per section.

    shortcut: sections without on-screen points fall back to a clipped narration line,
    upgrade when the template layer needs a dedicated body-text scene.
    """
    scenes: list = [TitleScene(kind="title", title=script.title)]
    for section in script.sections:
        points = [_clip(p) for p in section.on_screen_points if p.strip()]
        if not points:
            points = [_clip(section.narration)]
        scenes.append(BulletScene(kind="bullets", title=section.title, bullets=points[:5]))
    return ScenePlan(scenes=scenes)
