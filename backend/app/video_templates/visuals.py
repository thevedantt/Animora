"""Checks and fills the data visuals (chart, timeline, diagram, map) after the AI writes their slots.

- chart: every value is a plain number; a line chart needs 3 or more points.
- timeline: every event has a date with a year.
- diagram: the arrows ("1>2, 2>3") join nodes that exist; at least one arrow.
- map: each place is looked up in the gazetteer (Natural Earth names, India's official view); the pipeline
  writes its "lat,lon" into <slot><i>At. A place we can't find is dropped, never guessed.
- sources(): the on-screen source line of a number scene and the Sources line of the last scene.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date
from functools import cache
from pathlib import Path

VISUALS = ("chart", "timeline", "diagram", "map")
EDGE = re.compile(r"(\d+)\s*(?:>|->|→|-)\s*(\d+)")
YEAR = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")


def pipeline_slot(name: str) -> bool:
    """Slots the pipeline fills, never the AI: a flow's lit node, map coordinates, the Sources line."""
    return name.endswith(("Active", "At")) or name == "sources"


@cache
def gazetteer() -> dict[str, list[float]]:
    return json.loads((Path(__file__).resolve().parents[1] / "assets" / "gazetteer.json").read_text(encoding="utf-8"))


def place(name: str) -> list[float] | None:
    key = re.sub(r"\s+", " ", name.strip().lower().removeprefix("the "))
    return gazetteer().get(key)


def number(text: str) -> float | None:
    try:
        value = float(text.replace(",", "").strip())
    except ValueError:
        return None
    return value if math.isfinite(value) else None  # "nan" and "inf" parse but can't be plotted


def check(layer, slots: dict[str, str], where: str, fix, errors: list[str]) -> None:
    """fix(strict_error, warning) -> bool, as in validate_script: True means drop or change the value."""
    key, kind = layer.slot, layer.kind
    items = [i for i in range(1, layer.maxNodes + 1) if slots.get(f"{key}{i}")]

    def drop(i: int, why: str) -> None:
        if fix(f"{where} {key}{i}: {why}", f"{where}: {key}{i} dropped, {why}"):
            for name in [n for n in slots if re.fullmatch(rf"{key}{i}(?:[A-Z]\w*)?", n)]:
                del slots[name]
            items.remove(i)

    if kind == "chart":
        for i in list(items):
            if number(slots.get(f"{key}{i}Value", "")) is None:
                drop(i, f"value {slots.get(f'{key}{i}Value')!r} is not a number")
        if slots.get(f"{key}Kind") == "line" and len(items) < 3:
            slots[f"{key}Kind"] = "bar"
    elif kind == "timeline":
        for i in list(items):
            if not YEAR.search(slots.get(f"{key}{i}Date", "")):
                drop(i, f"date {slots.get(f'{key}{i}Date')!r} has no year")
    elif kind == "diagram":
        pairs = []
        for a, b in EDGE.findall(slots.get(f"{key}Edges", "")):
            a, b = int(a), int(b)
            if a != b and a in items and b in items and (a, b) not in pairs:
                pairs.append((a, b))
        if not pairs:
            errors.append(f"{where}: the diagram needs arrows between its nodes, like 1>2, 2>3")
        slots[f"{key}Edges"] = ", ".join(f"{a}>{b}" for a, b in pairs)
    elif kind == "map":
        for i in list(items):
            at = place(slots[f"{key}{i}"])
            if at is None:
                drop(i, f"no place named {slots[f'{key}{i}']!r} on the map")
            else:
                slots[f"{key}{i}At"] = f"{at[0]},{at[1]}"
    if len(items) < layer.minNodes:
        errors.append(f"{where}: the {kind} needs at least {layer.minNodes} items, has {len(items)}")


def sources(template, scenes: list[dict], facts: list[dict], web_sources: list[dict], kind: str,
            today: date | None = None) -> None:
    """A scene showing a fact's number gets "Source: NPCI, 2026"; the last scene lists the web sources (and
    "As of <date>" for news). Only fills slots the scene type has."""
    def has(sc, name):
        return sc.get("type") in template.scenes and any(s.name == name for s in template.slots(sc["type"]))

    for sc in scenes:
        shown = str(sc["slots"].get("number") or "")
        digits = re.sub(r"[^\d.]", "", shown)
        fact = next((f for f in facts if digits and digits == re.sub(r"[^\d.]", "", str(f.get("number") or ""))), None)
        if fact and fact.get("source") and has(sc, "source"):
            year = YEAR.search(f"{fact.get('period') or ''} {fact.get('quote') or ''}")
            sc["slots"]["source"] = f"Source: {fact['source']}" + (f", {year.group(1)}" if year else "")
    last = scenes[-1] if scenes else None
    if last is not None and web_sources and has(last, "sources"):
        domains = list(dict.fromkeys(re.sub(r"^www\.", "", s["url"].split("/")[2]) for s in web_sources))[:3]
        line = "Sources: " + ", ".join(domains)
        if kind == "news":
            line += f" · As of {(today or date.today()).strftime('%d %b %Y')}"
        last["slots"]["sources"] = line
