# 0054: Each reel picks its goal, its asks and its pace

Date: 2026-11-30. Follows `docs/kallaway-methods.md` ("What we don't take").

## Context

We had left two of Kallaway's methods out, because his numbers say neither adds reach:
- a new picture every 1.5-2 s;
- "comment KEYWORD" asks, where the viewer comments a word and gets a freebie by DM.

The creator now wants both:
- **SpeakEZ's main channel** has to sell SpeakEZ.
- **Alpha Physics**, a channel to come, will sell too.
- **The SpeakEZ education channels** will mostly not use them.

The creator first agreed to a per-channel purpose, then corrected it: "it has to be flexible per reel". Any channel can tell a story, teach or sell.

Until now a reel's ask came from the rules (a send line, or a silent end card) or from its template. The 19 Nov rule rejected "COMMENT: keyword" cards. A reel had at most one ask.

## Decision

1. **A goal per reel:** `story`, `educate` or `sell` (`story.json` `goal`).
   - It is a new rulebook kind dimension, `goal`, so a rule can apply to one goal.
   - Stories made before this count as `story`.

2. **Asks per reel** (`story.json` `asks`):
   - Either `"writer"` (the rules or the template decide, as before) or at most two asks.
   - Each ask is `{kind: send | keyword, at: middle | end}`, never two at one place.
   - A keyword ask uses one of the channel's offers (`{id, keyword, gives}`). The story keeps a copy of the keyword and what the viewer gets, so a later edit to the channel never changes a reel already written.
   - The chosen asks replace every rule about asks, send lines and ending on the story, and they replace a template's own ask.
   - The writer never adds an ask the reel didn't choose. That is what the 19 Nov ban becomes.

3. **The writer is told the asks and checked against them** (`reelgen/asks.py`: `writer_text`, `line_problems`; in `room_write` and `room_t_write` through `{{asks}}`):
   - one narrator line with beat "ask" per ask;
   - an end ask is the last line, right after the punchline;
   - a middle ask comes after the first two lines, between a fifth and three quarters of the way in, and before the punchline;
   - a keyword ask says the keyword exactly;
   - each ask has a word range.

   The analysts are told the asks are the creator's choice (`judge_note`), so they don't grade them as faults.

4. **The picture.** The director keeps every ask line where the writer put it, and gives each ask a card (`part.asks`; `plan_cards` → `asks.cards`):
   - a middle ask's card shows over its line, long enough to read and at most 3.5 s;
   - an end ask's card runs from its line to the end, or to the outro;
   - a keyword card reads "Comment PHYSICS" (💬); a send card is the writer's end card (➤);
   - a keyword ask also puts "💬 Comment PHYSICS → the formula sheet" first in the Instagram caption and as the pinned comment.

5. **Pace per reel** (`story.json` `pace`, only when the creator picks one):
   - `fast` plans every shot 1-2.5 s (`fast_shot_min`, `fast_shot_max`; first 1.2-2 s, loosened on the first real reel: speech gives too few places to cut for a 2 s limit).
   - It also stretches the opening's picture rule over the whole reel, a picture at most 2.5 s (`fast_picture_max`).
   - Without a pace of its own, a reel takes its goal's default, except that a story written on a template keeps the template's pace (the creator's choice).

6. **A channel only gives defaults:**
   - `defaults.goal`;
   - `goals: {goal: {asks, pace}}`;
   - `offers`.

   Built-in defaults:

   | Goal | Asks | Pace |
   |---|---|---|
   | story | writer decides | measured |
   | educate | writer decides | fast |
   | sell | keyword at the end (only with an offer) | fast |

   New story starts from these, and the story page can change them. A change takes effect the next time the script and storyboard are written.

7. **Unchanged:**
   - The scoreboard keeps judging every reel on sends per 1,000 (the creator's choice).
   - The DMs are sent by a tool the creator sets up (ManyChat or similar); ReelGen only makes the ask.
   - The classic writer (series) keeps its own ask rules.
   - SpeakEZ News stays unpitched.

## Consequences

- A fast reel has two to three times as many shots, so its storyboard, drawings and animation take longer.
- The middle-ask fix in `direct._before`: an ask line used to go back at the end of the script after the hooks step. It now goes back after the line just before it. This also mends the rare middle send line the rules allowed.
- Open: whether keyword asks bring the comments and leads they should. The scoreboard doesn't measure that yet.
