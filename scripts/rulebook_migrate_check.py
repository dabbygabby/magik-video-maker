"""Check one prompt's move into the rulebook: the rewritten template filled with its rules must equal the prompt as it
was before the move (git HEAD), character for character.

    .venv/bin/python scripts/rulebook_migrate_check.py s0_script [--base HEAD]

Reads rules/rulebook/migration/<name>.md (the template with {{rules:<section>}} slots; it replaces prompts/<name>.md
only when the whole rulebook is built, so running jobs never see a half-moved prompt) and
rules/rulebook/migration/<name>.json ({"sections": {...}, "rules": [...]}). Prints OK, or the first differences.
"""
from __future__ import annotations

import difflib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reelgen import rulebook  # noqa: E402


def check(name: str, base: str = "HEAD") -> bool:
    original = subprocess.run(["git", "show", f"{base}:prompts/{name}.md"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout
    template = (ROOT / "rules" / "rulebook" / "migration" / f"{name}.md").read_text(encoding="utf-8")
    frag = json.loads((ROOT / "rules" / "rulebook" / "migration" / f"{name}.json").read_text(encoding="utf-8"))
    book = {"sections": frag["sections"], "rules": frag["rules"]}
    rulebook.validate(book)
    for sid in frag["sections"]:
        if not sid.startswith(name + "."):
            print(f"{name}: section {sid} must start with '{name}.'")
            return False
        if "{{rules:" + sid + "}}" not in template:
            print(f"{name}: section {sid} has no slot in the template")
            return False
    unused = [p["section"] for r in frag["rules"] for p in r.get("placements") or []
              if p["section"] not in frag["sections"]]
    if unused:
        print(f"{name}: placements in unknown sections {unused}")
        return False
    out = rulebook.expand(template, book)
    if out == original:
        n = len(frag["rules"])
        kept = sum(len(r["placements"][0]["text"]) for r in frag["rules"] if r.get("placements"))
        print(f"{name}: OK ({n} rules, {kept} of {len(original)} characters now live in the rulebook)")
        return True
    print(f"{name}: DIFFERENT")
    for line in list(difflib.unified_diff(original.splitlines(True), out.splitlines(True), "original", "rebuilt"))[:60]:
        sys.stdout.write(line if line.endswith("\n") else line + "\n")
    return False


if __name__ == "__main__":
    args = sys.argv[1:]
    base = "HEAD"
    if "--base" in args:
        i = args.index("--base")
        base = args[i + 1]
        del args[i:i + 2]
    sys.exit(0 if all(check(a, base) for a in args) else 1)
