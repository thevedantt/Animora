from manim import DOWN, LEFT, UP, FadeOut, LaggedStart, Mobject, Scene, Text, VGroup, Write, config

from app.schemas.scene import BulletScene, ScenePlan, TitleScene

SCENE_PAUSE_SECONDS = 1.0


def _fit(mobject: Mobject, max_width: float) -> Mobject:
    # Shrink only when too wide; scale_to_fit_width would also blow short text up to full width.
    return mobject.scale_to_fit_width(max_width) if mobject.width > max_width else mobject


class PlanScene(Scene):
    """Plays a ScenePlan one scene after another, fitting text to the frame."""

    def __init__(self, plan: ScenePlan, **kwargs):
        self.plan = plan
        super().__init__(**kwargs)

    def construct(self):
        max_width = config.frame_width - 1.5
        for item in self.plan.scenes:
            if isinstance(item, TitleScene):
                title = _fit(Text(item.title, font_size=60), max_width)
                self.play(Write(title))
                self.wait(SCENE_PAUSE_SECONDS)
                self.play(FadeOut(title))
            elif isinstance(item, BulletScene):
                header = _fit(Text(item.title, font_size=44), max_width).to_edge(UP)
                bullets = VGroup(*[Text(f"• {b}", font_size=30) for b in item.bullets])
                bullets.arrange(DOWN, aligned_edge=LEFT, buff=0.4)
                _fit(bullets, max_width).next_to(header, DOWN, buff=0.8)
                self.play(Write(header))
                self.play(LaggedStart(*[Write(b) for b in bullets], lag_ratio=0.3))
                self.wait(SCENE_PAUSE_SECONDS)
                self.play(FadeOut(header), FadeOut(bullets))
