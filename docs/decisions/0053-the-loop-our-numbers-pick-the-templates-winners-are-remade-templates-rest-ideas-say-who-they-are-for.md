# 0053: The loop: our own numbers pick the templates (winners are remade, tired templates rest, ideas say who they're for)

Date: 2026-11-30. Phase 5 of `docs/kallaway-methods.md`.

## Context

Phases 0-3 took Kallaway's advice. Phase 5 comes from his account's numbers instead (`reports/kallaway-study.md` §1,
points 3-4):
- **His first remake of a winner, 2.5-5 months later, beat his usual every time.** It broke out again in 5 of 9. Takes days later didn't.
- **New things wear off.** His first Claude reels broke out; of the 18 since August, one reached 2.3x.
- **Wide topics win.** Storytelling, AI tools and hooks broke out; strategy and business rarely did.

Our loop (ADR 0048, `docs/analysts.md`) already turns other creators' winners into templates. It never looked at our
own posts:
- 10 of 11 scoreboard posts weren't linked to a story (`reports/studio-assessment-2026-11-29.md`, item 3);
- most of those stories were removed in the 28 Nov clean-up, their text kept in `library/archive/stories/`.

## Decision

We discussed the design with the creator before building. They chose: flag winners with a button (not automatic), a median usual, all five pieces, and archived stories linkable.

1. **Posts linked to stories.**
   - The story page's "Mark posted" takes the Instagram link and/or the YouTube link and the date (`store.mark_posted`, `POST /api/scoreboard/story/{sid}/posted`).
   - It links the post chosen from the closest-titled candidates, else the channel's post already linked to the story, else the post with the same link, else a new post.
   - A link belongs to one post, and a post to one story.
   - Archived stories count as stories (`store.story`, `store.stories`), so old posts get their story back.
2. **A channel's usual and its winners** (`reelgen/loop.py`).
   - **The usual:** the median Instagram sends per 1,000 of the channel's last `usual_posts` (20) posts with at least `usual_min_viewers` (500) viewers, never below `usual_floor_per_1k` (1.0).
   - **One usual per channel, the judged post included.** Leaving the post out (as first proposed) moved TheRedRiverr's median from 2.0 to 1.5 for its best posts, and made 3-6-send reels "winners".
   - **A winner** is at least `remake_min_x` (2.5) times the usual, and its 90 % Poisson lower bound also beats the usual.
   - **The scoreboard shows it:** each post's x usual and state (few, below, usual, above "could still be luck", winner). A winner gets a "Make it a template" button.
   - **Nothing is spent until the creator presses the button.** It reads our reel from its public link (YouTube first, so no login is needed) through `templates.add(..., own=...)`. The four analysts and the pool run as for any template.
   - **An own template** is marked `own: true`, with `from_post` (channel, post, story, the date, per 1,000, the usual, x). Both survive a re-read (`templates.CARRY`).
   - **Today's data:** SpeakEZ's "They Did It" part 1 (8.5 per 1,000, usual 1.4: 6.1x) is the only winner.
3. **Remakes.**
   - An own template is hidden from every picker until `remake_after_days` (60) after it went up, and again for `remake_min_gap_days` (14) after any story is written on it.
   - Once due, the weekly plan must put at least one idea on it, and a wave one of its new angles, "the same skeleton in a new world" (`loop.remake_text`, `remake_ids` in both validators).
   - The idea or angle and the story it makes are marked `remake`.
   - 60 days is a starting guess, to be learnt from our numbers.
4. **Templates wear out.**
   - **Uses are worked out from the files, never stored:** every story (live or archived) whose `script.json` says `room.template`, joined to its first post and that post's score (`loop.uses_index`).
   - The Templates page shows them take by take.
   - **Resting:** a template whose last `template_rest_after` (2) judged takes were all below 1.0x rests for `template_rest_days` (30) from the last of them.
   - **`templates.for_story` leaves out** resting templates and own templates that aren't due, so the room picker (`room_t_pick`), the weekly plan and waves all skip them.
   - **Two fallbacks:** when every template rests, the resting ones come back (an own template never comes early). The filter fails open when the files can't be read.
   - A template the creator forces on a story still works.
5. **An idea's pull.**
   - Takes (`room_takes`, `room_t_takes`), wave angles and weekly ideas each give `pull`: `level` everyone / most / niche, and `why`.
   - It's in the schema and checked in code (`takes.pull_problems`), and shown on the take picker, the weekly plan and the waves.
   - The chosen take's pull goes into `script.json` `room.pull`. A story from an idea or angle keeps that one's pull as `idea_pull` until a take replaces it.
   - The scoreboard grades it once a post is `pull_grade_days` (7) old: takes, mean and median x usual per level (`loop.pull_report`).
   - The real comparison comes after a month of posts.
6. **Being first (news channels).**
   - **The reel finder** scores a news reel by its age (`news_fresh_days` 3 counts as new) and by the rival creators who covered the same item before it (`news_covered_max` 3 or more is late). The finder settings live per channel. "Same item" means two naming words shared and a third of all of them (`finder.first_of`, `same_item`).
   - **The weekly plan** for a news channel asks the web search when each story broke and how many rival short videos covered it (`first`: broke, covered_by, rivals, why). It ranks the week by that: day 1 is the most first (`weekly_plan.rank_first`; the same two numbers are config keys).

**Every number is a config key** (`config.yaml`, the loop block) or a finder setting, never hard-coded. No rule text was added to the rulebook. The only prompt change is the `pull` field and, on news weeks, the being-first paragraph built in code.

## Consequences

- **The loop now closes on our own reels:** post, mark posted, read back, flag the winner, read it in, remake it once it's due, and rest what stops working.
- **It isn't proven yet.** "Done when" in the phase plan is our first winner remade through the loop. That waits for the remake date: "They Did It" part 1 went up on 18 Nov, so 17 Jan 2027 at 60 days, unless the creator shortens it.
- **Our numbers are small** (one to two thousand viewers a reel). The lower bound keeps one or two sends from making a winner, but the usual will move as the channel grows.
- **Being first can't be checked on real data yet:** SpeakEZ News has no posts, accounts or finder seeds. It's tested on fixtures only.
- **Not blind-tested.** Phase 5 adds machinery, not writing rules, so it doesn't go through ADR 0052's blind test. The pull field is the one addition the writers see.
