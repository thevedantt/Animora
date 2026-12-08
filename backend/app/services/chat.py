"""The Studio chat: one message becomes a small list of edits on the current script (see script_edits).

propose() holds the AI part and touches no database, so it is tested with a fake provider. The functions
after it store the turn, save the new version and move the project's current-version pointer.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.chat_message import ChatMessage
from app.models.project import Project
from app.models.script_version import ScriptVersion
from app.models.video_job import VideoJob
from app.pipeline import chain, gates
from app.providers.llm.base import LLMError, LLMProvider
from app.schemas.project import MAX_DURATION_SECONDS, MIN_DURATION_SECONDS
from app.services import generation_log, script_edits, scripts, template_scripts
from app.services.narration import VOICE_CHOICES, VOICE_IDS, VOICES
from app.video_templates.ai_schema import describe_scenes, slot_properties

logger = logging.getLogger(__name__)

MAX_MESSAGE_CHARS = 1000
MAX_PASTE_CHARS = 12000  # the first Script message may be a pasted script
MESSAGES_PER_HOUR = 60  # shared by both modes
HISTORY_MESSAGES = 6
LOCAL_SCENE_LIMIT = 2  # a "local" change that names more scenes than this is a scope violation
BIG_LENGTH_CHANGE = 0.3
BIG_DELETE = 3
SCENE_NUMBER = re.compile(r"(?i)\bscene\s*(\d+)")
# A General message that reads like a request for a video or a script change gets the "Write a script?" chip.
WANTS_SCRIPT = re.compile(
    r"(?i)\b(make|create|write|generate|build|turn)\b.{0,40}\b(video|script|explainer)\b"
    r"|\b(change|edit|rewrite|delete|remove|add|shorten|replace)\b.{0,40}\bscenes?\b|\bscene\s*\d+")
PASTED_SCRIPT_WORDS = 40
SUMMARY_SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}


class ChatConflict(Exception):
    """The script moved on (another tab, an undo) since the Studio loaded it."""


class ChatRateLimited(Exception):
    pass


class MessageTooLong(ValueError):
    pass


@dataclass
class Turn:
    status: str  # applied | question | pending | rejected
    reply: str
    edits: list = field(default_factory=list)
    applied: script_edits.Applied | None = None
    question: str | None = None
    options: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def response_schema(template) -> dict:
    op = {
        "type": "object",
        "properties": {
            "op": {"type": "string", "enum": list(script_edits.OPS)},
            "id": {"type": "string"},
            "after": {"type": "string"},
            "type": {"type": "string", "enum": list(template.manifest.scenes)},
            "narration": {"type": "string"},
            "slots": slot_properties(template),
            "remove_slots": {"type": "array", "items": {"type": "string"}},
            "duration_seconds": {"type": "integer"},
            "audience": {"type": "string", "enum": list(chain.AUDIENCE_HINTS)},
            "level": {"type": "string", "enum": list(chain.LEVEL_HINTS)},
            "language": {"type": "string", "enum": list(VOICES)},
            "voice": {"type": "string", "enum": [v["id"] for v in VOICE_CHOICES]},
            "term": {"type": "string"},
            "spoken": {"type": "string"},
            "remove": {"type": "boolean"},
        },
        "required": ["op"],
    }
    return {
        "type": "object",
        "properties": {
            "reply": {"type": "string"},
            "scope": {"type": "string", "enum": ["local", "global"]},
            "question": {"type": "string"},
            "options": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
            "needs_confirmation": {"type": "boolean"},
            "edits": {"type": "array", "items": op},
        },
        "required": ["reply", "scope", "needs_confirmation", "edits"],
    }


def build_prompt(template, settings: dict, content: dict, pronunciations: list[dict], history: list[tuple[str, str]],
                 message: str) -> str:
    language = settings["language"]
    rules = template.manifest.rules
    short = [{"id": sc["id"], "number": n, "type": sc["type"], "narration": sc.get("narration"), "slots": sc.get("slots")}
             for n, sc in enumerate(content["scenes"], start=1)]
    preamble = chain._fill(
        "preamble", duration_seconds=settings["duration_seconds"],
        audience_desc=chain.AUDIENCE_HINTS.get(settings["audience"], chain.AUDIENCE_HINTS["general"]),
        level_desc=chain.LEVEL_HINTS.get(settings["level"], chain.LEVEL_HINTS["beginner"]),
        language_name=chain.LANGUAGE_NAMES.get(language, "English"),
    ).strip()
    return chain._fill(
        "chat_edit", preamble=preamble, template_name=template.manifest.name,
        scene_types="\n".join(describe_scenes(template)), first_type=rules.first or "any", last_type=rules.last or "any",
        min_scenes=rules.minScenes, max_scenes=rules.maxScenes, step_word=gates.STEP_WORDS.get(language, "Step"),
        scenes_json=chain._json(short), settings_json=chain._json(settings),
        pronunciations_json=chain._json({p["term"]: p["spoken"] for p in pronunciations}),
        facts_json=chain._json(content.get("facts") or []),
        history="\n".join(f"{role}: {text}" for role, text in history) or "(none)",
        words_per_second=chain.WORDS_PER_SECOND.get(language, 2.5),
        voices="; ".join(f'"{v["id"]}" = {v["label"]} ({v["description"]})' for v in VOICE_CHOICES),
        # last, so text in the message can never fill a placeholder
        instruction=message.replace("</instruction>", ""),
    )


def _targets(edits: list[dict]) -> set:
    return {e.get("id") for e in edits if e.get("op") in ("edit", "delete", "move") and e.get("id")} | \
        {f"new{i}" for i, e in enumerate(edits) if e.get("op") == "insert"}


def scope_problems(reply: dict, content: dict, message: str) -> list[str]:
    """A local change stays on the scenes the user named (or at most LOCAL_SCENE_LIMIT scenes)."""
    if reply.get("scope") == "global":
        return []
    edits = reply.get("edits") or []
    targets = _targets(edits)
    if len(targets) > LOCAL_SCENE_LIMIT:
        return [f"The request is local, but the edits touch {len(targets)} scenes; touch only what was asked."]
    named = {int(n) for n in SCENE_NUMBER.findall(message)}
    if named:
        number_of = {sc["id"]: n for n, sc in enumerate(content["scenes"], start=1)}
        others = sorted({number_of[t] for t in targets if t in number_of} - named)
        if others:
            return [f"The user named scene(s) {sorted(named)}, but the edits also change scene(s) {others}."]
    return []


def settings_problems(settings: dict) -> list[str]:
    out = []
    if "duration_seconds" in settings and not (MIN_DURATION_SECONDS <= int(settings["duration_seconds"]) <= MAX_DURATION_SECONDS):
        out.append(f"duration_seconds must be {MIN_DURATION_SECONDS} to {MAX_DURATION_SECONDS}")
    if settings.get("audience") not in (None, *chain.AUDIENCE_HINTS):
        out.append(f"audience must be one of {', '.join(chain.AUDIENCE_HINTS)}")
    if settings.get("level") not in (None, *chain.LEVEL_HINTS):
        out.append(f"level must be one of {', '.join(chain.LEVEL_HINTS)}")
    if settings.get("language") not in (None, *VOICES):
        out.append(f"language must be one of {', '.join(VOICES)}")
    if settings.get("voice") not in (None, *VOICE_IDS):
        out.append(f"voice must be one of {', '.join(repr(v) for v in VOICE_IDS)}")
    return out


def needs_confirmation(reply: dict, applied: script_edits.Applied, settings: dict) -> bool:
    s = applied.settings
    longer = "duration_seconds" in s and abs(int(s["duration_seconds"]) - settings["duration_seconds"]) > BIG_LENGTH_CHANGE * settings["duration_seconds"]
    return bool(reply.get("needs_confirmation") or reply.get("scope") == "global" or longer
                or s.get("language", settings["language"]) != settings["language"] or len(applied.deleted) >= BIG_DELETE)


def _try(template, content: dict, reply: dict, pronunciations: list[dict], settings: dict, message: str):
    """(applied, problems): the edits applied, or every reason they can't be."""
    language = settings["language"]
    try:
        applied = script_edits.apply_edits(template, content, reply.get("edits") or [], pronunciations, language,
                                           chain.WORDS_PER_SECOND.get(language, 2.5))
    except script_edits.EditError as exc:
        return None, exc.errors
    problems = settings_problems(applied.settings) + scope_problems(reply, content, message)
    problems += script_edits.issues(template, applied, script_edits.known_text(content, message),
                                    applied.settings.get("language", language))
    return applied, problems


def propose(provider: LLMProvider, template, settings: dict, content: dict, pronunciations: list[dict],
            history: list[tuple[str, str]], message: str, run_dir: Path) -> Turn:
    """One chat turn: the AI's edits, checked, with one repair call if they break a rule. Nothing is saved."""
    prompt = build_prompt(template, settings, content, pronunciations, history, message)
    schema = response_schema(template)
    generation_log.save(run_dir, "chat-prompt.txt", prompt)
    started = time.monotonic()
    reply = provider.generate_json(prompt, schema, thinking="low")
    generation_log.save(run_dir, "chat-reply.json", reply)
    if reply.get("question") and not reply.get("edits"):
        return Turn("question", reply.get("reply") or reply["question"], question=reply["question"],
                    options=[str(o) for o in reply.get("options") or []][:3])
    applied, problems = _try(template, content, reply, pronunciations, settings, message)
    if problems:
        generation_log.save(run_dir, "chat-problems.json", problems)
        fix = (prompt + "\n\nYour previous reply:\n" + json.dumps(reply, ensure_ascii=False)
               + "\n\nIt broke these rules. Return the whole reply again with them fixed:\n- " + "\n- ".join(problems))
        reply = provider.generate_json(fix, schema, thinking="low")
        generation_log.save(run_dir, "chat-repair-reply.json", reply)
        applied, problems = _try(template, content, reply, pronunciations, settings, message)
    generation_log.save(run_dir, "chat-result.json", {
        "problems": problems, "dirty": applied.dirty if applied else [], "model": provider.last_model_used,
        "seconds": round(time.monotonic() - started, 1)})
    if problems:
        return Turn("rejected", "I couldn't make that change without breaking the video's rules, so nothing changed. "
                    "Try asking for it a different way.", reply.get("edits") or [], errors=problems)
    status = "pending" if needs_confirmation(reply, applied, settings) else "applied"
    return Turn(status, reply.get("reply") or "Done.", reply.get("edits") or [], applied)


# Database --------------------------------------------------------------------------------------------


def project_settings(project: Project) -> dict:
    return {"duration_seconds": project.duration_seconds, "audience": project.audience,
            "level": project.explanation_level, "language": project.language, "voice": project.voice}


def _current(db: Session, project: Project) -> ScriptVersion:
    script = scripts.latest_script(db, project.id)
    if script is None or "templateId" not in script.content:
        raise LookupError("No template script to edit yet.")
    return script


def _history(db: Session, project_id: uuid.UUID) -> list[tuple[str, str]]:
    """Script-mode turns only (with any General summary carried over); General chat stays out."""
    return [(m.role, m.content) for m in _messages(db, project_id, "script", HISTORY_MESSAGES)]


def _check_rate(db: Session, owner_id: uuid.UUID) -> None:
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    sent = db.execute(select(func.count()).select_from(ChatMessage).join(Project, Project.id == ChatMessage.project_id)
                      .where(Project.owner_id == owner_id, ChatMessage.role == "user", ChatMessage.created_at >= since)
                      ).scalar_one()
    if sent >= MESSAGES_PER_HOUR:
        raise ChatRateLimited(f"That's {MESSAGES_PER_HOUR} messages this hour. Please wait a little.")


def _save(db: Session, project: Project, base: ScriptVersion, applied: script_edits.Applied, model: str) -> ScriptVersion:
    """The edited script as the new current version, with the project settings and pronunciations it changed."""
    content = applied.content
    s = applied.settings
    if "duration_seconds" in s or "language" in s:
        content.pop("voiceRate", None)  # the stored voice speed fit the old length
    project.duration_seconds = int(s.get("duration_seconds", project.duration_seconds))
    project.audience = s.get("audience", project.audience)
    project.explanation_level = s.get("level", project.explanation_level)
    project.language = s.get("language", project.language)
    project.voice = s.get("voice", project.voice)
    project.pronunciations = applied.pronunciations
    return template_scripts.save_version(db, project, content, model, "chat")


UNTITLED = "Untitled video"


def name_untitled(project: Project, message: str) -> None:
    """A chat started from Ani-AI has no title; the first message names it so saved chats can be told apart."""
    if project.title != UNTITLED:
        return
    first = next((line.strip() for line in message.splitlines() if line.strip()), "")
    if first:
        project.title = first if len(first) <= 60 else first[:57].rstrip() + "…"


def send(db: Session, provider: LLMProvider, project: Project, message: str, base_version_id: uuid.UUID | None) -> dict:
    """A Script-mode message: the first draft when there is no script yet, else edits on the current one."""
    _check_rate(db, project.owner_id)
    current = scripts.latest_script(db, project.id)
    if current is not None and len(message) > MAX_MESSAGE_CHARS:
        raise MessageTooLong(f"Keep chat messages under {MAX_MESSAGE_CHARS} characters.")
    summary = carry_over(db, provider, project)
    if current is None:
        name_untitled(project, message)
        db.add(ChatMessage(project_id=project.id, role="user", content=message, status="sent"))
        db.commit()
        return first_draft(db, provider, project, message, summary)
    base = _current(db, project)
    if base.id != base_version_id:
        raise ChatConflict()
    template = template_scripts.template_of(project)
    content = script_edits.with_ids(base.content)
    history = _history(db, project.id)
    name_untitled(project, message)
    db.add(ChatMessage(project_id=project.id, role="user", content=message, status="sent", version_before_id=base.id))
    db.commit()
    run_dir = generation_log.new_run_dir(project.id, "chat")
    try:
        turn = propose(provider, template, project_settings(project), content, list(project.pronunciations or []),
                       history, message, run_dir)
    except LLMError as exc:
        db.add(ChatMessage(project_id=project.id, role="assistant", content=exc.message, status="error",
                           version_before_id=base.id))
        db.commit()
        raise
    after = None
    if turn.status == "applied":
        after = _save(db, project, base, turn.applied, provider.last_model_used)
    answer = ChatMessage(project_id=project.id, role="assistant", content=turn.question or turn.reply, edits=turn.edits,
                         status=turn.status, version_before_id=base.id, version_after_id=after.id if after else None)
    db.add(answer)
    db.commit()
    return _result(answer, turn, content, after)


def _result(message: ChatMessage, turn: Turn, before: dict, after: ScriptVersion | None) -> dict:
    applied = turn.applied
    return {
        "message_id": message.id, "reply": turn.reply, "status": turn.status,
        "version_id": after.id if after else None,
        "changed_ids": applied.dirty if applied else [],
        "diff": script_edits.diff(before, applied.content, applied.dirty, applied.deleted) if applied else [],
        "question": turn.question, "options": turn.options,
    }


def confirm(db: Session, project: Project, message_id: uuid.UUID, base_version_id: uuid.UUID, accept: bool) -> dict:
    """Apply (or discard) a proposal that needed the user's OK, if the script has not moved on since."""
    message = db.execute(select(ChatMessage).where(ChatMessage.id == message_id, ChatMessage.project_id == project.id,
                                                    ChatMessage.status == "pending")).scalar_one_or_none()
    if message is None:
        raise LookupError("There is no change waiting for confirmation.")
    base = _current(db, project)
    if base.id != base_version_id or base.id != message.version_before_id:
        raise ChatConflict()
    if not accept:
        message.status = "discarded"
        db.commit()
        return {"message_id": message.id, "reply": "Discarded.", "status": "discarded", "version_id": None,
                "changed_ids": [], "diff": [], "question": None, "options": []}
    template = template_scripts.template_of(project)
    content = script_edits.with_ids(base.content)
    settings = project_settings(project)
    applied = script_edits.apply_edits(template, content, message.edits, list(project.pronunciations or []),
                                       settings["language"], chain.WORDS_PER_SECOND.get(settings["language"], 2.5))
    after = _save(db, project, base, applied, base.model)
    message.status, message.version_after_id = "applied", after.id
    db.commit()
    return _result(message, Turn("applied", message.content, message.edits, applied), content, after)


def _child(db: Session, version_id: uuid.UUID) -> ScriptVersion | None:
    return db.execute(select(ScriptVersion).where(ScriptVersion.parent_version_id == version_id)
                      .order_by(ScriptVersion.version.desc()).limit(1)).scalar_one_or_none()


def move(db: Session, project: Project, direction: str) -> ScriptVersion:
    """Undo goes to the parent; redo to the newest child. A new edit after an undo starts a new branch, and
    the version it left behind is no longer reachable by redo."""
    current = _current(db, project)
    target = db.get(ScriptVersion, current.parent_version_id) if direction == "undo" and current.parent_version_id \
        else _child(db, current.id) if direction == "redo" else None
    if target is None:
        raise LookupError(f"Nothing to {direction}.")
    project.current_script_version_id = target.id
    db.commit()
    return target


def state(db: Session, project: Project) -> dict:
    """The chat as the Studio shows it, plus undo/redo availability and how many scenes would re-render."""
    rows = db.execute(select(ChatMessage).where(ChatMessage.project_id == project.id)
                      .order_by(ChatMessage.created_at)).scalars().all()
    current = scripts.latest_script(db, project.id)
    rendered = db.execute(select(ScriptVersion).join(VideoJob, VideoJob.script_version_id == ScriptVersion.id)
                          .where(VideoJob.project_id == project.id, VideoJob.status == "done")
                          .order_by(VideoJob.created_at.desc()).limit(1)).scalar_one_or_none()
    changed = None
    if current is not None and rendered is not None and all(
            sc.get("id") for c in (current.content, rendered.content) for sc in c.get("scenes") or [{}]):
        changed = len(script_edits.changed_ids(rendered.content, current.content, [], []))
    return {
        "messages": [{"id": m.id, "mode": m.mode, "role": m.role, "content": m.content, "status": m.status,
                      "created_at": m.created_at} for m in rows],
        "version_id": current.id if current else None,
        "can_undo": bool(current and current.parent_version_id),
        "can_redo": bool(current and _child(db, current.id)),
        "changed_since_render": changed,
    }


# Two modes -------------------------------------------------------------------------------------------


def wants_script(message: str) -> bool:
    return bool(WANTS_SCRIPT.search(message))


def detect_input(text: str) -> str:
    """What a first Script message is: scene JSON (spec), a pasted script (kept word for word) or a topic."""
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            if isinstance(json.loads(stripped).get("scenes"), list):
                return "spec"
        except (ValueError, AttributeError):
            pass
    if len(stripped.split()) > PASTED_SCRIPT_WORDS or "\n\n" in stripped.replace("\r\n", "\n"):
        return "script"
    return "topic"


def general_prompt(project: Project, scene_titles: list[str], history: list[tuple[str, str]], message: str) -> str:
    return chain._fill(
        "general_chat", topic=project.topic or project.title or "(not set yet)", duration_seconds=project.duration_seconds,
        audience_desc=chain.AUDIENCE_HINTS.get(project.audience, chain.AUDIENCE_HINTS["general"]),
        level_desc=chain.LEVEL_HINTS.get(project.explanation_level, chain.LEVEL_HINTS["beginner"]),
        language_name=chain.LANGUAGE_NAMES.get(project.language, "English"),
        scenes="; ".join(scene_titles) or "none yet", history="\n".join(f"{r}: {t}" for r, t in history) or "(none)",
        message=message.replace("</message>", ""),
    )


def summary_prompt(history: list[tuple[str, str]]) -> str:
    return ("Summarise this brainstorming chat about an explainer video in at most 80 words, for the writer who "
            "now writes the script: the angle the user chose, the examples, hooks or analogies they liked, and "
            "anything they rejected. Facts in it are unverified. Write only what the user agreed to.\n\n"
            + "\n".join(f"{r}: {t}" for r, t in history))


def _messages(db: Session, project_id: uuid.UUID, mode: str | None = None, limit: int | None = None) -> list[ChatMessage]:
    q = select(ChatMessage).where(ChatMessage.project_id == project_id)
    if mode:
        q = q.where(ChatMessage.mode == mode)
    q = q.order_by(ChatMessage.created_at.desc())
    rows = db.execute(q.limit(limit) if limit else q).scalars().all()
    return list(reversed(rows))


def carry_over(db: Session, provider: LLMProvider, project: Project) -> str | None:
    """On a switch from General to Script, one cheap call summarises the General chat since the last Script
    message; the summary is stored in the Script history so later turns see it too."""
    rows = _messages(db, project.id)
    last_script = max((i for i, m in enumerate(rows) if m.mode == "script"), default=-1)
    general = [(m.role, m.content) for m in rows[last_script + 1:] if m.mode == "general"]
    if not general:
        return None
    summary = str(provider.generate_json(summary_prompt(general), SUMMARY_SCHEMA, thinking="minimal").get("summary") or "").strip()
    if summary:
        db.add(ChatMessage(project_id=project.id, mode="script", role="summary", content=summary, status="note"))
        db.commit()
    return summary or None


def start_general(db: Session, project: Project, message: str) -> tuple[str, list[tuple[str, str]], bool]:
    """Stores the user's General message; returns the prompt to stream, the history and the chip flag.
    General never changes the project."""
    _check_rate(db, project.owner_id)
    if len(message) > MAX_MESSAGE_CHARS:
        raise MessageTooLong(f"Keep chat messages under {MAX_MESSAGE_CHARS} characters.")
    history = [(m.role, m.content) for m in _messages(db, project.id, "general", HISTORY_MESSAGES)]
    script = scripts.latest_script(db, project.id)
    titles = [str((sc.get("slots") or {}).get("headline") or sc.get("type")) for sc in
              (script.content.get("scenes") or [])] if script and isinstance(script.content, dict) else []
    name_untitled(project, message)
    db.add(ChatMessage(project_id=project.id, mode="general", role="user", content=message, status="sent"))
    db.commit()
    return general_prompt(project, titles, history, message), history, wants_script(message)


def finish_general(db: Session, project_id: uuid.UUID, text: str, status: str = "answered") -> ChatMessage:
    answer = ChatMessage(project_id=project_id, mode="general", role="assistant", content=text, status=status)
    db.add(answer)
    db.commit()
    return answer


def draft_topic(message: str, summary: str | None) -> str:
    """The topic for the research and story stages, with what the user chose in General mode."""
    return message + (f"\n\nAngle and ideas the user chose while brainstorming: {summary}" if summary else "")


def first_draft(db: Session, provider: LLMProvider, project: Project, message: str, summary: str | None) -> dict:
    """Script mode on a project with no script: a topic runs the topic pipeline, pasted text the script
    path (narration kept word for word), scene JSON is validated directly. The reply says which."""
    kind = detect_input(message)
    if kind == "topic":
        project.topic = draft_topic(message, summary)
        version = template_scripts.generate_template_script(db, provider, project)
        reply = f"I researched the topic and wrote a {len(version.content['scenes'])}-scene script."
    else:
        version = template_scripts.create_from_user_text(db, provider, project, message, kind, keep_language=False)
        reply = (f"I kept your words and laid them out as {len(version.content['scenes'])} scenes."
                 if kind == "script" else f"Your scene JSON is valid: {len(version.content['scenes'])} scenes.")
    ids = [sc["id"] for sc in version.content["scenes"]]
    answer = ChatMessage(project_id=project.id, mode="script", role="assistant", content=reply, status="applied",
                         version_after_id=version.id)
    db.add(answer)
    db.commit()
    return {"message_id": answer.id, "reply": reply, "status": "applied", "version_id": version.id, "changed_ids": ids,
            "diff": script_edits.diff({"scenes": []}, version.content, ids, []), "question": None, "options": [],
            "path": kind}
