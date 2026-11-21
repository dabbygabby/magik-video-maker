"""The reel study's export: what winning reels do, learnt in the reel-study experiment (examples/reel-study).

The old playbook (published versions, the `{{playbook}}` prompt section) is retired (decision 0022): its lessons are
rules `study.*` in the rulebook. What stays is reading the experiment's own export, which the proposals
(`reelgen.studio.proposals`) compare with the rulebook.

- `fetch` runs the experiment's own export (`examples/reel-study/game/playbook.py export`): proven rules, patterns,
  confirmed beliefs, numbers (per format and per language), techniques and hypotheses, each with its evidence.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from reelgen.config import ROOT

SOURCE = ROOT / "examples" / "reel-study" / "game"


def fetch(source: Path | None = None, timeout: int = 120) -> dict:
    """The experiment's current playbook, exported as one JSON (it reads its own files; nothing is copied by hand)."""
    folder = Path(source or SOURCE)
    script = folder / "playbook.py"
    if not script.exists():
        raise ValueError(f"no reel-study playbook at {folder}")
    p = subprocess.run([sys.executable, str(script), "export"], cwd=folder, capture_output=True, text=True,
                       timeout=timeout)
    if p.returncode != 0:
        raise ValueError("the reel-study export failed: " + (p.stderr or p.stdout)[-400:])
    data = json.loads(p.stdout)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("the reel-study export has no items")
    return data
