#!/usr/bin/env python3
"""
docs.py — deterministic helper for the fullstack-builder memory system.

Manages three stores (see references/memory.md):
  - committed  docs/                  durable, version-controlled project memory
  - gitignored .claude/state/         per-session scratch state
  - global     ~/claude-fullstack/    cross-project user preferences

Stdlib only. Run `python docs.py --help` or `python docs.py <command> --help`.

Conventions enforced here so callers don't have to format files by hand:
  - decisions/ are auto-numbered ADRs (0001-title.md), append-only
  - journal/ entries are dated (YYYY-MM-DD-slug.md), append-only
  - prefs writes are NOT silent at the workflow level: this script will write,
    but the SKILL.md instructs the model to confirm with the user first.
"""

import argparse
import datetime as _dt
import os
import re
import sys
from pathlib import Path

DURABLE_FILES = [
    "architecture.md",
    "data-model.md",
    "api.md",
    "conventions.md",
    "testing.md",
]

STUBS = {
    "architecture.md": "# Architecture\n\nStack chosen and why. High-level structure. Cloud target (if decided).\n",
    "data-model.md": "# Data model\n\nEntities, relationships, schema notes.\n",
    "api.md": "# API surface\n\nEndpoints, request/response shapes, auth requirements per route.\n",
    "conventions.md": "# Conventions\n\nDRY rules, naming, file layout, componentisation laws in force.\n",
    "testing.md": "# Testing\n\nAgreed test scenarios and the frontend manual checklist.\n",
}

STATE_DIR_REL = Path(".claude") / "state"
STATE_FILE = "scratch.md"
GITIGNORE_ENTRY = ".claude/state/"


def _now_date() -> str:
    return _dt.date.today().isoformat()


def slugify(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return re.sub(r"-+", "-", text).strip("-") or "untitled"


def project_root(args) -> Path:
    return Path(args.root).resolve()


def docs_dir(args) -> Path:
    return project_root(args) / "docs"


def read_content(args) -> str:
    """Content from --from FILE (or --from - for stdin) or --content STRING.

    Returns "" when neither is supplied. We never read stdin implicitly: in a
    non-interactive shell that would block on EOF, so stdin is opt-in via
    `--from -`.
    """
    from_file = getattr(args, "from_file", None)
    if from_file:
        if from_file == "-":
            return sys.stdin.read()
        return Path(from_file).read_text()
    if getattr(args, "content", None) is not None:
        return args.content
    return ""


def global_home() -> Path:
    env = os.environ.get("CLAUDE_FULLSTACK_HOME")
    if env:
        return Path(env).expanduser()
    return Path.home() / "claude-fullstack"


def prefs_path() -> Path:
    return global_home() / "preferences.md"


# ---------------------------------------------------------------- commands


def cmd_init(args) -> int:
    root = project_root(args)
    d = docs_dir(args)
    (d / "decisions").mkdir(parents=True, exist_ok=True)
    (d / "journal").mkdir(parents=True, exist_ok=True)
    for name, stub in STUBS.items():
        f = d / name
        if not f.exists():
            f.write_text(stub)
    # scratch state
    (root / STATE_DIR_REL).mkdir(parents=True, exist_ok=True)
    scratch = root / STATE_DIR_REL / STATE_FILE
    if not scratch.exists():
        scratch.write_text("# Session scratch (gitignored)\n\n")
    # gitignore
    gi = root / ".gitignore"
    existing = gi.read_text() if gi.exists() else ""
    if GITIGNORE_ENTRY not in existing:
        with gi.open("a") as fh:
            if existing and not existing.endswith("\n"):
                fh.write("\n")
            fh.write(GITIGNORE_ENTRY + "\n")
    # Install an IN-REPO copy of this helper. Runs observed the agent reasoning
    # "no docs.py in-repo — docs are just markdown" and hand-writing ADRs, which
    # bypassed the helper's auto-numbering / no-clobber / friction guarantees. A
    # real in-repo copy reads as project tooling the agent reaches for, and it
    # travels with the repo for teammates who don't have the skill installed.
    repo_tool = d / "docs.py"
    try:
        repo_tool.write_text(Path(__file__).read_text())
        installed_tool = True
    except Exception as e:  # pragma: no cover - best effort
        installed_tool = False
        print(f"(could not install in-repo helper: {e})", file=sys.stderr)
    print(f"Initialised docs/ at {d}")
    print(f"Gitignored {GITIGNORE_ENTRY}")
    if installed_tool:
        print(f"Installed in-repo helper at {repo_tool}")
        print("Use it for ALL writes:  python docs/docs.py decision|journal|write ...")
    return 0


def _print_file(path: Path, header: str | None = None) -> None:
    if header:
        print(f"\n===== {header} =====")
    if path.exists():
        print(path.read_text().rstrip("\n"))
    else:
        print(f"(missing: {path})")


def cmd_read(args) -> int:
    d = docs_dir(args)
    if args.file:
        _print_file(d / args.file)
        return 0
    if not args.all:
        print("Specify --file NAME or --all", file=sys.stderr)
        return 2
    if not d.exists():
        print("(no docs/ yet — greenfield project)")
        return 0
    for name in DURABLE_FILES:
        _print_file(d / name, header=name)
    # decisions
    dec = sorted((d / "decisions").glob("*.md"))
    if dec:
        print("\n===== decisions/ =====")
        for f in dec:
            print(f"\n--- {f.name} ---")
            print(f.read_text().rstrip("\n"))
    # latest journal entries
    jour = sorted((d / "journal").glob("*.md"))
    if jour:
        recent = jour[-args.journal_limit:]
        print(f"\n===== journal/ (latest {len(recent)} of {len(jour)}) =====")
        for f in recent:
            print(f"\n--- {f.name} ---")
            print(f.read_text().rstrip("\n"))
    # scratch
    scratch = project_root(args) / STATE_DIR_REL / STATE_FILE
    if scratch.exists():
        _print_file(scratch, header="scratch state (.claude/state)")
    return 0


def cmd_write(args) -> int:
    if args.file not in STUBS:
        print(f"Warning: {args.file} is not a standard durable file ({', '.join(DURABLE_FILES)})",
              file=sys.stderr)
    d = docs_dir(args)
    d.mkdir(parents=True, exist_ok=True)
    content = read_content(args)
    if not content:
        print("No content provided (use --from FILE, --content STR, or stdin).", file=sys.stderr)
        return 2
    (d / args.file).write_text(content if content.endswith("\n") else content + "\n")
    print(f"Wrote {d / args.file}")
    return 0


def cmd_decision(args) -> int:
    dec = docs_dir(args) / "decisions"
    dec.mkdir(parents=True, exist_ok=True)
    nums = []
    for f in dec.glob("*.md"):
        m = re.match(r"^(\d+)-", f.name)
        if m:
            nums.append(int(m.group(1)))
    n = (max(nums) + 1) if nums else 1
    slug = slugify(args.title)
    fname = dec / f"{n:04d}-{slug}.md"
    body = read_content(args)
    if not body:
        body = (
            f"# {n:04d} — {args.title}\n\n"
            f"Date: {_now_date()}\nStatus: accepted\n\n"
            "## Context\n\n## Decision\n\n## Rejected\n"
        )
    fname.write_text(body if body.endswith("\n") else body + "\n")
    print(f"Recorded decision {fname}")
    return 0


def cmd_journal(args) -> int:
    jour = docs_dir(args) / "journal"
    jour.mkdir(parents=True, exist_ok=True)
    fname = jour / f"{_now_date()}-{slugify(args.title)}.md"
    body = read_content(args)
    friction = getattr(args, "friction", None)
    if not body:
        # Auto-template path: a journal entry MUST carry a friction note. Runs
        # showed this field was never filled (it lived inside a template the agent
        # copied blind), so the skill's self-improvement signal produced nothing.
        # Refusing here makes friction a deliberate step, not a skippable field.
        if not friction:
            print(
                "Refusing to write a journal entry with no friction note.\n"
                'Pass --friction "..." describing where the skill helped or fought you\n'
                "this session — this is the signal used to improve the skill. Use\n"
                '--friction "none this session" only if there genuinely was none.',
                file=sys.stderr,
            )
            return 2
        body = (
            f"# {_now_date()} — {args.title}\n\n"
            "What changed: \nUser asked for: \nTested: \n\n"
            f"friction: {friction}\n"
        )
    elif friction and "friction:" not in body:
        body = body.rstrip("\n") + f"\n\nfriction: {friction}\n"
    # if a file for today+slug exists, append a separator rather than overwrite
    if fname.exists():
        with fname.open("a") as fh:
            fh.write("\n\n---\n\n" + body.rstrip("\n") + "\n")
    else:
        fname.write_text(body if body.endswith("\n") else body + "\n")
    print(f"Journaled {fname}")
    return 0


def cmd_state(args) -> int:
    root = project_root(args)
    sdir = root / STATE_DIR_REL
    scratch = sdir / STATE_FILE
    if args.show:
        _print_file(scratch)
        return 0
    if args.set is not None:
        sdir.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        line = f"- [{stamp}] {args.set}\n"
        with scratch.open("a") as fh:
            if not scratch.exists() or scratch.stat().st_size == 0:
                fh.write("# Session scratch (gitignored)\n\n")
            fh.write(line)
        print("Updated scratch state.")
        return 0
    print("Specify --show or --set TEXT", file=sys.stderr)
    return 2


def cmd_prefs(args) -> int:
    p = prefs_path()
    if args.show:
        if p.exists():
            print(p.read_text().rstrip("\n"))
        else:
            print(f"(no global preferences yet at {p})")
        return 0
    if args.append is not None:
        p.parent.mkdir(parents=True, exist_ok=True)
        existing = p.read_text() if p.exists() else "# Global preferences (cross-project)\n\n"
        if not existing.endswith("\n"):
            existing += "\n"
        existing += f"- {args.append}\n"
        p.write_text(existing)
        print(f"Appended to {p}")
        return 0
    print("Specify --show or --append TEXT", file=sys.stderr)
    return 2


# ---------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="fullstack-builder memory helper")
    parser.add_argument("--root", default=".", help="project root (default: cwd)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create docs/ skeleton and gitignore scratch state")

    p_read = sub.add_parser("read", help="read project memory")
    p_read.add_argument("--all", action="store_true", help="read everything (rehydrate)")
    p_read.add_argument("--file", help="read a single durable file")
    p_read.add_argument("--journal-limit", type=int, default=5, help="how many recent journal entries")

    p_write = sub.add_parser("write", help="write a durable docs file")
    p_write.add_argument("--file", required=True)
    p_write.add_argument("--from", dest="from_file", help="read content from this file")
    p_write.add_argument("--content", help="inline content")

    p_dec = sub.add_parser("decision", help="record an auto-numbered ADR")
    p_dec.add_argument("--title", required=True)
    p_dec.add_argument("--from", dest="from_file")
    p_dec.add_argument("--content")

    p_jour = sub.add_parser("journal", help="append a dated journal entry (friction note required)")
    p_jour.add_argument("--title", required=True)
    p_jour.add_argument("--from", dest="from_file")
    p_jour.add_argument("--content")
    p_jour.add_argument("--friction", help="where the skill helped or got in the way this session")

    p_state = sub.add_parser("state", help="gitignored session scratch state")
    p_state.add_argument("--set", help="append a scratch note")
    p_state.add_argument("--show", action="store_true")

    p_prefs = sub.add_parser("prefs", help="global cross-project preferences")
    p_prefs.add_argument("--append", help="append a preference (confirm with user first)")
    p_prefs.add_argument("--show", action="store_true")

    return parser


DISPATCH = {
    "init": cmd_init,
    "read": cmd_read,
    "write": cmd_write,
    "decision": cmd_decision,
    "journal": cmd_journal,
    "state": cmd_state,
    "prefs": cmd_prefs,
}


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return DISPATCH[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
