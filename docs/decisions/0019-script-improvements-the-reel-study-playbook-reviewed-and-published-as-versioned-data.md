## Context

The reel-study experiment (examples/reel-study, isolated until now) learns what winning short videos do from real
reels: a prediction game ranks beliefs that beat plain Claude, a whole-reel anatomy measures every reel, research passes
find patterns across all of them, and creator advice from reels that teach content creation is checked against the
data. By 21 Nov 2026 it held 38 reels, one proven rule (E10), 15 patterns, 14 numbers per format and language, 29
techniques and a set of hypotheses. The creator asked for all of it to reach ReelGen's script writing, through a page
in the studio, with control over what goes in: those reels are mostly English talking-head, list and explainer reels,
ReelGen makes animated narrated story parts, and some lessons clash with rules ReelGen already decided (for example a
comment-keyword ask against the share-first CTA).

## Decision

- A studio page, **Script improvements** (`/script-improvements`, in the sidebar's Stories group), reviews the
  playbook. "Refresh from reel study" runs the experiment's own export (`examples/reel-study/game/playbook.py export`);
  items whose text did not change keep their mark and switch.
- **Claude suggests, the creator decides.** One call (`prompts/studio_playbook_marks.md`, task `playbook_marks`) reads
  every item next to ReelGen's own rules (the script prompt's rules, the hooks prompt and the retention rules) and marks
  it `fits`, `covered` (already in our rules), `not_applicable` or `clashes`, with a one-line reason; what fits starts
  switched on. It never overrides a mark or switch the creator set.
- **Published versions are data:** "Publish" freezes the switched-on items as `rules/playbook/v<N>.json` (like
  `rules/retention.json`, decision 0012). The newest version is the one in use.
- The script and hooks prompts get it as `{{playbook}}` (`reelgen/playbook.prompt_text`, filtered for the step and the
  story's language; pace numbers only from reels in that language). ReelGen's own rules win where they clash. Every
  script records `playbook_version` (and `hooks_playbook_version`), shown in the Script step.
- The Retention check adds the playbook's numbers (first proof, pace, turns a minute, where the payoff lands) to each
  part as **advice** (`playbook-N03` …, pass or warn), never as automatic fixes.
- "Try it on a story" (task `playbook_trial`) writes one part with and without the newest version, side by side with
  both sets of checks, in `library/.playbook/trials/`.

## Consequences

- The experiment stays its own folder and keeps learning; ReelGen only reads published versions, so a research pass
  never changes production scripts until the creator publishes again. (Its training moved into the studio on 21 Nov,
  decision 0021; the engine still lives in that folder.)
- Drafts and trials live in `library/.playbook/` (beside `.tasks`, so library scans never see them).
- Adding a placeholder to `s0_script.md` / `s0_hooks.md` means every caller must fill it; both callers
  (`scriptgen.draft_script`, `scriptgen.punch_up`) do.

## Addendum 21 Nov 2026: the picture lessons go to the storyboard

The game learns from the picture as well as the words (a guess is scored on job, shape, picture and topic; the anatomy
measures picture changes and faces), and 7 of v1's 10 items are about the picture, which the script writer cannot
make happen. So:
- `prompt_text(step="storyboard")` gives the storyboard planner (`s5_plan_script.md`, `{{playbook}}`, filled in
  `s5_plan.series_prompt_vars`) the picture patterns (`visuals`, `on_screen_text`), the picture numbers (N07, N08, N09,
  from all reels: picture pace does not depend on the spoken language) and the items that carry no aspect, with the
  instruction to take only what concerns the picture. Our directing rules win where they clash.
- Each plan records `playbook_version`; re-timing to the voice keeps it.
- Faces are checked on the storyboard (`playbook.faces`: every cast drawing has a face, so a shot with a character
  shows one). Picture changes are not: an estimate from the plan said every old storyboard had 4-5 s still stretches,
  but the rendered animation of the same part, measured with the reel study's own code, had 3.3 big changes per 10 s
  and a longest still stretch of 1 s (camera moves, captions and breathing are motion the plan cannot see). So after
  each part is animated (or a shot reanimated) the studio snapshots one frame a second (`render.snapshot`, ~15-40 s a
  part), measures it exactly as the reel study does (`playbook.frame_changes`, same thresholds, a test keeps them equal)
  and saves `picture.json`; the Animation step shows big changes per 10 s and the longest still stretch next to the
  face checks, as advice. A measure of an older composition is not shown; a failed measure never fails the step.
