"""Compares model setups for the writing stages on the 10-topic set.

    uv run python scripts/compare_models.py --setups scripts/model_setups.example.json --critic <model> [--out DIR]
        [--languages en,hi] [--export 5]

For every setup, topic and language: run the chain, voice it, and write one CSV row (topic, language,
setup, critic scores, gate failures, duration, cost, seconds). The critic model is fixed for every setup
and must not be one of the writers being compared, or it would grade its own work.

Then the first --export topics (first language) of each setup are rendered and copied to <out>/blind/
under random names, for a person to rank side by side. The answer key is <out>/blind-key.csv: do not
open it before ranking. Re-running skips rows already in the CSV.
"""

from __future__ import annotations

import argparse
import csv
import json
import secrets
import shutil
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app  # noqa: E402,F401  (logging)
from app.pipeline.chain import run_chain  # noqa: E402
from app.providers.llm.factory import get_llm_provider  # noqa: E402
from app.services import narration  # noqa: E402
from app.services.render import render_template_script  # noqa: E402
from app.video_templates import registry, validate_script  # noqa: E402

TOPICS = [
    "How RAG (retrieval augmented generation) stops AI chatbots from making things up",
    "How a UPI payment moves money between two banks in seconds",
    "How vaccines train your immune system",
    "How GPS on your phone finds your location",
    "Why the ozone hole is healing",
    "How compound interest grows your savings",
    "Why the sky is blue",
    "How a noise-cancelling headphone cancels sound",
    "How your credit score is calculated",
    "Why monsoon rain arrives in June in India",
]
WRITERS = ("story", "script", "repair")
FIELDS = ["topic", "language", "setup", "scores", "min_score", "gate_failures", "duration_seconds", "target_seconds",
          "cost_usd", "chain_seconds", "calls", "error"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--setups", required=True, help="JSON: {setup name: {stage: [model, fallback ...]}}")
    ap.add_argument("--critic", required=True, help="the one critic model for every setup")
    ap.add_argument("--out", default="media/model-compare")
    ap.add_argument("--languages", default="en")
    ap.add_argument("--template", default="template2")
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--export", type=int, default=5)
    args = ap.parse_args()

    setups: dict[str, dict[str, list[str]]] = json.loads(Path(args.setups).read_text(encoding="utf-8"))
    for name, stages in setups.items():
        writers = {m for stage in WRITERS for m in stages.get(stage, [])}
        if args.critic in writers:
            sys.exit(f"setup {name!r} writes with the critic model {args.critic}; pick a different critic")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / "results.csv"
    done = set()
    if csv_path.exists():
        with csv_path.open(encoding="utf-8") as f:
            done = {(r["topic"], r["language"], r["setup"]) for r in csv.DictReader(f)}
    provider = get_llm_provider()
    template = registry.get(args.template)
    languages = [lang.strip() for lang in args.languages.split(",") if lang.strip()]

    new_file = not csv_path.exists()
    with csv_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for name, stages in setups.items():
            stage_models = {**stages, "critic": [args.critic]}
            for t, topic in enumerate(TOPICS):
                for lang in languages:
                    if (topic, lang, name) in done:
                        continue
                    row = run_one(provider, template, topic, lang, name, stage_models, args.seconds,
                                  out / name / f"{t + 1:02d}-{lang}", render=t < args.export and lang == languages[0])
                    writer.writerow(row)
                    f.flush()
                    print(name, lang, topic[:40], row["min_score"], row["gate_failures"], row["error"] or "", flush=True)

    export_blind(out, setups, args.export, languages[0])


def run_one(provider, template, topic, lang, setup, stage_models, seconds, run_dir: Path, render: bool) -> dict:
    run_dir.mkdir(parents=True, exist_ok=True)
    row = {"topic": topic, "language": lang, "setup": setup, "target_seconds": seconds, "error": ""}
    try:
        project = SimpleNamespace(id=uuid.uuid4(), topic=topic, language=lang, audience="general",
                                  explanation_level="beginner", duration_seconds=seconds)
        started = time.monotonic()
        raw = run_chain(provider, project, template, run_dir, stage_models)
        row["chain_seconds"] = round(time.monotonic() - started, 1)
        clean, _ = validate_script(template, raw)
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        scores = summary.get("scores") or {}
        content = narration.narrate_template_script(clean, lang, run_dir / "audio", seconds)
        (run_dir / "scenes.json").write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
        row |= {"scores": json.dumps(scores), "min_score": min(scores.values()) if scores else "",
                "gate_failures": len(summary.get("issues_left") or []),
                "duration_seconds": round(narration.video_seconds(content), 1),
                "cost_usd": summary.get("cost_usd") if summary.get("cost_usd") is not None else "",
                "calls": summary.get("calls")}
        if render:
            render_template_script(content, run_dir, "video", run_dir / "audio")
    except Exception as exc:  # recorded; a re-run retries it
        row["error"] = f"{type(exc).__name__}: {exc}"[:300]
    return row


def export_blind(out: Path, setups: dict, count: int, language: str) -> None:
    """The rendered videos under random names, with the key in a separate file."""
    blind = out / "blind"
    shutil.rmtree(blind, ignore_errors=True)
    blind.mkdir()
    rows = []
    for name in setups:
        for t in range(count):
            video = out / name / f"{t + 1:02d}-{language}" / "video.mp4"
            if video.is_file():
                code = secrets.token_hex(3)
                shutil.copy(video, blind / f"{code}.mp4")
                rows.append({"file": f"{code}.mp4", "setup": name, "topic": TOPICS[t]})
    rows.sort(key=lambda r: r["file"])  # random order, not grouped by setup
    with (out / "blind-key.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file", "setup", "topic"])
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} videos in {blind}; the key is in {out / 'blind-key.csv'} (open it after ranking)")


if __name__ == "__main__":
    main()
