# Series mode (script-first) — contract

Decided 2026-11-18 with the creator: instead of cutting 30 s of the original audio, adapt the **whole story** into a
**3 × ~60 s series** in easy spoken Hinglish (`reelgen script` → `work/<story>/script.json`, approved by the
creator), narrated by **their cloned ElevenLabs voice** (`config.yaml: narrator_voice_id`), with Freesound music/SFX,
better-designed assets and real transitions. This document is the contract between the pieces.

> Decided 2026-11-19 from SpeakEZ stats (`performance/`): parts are now **~40 s** (`part_seconds`, script body
> `script_words_min/max` 60–72 words, 3–5 scenes, whole part ≤ `part_words_max` 100 words, at ~2.5 words/s). Viewers left at ~20 s
> of the 60–67 s parts, and the two flops had a card/voice clash or a vague, faceless opening.

## Directories

```
work/<story>/script.json            approved script (parts → scenes → lines; see reelgen/scriptgen.py SCHEMA)
work/lucknow-p1/bible.json          the story bible (characters, poses, settings) — reused; v2 assets are added to it
work/<story>-p<N>/                  one job per part (normal Job; job.extra = {"story": "<story>", "part": N, "scenes": [ids] | null})
  part.json                         that part of script.json (+ scene filter for slices)
  voice/line_<scene>_<i>.mp3/.json  one TTS call per line (audio + ElevenLabs alignment), cached by text+model hash
  audio_voice.wav                   voice only, 48 kHz mono, lines placed with pauses
  lines.json                        [{"scene", "i", "speaker", "delivery", "hinglish", "start", "end"}]  (clip seconds)
  words.json                        {"script": "roman", "words": [{"w","start","end"}], "sentences": [...]}  (same shape as S3)
  envelope.json                     loudness of the VOICE only (drives mouths), same shape as S2
  sound/<id>.mp3                    Freesound previews (preview-hq-mp3)
  sound.json                        chosen sounds: [{"role": "ambience"|"sfx", "scene", "line", "query", "freesound_id",
                                     "name", "username", "license", "url", "file", "start", "end", "gain_db"}]
  credits.txt                       attribution lines for every non-CC0 sound
  audio.wav                         the final mix (voice + ambience + sfx), what the composition plays
  plan.json, composition/, qa/, …   as today
```

## Voice (`reelgen/voice.py`)
- Decided 2026-11-30 (ADR 0055): a voice id `chatterbox:<name>` (`echo`, `puck`, `michael`; English stories default to
  `chatterbox:echo` through `narrator_voice_by_language`) is voiced locally by Chatterbox instead of ElevenLabs
  (`reelgen/chatterbox.py`, worker `tools/chatterbox/speak.py` in its own environment). Takes are wavs beside the mp3s in
  `work/<job>/voice/` with the same `.json` meta plus `checked`, `check_note`, `tries`, `seed` and per-word `words`
  (time and aligner confidence); the worker's log is `voice/chatterbox.log`. Every take is timed by a forced aligner
  (torchaudio MMS_FA) and redone with the next seed when it skipped or garbled words; it is cut 0.3 s after its last word.
  The word times become ElevenLabs-style per-character alignment, so the take/line/word assembly below is the same.
  Chatterbox has no previous/next text, audio tags or whisper; a scene's redo is a new seed. Settings: `chatterbox_*`
  in `config.yaml`. Set up: `cd tools/chatterbox && uv sync --python 3.12` (first run downloads ~3 GB of models).
- Decided 2026-11-18 ("They did it"): per-line synthesis sounded like reading notes (the intonation reset on every line,
  plus a fixed 0.25 s gap and a 1.3× atempo). Now `voice_take: scene` voices **each scene in one call** (whispered lines
  alone), splits the take back into lines by word count from the alignment, and keeps the voice's own pauses;
  `voice_tempo` 1.1. Narrator: "Bunty" (`ibbx9zDYGvLgtYzRbqqG`, ElevenLabs Voice Library, hi-IN Hinglish), usable by id
  through the API. `reelgen polish` rewrites the lines for spoken storytelling (connectors, questions, "..." beats,
  numbers written out in Devanagari) before voicing. The bullets below describe the older per-line mode (`voice_take: line`).
- One `POST /v1/text-to-speech/{voice_id}/with-timestamps` per line (`output_format=mp3_44100_128`), text = the line's
  `devanagari`. Model: `eleven_v4`; lines whose `delivery` contains "whisper" use `eleven_v4_turbo` with a
  `[whispers] ` prefix (measured: plain v4 doesn't whisper; turbo+tag is ~10 dB quieter). `previous_text`/`next_text` =
  neighbouring lines' Devanagari for continuity. Cache by sha1(model+text+voice).
- Assembly: lines in order; gap after a line 0.25 s, after a scene's last line 0.6 s, an extra 0.35 s before a line
  whose delivery says "sudden"; 0.3 s lead-in at the start, 0.8 s tail. Resample to 48 kHz mono, loudnorm -16 LUFS.
- Word timings: ElevenLabs gives per-character times for the Devanagari text; group into Devanagari words; map the
  line's Roman Hinglish words onto them **by index** when the counts match, otherwise spread the Roman words over the
  line's speech time by character length. Times offset by the line's start.

## Sound (`reelgen/sound.py`)
- Freesound API v2, `Authorization: Token $FREESOUND_API_KEY`. `GET /apiv2/search/text/?query=…&filter=…&fields=id,name,
  username,license,duration,previews,avg_rating,num_downloads&sort=score&page_size=15`.
- **Only** licenses "Creative Commons 0" and "Attribution" (never NonCommercial). Ambience: duration ≥ the scene
  length (or loopable ≥ 20 s), prefer higher rating/downloads. SFX: duration 0.2–6 s.
- Query from the script's plain-English description; if nothing passes the filters, retry with fewer words.
- Download `previews["preview-hq-mp3"]` into `sound/`. Record everything in `sound.json`; write `credits.txt`
  (`"<name>" by <username> (freesound.org/s/<id>) — CC BY 4.0`).
- Mix (ffmpeg): ambience per scene at −20 dB under the voice with 0.5 s fades and a short crossfade between scenes,
  ducked a further 4 dB while the voice speaks; each SFX at its line's start (−8 dB, peak-limited); the final mix
  loudness-normalised to −16 LUFS, true peak −1.5 dB.
- These are the defaults. With reference reels (the look's, else the reel study's best of the format; decision 0036)
  the studio's Sound step takes the levels, ducking, hit rate and places, bed contour and ending from their measured
  sound (`reelgen/sound_profile.py`, `reelgen/sound_match.py`, rule `sound.match-reference`) and names their
  Instagram track for the creator to add; the reference's audio is only measured, never mixed in.

## Design kit v2 (story bible additions, drawn once with Opus, previewed, approved by the creator)
- **Rig upgrade:** every character's standing and three-quarter drawings have `#leg-l`, `#leg-r` groups
  (`data-pivot` = hip) inside `#body`, and `data-hand="x y"` on `#arm-l` / `#arm-r` (the palm point, used to attach
  held props). Same visual design as approved — only grouping and anchors change.
- **Views:** `characters[i].views.three_quarter` = `{svg, viewbox [600,900], ground [300,880], rig}` drawn turned
  towards the viewer's right; facing left = mirrored. The original front drawing is `views.front`.
- **Props:** `bible.props[<id>] = {svg, viewbox, ground, grip?, beam_origin?, rig}` — e.g. `cow` (standing),
  `cow_grazing`, `phone_torch` (grip = where the hand holds it, beam_origin = the lens), `village_torch` (grip,
  flame point), `water_bottle` (grip). Drawn in the same flat style; animatable parts as named groups (`#tail`,
  `#head`, `#flame`).
- **Extras:** `villager_1`, `villager_2` as normal characters (`role: "extra"`), simpler faces, holding torches.
- **Set angles:** `settings[i].angles[<name>] = {svg, viewbox [1296, 2304], ground_y, layers}` — 20 % larger than the
  frame so the camera can move. Required groups: `#sky`, `#far`, `#mid`, `#ground` (behind actors) and `#fg-left`,
  `#fg-right` (in front of actors, confined to the outer 18 % of the width), no other foreground. `ground_y` = the
  y (in viewBox units) of the walkable ground line in the stage band. The caption band (frame y 1040–1220, i.e.
  viewBox y 1248–1464) must be dark and plain. Angles for `forest_edge_path`: `wide` (establishing),
  `bushes_low` (low angle into dry bushes), `reverse` (looking back towards the village).

## Plan v2 (script mode)
Shots come from the script's lines. Per shot (in addition to today's fields):
- `scene` (script scene id), `angle` (set angle name), `transition_in`: first shot of a scene uses the scene's
  `transition_in`; later shots in the same scene are `continuous` (no cut: same staging, the camera reframes with an
  eased move over 0.5 s) or `cut` (a deliberate new angle). Aim: ≤ 1 hard cut per line, mostly `continuous` inside a scene.
- Actors: `view` (`front` | `three_quarter`), `facing`, `pose`, `x`, `y`, `scale`, and `actions` (absolute times):
  `walk_to {x, y, t, dur}`, `turn {view, facing, t}`, `pose_to {pose, t}`, plus the existing acting vocabulary.
- Props: `[{id (library id), x, y, scale, held_by: cid | null, hand: "l"|"r", enter_t, motion}]`. A held prop is
  inlined inside that actor's arm group at its `data-hand` point, so it moves with the arm.

## Kit v2 (composer + kit.js)
- Set angle layers rendered behind (`sky, far, mid, ground`) and in front (`fg-left, fg-right`) of actors; props and
  actors depth-sorted by ground y; nothing else may overlap the actors.
- Transitions with real overlap: `cross_dissolve` (0.6 s), `whip_pan` (0.35 s, motion-blurred translate),
  `zoom_through` (0.5 s scale into the outgoing focus, incoming scales down from 1.15), `match_cut` (0.0 s cut, kit
  keeps the matched object's position), `flash` (white flash 0.15 s), `dip_to_black` (0.6 s). Overlapping shot clips
  sit on alternating track indices.
- `continuous` shots: one actor setup; the camera tween between the previous shot's framing and this one.
- Walk cycle: legs swing ±18° around the hip pivots at ~2 steps/s, a 6 px body bob, translate to the target.
- Pose/view changes: a 0.12 s squash-and-swap on the actor.

## Staging (`reelgen/staging.py`, run by `prepare_series_shots`)
Decided 2026-11-18 after the lucknow p1s4–p1s5 slice: the renderer places an actor once per DOM group (host shot +
`continuous` shots) and then only plays walks / turns / pose changes, so a continuous shot's own x/y never reach the
screen. Staging simulates each group the way it plays and fixes the plan deterministically (no model retry):
- nobody walks on their knees: a kneeling/sitting entry with a walk stands for the walk and takes the pose on arrival;
- someone kneeling while another lies in the same shot kneels at her head (walk end or start), facing her;
- every head stays in 260–990 px and inside the frame, and ≥85% of every body stays in the frame, at each key moment
  (shot start, after each walk/turn/pose change) under the camera at that moment (a mirror of kit.js camState, eased
  power2.inOut) and also with no zoom; fixes: move the group up/down, slide one start or walk end, shrink;
- upright actors (standing, sitting, kneeling) don't overlap (>5% of the narrower body): a walker moves its walk's end,
  otherwise the free one slides to the side with room (inside the frame as the shot's camera shows it, and not onto a
  third actor); a kneeler never moves; if nobody has room, the widest actor in the shot shrinks. Close-ups and re-aimed mediums are checked with no zoom (their final camera is aimed last);
- `close_up` / `medium` shots aim the camera at the shot's heads: close-ups zoom up to 1.8x (mediums keep their planned
  zoom), with the zoom's fixed point chosen so a low head (someone lying) isn't pushed into the captions;
- continuous shots' entries are rewritten to the simulated positions; `validate_plan`'s per-entry head check is off
  for staged plans (`ctx["staged"]`) and staging's own `problems()` are the errors sent back to the model.
- Principle 3 (decision 0039, rules `storyboard.looking-room` and `storyboard.depth-scale`): each shot gets its main
  subject (`subject`: the quoted speaker, else the line's subject, else the busiest actor); a group's first framed
  shot slides its whole cast together (at most `staging_compose_shift` of the width) so the subject's face is on a
  third (the centre when alone and facing the camera; the third behind its gaze when it looks to a side, or ahead of
  it with `looking_room: "behind"`); anyone else facing a near edge slides in if there is room; close-ups and mediums
  zoom about the point that lands the subject there; on a deep set angle (`ground_y` or `horizon_y`, not
  `depth: "flat"`) someone standing further back than the front actor is shrunk to the ground's perspective (an
  eye-level horizon when none is drawn), never below 0.4 (then it steps forward).
- Camera height (decision 0041, rules `storyboard.camera-height` and `storyboard.walk-depth`): a group is staged for its
  first shot's `camera_height`; on `low` / `high` every check measures the figure as that camera shows it (its drawing
  from that height, else the tilt of `camera_height.tilt_geo`), the group moves so its front character stands on that
  height's ground line (everyone keeping their depth behind it), the cast stands `camera_low_grow` bigger or
  `camera_high_shrink` smaller about its feet, and the depth scale's horizon is the height angle's
  (`camera_height.depth_lines`). On a deep set each walk gets a `depth_scale` (its end size over its start size by the
  same horizon), which the simulated states, the continuous entries and the kit's walk all follow.
- Held props take the bible's `props[id].held_scale` (phone 0.33, bottle 0.35, village torch 0.8): drawn at native
  size a phone was a third of Mohit's height. A held light with `aim` = a character in the shot gets the kit's beam.
- Set angles carry a one-line `description` and the planner sees each angle's ground line as a frame fraction
  (ground_y − 192) / 1920.

## A new story (decided 2026-11-18, "They did it" tech story)
Prompts are story-neutral; the genre and mood come from the bible's `story` block (horror stays horror). Per story:
1. Bible: `scripts/new_story_bible.py --video … --transcript … --job <story>-design` (S1 + S4 only).
2. `reelgen script --bible <that bible> --story <id>`.
   One standalone reel instead of a 3-part series (decided 2026-11-19, first test: `work/playbook`, a brief of
   another creator's reel retold): `reelgen script --parts 1 ...` (the prompts say "one-reel"; the part gets no
   "PART 1" label). Then hooks / polish / `make --part 1` as usual.
3. Design kit: `scripts/design_from_spec.py <spec>` from a spec JSON (`work/<design job>/design_spec.json`, example in
   `docs/example_design_spec.json`: rig/views/poses/props/angles with briefs, one
   angle per setting is enough), run with `design.ensure_*` + `poses.ensure_poses` (since 2026-11-20 every bible write
   goes through the design kit's lock, so poses can be drawn alongside the rest; the studio does). Check the pose sheet: a seated figure must be shorter than standing.
3b. `reelgen hooks --story <id> --bible <bible>` (decided 2026-11-18): rewrites each part's opening for Reels (first line
   ≤ 9 words, works without the other parts, no recap opener), adds `hook_text` (on-screen card for the first ~2.5 s,
   also the cover frame) and a CTA line + `cta_text` (follow for the next part / comment) at the end. The plan stage
   turns them into `plan["cards"]`; composer + kit.js draw them in the top band (y≈210, below the platform UI) and hide
   the part label meanwhile.
   Since 2026-11-19 the hooks step also writes a **re-hook** line (`rehook`: inserted 35–60% of the way in, 4–12 words,
   a visible turn) and the lines carry `beat: hook | rehook | cta`. Checked rules: every number on the card is also
   said (in digits) in the opening's `hinglish`, at most one before→after pair; no vague quantities (hazaaron, laakhon, kai, bahut saare) in the card
   or first line; the opening picture is the main human character's face with one emotion next to one concrete
   thing (prompt rule). `polish` keeps [RE-HOOK] lines ≤ 12 words and may not grow a part by more than 5%.
   **Superseded 2026-11-19 (rules 1-7 from `reports/Short video retention best practices.md`):**
   - Script/condense lines carry `beat`: `turn` (opens with lekin/isliye/tabhi/par/magar/achanak, a new problem or
     consequence), `proof` (starts within `proof_by_words` 12), `item` (tracked list entry), `reveal` (must be the last
     story line), or "". Turns at most `turn_max_gap_words` (22) apart, from the start to the end of the body; no line may
     start with "aur phir"/"aur bhi"; no "pichhle part" recaps. Parts carry `hud` {label, total} (total = item count).
     Checked by `check_story_rules` (scriptgen.py); `polish` keeps turn words.
   - Hooks: no `rehook` any more (old hooks.json still applies one); first line 5-10 tokens, card 3-7; the [PROOF] line
     must survive the opening and start within 20 tokens; `cta_kind` send | question | vote (vote needs `cta_vote: true`);
     `cta_text` may not start with COMMENT; the CTA line has one ask family.
   - Plan: `plan["beats"]` (beat times), `plan["hud"]` (label, total, ticks, start, end) drawn by kit.js at `hud_y`;
     the planner sees [TURN]/[PROOF]/[ITEM n/N]/[REVEAL] tags; `face_first` turns wide shots >2 s in the first 20 s into
     medium; a robot/app character alone in the first 20 s must be a gesturing close-up. The CTA card icon follows
     `cta_kind` (➤ send, ? question, ✓ vote). Shot prompts get `turns` (new element per turn, #n card per item).
   - Sound: one `turn_hit` Freesound pick placed 0.08 s before every turn/reveal line (reveal +2 dB), `turn_hits: true`.
   **Share-first (2026-11-19):** parts carry `send_to` (must name one specific person with a relative clause: jo/jis…/who),
   `send_reason` (funny | useful | outrage | awe | so_you) and `takeaway` (3-25 words, required when useful), checked by
   `check_story_rules`; no line, CTA or card may mention "Part N"; a `send` CTA must name the friend and may not be a
   generic "share karo". The planner/shot prompts make the [REVEAL] a still, screenshot-able frame (big key words + face).
   KPIs: `scripts/perf_kpis.py performance/<snapshot>.csv` sorts posts by shares per 1,000 reached (plus saves, likes,
   average watch and % watched).
3a. `reelgen condense --from <old story> --story <new id> --parts 2,3 --bible <bible>` (decided 2026-11-19): rewrites
   parts of a finished ~60 s series to today's `part_seconds`, keeping beats, places, characters and numbers and
   dropping the old hook/CTA lines (the part before is passed as context so it still follows what was posted).
   Then run 3b/3c on the new id and `reelgen make --story <new id> --part N`.
3c. `reelgen polish --story <id> --bible <bible>`: rewrites every line's wording for natural spoken storytelling (same
   scenes, lines, speakers, pictures; original kept as `script_before_flow.json`).
4. `reelgen make --story <id> --part 1 --bible <bible>`.
Non-human characters without legs (Bloat, Byte) skip the rig upgrade: a walk is a translate + bob. If the planner
may give them a held prop, add `data-hand="x y"` (the palm point) to their `#arm-l` / `#arm-r` by hand.

## Bang-motion craft on our design (decided 2026-11-18)
After a side-by-side with a bang-motion prototype, the creator chose to **keep our designed sets, characters and props**
and adopt bang-motion's animation craft:
- Captions: kinetic words (each rises `yPercent 60→0`, `scaleY 1.3→1`, short stagger) and the punch word on an accent
  **pill** (dark text) instead of a colour change; Bricolage Grotesque (OFL) replaces Poppins for captions and cards.
- Depth: set-angle layers drift at different speeds over each DOM group (sky/far/mid one way, fg the other).
- Character idle: head ~±1.5° / arms ~±1.2° sway about their pivots, skipped for parts the plan acts with or that hold a prop.
- Creative layer: `k.m` motion helpers (`assets/kit/kit_motion.js`: say, pop, slam, shake, fly, out, fall, drawOn,
  count, sway, sticker), handwritten `.hand` (Caveat) annotations, `.head` / `.hl` highlight markup, and the rules in
  `prompts/s6_shot.md` (a visual response per phrase, layered accretion ≤ 5, one slam per shot, holds, no caption repeats).
- Planner: close → look → home camera choreography per scene.

## Style directions and living sets (decided 2026-11-18, "agents" story)
- A story picks a **style direction** when its bible is made (`scripts/new_story_bible.py --style <name>`); the bible
  records it as `style.direction`. Prose lives in `prompts/styles/<name>.md` ("## House style" goes into the bible
  prompt, "## Sets" into the set-angle prompt); render tokens live in `reelgen/styles.py` (grain, vignette, dust,
  caption treatment). `dark_storybook` = the original look; `cartoon_stage` = bang-motion's bright flat stages
  (no grain/vignette/dust, captions on white cards, calm caption band instead of a dark one).
- **Living sets:** the set painter marks moving objects as `<g data-motion="spin|sway|bob|blink|pulse|flicker|drift|rise"
  data-pivot="x y" data-amp data-period>`; kit.js animates them for the whole DOM group on an inner wrapper group (so the
  painter's own transform is kept). Cartoon-stage sets ask for at least 10.
