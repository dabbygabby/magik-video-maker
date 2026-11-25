## Context

Even after decision 0023 the creator found the scripts "too bad", and couldn't say what was right: boring, not how a
person talks, random made-up stuff, the wrong idea for the audience. Mapping the old flow showed why: one call juggled
about fifteen jobs at once (story, words, Devanagari, pictures, beats, sound, transitions, the send test), about 75
mostly counting rules shaped it, four other prompts rewrote pieces of it (the editor, the hooks persona, the retention
fixer, the creator's notes), the cast was invented before the story, a one-line brief gave Claude nothing real to work
with, and the only judge was Claude grading itself (it passed scripts the creator called trash).

Agreed question by question on 24 Nov 2026, then tried by hand (reports/hand-trial-sitting-on-a-desk.md): a viewer judge
swiped the old animated script at line 5 (3/10) and watched the room's to the end (7/10); the creator rated it "meh, but
way better than before" (not funny enough, a bit like a Claude ad, predictable, not their voice).

Decided:
1. **What good is:** the reel study's winners (and the reels the creator adds), not Claude's opinion.
2. **The writer follows the closest winner's shape beat by beat**, plus a recipe of moves from all winners.
3. **Substance from research** (real facts, situations, the audience's own words); invention is allowed but must make
   sense to a person.
4. **One step at a time:** a story first (three very different takes; the creator picks or edits one; their rough telling
   leads when given), then the words alone by one writer (hooks and send line included), then direction that may not
   change a word.
5. **Judges:** a viewer reading line by line (several fresh reads) and an editor next to the winner; at most two rewrites
   by the same writer; the best round is kept; the creator's keep / meh / bad is the measure.
6. **Rules from zero:** only the winners' moves and the creator's decisions; the cast is made after the story.
7. **Don't overfit:** one trial is a hypothesis; the room is tested on varied inputs. Voice ("sound like me") is later.

## Decision

- **The engine** `reelgen/room/` (docs/writers-room.md): `research` (one call with web search, `LLM.ask(web=True)`:
  Claude Code sessions get only WebSearch and WebFetch, the API gets its web search tool), `model_reel` (the study reels
  ranked by format, language and views; Claude picks by subject, tone and shape), `takes` (three takes), `run.cast` (the
  CLI's cast; the studio uses its bible step fed the take), `writer` (the words only, 5 openings, an end card; checks:
  speakers, one point, a punchline last, openings, length in proportion with 15% slack, whole sentences in narration,
  invented numbers; then the punch-up: 6 different options for the hook, the point and the punchline, a viewer picks),
  `judges` (`room_viewer_reads` fresh viewer reads + one next-to-the-winner read; a round passes at `room_pass_score` 8
  with no swipe), `direct` (scenes, Devanagari, delivery, pictures, beats and sound with the words locked by line number;
  writes script.json, hooks.json and script_before_hooks.json so the Hooks step and the five hook variants keep working;
  a reel with no spoken ask gets `cta_silent` and its card shows over the last 1.5 s). `reelgen room` runs it from the
  terminal; `scripts/room_bench.py` runs a varied test set.
- **Prompts** `room_research`, `room_model`, `room_takes`, `room_cast`, `room_write`, `room_punchup`, `room_pick`,
  `room_viewer`, `room_vs_winner`, `room_direct`; rule sections `room_takes.rules`, `room_write.rules`, `room_write.moves`,
  `room_direct.rules` with rules from zero (`room.ai-not-the-hero`, `room.regulated-implied`, `room.ask-outside-scenes`,
  six `room.move-*` moves from the study).
- **The studio:** a one-part story is written by the room (`raw["writer"] = "room"`; a series stays classic). Its steps
  run Story (the key `outline`: research, model reel, three takes; pick or edit one) → Story bible (from the take) →
  Script (the room; redo notes go to the same writer) → Hooks (pick among the writer's openings; no call) → Retention is
  not used (`stories.NOT_USED`: approved, never stale, passed over by the gate) → cast and on as before
  (`stories.order(raw)`, `ROOM_STEPS`). Routes `/api/stories/{id}/room`, `/room/take`, `/room/rating`; the creator's
  ratings go to `room/ratings.json`.
- **Config:** `room_model_*`, `room_*_effort`, `room_viewer_reads` 2, `room_rounds` 2, `room_pass_score` 8,
  `room_punchup_options` 6, `room_model_candidates` 12, `research_max_searches`, `audience`.

## Consequences

- A script costs about 15-25 calls (research, model, takes, cast, then per round the words, the punch-up and its pick,
  two viewers and the editor; then direction) and takes 5-10 minutes.
- The classic writer, its rules and the retention step stay for series and older stories.
- Next: the creator's ratings over varied stories decide what changes; the room per part for series; the creator's own
  voice.
