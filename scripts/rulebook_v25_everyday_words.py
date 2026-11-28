"""Rulebook v25: every writer uses everyday words; a regional, rural or old Hindi word the viewer would have to guess
becomes the everyday one (26 Nov 2026: the first template story said "goth", "guldar" and "sankal" and the creator
asked what they mean). The viewer judge lists such words as confusing. Edits the draft; --publish publishes it."""
from __future__ import annotations

import sys

from reelgen import rulebook

WRITE = ("- **Everyday words only.** Every word is one a 20-year-old in Delhi, Lucknow or Mumbai uses in their own "
         "life. A regional, rural or old Hindi word they would have to guess (goth, guldar, sankal in a hill story) "
         "becomes the everyday word (gaushala, tendua, kundi). A place feels local through its names, customs and "
         "what people do there, never through words the viewer doesn't know.")
RULE = {
    "id": "language.everyday-words", "title": "Everyday words only, even in a village story", "source": "creator",
    "evidence": ("The creator, 26 Nov 2026, on the first template story (Pauri, nani's village): \"what is goth or "
                 "guldar or sankal\". The research and the writer had reached for local hill words; the audience is "
                 "18-24 and mostly urban."),
    "kinds": {}, "status": "active", "strength": "must", "settings": [], "check": None, "history": [],
    "placements": [
        {"section": "room_write.rules", "order": 5, "text": WRITE},
        {"section": "room_t_write.rules", "order": 5, "text": WRITE},
        {"section": "s0_script.voice", "order": 5, "text": WRITE},
        {"section": "room_t_takes.rules", "order": 5, "text": "- **Everyday words for things,** even in a village story: the leopard, the door latch, the cowshed, the way a young city viewer says them; never a regional word they would have to guess."},
        {"section": "room_takes.rules", "order": 5, "text": "- **Everyday words for things,** even in a village story: the leopard, the door latch, the cowshed, the way a young city viewer says them; never a regional word they would have to guess."},
        {"section": "room_viewer.rules", "order": 5, "text": "- **Words you don't use.** In `confusing`, list every word you wouldn't use yourself or would have to guess the meaning of (a regional, rural or old Hindi word), quoted, with its line number."},
    ],
}
SECTIONS = {"room_viewer.rules": {"prompt": "room_viewer", "step": "script", "title": "Writers' room: the viewer judge",
                                  "joiner": "\n", "after": "\n\n"}}


def main(publish: bool) -> None:
    book = rulebook.draft()
    book.setdefault("sections", {}).update(SECTIONS)
    if RULE["id"] not in {r["id"] for r in book["rules"]}:
        book["rules"].append(RULE)
    rulebook.validate(book)
    rulebook.save_draft(book)
    if publish:
        print("published v", rulebook.publish("Everyday words only, even in a village story (the creator, 26 Nov 2026)")
              .get("version"))


if __name__ == "__main__":
    main("--publish" in sys.argv)
