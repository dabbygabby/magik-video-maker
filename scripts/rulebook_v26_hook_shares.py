"""Rulebook v26: the hook rule follows the share data. Laal Choodiyan, which opens by saying what happened (two
strange facts, the why held back), has the most shares per viewer of the six picked reels (11.0 per 1,000 plays;
Granite Waves 9.9, Tower 11 7.2, Naam Mat Lena 6.6, the dhaba 5.4), so "never tell what happened" was wrong.
Edits the draft; --publish publishes it."""
from __future__ import annotations

import sys

from reelgen import rulebook

TAKES = ("- **The hook makes the viewer ask one question.** A rule, a belief, an impossible fact or a threat does it; so "
         "do the two strangest facts of what happened, said plainly with the why held back. Never a summary that "
         "also gives the answer.")
WRITE = ("- **The hook makes the viewer ask one question.** A rule, a belief, an impossible fact or a threat from this "
         "story's world does it (\"11 towers, 10 guards\"; \"when the dogs cry at night, don't say anyone's name\"); so "
         "do the two strangest facts of what happened, said plainly with the why held back (\"On my wedding night my "
         "husband called me by another woman's name, and in the morning his mother put that woman's bangles on my "
         "wrists\"). Never a summary that also gives the answer.")
JUDGE = "- Mark the hook down hard when the first line raises no question, or gives away the answer to the one it raises."
EVIDENCE = ("The creator's six picked reels, shares per 1,000 plays read 2026-11-26: Laal Choodiyan 11.0 (opens on two "
            "strange facts of what happened), Granite Waves 9.9 and Tower 11 7.2 (rules, an impossible count), Naam "
            "Mat Lena 6.6 (a belief), the lonely dhaba 5.4 (a scene), The missing girl 0.5. Every opening raises one "
            "question and holds back its answer; the kind of opening doesn't decide shares.")


def main(publish: bool) -> None:
    book = rulebook.draft()
    r = rulebook.rule(book, "tpl.hook-premise")
    r["title"] = "The hook makes the viewer ask one question"
    r["evidence"] = EVIDENCE
    texts = {"room_t_takes.rules": TAKES, "room_t_write.rules": WRITE, "room_t_judge.rules": JUDGE}
    for p in r["placements"]:
        p["text"] = texts.get(p["section"], p["text"])
    rulebook.validate(book)
    rulebook.save_draft(book)
    if publish:
        print("published v", rulebook.publish("The hook rule follows the share data: two strange facts of what "
                                              "happened, the why held back, are as good a hook as a premise").get("version"))


if __name__ == "__main__":
    main("--publish" in sys.argv)
