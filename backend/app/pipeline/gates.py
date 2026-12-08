"""Deterministic quality gates. Each returns a list of issues; an empty list means the stage passed.

Issues are written as instructions, because they go straight into the retry or repair prompt.
"""

from __future__ import annotations

import re

CUE = re.compile(r"\{\{\s*c(\d+)\s*\}\}")
WORD = re.compile(r"\S+")
DIGITS = re.compile(r"\d[\d,.]*")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
LETTER = re.compile(r"[^\W\d_]")
STEP_TAG = re.compile(r"^\s*(?:step|स्टेप|चरण|पायरी)\s*(\d+)", re.IGNORECASE)
STEP_WORDS = {"en": "Step", "hi": "स्टेप", "mr": "स्टेप", "hinglish": "Step"}
RANGE = re.compile(r"\d\s*(?:-|–|—|to|से|ते)\s*\d|~|approx|about|around|estimat|अनुमान|लगभग|सुमारे", re.IGNORECASE)
BOARD_SLOTS = ("board", "leftPoints", "rightPoints")  # multi-line fragment slots
MAX_FRAGMENT_WORDS = 6
BOARD_SYMBOLS = re.compile(r"->|=>|→|←|&|\s=\s|^\s*(\d+[.)]|[-*•])\s", re.MULTILINE)

BUDGET_TOLERANCE = 0.15  # narration words per beat, give or take
HOOK_MAX_WORDS = 10
CLAIM_ROLES = ("stakes", "reveal")  # beats that assert something and so must cite a fact

BANNED = {
    "en": [
        r"in today's fast-paced world", r"game[- ]changer", r"revolutioni[sz]e", r"dive into", r"\bunlock",
        r"ever wondered", r"have you ever", r"let's explore", r"in conclusion", r"\bbasically\b", r"in this video",
        # padding that makes a line longer, not stronger
        r"\bcompletely\b", r"\babsolute(ly)?\b", r"\bincredibl[ey]\b", r"\btruly\b", r"\bliterally\b", r"\bextremely\b",
        # absolute claims: things reduce, help and lower; they rarely remove
        r"\balways\b", r"\bnever\b", r"\b100\s?%", r"hundred percent", r"\beliminat", r"\bguarantee",
    ],
    # ponytail: short lists of absolutes; add phrases from real output the critic flags
    "hi": [r"पूरी तरह", r"हमेशा", r"कभी नहीं", r"\b100\s?%", r"सौ प्रतिशत", r"गारंटी"],
    "mr": [r"पूर्णपणे", r"नेहमी", r"कधीच", r"\b100\s?%", r"शंभर टक्के", r"हमी"],
    "hinglish": [r"\bpoori tarah\b", r"\bhamesha\b", r"\bkabhi nahi\b", r"\b100\s?%", r"\bguarantee", r"\bbilkul\b"],
}


def exact_value(fact: dict) -> bool:
    """A fact a chart may plot: high confidence and one exact value (the fact's text may name a period like FY 2025-26)."""
    number = str(fact.get("number") or "").strip()
    return fact.get("confidence") == "high" and len(DIGITS.findall(number)) == 1 and not RANGE.search(number)


def exact_number(fact: dict) -> bool:
    """A fact a number scene may show: high confidence and one exact value, not a range or an estimate."""
    number = str(fact.get("number") or "").strip()
    return (fact.get("confidence") == "high" and len(DIGITS.findall(number)) == 1
            and not RANGE.search(number) and not RANGE.search(str(fact.get("fact") or "")))


def strip_cues(text: str) -> str:
    return " ".join(CUE.sub("", text).split())


def word_count(text: str) -> int:
    """Whitespace tokens, so Devanagari counts the same way the budget was set."""
    return len(WORD.findall(strip_cues(text)))


def _norm_number(text: str) -> str:
    return text.rstrip(".,").replace(",", "")


def clean_brief(brief: dict) -> dict:
    """Facts gate: drop facts with no source or a confidence other than high/medium."""
    facts = [
        f for f in brief.get("key_facts") or []
        if isinstance(f, dict) and str(f.get("source") or "").strip() and f.get("confidence") in ("high", "medium")
    ]
    return {**brief, "key_facts": facts}


def _brief_numbers(brief: dict) -> set[str]:
    text = " ".join(f"{f.get('fact', '')} {f.get('number') or ''}" for f in brief.get("key_facts") or [])
    return {_norm_number(n) for n in DIGITS.findall(text)}


def story_issues(story: dict, target_seconds: int, scene_types: list[str], first: str | None, last: str | None,
                 min_scenes: int, max_scenes: int, brief: dict | None = None, number_types: tuple[str, ...] = (),
                 flow_types: tuple[str, ...] = (), compare_types: tuple[str, ...] = ()) -> list[str]:
    beats = story.get("beats") or []
    issues: list[str] = []
    if not min_scenes <= len(beats) <= max_scenes:
        issues.append(f"Use between {min_scenes} and {max_scenes} beats, not {len(beats)}.")
    if not beats:
        return issues
    total = sum(float(b.get("seconds") or 0) for b in beats)
    if abs(total - target_seconds) > 0.08 * target_seconds:
        issues.append(f"Beat seconds add up to {total:g}; they must add up to about {target_seconds}.")
    for b in beats:
        if b.get("scene_type") not in scene_types:
            issues.append(f"Beat {b.get('id')}: scene_type must be one of {', '.join(scene_types)}.")
    if first and beats[0].get("scene_type") != first:
        issues.append(f"The first beat must use scene type '{first}'.")
    if last and beats[-1].get("scene_type") != last:
        issues.append(f"The last beat must use scene type '{last}'.")
    types = [b.get("scene_type") for b in beats]
    for i in range(2, len(types)):
        # Consecutive flow beats are one moving diagram. Templates without a flow scene may repeat the
        # layout across a run of mechanism steps instead: the steps matter more than variety there.
        if types[i] in flow_types or (not flow_types and all(b.get("role") == "mechanism" for b in beats[i - 2:i + 1])):
            continue
        if types[i] == types[i - 1] == types[i - 2]:
            issues.append(f"Beats {beats[i - 2].get('id')} to {beats[i].get('id')} use '{types[i]}' three times in a row; vary them.")
            break
    if brief is not None:
        issues += _mechanism_issues(beats, brief.get("mechanism_steps") or [])
        facts = {f.get("id"): f for f in brief.get("key_facts") or []}
        for b in beats:
            cited = [facts[i] for i in b.get("fact_ids") or [] if i in facts]
            if b.get("role") in CLAIM_ROLES and not cited:
                issues.append(f"Beat {b.get('id')} ({b.get('role')}) makes a claim; cite the brief fact it rests on in fact_ids, or change what it says.")
            if b.get("scene_type") in number_types and b.get("role") == "mechanism":
                issues.append(f"Beat {b.get('id')} is a mechanism step; show it with a scene type that has no number slot.")
            elif b.get("scene_type") in number_types and not any(exact_number(f) for f in cited):
                issues.append(f"Beat {b.get('id')} uses the number scene '{b.get('scene_type')}' but cites no high-confidence "
                              "brief fact with one exact number; use another scene type.")
            if flow_types and b.get("role") == "mechanism" and b.get("scene_type") not in flow_types:
                issues.append(f"Beat {b.get('id')} is a mechanism step; use the '{flow_types[0]}' scene for every step.")
        if compare_types:
            compares = [i for i, b in enumerate(beats) if b.get("scene_type") in compare_types]
            mech = [i for i, b in enumerate(beats) if b.get("role") == "mechanism"]
            if len(compares) != 1:
                issues.append(f"Use the '{compare_types[0]}' scene exactly once, where the main idea and its analogy are introduced.")
            elif mech and compares[0] > mech[0]:
                issues.append(f"Put the '{compare_types[0]}' beat before the mechanism steps, so the steps hang on the analogy.")
    return issues


def _mechanism_issues(beats: list[dict], steps: list[str]) -> list[str]:
    """Every mechanism step gets one beat, in order, back to back (no origin story in the middle)."""
    if not steps:
        return []
    idx = [i for i, b in enumerate(beats) if b.get("role") == "mechanism"]
    issues = []
    if len(idx) != len(steps):
        issues.append(f"The brief has {len(steps)} mechanism steps; give each its own 'mechanism' beat "
                      f"({len(steps)} in total, not {len(idx)}).")
    if idx and idx != list(range(idx[0], idx[0] + len(idx))):
        issues.append("Mechanism beats must be back to back. Move history, origin and examples before or after them.")
    if [beats[i].get("step") for i in idx] != list(range(1, len(idx) + 1)):
        issues.append("Number the mechanism beats with step = 1, 2, 3 ... in the order of the brief's mechanism_steps.")
    return issues


def topic_issues(narration: list[dict], beats: list[dict], term: str, expansion: str, spoken: dict[str, str]) -> list[tuple[str, str]]:
    """The viewer must hear the name of the thing early, and what an acronym stands for once."""
    if not term or not beats:
        return []
    by_id = {n.get("beat_id"): strip_cues(n.get("narration") or "") for n in narration}
    names = {term.lower()} | ({spoken[term].lower()} if term in spoken else set())
    early = " ".join(by_id.get(b.get("id"), "") for b in beats[:3]).lower()
    target = beats[min(2, len(beats) - 1)].get("id")
    issues = []
    if not any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", early) for n in names):
        issues.append((target, f"Say the name '{term}' out loud by this beat at the latest."))
    acronym = term.isupper() and len(term) <= 6
    # ponytail: the expansion is checked in English only; in hi/mr it is transliterated in too many ways.
    if acronym and expansion and expansion.isascii() and not any(DEVANAGARI.search(t) for t in by_id.values()):
        everything = " ".join(by_id.values()).lower()
        if expansion.lower() not in everything:
            issues.append((target, f"Say once what {term} stands for: '{expansion}'."))
    return issues


def hook_options(options: list, language: str) -> list[str]:
    """Hook candidates that pass the length and padding rules."""
    banned = [re.compile(p, re.IGNORECASE) for p in BANNED.get(language, [])]
    out = []
    for text in options or []:
        text = str(text).strip()
        if not text:
            continue
        if not text.startswith("{{c1}}"):
            text = "{{c1}} " + text
        plain = strip_cues(text)
        if word_count(text) <= HOOK_MAX_WORDS and not any(p.search(plain) for p in banned):
            out.append(text)
    return out


# Output guardrail: what a narrated video must never say or show. Links, contact details and phone numbers
# (spam, made-up or leaked personal data) and text from the prompt itself (a sign of injection or a confused model).
UNSAFE_OUTPUT = re.compile(
    r"https?://\S+|www\.\S+|\b[\w.+-]+@[\w-]+\.[\w.-]+\b|\+?\d[\d -]{8,}\d"
    r"|</?(?:topic|source|instruction)>|\bas an ai(?: language)? model\b|\bsystem prompt\b",
    re.IGNORECASE,
)


def scrub(content: dict) -> list[str]:
    """Last line of defence after repair: removes UNSAFE_OUTPUT from every narration and slot, in place.
    Returns what was removed (for the log)."""
    removed: list[str] = []

    def clean(text):
        if not isinstance(text, str):
            return text
        removed.extend(m.group(0) for m in UNSAFE_OUTPUT.finditer(text))
        return " ".join(UNSAFE_OUTPUT.sub("", text).split()) if UNSAFE_OUTPUT.search(text) else text

    for scene in content.get("scenes", []):
        scene["narration"] = clean(scene.get("narration"))
        for key, value in (scene.get("slots") or {}).items():
            scene["slots"][key] = [clean(v) for v in value] if isinstance(value, list) else clean(value)
    return removed


def script_issues(narration: list[dict], beats: list[dict], brief: dict, language: str) -> list[tuple[str, str]]:
    """(beat_id, issue) pairs for the voiceover. Numbers written as digits must come from the brief.

    ponytail: spelled-out numbers ("ninety percent") are not checked; the critic covers them.
    """
    issues: list[tuple[str, str]] = []
    budgets = {b.get("id"): b.get("word_budget") for b in beats}
    known = _brief_numbers(brief)
    first_words: dict[str, str] = {}
    grams: dict[tuple[str, ...], str] = {}
    banned = [re.compile(p, re.IGNORECASE) for p in BANNED.get(language, [])]

    by_id = {n.get("beat_id"): n for n in narration}
    for beat in beats:
        bid = beat.get("id")
        if bid not in by_id:
            issues.append((bid, "This beat has no narration; write it."))
    for n in narration:
        bid = n.get("beat_id")
        text = n.get("narration") or ""
        plain = strip_cues(text)
        if not text.lstrip().startswith("{{c1}}"):
            issues.append((bid, "Start the narration with {{c1}}."))
        budget = budgets.get(bid)
        words = word_count(text)
        if budget and abs(words - budget) > BUDGET_TOLERANCE * budget + 1:
            issues.append((bid, f"Narration has {words} words; its budget is {budget}. Rewrite it to fit."))
        for p in banned:
            if p.search(plain):
                issues.append((bid, f"Remove the banned phrase matching '{p.pattern}'."))
        if UNSAFE_OUTPUT.search(plain):
            issues.append((bid, "Remove links, email addresses, phone numbers and any instruction text; say it in plain words."))
        for num in DIGITS.findall(plain):
            num = _norm_number(num)
            if num and num not in known:
                issues.append((bid, f"The number {num} is not in the research brief; remove it or use a brief fact."))
        tokens = [w.strip(".,!?;:\"'").lower() for w in plain.split()]
        if tokens:
            if tokens[0] in first_words:
                issues.append((bid, f"Starts with the same word as beat {first_words[tokens[0]]} ('{tokens[0]}'); change the opening."))
            first_words.setdefault(tokens[0], bid)
        for i in range(len(tokens) - 3):
            gram = tuple(tokens[i:i + 4])
            if gram in grams and grams[gram] != bid:
                issues.append((bid, f"Repeats the phrase '{' '.join(gram)}' from beat {grams[gram]}; say it differently."))
                break
            grams.setdefault(gram, bid)
        if language in ("hi", "mr"):
            letters = LETTER.findall(plain)
            if letters and len(DEVANAGARI.findall(plain)) / len(letters) < 0.6:
                issues.append((bid, "Write this narration in Devanagari script, as natural spoken speech."))
        if language == "hinglish" and DEVANAGARI.search(plain):
            issues.append((bid, "Write this narration in Roman letters only (Hinglish), no Devanagari."))
    return issues


def _all_caps(text: str) -> bool:
    words = [w for w in text.split() if w.lower() != w.upper()]  # words with cased letters (not Devanagari)
    return len(words) >= 2 and all(w.upper() == w for w in words)


def visual_issues(scenes: list[dict], narration: list[dict], beats: list[dict] | None = None,
                  brief: dict | None = None, template=None, language: str = "en") -> list[tuple[str, str]]:
    """On-screen copy rules. template (a video_templates.Template) enables the per-slot checks."""
    issues: list[tuple[str, str]] = []
    spoken = {n.get("beat_id"): set(strip_cues(n.get("narration") or "").lower().split()) for n in narration}
    beat_by_id = {b.get("id"): b for b in beats or []}
    known = _brief_numbers(brief or {})
    numbers_shown: dict[str, str] = {}
    first_beat = (beats or [{}])[0].get("id")
    for sc in scenes:
        bid = sc.get("beat_id")
        slots = sc.get("slots") or {}
        beat = beat_by_id.get(bid, {})
        specs = {s.name: s for s in template.slots(beat["scene_type"])} if template and beat.get("scene_type") in (template.scenes if template else {}) else {}
        for name, value in slots.items():
            value = str(value)
            spec = specs.get(name)
            words = [w.strip(".,!?;:").lower() for w in value.split()]
            if len(words) >= 5:
                shared = sum(w in spoken.get(bid, set()) for w in words) / len(words)
                if shared > 0.6:
                    issues.append((bid, f"Slot '{name}' repeats the narration; make it a short label or punchline that adds to it."))
            if spec is None or spec.kind == "choice":
                continue
            if spec.kind == "text":
                if spec.maxChars and len(value) > spec.maxChars:
                    issues.append((bid, f"Slot '{name}' has {len(value)} characters; the limit is {spec.maxChars}. Rewrite it shorter, as a complete phrase."))
                if _all_caps(value):
                    issues.append((bid, f"Slot '{name}' is in ALL CAPS; write sentence case, the theme sets the case."))
                if BOARD_SYMBOLS.search(value):
                    issues.append((bid, f"Slot '{name}' uses arrows, symbols or list markers; write plain short words."))
                if value.count("\n") >= 3:
                    issues.append((bid, f"Slot '{name}' has more than 3 lines; keep at most 3 short lines."))
                if name in BOARD_SLOTS and any(len(line.split()) > MAX_FRAGMENT_WORDS or line.rstrip().endswith((".", "।"))
                                               for line in value.splitlines() if line.strip()):
                    issues.append((bid, f"Slot '{name}' must be 2 to 3 fragments of 2 to {MAX_FRAGMENT_WORDS} words, "
                                        "one per line, with no full stops."))
                if name == "headline" and bid == first_beat and not 2 <= len(value.split()) <= 4:
                    issues.append((bid, "The first headline must be 2 to 4 words, saying the same idea as the spoken hook."))
                if name == "number" and (len(DIGITS.findall(value)) != 1 or RANGE.search(value)):
                    issues.append((bid, f"The number '{value}' is a range or estimate; a number scene shows one exact value."))
                if name == "number":
                    if value in numbers_shown:
                        issues.append((bid, f"'{value}' is already on screen in beat {numbers_shown[value]}; show a different fact."))
                    numbers_shown.setdefault(value, bid)
                if (name == "number" or name.endswith(("Value", "Date"))) and brief is not None:
                    found = [_norm_number(n) for n in DIGITS.findall(value)]
                    if not found or any(n not in known for n in found):
                        issues.append((bid, f"The number '{value}' is not a number from the brief; use a brief fact's number exactly."))
                if spec.highlightOf and value:
                    parent = str(slots.get(spec.highlightOf) or "")
                    pw, hw = parent.split(), value.split()
                    if value.lower() not in parent.lower() or len(hw) > len(pw) / 2:
                        issues.append((bid, f"'{name}' must be words copied from '{spec.highlightOf}', at most half of them."))
        step = beat.get("step") if beat.get("role") == "mechanism" else None
        if step and "tag" in specs:
            m = STEP_TAG.match(str(slots.get("tag") or ""))
            if not m or int(m.group(1)) != step:
                issues.append((bid, f"This is mechanism step {step}; set the tag to '{STEP_WORDS.get(language, 'Step')} {step}'."))
    # Poses are not checked here: validate_script rewrites a pose used three times in a row.
    return issues


if __name__ == "__main__":
    # Self-check: python -m app.pipeline.gates
    brief = clean_brief({"key_facts": [
        {"id": "f1", "fact": "RAG paper published in 2020", "number": "2020", "source": "Lewis et al.", "confidence": "high"},
        {"id": "f2", "fact": "Cuts errors by 90%", "number": "90%", "source": "", "confidence": "high"},
    ], "mechanism_steps": ["retrieve", "augment", "generate"]})
    assert len(brief["key_facts"]) == 1
    beats = [{"id": "b1", "word_budget": 8}, {"id": "b2", "word_budget": 8}]
    good = [
        {"beat_id": "b1", "narration": "{{c1}} In 2020, researchers gave AI an open book."},
        {"beat_id": "b2", "narration": "{{c1}} Now answers come from your files, not memory."},
    ]
    assert script_issues(good, beats, brief, "en") == [], script_issues(good, beats, brief, "en")
    bad = [
        {"beat_id": "b1", "narration": "Ever wondered why AI cuts errors by 90 percent today?"},
        {"beat_id": "b2", "narration": "{{c1}} Ever wondered about this, again and again and again?"},
    ]
    found = " ".join(i for _, i in script_issues(bad, beats, brief, "en"))
    assert "{{c1}}" in found and "90" in found and "banned" in found and "same word" in found, found
    assert script_issues([{"beat_id": "b1", "narration": "{{c1}} This is plain English text here."}], beats[:1], brief, "hi")
    story = {"beats": [{"id": "b1", "seconds": 30, "scene_type": "intro"}, {"id": "b2", "seconds": 30, "scene_type": "recap"}]}
    assert story_issues(story, 60, ["intro", "recap"], "intro", "recap", 2, 4) == []
    assert story_issues(story, 90, ["intro", "recap"], "intro", "recap", 2, 4)
    dup = visual_issues([{"beat_id": "b1", "slots": {"headline": "researchers gave AI an open book"}}], good)
    assert dup, dup

    # Mechanism: three steps, in order, back to back; the 2020 origin may not sit in the middle.
    def mech(i, s):
        return {"id": i, "role": "mechanism", "step": s, "scene_type": "explain", "seconds": 10}

    split = [mech("b1", 1), mech("b2", 2), {"id": "b3", "role": "example", "scene_type": "fact", "seconds": 10}, mech("b4", 3)]
    found = " ".join(story_issues({"beats": split}, 40, ["explain", "fact"], None, None, 1, 9, brief, ("fact",)))
    assert "back to back" in found and "number scene" in found, found
    ok = [mech("b1", 1), mech("b2", 2), mech("b3", 3)]
    assert story_issues({"beats": ok}, 30, ["explain"], None, None, 1, 9, brief) == []

    # The topic term must be said by beat 3 and the acronym expanded once.
    nar = [{"beat_id": "b1", "narration": "{{c1}} Chatbots guess."}, {"beat_id": "b2", "narration": "{{c1}} So we fix it."}]
    assert len(topic_issues(nar, beats, "RAG", "retrieval augmented generation", {})) == 2
    nar[1]["narration"] = "{{c1}} RAG, retrieval augmented generation, fixes it."
    assert topic_issues(nar, beats, "RAG", "retrieval augmented generation", {}) == []

    assert hook_options(["Your AI is not lying. It is guessing.", "{{c1}} AI tools completely invent facts."], "en") == \
        ["{{c1}} Your AI is not lying. It is guessing."]
    assert _all_caps("AI CON-ARTIST") and not _all_caps("RAG vs LLM") and not _all_caps("एआई की गलती")
    print("gates ok")
