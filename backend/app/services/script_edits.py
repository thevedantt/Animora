"""Edits from the Studio chat, applied to a template script. No I/O: the AI's reply goes in, a new script
and the ids of the scenes that changed come out. Scenes nobody asked about stay byte-identical.

An edit names a scene by its stable id ("s_7f3a"), never by position, so an insert earlier in the same
batch cannot shift the target of a later edit. Ops apply in a fixed order: settings, delete, edit,
insert, move, pronunciation.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import secrets
from dataclasses import dataclass, field

from app.pipeline import gates
from app.video_templates import ScriptValidationError, validate_script
from app.video_templates.validate import SCENE_ID

OPS = ("settings", "delete", "edit", "insert", "move", "pronunciation")
SETTINGS = ("duration_seconds", "audience", "level", "language", "voice")
PAD_SECONDS = 0.5


class EditError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


@dataclass
class Applied:
    content: dict
    pronunciations: list[dict]  # the project's own list after the batch
    settings: dict = field(default_factory=dict)
    dirty: list[str] = field(default_factory=list)  # ids whose content changed, new ones included
    deleted: list[str] = field(default_factory=list)


def _new_id(taken: set) -> str:
    while (sid := f"s_{secrets.token_hex(2)}") in taken:
        pass
    taken.add(sid)
    return sid


def with_ids(content: dict) -> dict:
    """A copy where every scene has a unique id. Scripts saved before ids existed get them on load."""
    content = copy.deepcopy(content)
    scenes = content.get("scenes") or []
    taken = {sc.get("id") for sc in scenes}
    seen: set = set()
    for sc in scenes:
        sid = sc.get("id")
        if not (isinstance(sid, str) and SCENE_ID.fullmatch(sid)) or sid in seen:
            sc["id"] = _new_id(taken)
        seen.add(sc["id"])
    return content


def _said(scene: dict, pronunciations: list[dict]) -> list:
    narration = scene.get("narration") or ""
    return sorted((p["term"], p["spoken"]) for p in pronunciations if p.get("term") and p["term"] in narration)


def scene_hash(scene: dict, pronunciations: list[dict]) -> str:
    """What the viewer sees and hears of one scene. A pronunciation counts for every scene that says the term."""
    data = [scene.get("type"), scene.get("narration"), scene.get("slots"), _said(scene, pronunciations)]
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def changed_ids(before: dict, after: dict, pron_before: list[dict], pron_after: list[dict]) -> list[str]:
    old = {sc["id"]: scene_hash(sc, pron_before) for sc in before.get("scenes") or [] if sc.get("id")}
    return [sc["id"] for sc in after.get("scenes") or [] if old.get(sc["id"]) != scene_hash(sc, pron_after)]


def _index(scenes: list[dict], sid) -> int:
    return next((i for i, sc in enumerate(scenes) if sc.get("id") == sid), -1)


def _clean_text(value) -> str:
    return re.sub(r"<[^>]*>", "", str(value)).strip()


def _apply_slots(template, scene: dict, slots, replace: bool, errors: list[str], label: str) -> None:
    if slots is None:
        return
    if not isinstance(slots, dict):
        errors.append(f"{label}: slots must be an object")
        return
    specs = {s.name: s for s in template.slots(scene["type"])}
    current = {} if replace else dict(scene.get("slots") or {})
    for name, value in slots.items():
        if value is None:
            spec = specs.get(name)
            if spec is not None and not spec.optional:
                errors.append(f"{label}: '{name}' is required in a {scene['type']} scene and cannot be removed")
            current.pop(name, None)
        else:
            current[name] = _clean_text(value)
    scene["slots"] = current


def _required(template, stype: str) -> list[str]:
    return [s.name for s in template.slots(stype) if not s.optional and s.kind != "choice"]


def _flow_layers(template) -> dict[str, str]:
    return {t: layer.slot for t, sc in template.scenes.items() for layer in sc.layers if layer.kind == "flow"}


def _flow_runs(template, scenes: list[dict]) -> list[list[dict]]:
    prefixes = _flow_layers(template)
    runs: list[list[dict]] = []
    for i, sc in enumerate(scenes):
        if sc["type"] in prefixes:
            if i and runs and scenes[i - 1]["type"] == sc["type"] and runs[-1][-1] is scenes[i - 1]:
                runs[-1].append(sc)
            else:
                runs.append([sc])
    return runs


def _unify_flows(template, scenes: list[dict], touched: set, language: str, old_runs: set) -> None:
    """A run of flow scenes shares one diagram (the nodes of a scene this batch touched, else the most
    complete one); each lights up its own step, and a "Step k" tag follows its position in the run.
    Runs the batch did not touch or reshape are left exactly as they were."""
    prefixes = _flow_layers(template)
    for run in _flow_runs(template, scenes):
        if tuple(sc["id"] for sc in run) in old_runs and not any(sc["id"] in touched for sc in run):
            continue
        stype = run[0]["type"]
        prefix = prefixes[stype]
        layer = next(ly for ly in template.scenes[stype].layers if ly.kind == "flow")
        keys = [k for n in range(1, layer.maxNodes + 1) for k in (f"{prefix}{n}", f"{prefix}{n}Icon")]
        count = lambda s: sum(bool(s.get("slots", {}).get(f"{prefix}{n}")) for n in range(1, layer.maxNodes + 1))  # noqa: E731
        edited = [s for s in run if s["id"] in touched]
        base = (edited[-1] if edited else max(run, key=count))["slots"]
        nodes = max(count({"slots": base}), 1)
        for k, sc in enumerate(run, start=1):
            slots = sc.setdefault("slots", {})
            for key in keys:
                if base.get(key):
                    slots[key] = base[key]
                else:
                    slots.pop(key, None)
            if len(run) > 1:
                slots[f"{prefix}Active"] = str(min(k, nodes))
                if gates.STEP_TAG.match(slots.get("tag") or ""):
                    slots["tag"] = f"{gates.STEP_WORDS.get(language, 'Step')} {k}"


def _estimate(template, scene: dict, wps: float) -> float:
    spec = template.scenes[scene["type"]].duration
    seconds = gates.word_count(scene.get("narration") or "") / wps + PAD_SECONDS
    return round(min(max(seconds, spec.min), spec.max), 2)


def apply_edits(template, content: dict, edits: list, pronunciations: list[dict], language: str,
                words_per_second: float = 2.5) -> Applied:
    """The batch applied to a copy, or EditError with every problem; nothing is half-applied."""
    before = with_ids(content)
    scenes = copy.deepcopy(before["scenes"])
    errors: list[str] = []
    if not isinstance(edits, list) or not all(isinstance(e, dict) for e in edits):
        raise EditError(["edits must be a list of objects"])
    unknown = sorted({str(e.get("op")) for e in edits} - set(OPS))
    if unknown:
        raise EditError([f"unknown op {op!r}" for op in unknown])
    by_op = {op: [e for e in edits if e.get("op") == op] for op in OPS}
    taken = {sc["id"] for sc in scenes}
    touched: set = set()

    settings = {}
    for e in by_op["settings"]:
        for key in SETTINGS:
            if e.get(key) is not None:
                settings[key] = e[key]

    deleted = []
    for e in by_op["delete"]:
        i = _index(scenes, e.get("id"))
        if i < 0:
            errors.append(f"delete: no scene {e.get('id')!r}")
            continue
        deleted.append(scenes.pop(i)["id"])

    for e in by_op["edit"]:
        sid = e.get("id")
        if sid in deleted:
            errors.append(f"edit: scene {sid} is deleted in the same batch")
            continue
        i = _index(scenes, sid)
        if i < 0:
            errors.append(f"edit: no scene {sid!r}")
            continue
        sc = scenes[i]
        label = f"edit {sid}"
        if e.get("type") is not None and e["type"] != sc["type"]:
            if e["type"] not in template.scenes:
                errors.append(f"{label}: unknown scene type {e['type']!r}")
                continue
            given = e.get("slots") if isinstance(e.get("slots"), dict) else {}
            missing = [n for n in _required(template, e["type"]) if not given.get(n)]
            if missing:
                errors.append(f"{label}: a {e['type']} scene needs the slots {', '.join(missing)}")
                continue
            sc["type"] = e["type"]
            _apply_slots(template, sc, given, True, errors, label)
        else:
            slots = dict(e.get("slots") or {}) if isinstance(e.get("slots") or {}, dict) else e.get("slots")
            if isinstance(slots, dict):
                slots.update({name: None for name in e.get("remove_slots") or []})
            _apply_slots(template, sc, slots or None, False, errors, label)
        if e.get("pose") is not None:
            sc.setdefault("slots", {})["pose"] = _clean_text(e["pose"])
        if e.get("narration") is not None:
            sc["narration"] = _clean_text(e["narration"])
        touched.add(sid)

    last_after: dict = {}
    for e in by_op["insert"]:
        after = e.get("after") or "start"
        if after != "start" and _index(scenes, after) < 0:
            errors.append(f"insert: no scene {after!r} to insert after")
            continue
        stype = e.get("type")
        if stype not in template.scenes:
            errors.append(f"insert: unknown scene type {stype!r}")
            continue
        slots = e.get("slots") if isinstance(e.get("slots"), dict) else {}
        missing = [n for n in _required(template, stype) if not slots.get(n)]
        if missing or not str(e.get("narration") or "").strip():
            errors.append(f"insert: a {stype} scene needs narration and the slots {', '.join(missing) or '(none missing)'}")
            continue
        sc = {"id": _new_id(taken), "type": stype, "duration": 0.0, "narration": _clean_text(e["narration"]),
              "slots": {k: _clean_text(v) for k, v in slots.items() if v is not None}}
        anchor = last_after.get(after, after)  # several inserts after one scene keep their order
        scenes.insert(0 if anchor == "start" else _index(scenes, anchor) + 1, sc)
        last_after[after] = sc["id"]
        touched.add(sc["id"])

    for e in by_op["move"]:
        sid, after = e.get("id"), e.get("after") or "start"
        i = _index(scenes, sid)
        if i < 0 or sid == after or (after != "start" and _index(scenes, after) < 0):
            errors.append(f"move: cannot move {sid!r} after {after!r}")
            continue
        sc = scenes.pop(i)
        scenes.insert(0 if after == "start" else _index(scenes, after) + 1, sc)

    prons = {p["term"]: p["spoken"] for p in pronunciations}
    for e in by_op["pronunciation"]:
        term = _clean_text(e.get("term") or "")
        if not term or len(term) > 40:
            errors.append("pronunciation: a term of 1 to 40 characters is needed")
            continue
        if e.get("spoken") is None or e.get("remove"):
            prons.pop(term, None)
        else:
            prons[term] = _clean_text(e["spoken"])[:80]

    if errors:
        raise EditError(errors)

    old_runs = {tuple(sc["id"] for sc in run) for run in _flow_runs(template, before["scenes"])}
    _unify_flows(template, scenes, touched, settings.get("language", language), old_runs)
    new_prons = [{"term": t, "spoken": s} for t, s in prons.items()]
    script_prons = before.get("pronunciations") or []
    draft = {**before, "scenes": scenes}
    dirty = changed_ids(before, draft, script_prons + pronunciations, script_prons + new_prons)
    for sc in scenes:
        if sc["id"] in dirty and (sc["id"] in touched or not sc.get("duration")):
            sc["duration"] = _estimate(template, sc, words_per_second)

    # Strict checks for the scenes that changed, plus the whole-script rules (count, first and last type).
    positions = {str(i + 1) for i, sc in enumerate(scenes) if sc["id"] in dirty}
    try:
        validate_script(template, draft, strict=True)
    except ScriptValidationError as exc:
        mine = [err for err in exc.errors
                if not re.match(r"(?i)scene \d+", err) or re.match(r"(?i)scene (\d+)", err).group(1) in positions]
        if mine:
            raise EditError([_by_id(err, scenes) for err in mine]) from exc
    clean, _ = validate_script(template, draft)
    old = {sc["id"]: sc for sc in before["scenes"]}
    clean["scenes"] = [old[sc["id"]] if sc["id"] not in dirty and sc["id"] in old else sc for sc in clean["scenes"]]
    for key, value in before.items():
        clean.setdefault(key, value)
    return Applied(content=clean, pronunciations=new_prons, settings=settings, dirty=dirty, deleted=deleted)


def _by_id(error: str, scenes: list[dict]) -> str:
    """'Scene 3 headline: ...' -> 'Scene 3 (s_7f3a) headline: ...', so the repair call knows which id."""
    m = re.match(r"(?i)(scene (\d+))", error)
    if not m or not 0 < int(m.group(2)) <= len(scenes):
        return error
    return f"{m.group(1)} ({scenes[int(m.group(2)) - 1]['id']}){error[m.end():]}"


def issues(template, applied: Applied, known_text: str, language: str) -> list[str]:
    """The generation gates for the changed scenes, plus: no number that is not already in the script,
    the research facts or the user's message."""
    scenes = applied.content["scenes"]
    dirty = set(applied.dirty)
    known = {gates._norm_number(n) for n in gates.DIGITS.findall(known_text)}
    beats = [{"id": sc["id"], "scene_type": sc["type"]} for sc in scenes]
    mine = [{"beat_id": sc["id"], "slots": sc.get("slots") or {}} for sc in scenes if sc["id"] in dirty]
    narration = [{"beat_id": sc["id"], "narration": sc.get("narration") or ""} for sc in scenes if sc["id"] in dirty]
    out = [f"{sid}: {problem}" for sid, problem in
           gates.visual_issues(mine, narration, beats, {"key_facts": [{"fact": known_text}]}, template, language)]
    for sc in scenes:
        if sc["id"] in dirty:
            for n in gates.DIGITS.findall(sc.get("narration") or ""):
                if gates._norm_number(n) not in known:
                    out.append(f"{sc['id']}: the number {n} is not in the script, the research facts or the user's "
                               "message; remove it or use a known number")
    return out


def known_text(content: dict, message: str) -> str:
    """Every number the chat may use: the current script, its research facts and the user's message."""
    parts = [message, json.dumps(content.get("facts") or [], ensure_ascii=False)]
    for sc in content.get("scenes") or []:
        parts += [sc.get("narration") or "", *map(str, (sc.get("slots") or {}).values())]
    return " ".join(parts)


def diff(before: dict, after: dict, dirty: list[str], deleted: list[str]) -> list[dict]:
    """Before and after of each changed scene, with its display number in the new script."""
    old = {sc["id"]: sc for sc in before.get("scenes") or []}
    out = []
    for n, sc in enumerate(after["scenes"], start=1):
        if sc["id"] in dirty:
            was = old.get(sc["id"])
            out.append({"id": sc["id"], "number": n,
                        "before": {k: was[k] for k in ("type", "narration", "slots")} if was else None,
                        "after": {k: sc[k] for k in ("type", "narration", "slots")}})
    out += [{"id": sid, "number": None, "before": {k: old[sid][k] for k in ("type", "narration", "slots")}, "after": None}
            for sid in deleted if sid in old]
    return out
