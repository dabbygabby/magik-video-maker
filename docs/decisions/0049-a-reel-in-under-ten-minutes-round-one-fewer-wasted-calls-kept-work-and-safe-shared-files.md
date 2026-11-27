## Context

On 27 Nov 2026 one reel took about 29 minutes of machine time (story `teen-seeti`: 72 s, 28 shots, cast reused), and 30-60 minutes with hand fixes. The creator posts two reels a day per channel and set the target: any reel, a brand-new cast included, in under 10 minutes from locked words to the rendered file, with nobody touching it.

Five analyses of the recorded model calls (`scripts/reel_timing.py` and the reports in the session's notes) found where the time went:
- **The animation's fix round was mostly one error.** A shot named a font the renderer cannot load inside the `font:` shorthand; the part check read only `font-family:`; the page check then reported a page-wide error that could not be tied to a shot, so every shot was asked again (28 of 28 on `teen-seeti`, for one unused fallback font).
- **The storyboard's first answer failed its own checks 50 times in 62,** and every retry rewrote the whole plan: 37% of all planning time. On the subscription backend the model is not held to the answer's schema while it writes; the CLI checks afterwards and makes it write the whole answer again.
- **Finished animation was thrown away.** A re-run after three shots changed redid all 28.
- **A redrawn picture did not reach the reel.** The part's folder keeps its own copy of the drawings, refreshed only by the storyboard step, and the render call rendered the old page.
- **The music for a horror story copied a business reel's beat,** because sound references were picked by format alone.
- **Two steps of one story could overwrite each other's files,** which rules out running anything side by side.

## Decision

Round one removes waste without changing what the models are asked to make.

- **Animation (`s6_compose.py`, `composer.py`).** A page error goes only to the parts that cause it (by font name, selector or the time on screen); fonts the renderer cannot load are replaced in code, in both CSS forms and in JS, and the prompt lists the kit's fonts; shot CSS is scoped automatically; stickers get a dark default ink. A part whose prompt is unchanged keeps its animation, its fixed version included (`compose_reuse`: `auto` in the studio, where pressing Animate with nothing changed still redoes everything; `all` for a run that resumes; `none`). `rebuild_page` assembles the page from the saved animation with no model call.
- **Storyboard (`s5_plan.py`, `acting.py`).** The answer is repaired in code before it is checked, for every mistake that needs no creative decision; each repair is recorded in `plan.json` (`repairs`). A retry asks only for the shots that still fail (`prompts/s5_plan_fix.md`). Fidgets are on unless the model switches them off. A gesture a character cannot play in that pose or view is swapped for the nearest playable one when the plan is prepared (`acting.playable`).
- **Shared files and model calls (`stories.py`, `tasks.py`, `llm.py`).** `story.json` is written under a file lock with a temp file per writer (`stories.update_raw`). One limit on simultaneous model calls per process (`llm_max_concurrent`, with a critical and a background class); `compose_workers` no longer caps the animation at 12. Each headless call ends its process when the answer is in (about 2 s saved per call), a stalled call is killed and retried once, and each call's log records the CLI's turns (`cc`).
- **Drawings and sound reach the render (`s4_bible.sync_kit`, `story_variants.py`).** The part's copies are synced by content before animating and before rendering; the page is rebuilt when any input is newer. A drawing whose size or ground line changed blocks the render until the storyboard is staged again.
- **Music by genre (`sound_profile.py`, `sound_match.py`, `story_audio.py`, `channels.py`).** A reference's music style is copied only from reels of the story's genre; otherwise the genre and mood shape the search, and tempo weighs less than the kind of music. A story made from an earlier story's cast starts with that story's bed; a channel may name a default bed.

## Consequences

- Replaying 59 recorded storyboard answers with no model call: 12 passed at the time, 32 pass after repair; 24 of the other 27 get a retry for their failing shots only.
- On the recorded animation fix rounds, 182 fix calls become about 28, and the font-only rounds do not run.
- Still to come: one unattended run that starts every step when its inputs exist, the storyboard planned per scene with a smaller answer, drawings started early and drawn only when used, and the plan checked on stills before animation is paid for.
- Known gaps: several studio modules still save `story.json` without `update_raw`; the model-call limit does not span separate worker processes; `GENRE_BED` in `sound_match.py` is a table in code and belongs in the rulebook.
