"""Add the rule storyboard.plan-check (a staged storyboard is checked for what its frames really show, before animation
is paid for) to the rulebook draft and publish it. Idempotent: when the newest published version already has the rule as
written here, nothing changes. Refuses when the draft holds other unpublished changes (publish or drop those first).

    .venv/bin/python scripts/add_plan_check_rule.py [--dry-run] [--folder rules/rulebook]
"""
from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelgen import plan_check, rulebook  # noqa: E402

RULE_ID = plan_check.RULE
NOTE = "The plan check: each staged shot is judged for what its frame shows (subject hidden, out of frame, under captions)"

LABELS = {
    "check_face_covered": ("The subject's face counts as hidden with this share of it behind something drawn in front", "share"),
    "check_prop_covered": ("A prop that is the subject counts as hidden with this share of its drawing covered", "share"),
    "check_in_frame": ("The subject counts as out of the frame with less than this share of it inside", "share"),
    "check_face_top": ("The platform's top band: no subject face above this line (share of the frame's height)", "share"),
    "check_caption_top": ("The caption band's top (share of the frame's height)", "share"),
    "check_caption_bottom": ("The caption band's bottom (share of the frame's height)", "share"),
    "check_face_band_share": ("A face counts as in the caption or top band with this share of it inside the band", "share"),
    "check_free_prop_covered": ("Advice: a free prop with this share of its drawing behind a body", "share"),
    "check_close_face_min": ("Advice: a close-up's subject face smaller than this share of the frame's height", "share"),
    "check_medium_face_min": ("Advice: a medium shot's subject face smaller than this share of the frame's height", "share"),
    "check_hold_share": ("A fault counts only when it is true at this share of the shot's samples (camera move, walks)", "share"),
    "check_reask": ("1: a must finding left after staging asks the planner again for that shot (the one shared retry); 0: report only", ""),
}


def make_rule() -> dict:
    return {
        "id": RULE_ID,
        "title": "Each shot shows what it is about",
        "source": "creator",
        "evidence": ("Read-only analysis of 17 stories (331 shots, 27 Nov 2026): 35 of 87 free props were at least half "
                     "behind a body (the pressure cooker of teen-seeti behind three people in five shots), and the "
                     "creator fixed such frames by hand after animation was paid for. The staged storyboard already "
                     "holds every position, size and camera move, so what a frame shows can be measured with no render: "
                     "the subject hidden or out of the frame, a face under the captions or in the top band, someone "
                     "never in the frame. Thresholds were set on the 17 stories restaged with today's code, favouring "
                     "few, certain findings."),
        "kinds": {"production": ["animation"]},
        "status": "active",
        "strength": "must",
        "settings": [{"key": k, "value": v, "step": "storyboard", "label": LABELS[k][0], "unit": LABELS[k][1]}
                     for k, v in plan_check.DEFAULTS.items()],
    }


def _without_history(r: dict | None) -> dict | None:
    if r is None:
        return None
    r = copy.deepcopy(r)
    r.pop("history", None)
    return r


def _find(book: dict | None, rid: str) -> dict | None:
    return next((r for r in (book or {}).get("rules") or [] if r.get("id") == rid), None)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="say what would happen, change nothing")
    ap.add_argument("--folder", type=Path, default=None, help="the rulebook folder (default rules/rulebook)")
    a = ap.parse_args(argv)
    want = make_rule()
    pub = rulebook.published(folder=a.folder)
    if _without_history(_find(pub, RULE_ID)) == want:
        print(f"{RULE_ID} is already published as written (v{pub.get('version')}); nothing to do")
        return 0
    draft = rulebook.draft(folder=a.folder)
    others = [rid for rid in rulebook.changed(draft, pub) if rid != RULE_ID]
    if others:
        print(f"refused: the draft has other unpublished changes ({', '.join(sorted(others))}); publish or drop them "
              "first", file=sys.stderr)
        return 2
    have = _find(draft, RULE_ID)
    if have is not None:
        want["history"] = have.get("history") or []
        draft["rules"] = [want if r.get("id") == RULE_ID else r for r in draft["rules"]]
    else:
        draft.setdefault("rules", []).append(want)
    if a.dry_run:
        rulebook.validate(draft)
        print(f"would {'update' if have else 'add'} {RULE_ID} and publish v{(pub or {}).get('version', 0) + 1}")
        return 0
    rulebook.save_draft(draft, folder=a.folder)
    book = rulebook.publish(NOTE, folder=a.folder)
    print(f"published v{book['version']} with {RULE_ID}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
