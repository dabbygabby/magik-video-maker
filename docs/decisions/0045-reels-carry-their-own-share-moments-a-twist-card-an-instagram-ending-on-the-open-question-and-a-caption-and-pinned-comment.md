## Context

Retention improved, but on Instagram our reels drew 0 comments and about 0.1% shares
(`performance/theredriverr/2026-11-26/read.json`). Instagram ranks reach on sends, comments and reposts, so we were capped.

The writers' room did plan a send target for every story (`send_to`), but it never reached the screen:
- the ending was "Follow for Part 2";
- the silent end card came after most viewers had left (about a quarter reach the end).

The creator decided in two Q&As (`docs/channels-and-sharing.md`) on psychology-first triggers mixed with light asks:
- a short card at the story's twist, while most viewers are still watching;
- an Instagram cut that ends on the story's open question;
- a caption and pinned comment written for every reel;
- never a spoken ask.

Interactive mechanics are to be tested daily.

## Decision

**The writer** (`reelgen/room/writer.py`, rule `room.share-moments`, rulebook v23) writes five more things with the words, in the story's caption script:
- `twist_card`: 5-9 words, shown at line `twist_at`, normally the turn or the big reveal;
- `end_question`: 4-12 words, the open question the Instagram cut ends on;
- `caption`: the question or send line, then 3-5 plain search words, at most 2 hashtags;
- `pinned_comment`: the debate question.

They are required and checked only while the rule is published.

`direct.build` puts them on the part as `twist` {scene, line, text}, `end_question`, `caption`, `pinned_comment` and `mechanic`.

**Mechanics:** a story has a `mechanic`, one of `none | spot_it | pov_choice | comments_decide | guess`, chosen on New story. Its guidance is the placement of rule `room.mechanic-<name>` in the new rulebook sections `room_write.mechanic` and `room_direct.mechanic`, filling the prompts' `{{mechanic}}` slot.
- **spot_it:** the director plants one hidden detail.
- **pov_choice:** the story is told to the viewer and stops at a choice.
- **comments_decide:** it stops at the character's decision, and the next part follows the answers.
- **guess:** a held beat before the reveal.

**The twist card** (`plan_cards`, card kind `twist`):
- It starts with its line, after the hook card ends.
- It is up for 2-3 s, within the read time.
- It never runs past the outro.

In the page it pops in at the top in the look's accent colour, tilted like the hook card but smaller, holds, and is gone by its end. The kit has a branch for it, and its CSS is `.card.twist`.

**Platform cuts** (`reelgen/platform_cuts.py`, run after every render of a story that has a channel; `render.json` `cuts`, and `cut_errors` when a cut fails, which never fails the render). Each cut follows the channel's `endings`:
- **follow:** the base video, ending on the black "Follow for Part N" card (a hard link).
- **reveal:** the base trimmed to T0 + 0.3 s.
- **question:** the base up to T0, then a held frame for 2-3 s:
  - The question is read once at the card reading rate, clamped to 2-3.5 s, and never held for less than the base's remaining tail.
  - The held frame is the last one before T0 that shows a picture: not black (mean brightness ≥ 0.06), not a white flash (≤ 0.6), and with edges (≥ 0.045). A jump-scare ending holds the creature's face, not the black or the flash.
  - It is darkened by a 55% scrim, with the question in the reel's own caption font (rendered by HTML in headless Chrome) in the upper middle, clear of the caption band. A 0.25 s fade leads into it.

T0 is the outro card's start, else the last caption's end + 0.15 s.

**The studio:**
- Instagram and YouTube cut downloads next to "Download video".
- Read-only Instagram caption and pinned comment boxes with Copy buttons.
- A Mechanic select on New story, and a badge on the story header. `PUT /api/stories/{id}/mechanic` exists; there is no header control yet.

## Checked

On a copy of Chalawa (no new writing, voice or render calls):
- The Red Riverr's cuts: an Instagram cut of 64.6 s that holds the chalawa's face with "Meera kab badli thi... ghar se nikalte hi, ya raaste mein?", and a YouTube cut that keeps "Follow for Part 2".
- SpeakEZ's YouTube cut ends on the reveal (62.1 s).
- A recomposed copy showed the twist card at 22.3 and 23.3 s, gone by 24.7 s.

Two bugs were found and fixed on the way:
- **Hard-link truncation:** a new cut written into an old follow cut's name truncated the base through the hard link. Every cut now removes its old file first, and there is a regression test.
- **Held frame and hold time:** the first held frame was black, then the white flash, and the hold was 8 s from the "read three times" rule.

## Consequences

- Every new room story carries its share moments, and every render of a channel's story gives both platforms' cuts.
- Reels made before this keep one video; their cuts come with their next render.
- Still to build: Claude reading a comments_decide reel's comments (through the Research browser) to suggest the next part, and the weekly plan of ideas.
