## Context

On 29 Nov 2026 we studied every reel of Kallaway (@kallawaymarketing), a creator who teaches short-form video: 207 reels, read, tagged and counted (`reports/kallaway-study.md`). The creator asked for all of his methods to be built in, from the script to the animation, characters and sound, phase by phase (`docs/kallaway-methods.md`).

Two things pull against that:
- **Our rule: rules come from reels the creator picks.** Since ADR 0048, template stories follow only their templates' rules. His methods are a teacher's advice, from another niche (talking-head creator education).
- **His own account doesn't back all of his advice.** A number in the hook, the frame-0 match and a named method appear as often in his ordinary reels as in his breakouts.

## Decision

1. **A source of their own.**
   - A teacher's methods are rulebook rules with source `advice`, ids `craft.<area>-<name>`, always `should`.
   - Each rule's evidence names his reels and says what his own numbers show.
   - The source is generic, so another teacher can join it.
2. **Ranked last.**
   - His rules sit in their own `<prompt>.craft` sections, placed after every other rule. Each section's header says that the template's skeleton, the analysts' must-keep lists and the rules above win where they disagree.
   - They reach template stories too, under the template. That's the change to ADR 0048.
3. **Graded, never failing alone.**
   - The analysts grade the rules in force as `K:<rule id>` checks next to the reel's checklist (`reelgen/craft.py`, `{{craft}}` in `analyst_grade`).
   - A `K:` check is left out of the score.
   - A failed one may give one of the grader's three fixes, after the reel's own, never one that undoes a must-keep.
4. **One switch.**
   - `craft_on: false` (config, or a story's `settings` through `COMPARE_SWITCHES`) leaves every advice rule out of the prompts, the checks (`scriptgen.strengths_of`) and the grading (`rulebook.advice_on`).
5. **Kept only when they win.**
   - Each phase goes into the rules draft and is tested blind first: `scripts/room_bench.py --compare craft_on`, three varied inputs, the same plan, take and cast written with the switch off and on, labelled A/B at random.
   - A phase is published when the new way wins at least 2 of 3. Its reels' posted numbers then strengthen or retire its rules.
6. **Phase 1, the opening.** Seven rules:
   - triple hook
   - contrast
   - desire hook
   - lock-in
   - the card says what the first line says
   - the first two seconds show the first line
   - the card, the line and the first picture say one thing

   While the card rule is in force, a card's number must be said as digits in its opening's line (`writer.card_number_problems`). The picture analyst now sees the hook card.
7. **Not taken:**
   - a number in every hook;
   - a new picture every 1.5-2 s on horror;
   - "comment KEYWORD" asks;
   - posting volume.

## Consequences

- His methods can be tried on one story or switched off for all, and they never override what a picked reel shows.
- Template stories now follow rules that don't come from their templates, ranked below them.
- Every phase costs a blind test, about twice a normal room run per input, before it is published.
