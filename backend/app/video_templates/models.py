"""Shapes of a template pack on disk (manifest.json + scenes/*.json).

A template pack is data only: the code never changes when a pack is added.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Box = tuple[int, int, int, int]  # x, y, width, height on the template canvas


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Canvas(_Strict):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps: int = Field(default=30, gt=0)


class FontFace(_Strict):
    family: str
    src: str
    weight: int = 400


class TextStyle(_Strict):
    font: str | None = None
    weight: int | None = None
    size: float | None = None
    minSize: float | None = None
    color: str | None = None
    background: str | None = None
    border: str | None = None
    lineHeight: float | None = None
    letterSpacing: float | None = None  # in em
    align: Literal["left", "center", "right"] | None = None
    transform: Literal["none", "uppercase", "lowercase"] | None = None
    paddingX: float | None = None


class Rules(_Strict):
    minScenes: int = 1
    maxScenes: int = 12
    first: str | None = None
    last: str | None = None


class Manifest(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_\-]+$")
    version: int = 1
    name: str
    description: str = ""
    canvas: Canvas
    fonts: list[FontFace] = []
    styles: dict[str, TextStyle] = {}
    scenes: list[str]
    rules: Rules = Rules()
    prompt: str = ""
    preview: str | None = None
    # Optional looping background track inside the pack, e.g. "music/bed.mp3". Ducked under the voice.
    music: str | None = None
    # Fixed text in the video's language: a layer with "text": "i18n:follow" shows strings["follow"][language],
    # falling back to "en".
    strings: dict[str, dict[str, str]] = {}


class Highlight(_Strict):
    slot: str
    maxChars: int = Field(gt=0)
    hint: str = ""
    style: str | None = None  # defaults to the manifest's "highlight" style


Enter = Literal["none", "fade", "slide-up", "zoom-in", "pop"]

# Layers drawn from N numbered items (<slot>1..<slot>N, minNodes..maxNodes of them). Per item: the label (the
# layer's maxChars) plus these extra slots (suffix, kind, maxChars, hint, optional).
ITEM_SLOTS: dict[str, list[tuple[str, str, int | None, str, bool]]] = {
    "flow": [("Icon", "image", None, "Icon of node {i}", True)],
    "chart": [("Value", "text", 12, "Value of bar or point {i}: one number exactly as in the brief, digits only "
                                    "(1250, 4.5, 21.7)", False)],
    "timeline": [("Date", "text", 12, "Date of event {i}: a year (2016) or month and year (Oct 2026), from the brief", False),
                 ("Icon", "image", None, "Icon of event {i}", True)],
    "diagram": [("Icon", "image", None, "Icon of node {i}", True)],
    "map": [("At", "text", None, "Set by the pipeline: lat,lon of the place", True)],
}
# Whole-layer slots (suffix, kind, maxChars, hint, optional, options for choices).
LAYER_SLOTS: dict[str, list[tuple[str, str, int | None, str, bool, list[str] | None]]] = {
    "flow": [("Active", "choice", None, "Which node is lit up (set by the pipeline for mechanism steps)", True, "nodes")],
    "chart": [("Kind", "choice", None, "bar to compare things; line for change over time (3 or more points)", True, ["bar", "line"]),
              ("Unit", "text", 12, "Unit of every value, the same for all (%, crore, km, billion)", True, None),
              ("Highlight", "choice", None, "Which bar or point is the key one (auto: the largest bar, the last point)", True, "auto+nodes"),
              ("Source", "text", 40, "Where the numbers come from, e.g. NPCI, 2026", False, None)],
    "timeline": [("Source", "text", 40, "Where the dates come from", True, None)],
    "diagram": [("Edges", "text", 60, "Arrows between nodes by number, comma separated: 1>2, 2>3, 3>1", False, None)],
    "map": [("Focus", "choice", None, "india for places in India, world otherwise", True, ["india", "world"])],
}


class Layer(_Strict):
    kind: Literal["image", "text", "rect", "caption", "flow", "chart", "timeline", "diagram", "map"]
    box: Box
    # fixed content
    src: str | None = None
    text: str | None = None
    fill: str | None = None
    # dynamic content (filled by the AI)
    slot: str | None = Field(default=None, pattern=r"^[a-zA-Z][a-zA-Z0-9]*$")
    maxChars: int | None = Field(default=None, gt=0)
    hint: str = ""
    optional: bool = False
    fallback: str | None = None
    highlight: Highlight | None = None
    # image slot where the AI picks one of these named assets (e.g. character poses);
    # the first entry is the default
    choices: dict[str, str] | None = None
    # caption layer: shows the scene narration a few words at a time
    maxWords: int = Field(default=3, gt=0)
    # flow layer: a row of icon nodes joined by arrows, one lit up. Its slots are <slot>1..<slot>N (labels,
    # maxChars each), <slot>1Icon..<slot>NIcon (icons) and <slot>Active (which node is lit, from 1).
    minNodes: int = Field(default=3, gt=0)
    maxNodes: int = Field(default=4, gt=1)
    # look and motion
    style: str | None = None
    enter: Enter = "none"
    delay: float = 0

    @model_validator(mode="after")
    def _check(self) -> "Layer":
        if self.kind == "caption":
            if self.slot or self.src or self.text:
                raise ValueError("a caption layer shows the narration; it takes no slot, src or text")
            return self
        if self.kind in ITEM_SLOTS:
            if not self.slot or not self.maxChars or self.minNodes > self.maxNodes:
                raise ValueError(f"a {self.kind} layer needs a slot, maxChars, and minNodes <= maxNodes")
            return self
        if self.choices is not None:
            if self.kind != "image" or not self.slot or not self.choices:
                raise ValueError("'choices' needs an image layer with a slot and at least one option")
        if self.slot is None:
            if self.kind == "image" and not self.src:
                raise ValueError("a fixed image layer needs 'src'")
            if self.kind == "text" and self.text is None:
                raise ValueError("a fixed text layer needs 'text'")
            if self.highlight is not None:
                raise ValueError("'highlight' only works on a text slot")
        else:
            if self.kind == "rect":
                raise ValueError("rect layers cannot be slots")
            if self.kind == "text" and self.maxChars is None:
                raise ValueError(f"text slot '{self.slot}' needs 'maxChars'")
            if self.highlight is not None and self.kind != "text":
                raise ValueError("'highlight' only works on a text slot")
        return self


class Duration(_Strict):
    min: float = Field(gt=0)
    max: float = Field(gt=0)


class Scene(_Strict):
    type: str
    purpose: str = ""
    duration: Duration
    layers: list[Layer]


class SlotSpec(BaseModel):
    """One value the AI must (or may) write for a scene."""

    name: str
    kind: Literal["text", "image", "choice"]
    maxChars: int | None
    hint: str
    optional: bool
    highlightOf: str | None = None  # set when this slot boxes words of another slot
    options: list[str] | None = None  # for kind "choice"


class Template(BaseModel):
    """A loaded, validated template pack."""

    manifest: Manifest
    scenes: dict[str, Scene]
    root: str  # absolute folder path, for serving assets

    @property
    def id(self) -> str:
        return self.manifest.id

    def slots(self, scene_type: str) -> list[SlotSpec]:
        specs: list[SlotSpec] = []
        for layer in self.scenes[scene_type].layers:
            if layer.slot is None:
                continue
            if layer.kind in ITEM_SLOTS:
                for i in range(1, layer.maxNodes + 1):
                    specs.append(SlotSpec(name=f"{layer.slot}{i}", kind="text", maxChars=layer.maxChars,
                                          hint=f"Item {i}. {layer.hint}".strip(), optional=i > layer.minNodes))
                    for suffix, kind, chars, hint, optional in ITEM_SLOTS[layer.kind]:
                        specs.append(SlotSpec(name=f"{layer.slot}{i}{suffix}", kind=kind, maxChars=chars,
                                              hint=hint.format(i=i), optional=optional or i > layer.minNodes))
                for suffix, kind, chars, hint, optional, options in LAYER_SLOTS[layer.kind]:
                    nodes = [str(i) for i in range(1, layer.maxNodes + 1)]
                    opts = nodes if options == "nodes" else ["auto", *nodes] if options == "auto+nodes" else options
                    specs.append(SlotSpec(name=f"{layer.slot}{suffix}", kind=kind, maxChars=chars, hint=hint,
                                          optional=optional, options=opts))
                continue
            if layer.choices:
                specs.append(
                    SlotSpec(
                        name=layer.slot,
                        kind="choice",
                        maxChars=None,
                        hint=layer.hint,
                        optional=True,  # falls back to the first option
                        options=list(layer.choices),
                    )
                )
            else:
                specs.append(
                    SlotSpec(
                        name=layer.slot,
                        kind="image" if layer.kind == "image" else "text",
                        maxChars=layer.maxChars,
                        hint=layer.hint,
                        optional=layer.optional or (layer.kind == "image" and layer.fallback is not None),
                    )
                )
            if layer.highlight:
                specs.append(
                    SlotSpec(
                        name=layer.highlight.slot,
                        kind="text",
                        maxChars=layer.highlight.maxChars,
                        hint=layer.highlight.hint,
                        optional=True,
                        highlightOf=layer.slot,
                    )
                )
        return specs

    def public_dict(self) -> dict:
        """What the frontend needs to render (no filesystem paths)."""
        return {
            "manifest": self.manifest.model_dump(),
            "scenes": {k: v.model_dump() for k, v in self.scenes.items()},
        }
