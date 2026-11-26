"""Rulebook v24 (decision 0048): rules for stories written on templates, learnt from the creator's six picked horror
reels (reports/reel-breakdowns/six-horror-winners.md), and the older rules those reels contradict tied to the other
writers. Edits the draft; publish from the Rules page or with --publish. Run once."""
from __future__ import annotations

import sys

from reelgen import rulebook

EVIDENCE = ("The creator's six picked reels, read 2026-11-26 (reports/reel-breakdowns/six-horror-winners.md): Tower 11 "
            "(145K likes, 4.8K comments), the lonely dhaba (1.4M, 2.6K), The missing girl (1.5M, 1.7K), Naam Mat Lena "
            "(152K, 1.2K), Granite Waves (4.6M, 11K), and Laal Choodiyan (44K, 85: the one that followed our old rules)")
T = {"writer": ["template"]}
SECTIONS = {
    "room_t_takes.rules": {"prompt": "room_t_takes", "step": "script", "title": "On a template: the three takes",
                           "joiner": "\n", "after": "\n\n"},
    "room_t_write.rules": {"prompt": "room_t_write", "step": "script", "title": "On a template: the writer",
                           "joiner": "\n", "after": "\n\n"},
    "room_t_judge.rules": {"prompt": "room_t_vs_template", "step": "script",
                           "title": "On a template: the judge next to the reel", "joiner": "\n", "after": "\n\n"},
}


def rule(rid, title, strength, placements, why, kinds=None):
    return {"id": rid, "title": title, "source": "template_reels", "evidence": f"{EVIDENCE}. {why}",
            "kinds": kinds or dict(T), "status": "active", "strength": strength, "settings": [], "check": None,
            "placements": [{"section": s, "order": o, "text": t} for s, o, t in placements], "history": []}


NEW = [
    rule("tpl.hook-premise", "The hook raises one question; it never tells what happened", "must", [
        ("room_t_takes.rules", 10, "- **The hook raises one question; it never tells what happened.** Each take opens on a rule, a belief, an impossible fact or a threat from its own world. A take that opens by summing up the event gives the story away."),
        ("room_t_write.rules", 10, "- **The hook raises one question; it never tells what happened.** The first line is a rule, a belief, an impossible fact or a threat from this story's world (\"11 towers, 10 guards\"; \"when the dogs cry at night, don't say anyone's name\"; \"she disappeared last summer\"). A first line that sums up the event (\"On my wedding night my husband called me by another woman's name...\") gives the story away."),
        ("room_t_judge.rules", 10, "- Mark the hook down hard when the first line sums up what happened instead of raising one question."),
    ], "Five of the six open on a premise; the one that opened on a summary of the event got the fewest likes and comments by far."),
    rule("tpl.ending-turns-hook", "The ending turns the hook's own words, and stops", "must", [
        ("room_t_takes.rules", 20, "- **The ending turns the take's own hook** (the forbidden thing happens, the count breaks, the one you trusted is part of it), and the take stops there."),
        ("room_t_write.rules", 20, "- **The last line turns the hook's own words, and the reel stops there.** The forbidden name is said, the count breaks, the girl they call dead is seen. No explanation, no moral, no recap after it."),
        ("room_t_judge.rules", 20, "- Mark the ending down hard when anything is said after the line that turns the hook, or when the ending doesn't answer to the hook at all."),
    ], "Naam Mat Lena ends on the forbidden name, Tower 11 on the count of 11 out of 10, The missing girl on 'and I know they have too', Granite Waves on 'tired of pretending I don't see them'; Laal Choodiyan buried its best line and kept talking."),
    rule("tpl.one-situation", "One night, one place, one ordinary want", "should", [
        ("room_t_takes.rules", 30, "- **One night, one place, one ordinary person with an ordinary want** (to see a girlfriend, to keep a job for the free house, to finish some work); the horror gets in the way of that want. Never a list of rules or facts read out."),
        ("room_t_write.rules", 30, "- **One night, one place, one ordinary person with an ordinary want,** said early and simply; the horror gets in the way of it."),
    ], "Every winning reel is one situation told as it happens; our weakest script read five rules out as a list."),
    rule("tpl.one-rule", "Rules are handed over in one breath; the story tests one", "should", [
        ("room_t_takes.rules", 40, "- **At most three rules, handed over in one breath inside the story** (an old hand, a grandmother), and the story breaks or tests one of them."),
        ("room_t_write.rules", 40, "- **At most three rules, given in one breath by someone in the story,** never read to the camera one by one; the story breaks or tests one of them."),
    ], "Tower 11 and Granite Waves give three rules in one go and test one; Naam Mat Lena gives one."),
    rule("tpl.open-loops", "Leave questions open", "should", [
        ("room_t_write.rules", 50, "- **Leave questions open.** About every 10 seconds the viewer should be asking something the reel hasn't answered (why is the road this strange, why is he different when he comes back, how does the old man know). Some are never answered: people comment their theories."),
        ("room_t_judge.rules", 50, "- Note any line that answers a question the reel should have left open."),
    ], "The lonely dhaba answers none of the five questions it raises and got 2.6K comments."),
    rule("tpl.personal-climax", "The climax is personal and physical", "should", [
        ("room_t_write.rules", 60, "- **The climax is personal and physical:** under their feet, in their own voice, their own name, behind their own locked door."),
    ], "Tower 11: a knock on his own trapdoor and his own voice on the wireless; Naam Mat Lena: his own name.",
         kinds={"writer": ["template"], "genre": ["horror", "mystery"]}),
    rule("tpl.humour-first", "A light joke early makes the hero likeable", "idea", [
        ("room_t_takes.rules", 70, "- **A light, true-to-life joke early** can make the viewer like the hero before it turns, and gives people a reason to send it."),
        ("room_t_write.rules", 70, "- **A light, true-to-life joke early** (a salesman who shouts 'sale!' into the guards' wireless; 'I'd rather take the scenic route') makes the viewer like the hero before it turns."),
    ], "Two of the six (Tower 11, Granite Waves) open the hero with a joke; both drew the most comments."),
    rule("tpl.leave-room", "Leave room for the sound", "should", [
        ("room_t_write.rules", 80, "- **Leave room for the sound.** Short sentences (6-8 words on average). A short fragment as a beat after a full sentence is welcome (\"Dheemi. Saaf.\" \"Mera naam.\"); a line made only of notes or headlines is not."),
    ], "The six speak at 1.5-2.1 words a second including silences, 6-8 words a sentence, 10-24 % of sentences 1-3 words."),
    rule("tpl.first-person", "Told by the one it happened to", "should", [
        ("room_t_takes.rules", 90, "- **Told by the one it happened to** (\"main\", \"meri dadi\") unless the skeleton is pure dialogue or an outside narrator."),
        ("room_t_write.rules", 90, "- **Told by the one it happened to** (\"main\", \"meri dadi\", \"mere dost\") unless the skeleton is pure dialogue or an outside narrator: it makes it feel true."),
    ], "Four of the five spoken reels are first person; the fifth is pure dialogue."),
    rule("tpl.asks-out-of-story", "No spoken ask, except a vote the next part follows", "must", [
        ("room_t_write.rules", 100, "- **No line asks for anything** (follow, send, comment, like) except a spoken yes/no vote when the next part really follows the answer. A send line is text after the story, never spoken."),
        ("room_t_judge.rules", 100, "- Any spoken follow, send or like request is a fix (only a yes/no vote that decides the next part may be spoken)."),
    ], "Three of the six ask nothing, one shows a send line as text after the end, one speaks a yes/no vote that decides Part 2 (4.8K comments); the one that spoke 'follow for Part 2' was the weakest."),
    rule("tpl.pictures-follow-the-reel", "The pictures follow the template's reel", "should", [
        ("room_direct.rules", 15, "- **The pictures follow the skeleton's reel.** Open on its kind of first picture (the threat, the odd thing, a close-up of what the hook names), which need not be a face; use its on-screen devices (coloured key words, labels, a counter, sound words) where this story has the same moments."),
    ], "The winners open on a crying dog's eye, a missing poster, a map with a red 11, a dark doorway; not on a face."),
]

# rules the six reels contradict, kept for the other writers (they came from SpeakEZ tech data and the reel study)
NOT_ON_TEMPLATES = ["room.face-first", "storyboard.faces-and-motion", "study.e08", "storyboard.beat-reveal"]


def main(publish: bool) -> None:
    book = rulebook.draft()
    book.setdefault("sections", {}).update(SECTIONS)
    have = {r["id"] for r in book["rules"]}
    for r in NEW:
        if r["id"] not in have:
            book["rules"].append(r)
    for r in book["rules"]:
        if r["id"] in NOT_ON_TEMPLATES:
            r["kinds"] = {**(r.get("kinds") or {}), "writer": ["classic", "room"]}
    rulebook.validate(book)
    rulebook.save_draft(book)
    print(f"draft: {len(NEW)} template rules, {len(NOT_ON_TEMPLATES)} rules tied to the other writers")
    if publish:
        out = rulebook.publish("Stories on templates (decision 0048): rules from the creator's six picked reels; "
                               "face-first, the faces-in-20-s rules and the counter reveal no longer apply to them")
        print("published v", out.get("version"))


if __name__ == "__main__":
    main("--publish" in sys.argv)
