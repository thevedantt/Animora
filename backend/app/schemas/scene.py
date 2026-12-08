from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field


class TitleScene(BaseModel):
    """Opening card with the video title."""

    kind: Literal["title"]
    title: str = Field(min_length=1, max_length=120)


class BulletScene(BaseModel):
    """One script section shown as short on-screen points."""

    kind: Literal["bullets"]
    title: str = Field(min_length=1, max_length=120)
    bullets: list[str] = Field(min_length=1, max_length=5)


SceneItem = Annotated[Union[TitleScene, BulletScene], Field(discriminator="kind")]


class ScenePlan(BaseModel):
    """Ordered scenes for the renderer. Built from a saved script, never from raw AI output."""

    scenes: list[SceneItem] = Field(min_length=1, max_length=13)
