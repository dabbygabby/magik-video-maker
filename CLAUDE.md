# ReelGen — Proof of Concept Spec

> This file is the reference spec for this project. Claude: read it fully before writing any code,
> build in the milestone order at the bottom, and keep this file updated if a decision changes.

## 1. Goal

A command-line tool that takes **one of my YouTube videos + its transcript** and produces a
**30-second vertical animated reel** where:

- the **audio is my original voiceover**, cut from the video (the video picture is never used),
- the **visuals are 2D flat-vector animation built from SVG/HTML/CSS/JS** — NOT generative video models,
- **Claude invents the characters, settings and staging** from what the story is about,
- captions appear word-synced, big and bold, Instagram/YouTube-Shorts style.

Visual reference: a dark, warm, sepia-toned "storytelling" reel — simple round-headed characters
(flat shapes, a few facial details like eyebrows, moustache, wrinkles), a dark wooden-door / room
background, floating dust particles, a hand sliding into frame, a small part label at top
("PART 1"), and large white captions with a dark shadow over the lower-middle of the frame.

This is a **proof of concept**: one 30s clip, end-to-end, from one command. No web UI, no batch
mode, no Remotion template gallery. Get it working, then we scale.

## 2. The command

```bash
# I pick the segment myself
reelgen make --video input/myvideo.mp4 --transcript input/myvideo.srt --start 00:04:12 --duration 30

# Claude picks the best 30s segment from the transcript
reelgen make --video input/myvideo.mp4 --transcript input/myvideo.srt --auto

# Resume / redo from a stage (every stage caches its output)
reelgen make ... --job <job_id> --from-stage plan
```

Output: `out/<job_id>.mp4` plus a `work/<job_id>/` folder holding every intermediate file.

Transcript input: accept `.srt`, `.vtt`, or `.json` (YouTube-style segments with start/duration/text).

## 3. Tech choices

| Concern | Choice | Notes |
|---|---|---|
| Orchestrator / CLI | **Python 3.11+** (`typer` or `argparse`) | Runs stages, shells out to ffmpeg + renderer |
| LLM calls inside the CLI | **Anthropic Python SDK**, key from `ANTHROPIC_API_KEY` | Model name in `config.yaml`, default `claude-sonnet-5-5`; allow `claude-opus-5-5` for the code-writing stage |
| Audio cut / mux | **ffmpeg** | |
| Word timestamps | **ElevenLabs Scribe** (`scribe_v2`, key from `ELEVENLABS_API_KEY`); local **faster-whisper** kept as `words_engine: whisper` | Narration is Hindi / Hinglish. Decided 2026-11-18: on the real video, whisper large-v3 + VAD missed the 8 s cold open (dialogue under music) and took 4.6 min on CPU; Scribe got every word in ~14 s |
| Lip sync (POC) | **Audio loudness envelope** → 3 mouth states | Rhubarb Lip Sync is a later upgrade |
| Renderer | **HyperFrames** (HeyGen, Apache-2.0): HTML + GSAP → deterministic MP4 | Install its agent skills: `npx skills add heygen-com/hyperframes` and `npx skills add greensock/gsap-skills`. Needs Node ≥ 22 + FFmpeg. |
| Fallback renderer | Remotion (React) | Only if HyperFrames blocks us. Keep renderer code behind one module (`render.py`) so it's swappable. |

> Decided 2026-11-18 (series mode, see `docs/series-mode.md`): narration is ElevenLabs `eleven_v4` with the Voice Library
> voice "Bunty" (`ibbx9zDYGvLgtYzRbqqG`), one TTS call per scene (`voice_take: scene`) for natural flow, `voice_tempo` 1.1;
> scripts go `reelgen script` → `reelgen hooks` (Reels hook + CTA cards) → `reelgen polish` (spoken-storytelling wording).

> Decided 2026-11-19 (SpeakEZ stats in `performance/`): series parts are **~40 s with a re-hook in the middle**
> (`part_seconds: 40`), and hooks must make one claim (every card number is also spoken), name a real number or
> pain, and open on a human face with a clear emotion. See `docs/series-mode.md` › 3b.

> Decided 2026-11-19 (research report `reports/Short video retention best practices.md`, rules 1-7): scripts tag lines
> `turn` / `proof` / `item` / `reveal`; a turn (lekin/isliye/tabhi…) at least every 22 words (~8 s), never "aur phir";
> proof of the hook in the first 12 words; the biggest reveal is the last story line; lists only as tracked `item`s with a
> part `hud` counter the kit draws ("LOOT 1/3"); no intros/flashbacks/recaps. Hooks: one claim, card 3-7 words, line 5-10
> words; the single mid-part re-hook is gone (the turn chain replaces it). CTA: one ask, `cta_kind` send | question
> (vote only with `cta_vote`); "COMMENT: <keyword>" cards are rejected. Shots: no wide >2 s and no robot-alone shot in the
> first 20 s; every turn pops a new on-screen element and gets a sound hit (one Freesound pick, reused).

> Decided 2026-11-19 (share-first): Instagram ranks on sends per reach, and our consumer-problem reels got shared while
> B2B ones got 0 sends. Every part carries a send test: `send_to` (one specific person, "us dost ko jo…"), `send_reason`
> (funny | useful | outrage | awe | so_you) and `takeaway` (required when useful); the [REVEAL] is the screenshot-able line
> people send it for; parts stand alone (no "Part N" in narration or CTA); the send CTA names that friend. Track
> shares/saves per 1,000 reached with `scripts/perf_kpis.py performance/<snapshot>.csv`.

> Decided 2026-11-18: LLM calls can run in a headless Claude Code session (`claude -p`, stream-json in/out,
> `--json-schema`, tools/settings/CLAUDE.md off) on the long-lived subscription token (`CLAUDE_CODE_OAUTH_TOKEN` from
> `claude setup-token`), falling back to `ANTHROPIC_API_KEY` (`llm_backend: auto | claude_code | api`).

> Decided 2026-11-19 (studio): a local web UI is built slice by slice on top of the CLI: Next.js Pages Router + shadcn in
> `studio/`, FastAPI in `reelgen/studio/`, `reelgen studio` runs both (web :4100, API :4101). Files stay the source of truth
> (no database). A shared `library/` (cast, sets, props, looks, voices, sounds; `reelgen library harvest`) tracks where
> each item was used so stories stop reusing one bible. See `docs/architecture.md` and `docs/decisions/`.

> Decided 2026-11-20 (studio order): source → bible → script → hooks → retention → cast → kit → storyboard → voices →
> sound → animate. Polish left the flow (code kept: `reelgen polish`). The storyboard is planned on line times estimated
> from the script (`retention.estimate_timing`); Voices re-times the plan to the real voice (`reelgen/retime.py`), so a
> voice never forces a re-plan. Retention fixes mark the storyboard, voices and sound stale, not the drawings. See ADR 0015.

> Decided 2026-11-20 (rig): a character may carry a rubber-hose rig (`library/cast/<id>/hose.json`, bible `hose`): the kit
> draws its arms and legs from pose numbers (`assets/kit/hose.js`, `reelgen/rig.py`). The planner directs a `jointed`
> character with named gestures in `acting` and a `reach` action; stances the rig has (standing, Arjun's sitting) are
> posed, everything else stays a drawing. Characters without a rig are untouched. See `docs/rig.md` and ADR 0017.

> Decided 2026-11-21 (looks from screenshots): a reference screenshot is only measured, never copied. Each shape's true
> edge is found and the simplest clean shape fitted (`reelgen/looktrace/fit.py`, `redraw.py`); a look's rules are measured
> on those clean characters (`kit.py`, `trace/kit.json`) and must be able to rebuild the artist's own character; new
> characters come from the kit (Claude picks parameters, code draws), full figures with joints. No image generation,
> no traced shapes in any drawing. Switched on per look; the Cast step then offers three versions. See ADR 0018.

> Decided 2026-11-21 (script improvements, ADR 0019): the reel-study playbook (examples/reel-study: what winning reels do,
> learnt from real reels) is reviewed on the studio's Script improvements page (Claude suggests fits / covered /
> not_applicable / clashes, the creator switches items on) and published as `rules/playbook/v<N>.json`; the script and
> hooks prompts get the newest version as `{{playbook}}`, our own rules win where they clash, and the Retention check
> shows its numbers as advice. The storyboard planner (`s5_plan_script.md`) gets the picture items too; faces are
> checked on the storyboard, picture changes measured on the animation (one frame a second, the reel study's measure).
> Retired 2026-11-21 (ADR 0022): the Script improvements page, `rules/playbook/` and the study's Write a script page; the lessons are rulebook rules `study.*` and the study proposes changes on the Rules page.

> Decided 2026-11-21 (one rulebook, ADR 0022): every rule a step follows lives in `rules/rulebook/` (`reelgen/rulebook.py`):
> prompt text (prompts hold `{{rules:<section>}}` slots that `render_prompt` fills), rule numbers (merged into the config
> by `load_config`; they left config.yaml) and the retention checks (rules/retention.json is gone). The creator edits a
> draft on the studio's Rules page and publishes versions; steps use the newest and record `rulebook_version`. v1
> reproduces the old prompts exactly. A rule may be tied to kinds of reel (format, production, language; stage 2): a
> story picks its kind on New story (Claude suggests the format), its steps get `rulebook.for_kind` and record
> `reel_kind`. The reel study proposes changes (stage 3): after each research pass Claude drafts add / change / retire
> proposals on the Rules page (stronger evidence wins; kinds instead of clashes); approving edits the draft; rejected
> lessons return only when their evidence grows; Script improvements and Write a script are retired. Stage 4: the study
> measures sound, voice, movement (local, YAMNet) and reads captions (media.json, captions.json; keeps audio + a small
> video); ReelGen measures its own voices, mix and captions the same way; 74 caption/mix/motion numbers left the code
> for the rulebook. Next stage: the creator's own reels as evidence. Design for many kinds of reel.

> Decided 2026-11-22 (scripts that speak, ADR 0023): the script writer, hooks step and story editor read the reel study's
> best reels of the same kind word for word (`reelgen/voice_examples.py`) and scripts are checked for whole spoken
> sentences (≤20% fragments, except skits) and invented numbers (≤4 a minute not in the source). The turn-every-22-words
> chain, exact non-round numbers and proof-by-word-12 are retired or loosened. **The length follows the story** (this
> replaces "~40 s parts"): by default Claude sets each part's `seconds` (20-120 s) with a reason, the creator can set one.
> Each part plans its retention (promise, value, pull, re-hooks); the send line goes mid-part (`cta_after`) with a
> silent end card. Every new check runs only while its rule is published (`scriptgen.rule_on`).

> Decided 2026-11-24 (the writers' room, ADR 0024, docs/writers-room.md): one-part studio stories are written by
> `reelgen/room/`: web research → the closest winning reel's shape → three takes the creator picks (or edits; their rough
> telling leads) → the cast from the take → the words alone by one writer (5 openings, an end card), key moments punched
> up → judged by fresh viewer reads and an editor next to the winner, rewritten at most twice, the best round kept →
> directed with the words locked. Rules start from zero (`room_*` sections); the creator's keep/meh/bad ratings are the
> measure. Retention isn't used for these stories; series and older stories keep the classic writer. `reelgen room`,
> `scripts/room_bench.py`. Don't tune it to one trial: test on varied inputs.

> Decided 2026-11-25 (reused cast, ADR 0025): New story can take an earlier story's cast and sets (`cast_from`, same
> look, cast drawn): the room's takes are written for them, the bible step copies the drawings and rewrites only the old
> story's text (`reelgen/studio/story_reuse.py`, `studio_bible_reuse`), and the kit keeps pictures that came drawn. The
> room's words may run at most 5% past the length (`WORDS_OVER`): a "60 s" script 15% over was voiced in 69 s.

> Decided 2026-11-25 (after the horror shorts, ADR 0026): the narrator reads every quote; a character's own voice only
> on the punch (`character_voice_lines`: 1, `voice.own_voice_lines`). No counter banner (`show_counter` false). Every
> reel ends on black "Follow for Part {next}" (`outro_seconds` 2; not the last part of a finished series), replacing the
> silent end card. The word budget follows the chosen narrator's measured pace (`reelgen/voice_pace.py`,
> `library/voice_pace.json`; Minku 2.55 words/s). A disguised character (`disguises`, set by the room's director) is
> drawn as the person it imitates until its reveal line. `scared` acting: wide eyes, pinched brows, a small "o" mouth the
> kit draws (talking too), from frame 0 when the opening is frightening; scripted jump scares are built and words stay
> inside the frame (rulebook v9-v11).

> Decided 2026-11-25 (looks and the animation test, ADR 0027-0028): a studio look can be picked as soon as its files are
> written (`look.md` + `style.json`, `styles.usable`), draft or approved; drafts show "(draft)" in New story. A look made
> from screenshots is written first (make_look), then traced. Every drawn character can be watched moving from the Cast
> step: "Watch it move" renders a labelled clip of every move the kit can play with it (`reelgen/character_demo.py`,
> `characters/<id>_test.mp4`), made like a reel on a plain stage.

> Decided 2026-11-25 (looks from reel links, ADR 0029): New look takes 1-3 Instagram reel links, with or without
> screenshots. `reelgen/look_source.py` downloads them (the reel study's fetch.py), measures their movement (media.py)
> and picks ~6 distinct frames as the look's references, swappable on the look page while it is a draft. Level 1: the
> measured shot length and camera use go into the look-writing prompt (`{{motion}}`). Level 2: `look_motion.apply` (in
> `story_cfg`, after the voice pace) sets the storyboard's shot lengths and the kit's push/drift amounts for every story
> in that look. A look without reels changes nothing.

> Decided 2026-11-25 (turnarounds, ADR 0030, phase 1 of 6): every character has four angles, front, three-quarter, side
> (profile) and back, facing right and mirrored for left. Claude draws each from the front (`s4_view_svg.md`,
> `design.ensure_views(views=...)`); `reelgen/views.py` keeps one only when it matches the front (height, ground,
> head, width for the turn, the front's colours); hidden parts may be empty groups. The Cast step draws them and shows a
> turnaround strip (redraw one angle; "draw the other angles" for older stories). Next: shots pick the angle from the
> camera (phase 2), a rigged side view and a walk cycle (3), prop angles (4), the reference's camera playbook (5) and
> sound (6).

> Decided 2026-11-25 (camera angles, ADR 0031, phase 2 of 6): each set angle has a `camera` (front, three_quarter,
> side, reverse, *_left), planned on the Sets step and read from old names; the storyboard gives characters (and turns) a
> `heading` in the place (camera, right, away, ...), and `reelgen/camera_angles.py` turns heading + camera into the
> drawing and mirroring (falling back to the nearest drawing the character has). Rule `storyboard.camera-angles`
> (rulebook v12).

> Decided 2026-11-25 (walks, ADR 0032, phase 3a of 6): a walk turns the character the way it goes (`reelgen/walks.py`:
> across = side view facing the way it walks, towards the camera = front, away = back; back to its earlier drawing a
> beat after arriving). The kit's walk cycle follows the drawing: in profile the legs swing ±24° forward/back and the arms
> against them; steps follow the distance. No knee bend yet: phase 3b rigs the side view.

> Decided 2026-11-25 (side rig, ADR 0033, phase 3b of 6): a side view gets its own rig when it is drawn
> (`rig_convert.convert(view="side")`, `design.rig_view`, bible `views.side.hose`, key `<id>/side`; kept only with legs):
> hose.js `Rig.walk` plants each foot where it lands, bends the knees forward, bobs the pelvis and swings the arms,
> at a steady pace (`walkEase`, stride 0.62 leg lengths); every gesture has a profile version done forward. Raghav,
> Kabir and Aarav rig; a long skirt (Meera) keeps the swing walk. The Cast page says "Walks with joints" or why not.

> Decided 2026-11-25 (prop angles, ADR 0034, phase 4 of 6): a prop knows which side its drawing shows (`drawn_from`,
> `drawn_facing`, `same_all_round`; looked at once by `design.classify_props`) and faces a heading like a character
> (default: as drawn; storyboard `heading`, rulebook v13); a held prop turns with its holder. After a storyboard,
> `reelgen/prop_angles.py` draws only the sides the shots show that are missing (`design.ensure_prop_views`, into the
> story's kit, checked against the prop's own drawing); the composer, storyboard preview and kit page use them.

> Decided 2026-11-25 (camera playbook, ADR 0035, phase 5 of 6): the reel study measures what the camera does shot by
> shot (`examples/reel-study/game/camera.py`, local: 12 frames a second, phase correlation on a 4x4 grid, x/y sharpness
> for smears): push in / pull out / pan, crash zoom and snap out, whip pan (joining two shots or not), handheld shake
> and orbit (parallax round a held subject, low confidence: a camera following a walk looks the same), each tied to the
> moment it starts on (hook, turn, reveal, sound hit, stressed word, CTA). `runs/<reel>/camera.json` is kept in git; a
> look learnt from reels gets `library/looks/<id>/camera.json` (`reelgen camera measure`). `reelgen/camera_playbook.py`
> pools them: the look's own reels set the kit's move sizes (`apply`, in `story_cfg` after look_motion) and lead the
> planner's playbook; the study's best reels of the story's kind (same production, and format when 3+ match) fill in;
> the rule `storyboard.camera-playbook` places it and our other rules win. New kit moves: `crash_zoom`, `whip_pan` (a
> continuous shot's whip or a landing; whip transitions get a sideways smear), `orbit_left/right` (set layers slide
> with parallax and crossfade to the place's drawing that far round; `reelgen/orbit.py` swaps characters' and free
> props' drawings as the camera crosses each angle) and `camera.shake` (seeded handheld jitter, any move). Rulebook
> v14. Demo: `scripts/camera_demo.py` on a copy of a story. The measure under-counts small moves under static captions.

> Decided 2026-11-25 (sound from reels, ADR 0036, phase 6 of 6): the Sound step matches the measured sound of reference
> reels, never their audio: the look's own reels when it was learnt from reels (`library/looks/<id>/sound_profile.json`,
> measured when the look is made), else the reel study's best reels of the story's format (`runs/<reel>/sound_design.json`,
> `examples/reel-study/game/sound_design.py`); with neither the step is unchanged. Measured locally (YAMNet, Silero VAD,
> K-weighted loudness): what plays under the voice and how loud (LU between lines and under the voice), its ducking,
> tempo, mood and level over the reel; hits, risers and drops and what they land on (cuts, lines, beats); the ending.
> `reelgen/sound_match.py` sets the levels and ducking, ranks Freesound beds by bpm/key/loop, places hits as often and
> where the reference does (picture cuts and an end sting are moments too), moves the bed (contour, a drop before the
> reveal, the cut to silence), then measures our mix the same way and corrects it once (rule `sound.match-reference`).
> The Sound step shows the reference, "On Instagram, add: <track> by <artist>" from the reel's metadata (never in our
> file; "Leave out our music bed") and our mix next to theirs. `reelgen sound-profile --look <id> | --format <f>`.

> Decided 2026-11-25 (motion grammar, ADR 0037, phase A of docs/animation-principles.md): every character move prepares,
> leads, trails and settles, in every reel, with no storyboard change. Rig gestures and reaches get a wind-up key
> (`rig.track` `part: -share`); kit pulses, walks and steps wind up; the eyes move before a head tilt or a turn. Rig
> joints down a limb start a frame later each and overshoot more (`rig.motion`); the head trails leans and steps;
> stops lean past and settle (a drawn walk slides 2 % past); swaps settle. Squash and stretch keep volume (`squashOf`,
> sx·sy = 1, the rig's `squash` too) on flinches, swaps, walk contacts, prop arrivals and surprised faces; fast moves
> stretch; steps and eye looks arc; impacts use `motion_impact_ease`; a lint test bans linear eases on characters
> (shiver excepted). The numbers are the rulebook's `animation.motion-grammar` settings (v16), scaled by the look's
> cartoony dial `motion_cartoon` (0 storybook ... 1 rubbery; `look_motion.cartoon`: the look writer's `style.cartoon`,
> built-ins 0.25 / 0.75, else read from its motion notes), not measured from reels. "Watch it move" shows each one.

> Decided 2026-11-25 (acting choices, ADR 0038, phase B of docs/animation-principles.md): every acting move and rig
> gesture has a `speed` (snap ~0.1 s in, quick, normal, slow ~0.7 s; release, wind-up and settle by the square root)
> and a `size` (small 0.6×, big 1.5×, huge 2×; snaps push further; the look's dial scales it; capped, each face part
> limited); big and huge moves hold their extreme 2-4 frames (accent). "auto" takes the script's default
> (`reelgen/acting.py`): the line's subject moves big on the hook, turns, proofs and the reveal, listeners react small,
> a shocked line snaps and a sad or thoughtful one is slow; the planner may override, the creator adjusts through the
> storyboard note. `hold` keeps a character still for a beat. A look may animate characters on twos (`style.on_twos`,
> `motion_steps`; kit `stepTl`, the camera stays smooth). 21 new rig gestures with profile versions (hand to chin,
> over the mouth, wiping a tear, rubbing hands, fists, hugging oneself, scratching, facepalm, covering ears, shh,
> beckon, arms crossed, hands on hips, wave, clap; namaste, pleading, tauba, hand on heart, finger wag, forehead slap),
> repeating ones cycle (`poses.json` `cycle`), checked on every rig (`scripts/check_gestures.py`). Walks take a `mood`
> (angry, scared, tired, happy, sneaky). Plan checks: no hand over a face that is the point of the moment, and every
> reveal and turn has a big move on its subject (rulebook v17).

> Decided 2026-11-25 (staging, ADR 0039, phase C of docs/animation-principles.md; camera height comes last, after D):
> each shot has a main subject (`shot.subject`: the quoted speaker, else the line's subject, else its busiest actor),
> marked on the storyboard. `reelgen/staging.py` slides a group's cast together so the subject's face sits on a third,
> or the centre when it is alone and faces the camera; a face turned to a side gets the space ahead of it (looking
> room) unless the shot says `looking_room: "behind"`; close-ups aim at the same spot. On a deep set angle (a ground
> line or `horizon_y`) someone further back is no bigger than ground perspective allows (eye level when no horizon is
> drawn); flat sets are unchanged. Plan checks: one focus at a time (no two characters' big moves or gestures at once;
> the storyboard counts competing actions, aim 0) and a reaction shot holds still before it cuts (code adds the `hold`
> when it can). CTA, outro and counter cards stay up to be read three times (`reelgen/readtime.py`; the hook stays
> fast). Every number is a rulebook setting (v18); each part runs only while its rule is published.

> Decided 2026-11-25 (drawings, ADR 0040, phase D of docs/animation-principles.md): a drawing names its floppy parts
> (`<g id="ponytail" data-drag="0.6" data-pivot="x y">`: hair, a dupatta or pallu, a strap, a tail; on the head or a
> direct child of `#body`, never a limb; `svgkit.drag_problems`), asked for by the drawing prompts (rule
> `cast.drag-parts`, a new rulebook step `cast`). When the page is built the kit samples each pivot on the stage (no
> layout, no camera), runs a damped spring on its angle (`dragSim`; rule `animation.drag-layer`, scaled by the look's
> cartoony dial) and stores it frame by frame; the rig converter draws body parts whole in the chest's or pelvis's frame
> (`parts.drag`). Existing casts get them from "Mark floppy parts" on the Cast step (`design.ensure_drag_parts`: the
> picture must not change; then the angles and the rigs). Rigged characters stand relaxed with the weight on one leg
> (`rig.relaxed_pose`, bible `stance` hip | pocket | loose); symmetric gestures play the free arm 2 frames late and 8 %
> short (`rig.symmetric`, track `twin`); idle is never mirrored (rule `animation.weight-and-twins`). The bible names each
> character's `signature`, which the drawing pushes; the Cast page says when two silhouettes overlap more than 0.85
> (`reelgen/appeal.py`, rule `cast.distinct-silhouettes`). Rulebook v19. The depth scale is phase C's (ADR 0039).

> Decided 2026-11-26 (camera height, ADR 0041, the last piece of principle 3; walks into the distance, the rest of 11):
> a shot has a `camera_height`: `eye` (default; every old plan), `low` (power, menace) or `high` (small, helpless),
> picked by the planner (rule `storyboard.camera-height`); a new height is a cut; the Sets step may suggest an angle's
> `heights`. After the plan, `reelgen/camera_height.py` `ensure` draws only the heights the storyboard uses, into the
> story's kit: the set angle repainted from its eye-level drawing (`design.ensure_set_heights`, `s4_set_height`), its
> ground line and horizon on `#ground` where `set_spec` asks (low: ground lower, horizon at 0.35 eye heights; high:
> ground higher, horizon above the heads), the same colours; a failure sends those shots back to eye level and restages.
> Every figure and free prop is tilted about its feet (CSS perspective + rotateX + scaleY, `tilt_css`; `tilt_point` mirrors
> it for staging, checked against Chrome); characters are also drawn from below or above from their own view's drawing
> where a shot shows them (rule `cast.height-views`, `design.ensure_height_views`, checked like a turnaround; rigged again
> by `rig_convert` when it can; a gesturing rigged character without a height rig keeps its tilted eye rig). Staging
> measures the tilted or drawn figure, takes the horizon from the height (`depth_lines`), stands the group's front
> character on the height's own ground line, grows the cast 1.15× on low and shrinks it 0.85× on high. On a deep set a walk gets a `depth_scale` from the same horizon (rule `storyboard.walk-depth`)
> and the kit scales a `-dz` box with the walk's ease. Studio: a height badge and the height's set on the storyboard,
> the angles' heights on the Sets step (redrawable), the drawings from below and above on the kit page. Rulebook v20;
> demo `scripts/height_demo.py`. Every principle of docs/animation-principles.md is now built.

> Decided 2026-11-26 (smears and fidgets, ADR 0042, the open pieces of docs/animation-principles.md; camera height is
> ADR 0041): on a frame where a rig's hand (with what it holds), a drawn arm or the whole character moves faster than
> a threshold in its own heights a second (`smear_limb` 8, `smear_body` 1.4; a limb's own move, the body's left out;
> the camera never counts), the kit draws half-transparent copies of it along the path it just came, stretched into
> one streak or spaced apart (`smear_style`, a look's `style.smear`); a fast turn smears sideways. Speeds are measured
> once when the page is built (kit.js `smearLayer`, after the drag layer, whose samples double as its scan), and each
> smear frame's copy is stored, so frames stay seekable; the look's cartoony dial scales it (storybook barely
> smears). Idle characters fidget (`reelgen/fidgets.py`, planned by the composer like blinks, seeded): a weight shift
> (a rig's `fidget_shift`: the relaxed stance on the other leg; a drawing's `shift_weight` lean), hair, dupatta, glasses,
> a scratch, fingers (poses.json `fidgets`, rig front only), a glance; a nervous character more often, a calm one less;
> never on the main subject's beat, a hold, a reveal or turn, or while another character takes the focus; always small;
> the planner's `fidgets: false` (shot or character) switches it off. The look-alike check compares the body without
> its arms, the head and hair, the proportions and the colours (limit 0.80; a recolour or a swung arm still flags,
> unrelated adults don't). Pose drawings (sitting, kneeling, lying) keep and get floppy parts too ("Mark floppy parts",
> `s4_pose_svg.drawing`). Each runs only while its rule is published (`animation.smears`, `animation.fidgets`;
> rulebook v21). "Watch it move" adds "Smears" and "Fidgets".

> Decided 2026-11-26 (weekly plan, ADR 0046): once a week Claude proposes 7 ideas per channel (`reelgen/weekly_plan.py`,
> `prompts/plan_week.md`, web search) from study winners of the channel's genre, the creator's unused sources, viewers'
> stories and the web, covering the genre's test formats (each once, none more than twice); reels already made
> (studio stories and terminal series) are never retold. The creator approves on the studio's Weekly plan page and an
> approved idea becomes a story (channel defaults, format, mechanic, brief), nothing run. `library/channel_plans/`.

> Decided 2026-11-26 (templates, ADR 0048, docs/templates.md): the creator picks winning reels and each is read once
> into a **template**, its skeleton (hook type and shape, want, beats with times, open loops, climax, ending, ask,
> on-screen devices, measured pace; `reelgen/templates.py`, `prompts/template_read.md`, `library/templates/<id>/`,
> studio Templates page, `reelgen template add`). A writers'-room story whose channel has templates is written on them
> (`from_templates`, `template`): three takes each on one template, the writer follows the chosen skeleton beat by beat
> with an original world and lines (`room_t_*` prompts), the judge compares it to the reel and lists anything copied.
> The rules for these stories come only from the templates (kind dimension `writer`: classic | room | template; rules
> `tpl.*`, rulebook v24); face-first and the faces-in-20-s storyboard rules no longer apply to them. Asks go where the
> winners put them: none, a send line as text after the end (`send_after` card), or a spoken yes/no vote only when
> the next part follows it (split `vote` card); no follow outro, no twist card. The weekly plan pitches ideas on named
> templates instead of forcing test formats. Channels without templates are unchanged.

> Decided 2026-11-27 (a reel in under ten minutes, round one, ADR 0049): the animation's page errors go only to the
> parts that cause them and unloadable fonts are replaced in code; a part whose prompt is unchanged keeps its
> animation (`compose_reuse`), and `s6_compose.rebuild_page` rebuilds the page with no model call. The storyboard's
> answer is repaired in code before it is checked (`plan.json` `repairs`), a retry asks only for the failing shots,
> fidgets are on by default and unplayable gestures are swapped (`acting.playable`). `story.json` is written under a
> lock (`stories.update_raw`); model calls share one limit per process (`llm_max_concurrent`). The part's copy of the
> drawings is synced before animating and rendering (`s4_bible.sync_kit`). The music bed follows the story's genre and
> a series keeps its bed. `scripts/reel_timing.py <story>` shows where a reel's time went.

> Decided 2026-11-27 (a reel in under ten minutes, round two, ADR 0050): `reelgen make-it <story>` (and
> `POST /api/stories/{id}/make`) takes a story from an approved script to the rendered file in one process, as a graph
> of nodes that each start when their inputs exist (`reelgen/studio/make_run.py`, `make_nodes.py`; `run.json`; running
> again keeps what is still valid). Approving the bible draws the missing cast fronts in the background
> (`run_cast_early`). The storyboard plans on provisional sizes and is restaged without a model call when drawings
> land (`plan_raw.json`, `s5_plan.restage`); its answer is the short form code expands (`plan_answer: slim`,
> `plan_split: scenes` is off). A pose, view, prop side or low/high drawing is drawn only when a plan uses it, side by
> side; `draw_effort` sets the thinking per kind of drawing. Animation is `write_shots` + `assemble_and_check`; shots
> whose drawings are not final are written after restaging. Sound is `prepare_sound` + `mix_sound`. Headless calls
> poll instead of watching files (they waited minutes for macOS's file-event service). Measured: a 57 s reel with two
> new characters and a new place took 19 min, then 11 min 19 s; a story with nothing drawn before (four characters,
> three places) takes 9 min 13 s from locked words (directing 82 s, run 7 min 51 s), with places at medium thinking and
> a place's low/high angle no longer waiting for other places (`set_heights`, `set_heights_late`).

> Decided 2026-11-27 (a story's own numbers): a story may carry its own rule numbers in `settings` (story.json;
> `stories.own_settings`, applied last in `story_cfg`, only numbers the config already has), so a change can be tried
> on one reel before it becomes a rule. First use: the close, fast opening tried in the "Dadi Ke Niyam" reels
> (`teen-seeti`, `nakhun`: captions 116 px, shots at most 3 s). It is a test, not a rule: see
> `reports/reel-breakdowns/winners-vs-flops.md` for why.

> Decided 2026-11-27 (right the first time, round one, ADR 0051): staging sets the camera of every close-up and
> medium so the main subject's measured face reaches a target share of the frame (rule `storyboard.framing-sizes`,
> rulebook v29: close-up 0.20, medium 0.10 / 0.085 / 0.075 for one / two / three people, a medium cuts a standing
> figure at 0.8, zoom up to 3.0; `reelgen/faces.py` measures faces with the heads); a listener ends mostly in or out
> of the frame; a shot that cannot reach its target says why (`framing_note`); wide shots, inserts and shots with no
> cast are unchanged. The shot writer is told the settled camera and puts cards in a screen layer (`k.toScreen`). A
> disguised speaker is the subject as the figure on screen. A shot that styled an element and never drew it is mended
> in code (a class found nowhere is still asked again). The studio has a "Make it" button and the run's live timeline
> on the story page. Measured: the same words went from one 8.1 s opening picture and small figures to eight pictures
> in 20 s and faces that fill the frame, in 9 min 5 s from locked words.

> Decided 2026-11-27 (the opening's pace, rulebook v28): the series storyboard's `series_shot_min/max` are rule
> numbers (defaults 1.5 / 6 s), and a look (`style.opening` {seconds, picture_max}) or a story's own `settings` may set
> `opening_seconds` (0 = no rule) and `opening_picture_max`. A picture is a run of shots joined by `continuous` (a
> continuous whip or crash zoom starts a new one), counted inside the opening only, with 0.3 s slack. The planner is
> told the numbers (rule `storyboard.opening-pace`, `{{cfg:<key>}}` in a rule's text, left out when the number is 0);
> after the repairs a picture still too long is asked again once, alone; what is left is cut in code to another framing
> (close_up <-> medium), not counted toward the scene's cut limit (nor are the planner's cuts inside the opening). The
> planner's character list says where each rigged character's gestures play (`gestures_play`).

> Decided 2026-11-28 (fewer follow-up calls, a shorter sound search; ADR 0049 addendum): what the storyboard's
> follow-up calls asked that needs no creative choice is repaired in code: a too-long shot with a crash zoom, a whip
> or a held prop is split (the move stays in the first half); of two big moves at once the shot's subject keeps its
> move, else the line's speaker, else the earlier one; a late reaction is moved earlier and held; one kneeler a head
> and a free kneeler slides clear; a framing-only cut over a scene's limit becomes a camera move. The opening's one
> re-ask goes out with the fix round when both are known. Sound preparation searches in a burst (at most 55 a minute,
> `freesound_searches_per_minute`), halves a description's shorter variants instead of trying each, skips a query
> holding all the words of one that found nothing, and downloads the picks in the background
> (`sound_prefetch_background`). A story's family (`cast_from`, through a world; `reelgen/studio/sound_family.py`)
> lends its bed, and a room tone only to a scene of the same place that reads alike (`sound_family_match` 0.5).
> Measured on a quick story: press to file 101 -> 76 s, sound preparation 137 -> 72 s, ready 139 -> 117 s (now the kit
> plan and one new set angle, not sound).

> Decided 2026-11-28 (clean-up, to free disk space): every story, older series and test folder was removed from `work/`
> and every finished video from `out/`. What stays: the Dadi Ke Niyam world, the design folders of the older series
> (`lucknow-series-design`, `uttarakhand-design`, `agents-design`, `they-did-it-design`) and `work/lucknow-p1` (text
> only, with a silent `audio.wav`: the composer tests' sample job). The words and drawings of each removed folder are
> in `library/archive/stories/<folder>/` (`stories.archive_dir()`); the weekly plan reads them so it neither retells a
> removed story nor reuses its source. Every library character, place, prop, look and voice has a `user.json` with
> `kept: true`, so the library's refresh never removes it. The series' music bed lives in the world's
> `sound_plan.json`. Looks keep their rules, numbers and reference pictures only; reel-study media, template reels,
> downloaded sounds and scoreboard recordings were deleted (findings, skeletons and numbers stay).

> Decided 2026-11-29 (analysts, docs/analysts.md, report reports/analysts-old-vs-new.md): the loop is find outliers (the
> reel finder) -> the creator picks -> analyse -> pool -> write on the template -> grade -> make -> post -> read our reel
> back -> repeat. When a reel becomes a template, four analysts read it on their own (`reelgen/analysts.py`,
> `prompts/analyst_<hook|script|cta|composition>.md`; each with its own material: the first 3 s at 10 fps, the timed
> transcript, the last 12 s and the sorted comments, the measured cuts, camera and sound) and give findings, a recipe,
> must keep / free to change, lessons and a grading checklist; the skeleton reader reads their reports. Lessons pool
> per genre (`library/learnings/<genre>.json`, `reelgen/learnings.py`): reinforced by more reels (strength by how far
> each beat its creator's usual), clashes kept with `depends_on`. The template writer and takes get the reports and the
> pool; the hook, script and ending analysts grade the words (`analyst_grade`, at most 3 fixes, words only) and the
> picture analyst grades the direction (redone once below `analyst_pass` 7), replacing `room_t_vs_template`.
> `analysts_on: false` (config, or a story's `settings`) is the old room. Waves turn their breakout proof reels into
> analysed templates (`wave_templates`, `wave_template_min_x`), plan angles with the pool, and read back every made reel
> (`story_readback`, `readback.json`). First blind test: the creator picked the new room's script.

> Decided 2026-11-29 (Kallaway's methods, ADR 0052, `docs/kallaway-methods.md`, from `reports/kallaway-study.md`, 207
> reels; phases 0-1 published as rulebook v36 after winning a blind test 3 of 3; phase 2, story beats, as v37 after its first set lost and was trimmed to 5 rules, then won 2 of 3 and tied 1 (v38 fixed its but/so rule's words per language); phase 3, the picture, as v39 after winning 2 of 3 on copies of made stories: body-part inserts (`about: "<id>:feet|hands|eyes"`), and a per-line picture check (`reelgen/line_check.py`) that Make it runs before the render, redrawing a key line's shot once when its drawing misses what matters; phase 4's cast rule lost 0 of 3 and was dropped, sound was already covered; each later phase only after its own): his methods enter phase by phase (0 ground, 1 opening, 2 story beats, 3 picture, 4 characters and sound, 5 the
> loop) as rulebook rules of a new source `advice` (`craft.*`, should, switchable), ranked under the creator's rules and
> the copied reel's analysis (they now reach template stories too, under the template), graded as `K:` items that never
> fail a draft alone, each phase kept only if it wins a blind test (`craft_on` compare switch). Not taken: numbers in
> every hook, 1.5-2 s cuts on horror, comment-keyword asks, posting volume.

> Decided 2026-11-29 (drawings that never flip): a character drawing whose root says `data-mirror="never"` (letters
> or a logo on it, like SpeakEZ's "E Z" eyes) always shows as drawn: `reelgen/mirror.py` turns every facing "left" its
> shots give it (on the character or in a turn) into "right", in the plan before staging and again in the composer.
> The mark travels with the file, so library copies and reused casts keep it. Other characters flip as before.

> Decided 2026-11-30 (the loop, ADR 0053, phase 5 of docs/kallaway-methods.md): our own numbers pick the templates
> (`reelgen/loop.py`). The story page marks a reel posted (links + date; archived stories count). A channel's usual is
> the median Instagram sends per 1,000 of its last 20 posts with 500+ viewers; a post at `remake_min_x` (2.5) with its
> lower bound above the usual is a winner, flagged on the scoreboard, and its button reads it into an `own: true`
> template, whose remake the weekly plan and waves must propose from `remake_after_days` (60) after it went up, never
> within `remake_min_gap_days` (14) of its last use. Template uses are worked out from the files (stories, live or
> archived, joined to posts); after 2 judged takes below the usual a template rests 30 days (`templates.for_story`
> skips it). Takes, wave angles and weekly ideas carry a `pull` (everyone / most / niche + why), graded on the scoreboard
> after 7 days. News: the finder and the weekly plan rank by how new an item is and how many rivals covered it first.

> Decided 2026-11-30 (reel goals, ADR 0054): each reel picks a `goal` (story | educate | sell; a rulebook kind
> dimension), its `asks` ("writer" as before, or at most two `{kind: send | keyword, at: middle | end}`; a keyword ask
> uses a channel offer `{id, keyword, gives}`, copied into the story) and its `pace` (`fast`: shots 1-2.5 s and a new
> picture at least every 2.5 s through the reel; without one, the goal's default, a template story keeping its
> template's). Chosen asks replace the ask rules and a template's ask; the writer never adds one it wasn't given
> (`reelgen/asks.py`, `{{asks}}` in room_write / room_t_write); each gets a card (middle: over its line; end: to the
> end), and a keyword ask leads the caption and is the pinned comment. A channel only gives defaults (`defaults.goal`,
> `goals`, `offers`). The scoreboard keeps sends per 1,000; the creator sets up the DM tool.

> Decided 2026-12-12 (rich illustrated looks, ADR 0055): a look whose style.json says `"drawing": "rich"` (first:
> `ink_horror`, TheRedRiverr's test look, from the 12 Dec design study) is drawn as a semi-realistic illustration: real
> proportions and faces, inked outlines, cel shading by one named light, detailed places, fog and grain. The prompt files
> stay as they are: `prompts/variants/rich.yaml` swaps their flat-style lines for such a story (`LLM.render_prompt`,
> `reelgen/look_drawing.py`, applied in `story_cfg`), drawings from a brief see the look's reference frames, every
> drawing call gets high effort and 64k tokens, the checks allow filters, clip paths, masks and patterns and bigger files
> (`svgkit.RICH`; effects hoisted into one root `<defs>`), and `"hose": false` keeps drawn limbs (no rubber-hose rig).
> Flat looks are unchanged. Demo: `scripts/look_demo.py`. A rich look's close-ups may zoom to 6x. First whole story:
> Bhangarh "Barahvaan Haath" (12 Dec), 27.7 min from locked words against 14.8 min flat; the posts will judge it.

> Decided 2026-11-26 (share moments and platform cuts, ADR 0045): the room writer also writes a `twist_card` (5-9 words
> at line `twist_at`, a card for 2-3 s at the twist), an `end_question`, an Instagram `caption` (question + 3-5 search
> words) and a `pinned_comment` (rule `room.share-moments`, rulebook v23); stories have a `mechanic` (none | spot_it |
> pov_choice | comments_decide | guess, rules `room.mechanic-*` fill `{{mechanic}}`). After every render a channel's story
> gets per-platform cuts (`reelgen/platform_cuts.py`, `render.json` `cuts`): follow (the base), reveal (trimmed at the
> story's end) or question (the last real picture held 2-3 s under a scrim with the question). Asks are never spoken.

> Decided 2026-11-26 (channels, ADR 0043, plan in docs/channels-and-sharing.md): a channel is a studio setup, a file
> `library/channels/<id>.json` (`reelgen/channels.py`): language, **genre**, topics, audience, IG/YT handles, story
> defaults (look, narrator, format, parts, writer, length), endings per platform (question | follow | reveal) and reel
> finder settings. New story starts with a channel (pre-fills, presets the narrator); stories record `channel`; reel
> kinds gain `genre` (`rulebook.KIND_DIMS`; built-in `GENRES` plus any channel's own, `rulebook.genres()`), so rules and
> study lessons can be scoped to a genre and carry across channels; stories without a channel are unchanged. Channels
> today: theredriverr (Hinglish horror) and speakez (English tech). More topical channels will follow: never hard-code one.

> Decided 2026-11-26 (the genre reel finder, ADR 0044): every studied reel has a `genre` (anatomy field; the 39 older
> ones backfilled, audit `runs/genres.json`), and voice examples, the camera playbook and the sound reference prefer the
> story's genre once the study has enough reels of it (no genre: unchanged). `examples/reel-study/game/finder.py` fills a
> shortlist per channel (`finder/<channel>/candidates.json`) from the channel file's finder settings: YouTube Shorts
> search and seed channels (no login), Instagram seeds only through the Edge profile named "Research" (never Profile 1;
> each seed's reels page read in that browser and recorded with `finder.py ig-page`, each reel then read by yt-dlp); cheap screening, one Sonnet quick check on YouTube's three auto-frames (look, narration,
> language, genre fit), a score with reasons, what each reel can teach (narrated: words, story, sharing; animated also
> picture, motion). The creator approves on Reel study › Shortlist, up to `weekly_cap` a week; the queue takes YouTube
> Shorts links (`REEL_STUDY_YTDLP` for a recent yt-dlp). YouTube comments are sorted by why people wrote them
> (`game/comments.py`, `runs/<reel>/comments.json`).

> Decided 2026-11-26 (the scoreboard, ADR 0047): every posted reel's numbers per channel, in `performance/<channel>/`
> (`posts.json` links each post to its story; `scoreboard.json` holds the accounts, the test start and the bar; every read
> is kept). Instagram comes from the creator's daily screen recordings (`reelgen/scoreboard/instagram.py`: ffmpeg frames,
> Haiku reads them, Sonnet reads the retention chart's touch labels and re-reads disagreements, every number checked
> against Instagram's stated rates); YouTube from a read-only script in a signed-in Studio tab (`youtube.py`, Studio's own
> `yta_web/join`, 100-point curves), run by the bookmark or by the "Refresh YouTube" task through Claude in Chrome in the
> right browser (Chrome for TheRedRiverr, Edge for SpeakEZ). The Scoreboard page compares formats (mechanic, else format)
> against a bar frozen before the test: 3x the before-test rate per 1,000 viewers, at least 1.0, with a 90 % Poisson lower
> bound so one or two sends don't count; sample sizes are always shown. `python -m reelgen.scoreboard backfill | read | show`.

> Decided 2026-11-26 (the eyes lead, the last piece of principle 2; all 12 principles are now in): just before a free
> prop arrives in a shot or a reveal line's on-screen subject speaks, every other character there glances its way, a
> small quick look that lands as it happens (`acting.add_look_before`, rule `storyboard.look-before`, rulebook v22);
> not the thing itself, a back view, a speaker, a hold or freeze, a planner's move round that moment, or someone right
> at it; never too early in the shot or inside the held beat before a cut.

> Decided 2026-11-21 (language, ADR 0020): a story chooses Hinglish (default), English or Hindi; `hinglish` stays the
> caption field and `devanagari` the voice field (English: English in both; Hindi: Devanagari in both);
> `reelgen/language.py` fills the prompts' language placeholders and the checks accept all three languages' words.

> Decided 2026-11-21 (reel study in the studio, ADR 0021): the reel study is trained from the studio's *Reel study*
> group (Reels, Beliefs (the game's rulebook), Playbook, Write a script, Script improvements); the old page on :4110 is retired. The engine
> stays in `examples/reel-study` (`game/service.py`, served at `/api/reel-study` by `reelgen/studio/reel_study.py`);
> each reel's anatomy, advice and Instagram stats are kept in git.

**Claude: do not guess the HyperFrames API or CLI flags.** Read the installed skills and the repo
README (`github.com/heygen-com/hyperframes`) first, and write down what you learn in
`docs/hyperframes-notes.md`.

## 4. Folder layout

```
reelgen/
  CLAUDE.md                 # this file
  config.yaml               # models, fps, resolution, style knobs
  reelgen/                  # python package
    cli.py
    stages/
      s1_select.py
      s2_audio.py
      s3_words.py
      s4_bible.py
      s5_plan.py
      s6_compose.py
      s7_qa.py
      s8_render.py
    llm.py                  # thin Anthropic wrapper: retries, JSON-mode parsing, logging prompts/responses
    render.py               # renderer adapter (HyperFrames now, Remotion later)
  prompts/                  # one .md prompt per LLM stage, versioned, NOT inlined in python
  assets/
    fonts/                  # local font files (no network fonts at render time)
    textures/               # optional grain/paper textures
  input/                    # my videos + transcripts (gitignored)
  work/<job_id>/            # per-job intermediates
  out/                      # final mp4s
  docs/
```

## 5. Pipeline stages

Every stage reads the previous stage's files from `work/<job_id>/`, writes its own, and is skipped if
its output already exists (unless `--from-stage` says otherwise). Log every LLM prompt and response to
`work/<job_id>/llm/` for debugging.

### S1 — Select segment → `select.json`
- If `--start` is given: just record start/end.
- If `--auto`: send the timestamped transcript to Claude. Ask for the single best **~30s (26–34s)**
  self-contained moment: strong opening line (hook), clear mini-arc, ends on a beat (cliffhanger is fine,
  it's "Part 1"). Must start and end on sentence boundaries.
```json
{"start": 252.3, "end": 282.1, "title": "7 Dibbe", "part_label": "PART 1",
 "hook": "Papa hans diye...", "reason": "..."}
```
> Built in M6: YouTube caption cues split mid-sentence, so S1 re-splits the transcript into real sentences
> (`transcript.sentences`, times interpolated by character) and Claude picks sentence numbers, not times. The
> cut points are then snapped to real pauses in the audio with `silencedetect`, trying -32 → -28 → -24 dB
> (narration over a music bed has no pauses at -32 dB).

### S2 — Extract audio → `audio.wav`, `envelope.json`
```bash
ffmpeg -ss <start> -to <end> -i <video> -vn -ac 1 -ar 48000 -af "loudnorm" work/<job>/audio.wav
```
- Add ~0.15s of fade-in and fade-out.
- Compute a loudness (RMS) value **per video frame** (30fps), normalised 0–1 and smoothed → `envelope.json`.
  This drives the mouths.

### S3 — Word timestamps → `words.json`
- Send `audio.wav` to ElevenLabs Scribe (`timestamps_granularity=word`, `language_code=hi`); raw result cached
  in `words_raw.json`. (`words_engine: whisper` runs faster-whisper locally instead, with VAD on: without
  VAD, large-v3 dropped half of a 30 s window.)
- Clean-up: fold stutter fragments into the next word, move each phrase's first word to the voice onset in
  the envelope (speech-to-text starts them 0.25–0.6 s early), keep real repeats ("baar baar").
- Use the original transcript text as the reference for spelling. Whisper may output Devanagari;
  config option `caption_script: roman | devanagari` (default **roman / Hinglish**, like
  "Papa hans diye..."). Transliterate via Claude if needed, keeping the timings.
```json
{"words": [{"w": "Papa", "start": 0.42, "end": 0.71}, ...],
 "sentences": [{"text": "Papa hans diye...", "start": 0.42, "end": 1.9}]}
```

### S4 — Story bible → `bible.json` + `characters/*.svg`
One Claude call with the **full** transcript (not just the 30s), so the characters fit the whole
story and stay the same in Part 2, 3, ...
- Characters (2–4 maximum): id, name, role, age, look, palette (hex), personality → acting notes.
- **Each character is a layered SVG** with named groups, so code can animate the parts:
  `#body`, `#head`, `#eyes` (with `#eye-l` and `#eye-r`, blink-able), `#brows`, `#mouth-closed`,
  `#mouth-half`, `#mouth-open`, `#arm-l`, `#arm-r` (pivot at the shoulder), plus optional accessories
  (`#moustache`, `#glasses`, `#bindi`, ...).
- Settings (2–3): id, description, palette, the layers it is built from (background, midground,
  foreground props).
- Global style block: see §6.
- **Validate:** each SVG parses, has the required group ids, and fits a 1080×1920 canvas at the
  intended scale. Render one PNG of each character to `characters/preview_<id>.png` and show it in the log.
- Later parts of the same story **reuse** an existing bible (`--bible path/to/bible.json`).

### S5 — Scene plan → `plan.json`
Claude takes `words.json` + `bible.json` + `select.json` and directs the clip as **4–8 shots**, with
shot boundaries snapped to word or sentence boundaries.
```json
{"fps": 30, "duration": 29.8,
 "shots": [
  {"id": "s1", "start": 0.0, "end": 3.2, "setting": "dark_room",
   "camera": {"type": "slow_push_in", "from": 1.0, "to": 1.08},
   "characters": [{"id": "papa", "x": 0.35, "y": 0.62, "scale": 1.0, "facing": "right",
                   "acting": [{"t": 0.4, "do": "brows_raise"}, {"t": 1.2, "do": "eyes_wide"}],
                   "speaking": false}],
   "props": [{"id": "hand_from_right", "enter_t": 1.8, "motion": "slide_in"}],
   "fx": ["dust_particles", "vignette"],
   "transition_out": "cut"}
 ],
 "captions": [{"text": "Papa hans diye...", "start": 0.42, "end": 1.9, "emphasis": ["hans"]}]}
```
Directing rules for the prompt:
- Narration is third-person storytelling. A character's mouth moves **only** when the narration is
  directly quoting that character (`speaking: true`); the rest of the time, characters act (blink,
  look around, react, gesture).
- Every shot has **some motion at all times**: idle breathing (body scale 1.0↔1.01), blinks every
  2–5s, a slow camera drift, and particles. No shot should ever be a frozen frame.
- Cut on emotion beats. Use a close-up for reactions and a wide shot to set up the scene.
- Captions in chunks of 1–4 words. Emphasise the punch word (shown slightly bigger or in an accent colour).

> Decided 2026-11-18 (series mode): positions, kneeling next to someone lying, frame edges and close-up
> camera aim are fixed deterministically by `reelgen/staging.py`, which simulates each continuous group the way the
> kit plays it (see `docs/series-mode.md` › Staging). Close-ups may zoom to 1.8x.

### S6 — Compose → `composition/` (HyperFrames project)
Claude **writes the actual HTML/CSS/GSAP code** for the clip from `plan.json` + `bible.json`,
embedding the character SVGs inline. This is the creative step, so it's not templated, but it must
follow these hard rules:

> Decided 2026-11-18 (M4): the composition is split into a deterministic **shell** (`reelgen/composer.py` +
> `assets/kit/kit.js`: characters inlined from the bible's SVGs, captions, mouth sync, blinks, breathing,
> camera defaults, transitions, dust/grain/vignette, label, audio) and a **creative layer** that Opus writes
> (settings art, props, foreground, per-shot GSAP choreography through a small `k` helper). Characters and
> captions can't drift and Opus never re-types SVGs. The contract is `docs/compose-kit.md`. Static checks +
> HyperFrames `check` errors are fed back to the model for up to `compose_fix_rounds` fix passes.
> The creative layer is written by small parallel calls (one per setting, then one per shot, at
> `compose_effort: medium`) and fixes re-ask only the broken part: a single call for the whole clip at effort
> `high` spent its entire 64k-token budget thinking (612 s) and never finished.
- 1080×1920, 30fps, duration = audio length. Audio track = `audio.wav`.
- **Deterministic and seekable:** every animation lives on a GSAP timeline that the renderer controls.
  No `setTimeout`/`setInterval`, no real-time clock, no unseeded `Math.random` (use a seeded PRNG
  for particles), no network requests, no web fonts from a CDN; only fonts in `assets/fonts/`.
- Mouths: for each frame where a character has `speaking: true`, choose
  closed (<0.15) / half (<0.45) / open from `envelope.json`. Embed the envelope as a JS array.
- Captions: driven by `captions` from the plan. Bold sans font (e.g. Poppins ExtraBold, or Noto Sans
  Devanagari when the script is Devanagari), white, with a soft dark shadow/stroke, centred,
  sitting at roughly 55–62% of the frame height, a quick pop-in (scale 0.9→1, 120ms).
- Part label ("सात डिब्बे · PART 1" style) small and low-opacity at the top.
- Keep it in one `index.html` (+ inline CSS/JS) unless HyperFrames requires otherwise.
- Use the HyperFrames lint/validate command if one exists; fix every error before going on.

### S7 — Visual QA loop → `qa/`
- Render still frames at ~6 timestamps (the middle of each shot, plus the first and last frame) to `qa/*.png`.
- Send the frames + plan to Claude (vision) with a checklist: characters fully in frame and not
  clipped, nothing overlapping the captions, captions readable and inside the safe zone (top 8% and
  bottom 15% kept clear for platform UI), the right characters in the right shot, nothing broken or
  missing (unrendered SVG, black frame).
- Claude returns either `{"pass": true}` or a list of fixes → apply the fixes to the composition → re-check.
  **Max 3 rounds**, then continue and log the remaining issues. (Default lowered to **1 fix round** via
  `qa_max_rounds` on 2026-11-18: a fresh `--auto` run with 3 rounds took 12 min 48 s, QA alone 280 s, and
  rounds 2–3 were mostly polish.)

> Decided 2026-11-18 (M5), from two real QA runs on lucknow-p1:
> - Geometry is **measured on the rendered page** (headless Chrome seeks the timeline and reads each head's
>   box), not computed from plan.json: a choreography "fix" moved an actor 560 px and the plan math never saw it.
>   The reviewer gets these measurements (so it stops calling faint characters "missing") and the head-safe
>   rule with each character's allowed `y` range (so it stops proposing moves the validator rejects).
> - Characters move only through the plan; `part_problems` rejects actor x/y tweens over ±120 px.
> - Fixes are cheapest-first: `move_character` / `adjust_camera` edit the plan; `redo_shot` / `redo_setting`
>   re-ask just that part. Redos can regress other things, so the final composition keeps **the best version of
>   each shot** across rounds (fewest majors per the reviewer, original wins ties), then one final review.
> - A new QA run always starts from the pre-QA baseline (`qa/plan_before_qa.json`), never on top of old edits.

### S8 — Render → `out/<job_id>.mp4`
- HyperFrames render → H.264, yuv420p, 1080×1920, 30fps, AAC audio. Fast preset for the POC.
- Verify with ffprobe: duration is within 0.1s of the audio, and the file has both a video and an audio stream.
- Print a summary: job id, segment, characters invented, shot count, render time, output path.

## 6. House style (goes into the bible and every prompt)

- **Look:** flat 2D vector, soft shapes, minimal outlines, subtle paper/grain texture, warm low-key
  lighting (dark browns, ambers, muted reds, off-white clothing), vignette.
- **Characters:** Indian everyday people (family, neighbours, shopkeepers), simple geometric
  construction (round or oval heads, a few lines for wrinkles), expressive eyebrows, big simple eyes.
  Charming, not realistic.
- **Motion:** gentle and storybook-like. Eases: `power2.inOut` for the camera, `back.out(1.4)` for
  props entering. Nothing jittery.
- **Mood follows the story:** a tense story gets darker with slower pushes; a funny one gets brighter
  with snappier cuts.
- **Never** draw real people, celebrities, logos or copyrighted characters.

## 7. config.yaml (starting values)

```yaml
model_default: claude-sonnet-5-5
model_compose: claude-opus-5-5
fps: 30
width: 1080
height: 1920
target_duration: 30
caption_script: roman      # roman | devanagari
words_engine: elevenlabs   # elevenlabs (Scribe) | whisper (local faster-whisper)
whisper_model: large-v3    # only used when words_engine: whisper
qa_max_rounds: 1           # was 3; one fix round keeps a fresh run near ~10 min (decided 2026-11-18)
render_preset: fast
```

## 8. Acceptance criteria for the POC

1. One command produces a playable `out/<job>.mp4`: 1080×1920, 30fps, 26–34s, with my voice.
2. At least 2 invented characters that look the same in every shot they appear in.
3. 4–8 shots with at least 2 different camera framings, and some motion in every frame.
4. Captions within ~150ms of the spoken words, never clipped, readable on a phone.
5. Mouths move only while a character is being quoted, and they follow the voice.
6. Re-running with `--from-stage compose` regenerates the visuals without redoing the audio or whisper.
7. Total runtime is under ~10 minutes on my machine (not counting the first-time model downloads).

## 9. Build order (milestones)

Claude: finish and **show me** each milestone before starting the next.

- **M0 — Environment check:** `reelgen doctor` checks ffmpeg, Node ≥ 22, Python, faster-whisper,
  the HyperFrames CLI, `ANTHROPIC_API_KEY`, and the fonts. Install the HyperFrames + GSAP skills.
  Write `docs/hyperframes-notes.md`.
- **M1 — Audio path:** S1 (manual `--start` only), S2, S3. Print the words with their timings.
- **M2 — Hello render:** a hand-written HyperFrames composition (one rectangle character, captions
  from `words.json`, audio) renders to MP4. This proves the renderer, audio sync and captions before
  any AI-generated visuals are involved.
- **M3 — Bible:** S4 with character preview PNGs. I review the look here.
- **M4 — Plan + compose:** S5 + S6 → the first fully generated clip.
- **M5 — QA loop:** S7.
- **M6 — Auto-select + polish:** `--auto` in S1, the summary output, error messages.

## 10. Out of scope for the POC (later)

Batch mode across my whole library · Part 2/3 continuity runs · Rhubarb lip sync · background music
and SFX · a reusable character library across stories · uploading/scheduling · web UI.
