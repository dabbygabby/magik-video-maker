## Context

Round one (ADR 0049) removed wasted calls. A reel still took about 27 minutes, because the steps ran one after another and each step waited for everything the step before it made. Timing the recorded calls showed four more causes:

- **Every headless call waited before it sent its request,** 18 to 235 s (median 142 s for an animation call). macOS's file-event service was busy, and each `claude -p` process registered file watchers before starting.
- **The storyboard waited for drawings it does not need.** It needs each drawing's size and ground line, not the picture.
- **Drawings were made one after another** and some were made that no shot used; about 60 % of a drawing call is thinking.
- **The Sound step made about 126 searches at the rate limit** and downloaded one file at a time.

## Decision

**One unattended run (`reelgen/studio/make_run.py`, `make_nodes.py`; `reelgen make-it <story>`, `POST /api/stories/{id}/make`, `GET /api/stories/{id}/run`).** From an approved script to the rendered file, in one process, as a graph of nodes; each node starts when the nodes it waits for are done. `work/<id>/run.json` records every node (state, times, a fingerprint of its inputs and outputs). Running again keeps what is still valid. A node that fails is tried once more; what does not need it still finishes. While it runs the story is locked and its steps show as running.

The nodes: cast, hooks, voices, kit plan, sets, props, sound preparation, storyboard, the drawings the plan uses (poses and views per character, prop sides, sets from low and high, characters from low and high), restaging, shot animation, held and stale shots, sound mix, page + check + video, render and cuts.

- **Headless calls start at once (`llm.py`).** Each `claude -p` process polls instead of registering watchers (`CHOKIDAR_USEPOLLING=1`) and gets its own config folder from a small pool (`work/.claude-cli/slot-N`). The wait before a request went from 18-235 s to about 0.5 s.
- **The storyboard is off the drawing path (`s5_plan.py`).** `plan_series(provisional=...)` plans on provisional sizes for drawings that do not exist yet and keeps the model's answer (`plan_raw.json`); `restage` places the same answer again when the real drawings land, with no model call, and reports the shots that moved more than `RESTAGE_MOVE_PX`.
- **Drawings in pieces (`design.py`, `story_design.py`).** The cast's fronts, the kit plan, sets and props are separate pieces; a pose, view, prop side or low/high drawing is drawn only when a plan uses it (`ensure_for_plan`), side by side per character. Small faults are repaired in code instead of redrawn. `draw_effort` sets the thinking per kind of drawing (medium for poses, views, props and low/high drawings after a side-by-side check by eye; fronts and sets stay high).
- **The cast is drawn early.** Approving the bible starts the missing fronts in the background (`run_cast_early`, `reelgen cast-early <story>`, `run_cast.json`), while the script is still being written; a run that starts meanwhile waits for it instead of drawing twice.
- **Animation in two halves (`s6_compose.py`).** `write_shots` (the model calls; needs no drawing and no audio) and `assemble_and_check` (the page, the check, the video rendered alongside). The run writes straight away only the shots whose drawings are final (`write_shots(only=...)`) and the held ones after restaging; `stale_shots` rewrites a shot only when restaging moved it. One bad shot plays plain with a warning instead of failing the step.
- **Sound in two halves (`story_audio.py`).** `prepare_sound` (plan, searches, downloads; cached in `~/.cache/reelgen/freesound`) runs beside the storyboard, `mix_sound` after the voice and the plan; speech calls run four at a time (`tts_max_parallel`). Cut hits placed on an older plan's cuts are placed again.
- **The storyboard's answer is short (`plan_answer: slim`, `prompts/s5_plan_slim.md`).** The model writes the creative choices; code fills in times, ids, transitions, zoom numbers, mouths and every default (`expand_slim`). A call that did not think wrote one shot a line, so the task asks for the rhythm first (`PACE`). `plan_split: scenes` plans an outline and then groups of scenes side by side; it is off, because on one story it dropped camera moves.
- **Directing repairs numbers counted from 0 (`room/direct.py` `repair`)** instead of asking for the whole answer again.

## Consequences

Three test reels, each timed from locked words to the rendered file:

| Test | Story | How | Directing | Run | From locked words |
|---|---|---|---|---|---|
| 1 | teen-seeti-2 (72 s, cast reused) | step by step, after round one | - | - | about 27 min |
| 2 | jhaadu (57 s, two new characters, one new place) | the run | 107 s | 17 min 24 s | about 19 min |
| 3 | jhaadu-2 (the same words) | the run, cast drawn early, drawings side by side, short storyboard answer | 150 s | 8 min 49 s | 11 min 19 s |
| 4 | nimbu-mirchi (65 s, nothing drawn before: four characters, three places, a disguise) | the run, after the fixes below and with places at medium thinking | 82 s | 7 min 51 s | **9 min 13 s** |

- Test 3's cast (two fronts) was drawn in 3 min 43 s before the words were locked. Its directing was 108 s plus a 42 s retry for line numbers counted from 0, which code now repairs: 10 min 37 s without it.
- The chain that set test 3's time: kit plan 68 s, the new place's two angles 266 s, that place from low 103 s, restaging 1 s, the 13 held shots 59 s, page + check + video 29 s, render 2 s. The storyboard (27 s) was not on it.
- **After test 3:** a place seen from low or high no longer waits for other places to be drawn (`set_heights` starts with the storyboard, `set_heights_late` draws the ones still being drawn); places are drawn at medium thinking (`draw_effort.set_angle`, the creator's yes on `reports/speed/less-thinking-places.png`: 81-107 s against 134-259 s).
- **Test 4 is under ten minutes with nothing drawn before.** Its cast (four fronts) took 2 min 49 s before the words were locked. The chain: kit plan 59 s, storyboard 59 s (one two-shot fix), Mama's poses and views 91 s, Mama from low 123 s, restaging 1 s, the 17 held shots 106 s, page + check + video 31 s, render 2 s. The three places took 166 s and were off the chain. The disguise needed no hand fix.
- **What test 4 still lost:** one shot's animation failed its check and was written again (the held shots took 106 s instead of about 60), and in the burst of 17 shot calls some waited 12-51 s before sending their request (the file-event service was at 95 % CPU; the machine had been up 40 days). By eye: the opening holds one picture for 8 s, the two riders stand beside the scooter (the kit has no pose for sitting on a prop), and several medium shots show small figures.
- **Test 3 was not under ten minutes.** What is left on the chain is drawing the place (at high thinking) and writing the held shots after the last drawing.
- The storyboard's short answer took 27 s in test 3 with no thinking, and gave 15 shots, four in the first 20 s (the full answer: 20 and eight, 129 s). With the rhythm asked for first: 20 shots and eight in 57 s on the same story, 26-32 shots in 67-136 s on teen-seeti-2 (219 s before), 13 in 16 s on show-it-once (127 s). The time of a storyboard is how much the model thinks, which it decides itself.
- A story's own `shot_max` does nothing for these plans: the planner of a series reads `series_shot_max`, which is not a config number, so a story cannot set it. The opening pace of the Dadi Ke Niyam reels comes from the bible's style text alone.

- The clock for "a reel" starts when the words are locked; the cast's fronts are drawn before that, while the words are written, and are reported apart.
- Still open: the first-pass quality work (a subject that fills the frame, a prop or a place detail as a shot's subject, a character drawn as another, stills checked before animation is paid for); a "Make it" button and the run's timeline in the studio; `plan_split: scenes` loses big camera moves the outline did not name and merges a very short crash-zoom shot away.
