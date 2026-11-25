## Context

On 22 Nov 2026 the creator watched a hook variant of the test story and called the script "trash": the share ask came
only at the very end, sentences were cut mid-way ("no human speaks like that"), and the script was filled with random
information. Asked whether we had studied how the reels in the study actually speak: we had not. The study turned
winning reels into rules and numbers (hook types, turns, pace, faces), never into how they sound, and the script writer
had never read a single winning transcript.

Measured on the 38 study reels against our scripts (as voiced and as written by the newest pipeline):

| | Study reels | Ours |
|---|---|---|
| Words per sentence | mostly 10-18 (Hindi animated story: 8) | 5-6 |
| Fragments (4 words or fewer) | 8-21% outside skits (skits 58%) | 23-64% |
| Lines opening on a turn word | ordinary linking | 7 of 12 |
| Written numbers per minute | at most 7 (the Hindi story) | 14-22, mostly invented |
| Share ask | 13 reels ask nothing; most others at the end | last line, 97% in |

Our own rules pushed the writer there: a turn every 22 words, exact non-round numbers as proof, proof by word 12, a
40 s word cap (60-76 words) with a slow voice, and the language note itself said "short sentences".

Agreed question by question (22 Nov 2026):
1. **The writer learns the voice both ways:** it reads real winning reels of the same kind, and their measured speech
   becomes checks.
2. **The send line comes mid-video** (right after the most relatable moment, about a third to half way in, while most
   viewers are still watching: our own data has the average viewer leaving at 9-25 s); the end keeps a silent card.
3. **Four rules loosened:** the turn chain (only real turns), exact numbers (only numbers from the source or that the
   point depends on), proof by word 12 (an early sign only; the payoff stays late), "aur phir" (only chains banned).
4. **The length follows the story**, from a short reel to about two minutes: "why are you sticking to 40s, that is
   overfitting... the hook and rehook and the value created for the user in entertainment or learning and deeper psych
   things in the background are the ones that actually create the retention... be flexible". Claude decides, the
   creator can override.

## Decision

- **Examples.** `reelgen/voice_examples.py` picks the study's best reels of the same kind (format first, then
  language, production, views) and gives them word for word to the script writer, the hooks step and the story editor
  (`{{voice_examples}}`; the rules `script.voice-of-winners` and `hooks.voice-of-winners` in new prompt sections
  `s0_script.voice` / `s0_hooks.voice`). The examples follow the study as it grows; a study reel used as a source is
  never its own example. `norms(kind)` gives the study's speech numbers per format.
- **Speech checks** (`scriptgen.speech_problems`): `script.whole-sentences` (must, every format but skits; at most
  `speech_fragment_max` 0.2 of sentences of 4 words or fewer) and `script.numbers-sparing` (must; at most
  `speech_invented_numbers_per_min_max` 4 numbers a minute that are not in the source or outline).
- **Rules loosened:** `script.turn-chain` retired for `script.real-turns` (should: real turns, ordinary linking, only
  consecutive banned openers flagged); `study.p13` now "numbers only where they matter"; `script.proof-early` is an
  early sign with the payoff late (`proof_by_words` 20); `script.adapt-freely` no longer invites invented moments; the
  language notes ask for whole spoken sentences instead of short ones.
- **Length.** A story's `length_s` may be None with `length_auto` (the default for new stories): while
  `script.length-from-story` is in force the writer sets each part's `seconds` (`length_auto_min_s` 20 to
  `length_auto_max_s` 120) and `seconds_why`, and the word budget, scenes and the hooks' word cap follow that part's
  own length (`scriptgen.script_limits`). The creator can set a length on the story (or in a redo note), which wins.
  `stories.story_cfg` scales to the chosen length once the script exists; the studio shows "80 s · Claude".
- **Retention by plan:** each part carries a `plan` (promise, value, pull, re-hooks) written before its lines
  (`script.retention-plan`, must) and lines may be `rehook` beats (`script.rehooks`, should, from `rehook_from_s` 35).
  The story editor scores two more things, `sounds_spoken` and `holds_attention` (nine scores).
- **Send line mid-part:** `hooks.cta` retired for `hooks.send-mid-video`: the hooks answer gives `cta_after` (scene,
  line) and `apply_hooks` inserts the line there (before the opening is spliced, sfx following their lines); the
  validator keeps it after any replaced line, before the reveal, 20-67% of the way in. `plan_cards` shows the CTA card
  silently over the last 1.5 s when the ask was said mid-part.
- **Versioned behaviour.** Every new check runs only while its rule is in force in the story's rulebook
  (`scriptgen.rule_on`); with the published v5 everything behaves as before until the creator publishes the draft. A
  prompt slot for a section an older version lacks renders empty (`rulebook.section_text`), so v1-v5 prompts are
  byte-identical; a test checks every slot against the draft.
- **Hook card overlap (same day):** each shot writer is told which kit cards are on screen during its shot, their box
  and times (`s6_compose.kit_overlays`, `{{overlays}}`), and the rule `animation.shot-clear-of-cards` keeps its
  graphics out from under them.

## Consequences

- Scripts get longer where the story needs it, and shorter where it doesn't; the voice, storyboard and animation
  steps already follow the part's real length.
- The test set (`scripts/script_bench.py`) now compares the published rules' scripts with the draft's over several
  tries, both scored by today's editor, with the hooks step on the first try.
- Open: whether the 0.2 fragment share and 4 invented numbers a minute are the right limits is for the test and the
  creator's reading to show; both are rule settings on the Rules page.
- Test of 22 Nov (run 20261122-0647): the editor's totals rose from 28-32 to 30-36 of 45, fragments fell to 0-15%,
  no invented numbers, the send line 28-46% in. Claude leaned long (two inputs at the 120 s limit, the 77 s tailor
  story written at 105-120 s); the creator chose to keep the length choice as it is, with no push toward shorter.
