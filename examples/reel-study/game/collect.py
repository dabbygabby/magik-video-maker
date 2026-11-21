"""Hand briefs to the helpers and collect what they hand back, untouched.

Guessers and judges are read-only helper Claudes that start with none of this project's notes. They cannot write
files, so each replies with one JSON object. This script takes that reply out of the helper's own saved transcript
(never retyped by anyone), saves it, and writes down every tool call the helper made so peeking would show.

    python collect.py brief <folder> --kind book|twin|judge|briefer|hook_book|hook_twin|hook_judge
    python collect.py save <transcript.jsonl> <folder> --kind guess|verdict|brief
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALLOWED_TOOLS = {"Read"}
# which brief file each kind of helper gets, and whether it keeps the rulebook-only paragraphs
# (reels 1-2 were played this way, by helpers that read their folder; later reels go through runner.py)
BRIEFS = {"book": ("subagent/guesser.md", True), "twin": ("subagent/guesser.md", False),
          "judge": ("subagent/judge.md", False), "briefer": ("subagent/briefer.md", False),
          "hook_book": ("subagent/hook_guesser.md", True), "hook_twin": ("subagent/hook_guesser.md", False),
          "hook_judge": ("subagent/hook_judge.md", False)}
REPORT_TOOLS = {"SubagentHandback"}


def render_brief(kind: str, folder: Path) -> str:
    """The brief for one helper: the text under the first '---' line, with the rulebook-only paragraphs kept
    (book) or dropped (twin)."""
    name, with_book = BRIEFS[kind]
    src = (HERE / "briefs" / name).read_text()
    body = src.split("\n---\n", 1)[1].strip()
    out = []
    for para in re.split(r"\n\s*\n", body):
        if para.startswith("BOOK ONLY:"):
            if not with_book:
                continue
            para = para[len("BOOK ONLY:"):].strip()
        out.append(para)
    return "\n\n".join(out).replace("{{TABLE}}", str(folder)) + "\n"


def read_transcript(path: Path) -> tuple[str, list[dict]]:
    """The helper's final report text and its tool calls [{tool, target}], in order."""
    report, calls = "", []
    for line in path.read_text().splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("type") != "assistant":
            continue
        content = (row.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if block.get("type") == "text" and block.get("text", "").strip():
                report = block["text"]
            if block.get("type") != "tool_use":
                continue
            args = block.get("input") or {}
            if block.get("name") in REPORT_TOOLS:
                texts = [v for v in args.values() if isinstance(v, str)]
                if texts:
                    report = max(texts, key=len)
                continue
            target = next((str(args[k]) for k in ("file_path", "path", "command", "pattern", "url", "query")
                           if args.get(k)), "")
            calls.append({"tool": block.get("name"), "target": target})
    return report, calls


def extract_json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise SystemExit("the helper's reply holds no JSON object")
    return json.loads(text[start:end + 1])


def audit(calls: list[dict], folder: Path) -> list[str]:
    """Every tool call that was not a Read inside the helper's own folder."""
    world = folder.resolve()
    bad = []
    for c in calls:
        inside = False
        if c["tool"] in ALLOWED_TOOLS and c["target"]:
            try:
                inside = Path(c["target"]).resolve().is_relative_to(world)
            except OSError:
                inside = False
        if not inside:
            bad.append(f"{c['tool']} {c['target']}".strip())
    return bad


def save(transcript: Path, folder: Path, kind: str) -> int:
    report, calls = read_transcript(transcript)
    data = extract_json(report)
    bad = audit(calls, folder)
    opened = [Path(c["target"]).name for c in calls if c["tool"] == "Read"]
    (folder / "audit.json").write_text(json.dumps(
        {"tool_calls": calls, "outside_its_folder": bad, "files_read": opened}, indent=2, ensure_ascii=False))
    if kind == "guess":
        (folder / "guess.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
        wrote = "guess.json"
    elif kind == "brief":
        (folder / "brief_of_reel.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
        wrote = "brief_of_reel.json"
    else:
        for key in ("verdict_1", "verdict_2"):
            if key not in data:
                raise SystemExit(f"the judge's reply has no {key}")
            (folder / f"{key}.json").write_text(json.dumps(data[key], indent=2, ensure_ascii=False))
        wrote = "verdict_1.json, verdict_2.json"
    verdict = "CLEAN" if not bad else "LOOKED OUTSIDE: " + "; ".join(bad)
    print(f"{folder.name}: wrote {wrote}; read {len(opened)} files; {verdict}")
    return 1 if bad else 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("brief")
    b.add_argument("folder", type=Path)
    b.add_argument("--kind", choices=sorted(BRIEFS), required=True)
    s = sub.add_parser("save")
    s.add_argument("transcript", type=Path)
    s.add_argument("folder", type=Path)
    s.add_argument("--kind", choices=["guess", "verdict", "brief"], required=True)
    args = ap.parse_args()
    if args.cmd == "brief":
        (args.folder / "brief.md").write_text(render_brief(args.kind, args.folder.resolve()))
        print(args.folder / "brief.md")
    else:
        sys.exit(save(args.transcript, args.folder.resolve(), args.kind))


if __name__ == "__main__":
    main()
