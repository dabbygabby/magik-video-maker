"""Add the rule storyboard.touches (the planner picks small per-shot extras, a glow, fog, a number card, a note ..., that
code draws: reelgen/touches.py, config shot_touches: set) to the rulebook draft and publish it. Idempotent: when the
newest published version already has the rule as written here, nothing changes. Refuses when the draft holds other
unpublished changes (publish or drop those first). The rule's text is the slim storyboard prompt's `{{touches}}` line
(section s5_plan_slim.touches, filled by code only while touches are on); the section is added to the draft too.

    .venv/bin/python scripts/add_touches_rule.py [--dry-run] [--folder rules/rulebook]
"""
from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelgen import rulebook, touches  # noqa: E402

RULE_ID = touches.RULE
SECTION = "s5_plan_slim.touches"
NOTE = "Touches: the planner picks small per-shot extras (lights, fog, number cards, notes, sound words) that code draws"

SECTION_DEF = {"prompt": "s5_plan_slim", "step": "storyboard",
               "title": "Touches: small extras code draws on a shot (config shot_touches: set)", "joiner": "\n"}

# The rule's text in three placements of the section (joined by new lines, in this order): the words line names
# {{cfg:touch_words_per_shot}}, so while that setting is 0 the planner is not told about word touches at all
# (rulebook.fill_cfg leaves a placement out when a number it names is 0) and touches.normalize drops any it writes.
TEXT_LIGHTS = (
    "- `touches` (optional): small extras that code draws; you only choose. Each is {\"kind\": ..., \"t\": seconds from the "
    "start of the shot, ...}. Colours by name (warm, cold, accent, danger, ink) or a hex from the style; `on` is a "
    "character id, a prop id of the shot, or \"x, y\" as fractions of the frame.\n"
    "  - Lights and air: glow (`on`, `color`, `size` small/normal/big, `mode` steady/flicker/pulse/flare; a flare peaks "
    "at `t`), fog (`where` low/high/all, `color`, `amount` light/normal/heavy), steam (`on`), dust (`what` "
    "dust/sparks/glints, `on`, `color`), flash (`color`, `strength` soft/normal/strong), rings (`on`, `color`, `count`, "
    "`style` arcs/rings), shake (`strength`)."
)
TEXT_WORDS = (
    "  - Words, 1-3 words each (`near` and `to` name a target as `on` does): card (`text` a number or status, `sub` a "
    "small line above it, `tone` neutral/bad/good, `near`), label (`text`, `on` the thing it names), note (hand-written "
    "`text`, `to` what its arrow points at), word (`text`, `style` sound/stamp, `on`). Put words on screen in about one "
    "shot in three, only where they carry the story (a number or status card, a name label, a note pointing at the "
    "thing, a sound word), at most {{cfg:touch_words_per_shot}} words-touch a shot."
)
TEXT_USE = (
    "  - Almost every shot has one light: a glow on the thing or the face the shot is about, flickering for a lantern, "
    "flaring on the word that lands. Add fog, dust or steam where the place calls for it. A flash, rings or a shake "
    "only on a hit. Nothing on a quiet beat that should stay still. At most {{cfg:touches_per_shot}} touches a shot."
)
PLACEMENTS = [(10, TEXT_LIGHTS), (11, TEXT_WORDS), (12, TEXT_USE)]
TEXT = "\n".join(t for _, t in PLACEMENTS)     # the whole text, as the planner reads it with words on


def make_rule() -> dict:
    return {
        "id": RULE_ID,
        "title": "The planner picks small per-shot touches (lights, fog, cards, notes, sound words) and code draws them",
        "source": "creator",
        "evidence": ("Five finished reels (jhaadu-2, nimbu-mirchi-2, teen-seeti, nakhun, dadi ke niyam) had the shot step's "
                     "model write each shot's lights and words as code: almost every shot a light, a few shots a number "
                     "card, a name label, a note with an arrow or a sound word. Code now draws the same extras from a "
                     "few parameters (reelgen/touches.py), so a shot costs no model call and the extras can't "
                     "drift; the planner only chooses them."),
        "kinds": {"production": ["animation"]},
        "status": "active",
        "strength": "must",
        "placements": [{"section": SECTION, "order": order, "text": text} for order, text in PLACEMENTS],
        "settings": [{"key": "touches_per_shot", "value": 3, "step": "storyboard",
                      "label": "Touches kept on one shot (the planner's choice is cut to this many)", "unit": "touches"},
                     {"key": "touch_words_per_shot", "value": 0, "step": "storyboard",
                      "label": "Word touches (card, label, note, word) kept on one shot; 0 = words off, the planner "
                               "isn't told about them", "unit": "touches"}],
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
    if _without_history(_find(pub, RULE_ID)) == want and SECTION in (pub.get("sections") or {}):
        print(f"{RULE_ID} is already published as written (v{pub.get('version')}); nothing to do")
        return 0
    draft = rulebook.draft(folder=a.folder)
    others = [rid for rid in rulebook.changed(draft, pub) if rid != RULE_ID]
    if others:
        print(f"refused: the draft has other unpublished changes ({', '.join(sorted(others))}); publish or drop those "
              "first", file=sys.stderr)
        return 2
    draft.setdefault("sections", {})[SECTION] = dict(SECTION_DEF)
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
