Where the main session stood when its context was compacted (21 Nov 2026). Full detail: `docs/studio-changes.md`
(sections "New story" and "Cast drawings"), ADR 0017 (rig) and ADR 0018 (looks), `docs/rig.md`, `docs/looktrace.md`.

**Done and in the studio**
- Rubber-hose rig: `assets/kit/hose.js`, `reelgen/rig.py`, `rig_convert.py`; 17 of 25 library characters are
  "jointed"; Cast rigs every new drawing; planner has 12 gestures and `reach`.
- Looks from screenshots: `reelgen/looktrace/fit.py` (clean shapes), `redraw.py` (`clean.json`), `kit.py`
  (`trace/kit.json`, `make_character`). The Cast step uses it for looks with the switch on (three versions per
  character, switchable). In a nutshell: approved, switch on, one measurable face (the girl). Paper editorial: draft,
  no kit. Look pages keep their traced section after approval and have "Add screenshots"
  (`POST /api/library/looks/{id}/refs`); the upload through the button was not exercised end to end.
- Tests: 1,197 passing. Nothing committed by this session (the repo has 126 uncommitted changes); never stage `.env`,
  `input/`, `work/`, `out/`, `performance/`.

**Left behind on purpose (creator: "keep for now")**
- Scratch story `work/casttest` + `work/casttest-design` ("Cast test (delete me)") and its two harvested library
  characters `library/cast/chintu`, `library/cast/sharma_uncle`. Also `work/rigtest-p1`, `out/rigtest-p1.mp4`.
- Unused code kept: `looktrace/adapt.py`, `body.cast_character`, `studio/look_recreate.py`.

**Open**
- Creator is about to test a real story in In a nutshell. Known guesses in new characters: every face is the girl's,
  hair other than hers, moustache/glasses/cap, closed and half mouths, the whole body; "swept back" hair fails.
  More screenshots (adult, elder, full-length figure, closed mouth) turn these into measurements; the wizard needs a
  second eye construction (lidded oval).
- Not done: seated stance for converted rigs (Arjun only), three-quarter rig, stepping walk, sets and props of a
  traced look (still drawn from the written style), the rest of the later list in `docs/studio-changes.md`
  (part length at story creation, direction cues, three hooks and CTAs, retention compare / curve, library sets and
  props, voice by id, sound timeline). QA (slice 8) paused.
- Parallel chat "Script writing improvement" (`local_59ede77d-0caf-4058-b53c-78137b390a9e`, on Opus, still running):
  built a rulebook game in `examples/reel-study` (beliefs proved by predicting a reel 3 s at a time; first reel
  scored 8.53 of 12 with the rulebook against 8.20 without). Integrate into the main work only when the creator says
  they are done there.
- Other linked chats, all idle: hose-rig `local_e9063fcd…`, presenter-adapt `local_0643438a…` (owns kit.py, body.py),
  trace-parts `local_f3ca022f…`, segment-parts `local_bdf29024…`, lowpoly-build, retention-curves, playbook-reel.

friction: none this session beyond the long context: the journal doubled as the hand-over note before a compaction and model switch
