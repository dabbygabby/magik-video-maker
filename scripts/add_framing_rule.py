"""Add the rule storyboard.framing-sizes (closer framing of close-ups and medium shots) to the rulebook draft and publish
it. Idempotent: when the newest published version already has the rule as written here, nothing changes. Refuses when
the draft holds other unpublished changes (publish or drop those first).

    .venv/bin/python scripts/add_framing_rule.py [--dry-run] [--folder rules/rulebook]
"""
from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelgen import rulebook, staging  # noqa: E402

RULE_ID = staging.FRAMING_RULE
NOTE = "Closer framing: close-ups and medium shots are zoomed and aimed for the size of their main subject's face"

LABELS = {
    "framing_close_face": ("A close-up's main subject: its face (brows to mouth) as a share of the frame's height", "share"),
    "framing_medium_face": ("A medium shot with one person: the face's share of the frame's height", "share"),
    "framing_medium_face_2": ("A medium shot with two people: the main subject's face's share of the frame's height", "share"),
    "framing_medium_face_3": ("A medium shot with three or more: the main subject's face's share of the frame's height", "share"),
    "framing_medium_cut": ("A medium shot's lower edge cuts a standing subject at this share of its height (no feet)", "share"),
    "framing_floor_max": ("A medium shot leaves at most this much floor under its subject's feet (share of the height)", "share"),
    "framing_zoom_max": ("The most the camera zooms into a set for a close-up or a medium shot", "x"),
    "framing_face_top": ("No face above this line (share of the frame's height from the top): the platform's top band", "share"),
    "framing_face_bottom": ("No face below this line (share of the frame's height): the captions start under it", "share"),
    "framing_eye_close": ("A close-up puts its subject's face centre on this line (share of the height)", "share"),
    "framing_eye_medium": ("A medium shot puts its subject's face centre on this line (share of the height)", "share"),
    "framing_listener_in": ("A listener counts as in the frame with at least this share of its head inside", "share"),
    "framing_lying_in": ("Someone lying counts as in the frame with at least this share of their body inside (their head alone doesn't read)", "share"),
    "framing_listener_out": ("... and as out of it with at most this share inside; nothing in between (no half faces)", "share"),
    "framing_listener_slide": ("A still listener in a medium shot may step this far towards the subject to share the frame (share of the width)", "share"),
}


def make_rule() -> dict:
    return {
        "id": RULE_ID,
        "title": "Close-ups and medium shots are framed for the subject's size",
        "source": "creator",
        "evidence": ("Measured on five reels (jhaadu-2, nimbu-mirchi, jhaadu, nakhun, teen-seeti, 27 Nov 2026): close-ups "
                     "showed a face (brows to mouth) of 0.10 of the frame with the whole body in view, medium shots whole "
                     "figures at 0.45 of the frame over 0.28 of empty floor. The winning animated reels the creator "
                     "studies show close-up faces of about 0.2 cut at the chest and medium shots cut at the waist or "
                     "thighs (reel study frames, read on a grid). Staging now zooms and aims each close-up and medium "
                     "shot for these sizes, inside the caption band and the platform's top band; listeners are either "
                     "mostly in the frame or out of it."),
        "kinds": {"production": ["animation"]},
        "status": "active",
        "strength": "must",
        "settings": [{"key": k, "value": v, "step": "storyboard", "label": LABELS[k][0], "unit": LABELS[k][1]}
                     for k, v in staging.FRAMING_DEFAULTS.items()],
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
