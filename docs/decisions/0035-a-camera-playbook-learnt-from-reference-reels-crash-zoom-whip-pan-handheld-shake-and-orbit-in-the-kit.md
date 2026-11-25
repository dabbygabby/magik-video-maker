## Context

Phases 1-4 (0030-0034) gave characters and props four angles and let a set angle's camera pick the drawing. The camera
itself still had only the moves the planner had always had (push, pull, pan, tilt, drift) and their sizes came from
defaults, or from a look's measured camera energy (0029). Winning reels use faster, louder moves on their key moments:
a punch-in on a reveal, a whip into a new place, a shaking camera on a scare, an arc round two people. The creator
chose "a camera playbook plus new moves" for phase 5: measure what the camera does in reference reels, tie it to the
moments it serves, give that to the storyboard planner, and give the kit the moves to play it.

## Decision

**The reel study measures the camera, shot by shot** (`examples/reel-study/game/camera.py`; local, no paid AI; nothing
in it imports ReelGen):
- Frames at 12 a second, 240 px wide. Between two frames, a 4x4 grid of phase correlations (media.phase_shift) and a
  robust least-squares similarity fit: zoom, a little rotation, a shift. Flat blocks (black, a plain wall) don't vote;
  a block's vote is weighted by its correlation peak, capped, so a pixel-identical caption can't outvote the picture.
- Cuts are the study's own (media.find_cuts at 6 frames a second, where an animated cut is one spike), except a spike
  that is the same picture blown up (a one-frame punch-in, found by matching zoomed copies block by block).
- Per shot: the slow move (push in / pull out / pan), measured a third of a second apart and chained, because video
  compression rounds away a slow push frame to frame; crash zoom (12%+ of zoom inside half a second, trimmed to the
  zoom itself, with what follows: hold / settle / continues) and snap out; whip pan (a short run of frames softer than
  both neighbours and smeared along one axis beyond both; a dissolve is softer too but its balance lies between, so it
  is not a whip; `joins` when it straddles a cut); handheld shake (the camera moves rigidly on most steps and its path
  jitters round its moving average: RMS px at 1080 wide and how fast); orbit (the edges slide while the middle holds:
  parallax round a held subject). An orbit can't be told from a camera following a walk, so it is reported with
  `confidence: "low"`; the kit's orbit is wanted either way.
- Each move is tied to the moments around its start (hook, turn, reveal or payoff, sound hit, stressed word, CTA) from
  the reel's anatomy.json and media.json; a look's reels (no anatomy) know only the hook and big jumps in loudness.
- `runs/<reel>/camera.json` (kept in git, like media.json); 37 study reels measured (38 min, 581 shots).
  `reelgen camera measure --study all | <reel>` and `--look <id>`.

**A look learnt from reels measures its reels too** (look_source: `source/camera_<code>.json` per reel,
`camera.json` pooled). A reel the measure can't read never fails the look.

**The camera playbook** (`reelgen/camera_playbook.py`) pools measures into rates and shares, never counts: per move
how often (per 10 s, share of shots), how long and how strong; per kind of moment which moves serve it.
- **Per look:** the look's own reels. They set the kit's move sizes for every story in the look (`apply`, in
  `story_cfg` after look_motion: crash amount and length, whip length, shake size and speed, push amount; only from
  moves seen at least twice, clamped) and lead the planner's playbook. A look without reels changes nothing.
- **Per kind of reel:** the study's best measured reels of the story's kind: the same production and format when at
  least 3 match, else the same production; most viewed first; at most 8.
- **The planner gets it as guidance:** rule `storyboard.camera-playbook` (rulebook v14) has its own section of
  s5_plan_script.md, a heading and how to use it, with the measured playbook (`{{camera_playbook}}`) below; the
  look's block comes first and wins for the look. The other rules win where they clash. v1-v13 rebuild their prompts
  exactly as before. `reelgen camera playbook --look --format --production` prints what the planner would get.

**New camera moves in the kit** (assets/kit/kit.js, deterministic and seekable; 14 new `motion_*` numbers in the
rulebook's motion-timing rule):
- `crash_zoom`: a punch-in on the focus point in `motion_crash_dur` (expo.out), a small overshoot, a settle, a slow
  creep, and a short kick on landing. Staging aims it at the shot's faces like a close-up push (a prop when the shot
  has no characters, by the planner's focus). In a continuous shot the punch starts from the framing before it.
- `whip_pan`: in a continuous shot the 0.5 s reframe becomes a fast expo.inOut swing to the new framing; a cut-in
  lands from the side (as far as the set's margin allows). A sideways smear (an SVG horizontal blur, `#whip-smear`)
  peaks mid-swing; whip-pan transitions use the same smear when the page has it, else the old CSS blur.
- `orbit_left` / `orbit_right`: the camera circles the subject over the shot (zoom at least `motion_orbit_zoom` to
  hide the set's edges). The set's layers slide with parallax: far ones with the camera, the foreground against it,
  the ground (under the subject's feet) still. If the setting has another drawn angle 20-90 degrees round that way,
  the orbit goes there and the set crossfades to it over the middle of the move, lifted so its floor meets the first
  one's; else it goes `motion_orbit_deg` (30) with parallax only. `reelgen/orbit.py` eases the camera's angle the way
  the kit does and, for every standing character with a heading, adds `turn` actions (`auto: "orbit"`) where the moving
  camera crosses into another drawing (camera_angles' thresholds, the nearest drawing the character has); free props
  that turn get `orbit_views` (prop_angles) and the composer stacks their drawings for the kit to swap. Continuous
  shots after an orbit are seen from where it ended. Staging may calm an orbit; then everything it added is removed.
- `camera.shake` (0-1, a new field of every storyboard camera): seeded handheld jitter on a wrapper around the camera,
  layered on any move.
- The studio storyboard shows the new moves, the orbit's end drawing and the shake.

## Consequences

- What the study's reels do. All 37: a new shot every 3.9 s; push-ins in 22% of shots; turns and reveals are mostly
  cut (64% / 51%) or held; crash zooms in 10 reels (0.11 per 10 s, 16% of zoom in 0.2 s, holding after 71% of the
  time), 8% of hooks; handheld shake in 14 reels. The 8 animation reels: a new shot every 2.9 s, push-ins in 39% of
  shots and on half the hooks, turns and reveals cut 75% / 72%, crash zooms rare (0.07 per 10 s). No whip pan was
  found in the 37 reels, so the playbook doesn't suggest one; the move is there for the rules and the planner.
- Re-planning a copy of Ammi Ki Awaaz part 1 with v14: the jump scare became a crash zoom with strong shake (0.9), the
  two turns got light shake (0.3, 0.2), a whip pan still joins scene 3; the original plan had only pushes, pulls and
  drifts.
- Demo clips (scripts/camera_demo.py on a copy of the story, one render at a time, 6-7 s each): crash zoom on Inaya's
  face, a whip from Ammi to Inaya in the same room and a whip between two places, light and strong shake, an orbit
  right of 45 degrees to a newly drawn three-quarter angle of the bedroom (both characters turn as it passes 22.5
  degrees) and an orbit left of 30 degrees with parallax only.
- The measure under-counts: on our own dark demo clips with static captions it found the whip joining two shots but
  not the push, the shake or the orbit (moves of about a pixel at 240 px under still overlays). It reads a punch-in
  as a cut there. It doesn't invent moves. Measuring at the kept videos' full width and masking caption bands is a
  follow-up.
- Orbits need a second drawing of the place to go far; most sets have one angle today, so orbits stay small (30
  degrees) until the Sets step draws a three-quarter angle. Phase 6 (sound from reference reels) is next.
