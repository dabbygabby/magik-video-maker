"""Add the rule storyboard.prop-subjects (a prop as a shot's subject, kept in view, and a prop too big for a hand stood
beside its holder) to the rulebook draft and publish it. Idempotent: when the newest published version already has the rule as written here, nothing changes. Refuses when
the draft holds other unpublished changes (publish or drop those first).

    .venv/bin/python scripts/add_prop_subject_rule.py [--dry-run] [--folder rules/rulebook]
"""
from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelgen import rulebook, staging  # noqa: E402

RULE_ID = staging.PROPS_RULE
NOTE = "Props as subjects: a shot may be about a prop, which is framed and kept in view; a prop too big for a hand stands beside its holder"

LABELS = {
    "prop_close_height": ("A close-up about a prop: the prop's drawn height as a share of the frame's height", "share"),
    "prop_medium_height": ("A medium shot about a prop: the prop's drawn height as a share of the frame's height", "share"),
    "prop_centre_y": ("Where a subject prop's middle lands (share of the frame's height from the top), clear of the captions", "share"),
    "prop_clear_slide": ("People step at most this far (share of the width) off a subject prop to keep it in view", "share"),
    "prop_hand_max_area": ("A held prop drawn bigger than this share of its holder's body stands on the ground beside them", "share"),
    "prop_beside_overlap": ("... overlapping the holder's body by this share of the prop's width, on the side of the hand", "share"),
}


ABOUT_TEXT = ("- `about`: when the shot is about a thing rather than a person, the id of that prop in this shot (code "
              'frames it and keeps people off it); "" otherwise.')


def make_rule() -> dict:
    return {
        "id": RULE_ID,
        "title": "A shot may be about a prop, and a prop is never hidden or hung from a hand it is too big for",
        "source": "creator",
        "evidence": ("Measured on 17 stories' storyboards (27 Nov 2026): 35 of 87 free-standing props stood at least half "
                     "behind a person (teen-seeti's pressure cooker was fixed by hand), and a scooter given to a hand "
                     "(nimbu-mirchi-2) floated, tilted, over its holder's head. A shot's subject could only be a "
                     "person. Now the planner may name the prop a shot is about (`about`), code infers it when plain "
                     "(nobody in the shot and one free prop), "
                     "frames it by its drawn box and moves people off it; a held prop bigger than its holder's hand "
                     "allows stands beside them."),
        "kinds": {"production": ["animation"]},
        "status": "active",
        "strength": "must",
        # the full answer's field, told to the planner as rule text (the slim prompt names its own `about` field);
        # only the full prompt has the shot-times slot
        "placements": [{"section": "s5_plan_script.shot-times", "order": 20, "text": ABOUT_TEXT}],
        "settings": [{"key": k, "value": v, "step": "storyboard", "label": LABELS[k][0], "unit": LABELS[k][1]}
                     for k, v in staging.PROP_DEFAULTS.items()],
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
