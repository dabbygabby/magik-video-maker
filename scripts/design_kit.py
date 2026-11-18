"""Draw and review the design kit v2 for a story bible.

    .venv/bin/python scripts/design_kit.py work/lucknow-p1/bible.json [--only rigs|views|props|extras|sets] [--force]
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rich.console import Console

from reelgen import design
from reelgen.config import load_config


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("bible", type=Path)
    ap.add_argument("--only", choices=["rigs", "views", "props", "extras", "sets"])
    ap.add_argument("--force", action="store_true", help="redraw even if present (with --only: just that step)")
    ap.add_argument("--item", action="append", help="limit a step to these ids (character / prop / extra / angle); repeatable")
    ap.add_argument("--no-sheets", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_config()
    bible = a.bible.resolve()
    say = Console().print
    t0 = time.time()
    want = lambda k: a.only in (None, k)  # noqa: E731
    only = set(a.item) if a.item else None
    pick = lambda d: {k: v for k, v in d.items() if only is None or k in only}  # noqa: E731

    steps = {}
    if want("rigs"):
        steps["rigs"] = lambda: design.ensure_rig_upgrade(
            bible, cfg, [c for c in design.RIG_CHARACTERS if only is None or c in only], force=a.force)
    if want("props"):
        steps["props"] = lambda: design.ensure_props(bible, cfg, pick(design.STORY_PROPS), force=a.force)
    if want("extras"):
        steps["extras"] = lambda: design.ensure_extras(bible, cfg, pick(design.STORY_EXTRAS), force=a.force)
    if want("sets"):
        steps["sets"] = lambda: design.ensure_set_angles(bible, cfg, "forest_edge_path", pick(design.STORY_ANGLES), force=a.force)
    results = {}
    with ThreadPoolExecutor(max_workers=max(1, len(steps))) as ex:  # independent steps run side by side
        futs = {k: ex.submit(f) for k, f in steps.items()}
        for k, f in futs.items():
            results[k] = f.result()
    if want("views"):  # needs the upgraded standing drawings
        results["views"] = design.ensure_views(
            bible, cfg, [c for c in design.VIEW_CHARACTERS if only is None or c in only], force=a.force)

    say("\n[bold]summary[/bold]")
    bad = 0
    for step, r in results.items():
        for k, v in r["done"].items():
            say(f"  {step:7} {k:18} {v}", highlight=False)
        for k in r["skipped"]:
            say(f"  {step:7} {k:18} skipped (exists)", highlight=False)
        for k, p in r["failed"].items():
            bad += 1
            say(f"  [red]{step:7} {k:18} FAILED[/red] {p[:400]}", highlight=False)
    if not a.no_sheets:
        sheets = design.render_review_sheets(bible, cfg)
        say("\n[bold]sheets[/bold]")
        for n, p in sheets.items():
            say(f"  {p}", highlight=False)
    c = design.llm_cost(bible.parent / "llm", t0 - 1)
    say(f"\nLLM: {c['calls']} calls, {c['input_tokens']} in / {c['output_tokens']} out tokens, ~${c['cost']:.2f}"
        + (" (some model prices unknown)" if c["unknown_price"] else ""), highlight=False)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
