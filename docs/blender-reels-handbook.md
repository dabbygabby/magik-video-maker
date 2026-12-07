# Blender reels handbook

Everything learnt making the Alpha Physics Blender reels on 4-7 Dec 2026, written so a new repo and a new chat can
start from here without the old conversation. Read sections 1-3 before writing anything; they are the creator's
standing rules. The rest is how to build.

**Changed on 7 Dec 2026:** the hook, the story order, the language and the voice (sections 1, 2.2-2.4 and 6). The
acted Hinglish "Didi" voice and the cold open with a rewind are out; a plain, quick narrator in simple English and
a question on frame 1 are in. Where an older reel folder disagrees with this file, this file wins.

The creator is Dabral sir, the physics teacher behind Alpha Physics (alphaphysics.online; Instagram and YouTube).
The audience is Class 11-12 students preparing for JEE and NEET: teenagers with short attention spans.

---

## 1. What a reel is

A 30-45 s vertical video (1080x1920, 30 fps) that makes one physics problem or idea obvious by showing it, built in
Blender, narrated in simple English by one plain narrator, ending on a free-sheet card for alphaphysics.online.

Reference reels:

| Reel | Folder | What to copy from it |
|---|---|---|
| Stacked-ball drop (the shape approved on 7 Dec) | `work/alpha-balls/` | Everything: the frame-1 question, the order of the story, the narrator, the screen layout, word-timed pictures, labels inside the picture |
| The shell that bursts mid-air, two cans and a gap | `work/alpha-shell/`, `work/alpha-cans/` | The same shape on two more topics; a range too wide for a tall frame shot down its length; a separate "bench" set for the explanation |
| Tunnel through the Earth | `work/alpha-tunnel/` | Two sets in one scene (inside view + cutaway), live number readouts, arrows that split into components. Its voice and hook are the old style |
| The glass-breaking catapult (two springs) | `work/alpha-glass/` | Word-timed pictures, skipping source frames in compositing. Its voice, hook and cold open are the old style |

Other finished reels: `alpha-cannon` (Newton's cannon), `alpha-ditch` and `alpha-ditch-hi` (ditch jump), `alpha-lift`
(coin in a lift), `alpha-thread` (snapping thread), `alpha-chase` (three robots), `alpha-loop`, `alpha-monkey`,
plus `alpha-springs` and `alpha-pulley` (the "boring" first versions, kept as what not to do). Each folder holds
`traj.py`, `scene.py`, `comp.py`, a voice script and `out/`. The full list with sheets is in `docs/alpha-videos.md`;
captions are in `docs/alpha-captions.md`.

---

## 2. Creative rules (confirmed by the creator; follow all of them)

### 2.1 Intuition first, never a lecture
- Students struggle because they cannot picture physics. Every reasoning step must be something they SEE.
- At most one formula, at the end, as a label (for example "N = mg / 2"). No derivations, no "therefore" chains.
- It must be entertaining and intuitive at once. A correct but flat explanation is a failure.
- SI units. Convert textbook feet to metres.
- Stay inside the JEE/NEET syllabus.

Intuition devices that worked:
1. A feeling the student already has (stomach in a lift, a rope pulling the hand).
2. The wrong guess plays out on screen first, then fails.
3. Extreme cases (a 100 kg block, then a 10 g one).
4. One change, side by side (1 spring against 2 springs, released together).
5. Make the invisible visible: force arrows that grow, split and join; a needle with a red limit zone; colour for
   state (red = stretched, blue = squashed); ghost copies left behind to show "it never changed".
6. Switch viewpoint (inside the lift, then outside it).
7. Slow motion, with a crawl just before the decisive moment.
8. Few numbers, ones you can feel (5 N against 10 N, a scale stuck on 30 kg).

### 2.2 The hook (frame 1 and the first 5 seconds)
The earlier hooks (a disaster on frame 0, a rewind, a slow line with a pause) were judged "sucky": too slow, and the
viewer was gone before the question. The rule now, taken from four English physics Shorts that beat their channels'
usual numbers (`examples/reel-study/finder/alpha-physics/engagement-study-2026-12-03/breakdowns/english-pattern.md`):
1. Frame 1 shows the objects already moving toward the event (balls already falling, the shell already in the air,
   the cans already rolling), with the question on screen as a big caption. No title, no setup shot, no rewind.
2. The question is spoken in under 5 seconds, in one or two short sentences: "Two balls, dropped together from one
   metre. How high does the small one bounce?"
3. Then the answer most people give, in one line ("Most people say one metre."), then "But watch." and the event.
4. No invented statistics ("90 % get this wrong") unless there is a source. No "JEE TRAP" theatre, no acted suspense.
5. The payoff is the physics itself made obvious. NEVER marks ("-1 / +4" was tried and rejected).

### 2.3 The story
- Order: the question -> the answer most people give -> "But watch." -> the event in slow motion -> the number that
  surprises -> "Why?" -> the why, as labels and arrows inside the picture, one step per line -> one dry closing line
  -> the free-sheet card.
- A new picture, label or camera every 1-3 seconds. Something moves every second; no static shot with a voice over it.
- The why is a replay of the same event with things added to it (arrows, a dot, a bar), not a diagram on a new slide.
- The closing line is dry and short ("And a higher ceiling." / "The centre of mass hit the flag. Nothing else did.").
  Never a recap.
- 30-45 seconds in all. If the why needs more than five or six lines, the idea is too big for one reel.
- NO "send this to the friend who..." line, in the voice or the caption.

### 2.4 Words and voice
- Simple English, the words a Class 11 student uses: short sentences, one idea each, everyday verbs. "The big ball
  hits the floor first, and comes back up at the same speed." Physics terms in English as the syllabus has them
  (centre of mass, speed, energy, spin). No Hinglish, no persona, no "chotu didi".
- One plain narrator, quick and flat: about 3-3.5 words a second, no acted pauses, no whispering, no drama. The acted
  "Didi" delivery was rejected in strong words: too slow, and it lost the viewer's attention. See section 6.
- At most one number the viewer has to hold at a time, and say it the way the picture shows it ("three times the
  speed is nine times the height").
- Word captions are always on (many viewers watch muted).
- Send the creator a voice-only preview (mp3) while building; he judges by ear and the model cannot hear.

### 2.5 Working rules
- Always render with EEVEE (section 5). Never Cycles unless he asks.
- Discuss a new format before building it; one change at a time; do not change an approved look without asking.
- Report honestly what was not checked. The model cannot listen to audio: say so every time.
- Before a new topic, look up what the topic's best Shorts do (reports are in
  `examples/reel-study/finder/alpha-physics/*-research/report.md`). Finding so far: winners use a real setup the
  viewer predicts wrong and a reading you can see (a needle, a number) that settles it; a breaking thing alone does
  not work unless the picture shows why.

---

## 3. What was tried and rejected (do not repeat)

| Tried | Verdict |
|---|---|
| 2D marker / stick-figure reels, 2D physics-sim reels | "Too cartoony, not at par" |
| Cartoon characters built in Blender by code (spheres, a CC0 game pack with 2D faces, MakeHuman/MPFB2, local AI 3D, a Blender Studio film rig, 2D cut-outs in a 3D set) | "All of them look terrible". Character reels are parked. Research: `reports/Blender cartoon character options.md` |
| Cycles renders | Too slow (about 6 s a frame; 1.1 s with every speed fix). EEVEE is 0.3-0.5 s |
| Static wide lab shots, long holds, tiny objects (first springs and pulley reels) | "Boring" |
| Equations on screen, feet, "guna/barabar" wording | Remade in metres with pictures |
| Hook that describes the setup ("ye block, ye kaanch...") | "Still not good"; replaced by the hook rule |
| Payoff in marks | Rejected |
| "Send this to the friend who..." line | "Sucks"; removed everywhere |
| Lines generated one by one, trimmed, sped up 1.18x | Killed tonality and pauses |
| Acted Hinglish "Didi" narrator with delivery tags (quiet, slow, teasing) and written pauses | Rejected on 7 Dec: far too slow, the tone was wrong, "lost all the attention". Use the plain narrator |
| Disaster on frame 0, then a rewind to the setup; a slow contradiction line; "Ab tum batao... A ya B?" with a silent beat | "Sucky" hooks. Replaced by the frame-1 question (2.2) |
| Didi + Bittu two-character stories | Dropped: not the best way to explain |

Objects, machines and cutaways in Blender are fine and look good: balls, blocks, springs, glass, dials, a bike, a
lift, robot vacuums, a half-cut Earth. People are the problem.

---

## 4. The pipeline

Four small scripts per reel, in one folder. Each stage only reads the previous stage's files.

```
voice.py   ->  voice/<line>.wav + voice/lines.json   (durations and word times)
traj.py    ->  traj.json                              (the whole timeline, one record per video frame)
scene.py   ->  frames/NNNN.png (+ frames/holds.json)  (Blender, EEVEE)
comp.py    ->  out/<reel>.mp4                         (upscale, text, sound, voice, end card)
```

Commands (from the repo root):

```bash
.venv/bin/python work/<reel>/voice.py                       # needs ELEVENLABS_API_KEY
tools/manim-venv/bin/python work/<reel>/traj.py
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P work/<reel>/scene.py -- --still 1,300,900
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P work/<reel>/scene.py -- --render 1-2550
tools/manim-venv/bin/python work/<reel>/comp.py work/<reel>/frames work/<reel>/out/<reel>.mp4
```

Tools on this Mac: Blender 5.1.2, Apple M4 Pro (24 GB, Metal), ffmpeg 8, Python with numpy, Pillow, pycairo and
pymunk (`tools/manim-venv`), ElevenLabs for the voice.

### 4.1 traj.py: the timeline is data
- It holds the physics (exact equations where possible; integrate with a small step otherwise) and the screen
  timeline. Everything downstream is driven by `traj.json`, so the picture, the text and the sound can never drift.
- It writes one dict per video frame: positions and angles, plus 0..1 values for every visual beat (`arrL`, `split`,
  `merge`, `reveal`, ...), a section name (`sec`), a view name when there are several sets, and `rate` (playback
  speed, for the slow-motion tag). It also writes `beats` (start time of each voice line), `events` (named moments
  with times, for sounds and cameras), `marks` (extra word-timed moments) and `vo` (line, start time).
- Pictures land on words: `lines.json` stores `[word, start, end]` per line, and a helper `wt(line, "खींचो")` returns
  when a word is spoken. The block is pulled on "kheencho", released on "chhod do", an arrow appears on its own word.
- Time warp for slow motion: screen time -> physics time with a base rate, and a crawl (rate about 0.02) for about a
  second just before the decisive event, so the question can hang in the air. Keep moving during the crawl; never
  freeze unless it is a deliberate "pause".
- Check the physics in the script and print the key numbers (for example "meet at 2.000 s, path 2.000 m").
- If a full physics engine fights the textbook model (a pymunk bike rolled out of a round ditch at any speed), script
  the motion from the textbook equations instead.

### 4.2 scene.py: one function draws any frame
- Build the whole scene by script from an empty file (`bpy.ops.wm.read_factory_settings(use_empty=True)`), then define
  `apply(i)` that sets every object, material value, visibility and the camera for frame `i` from `traj.json`. Stills
  and the animation both call it, so a still is always exactly the frame the video will show. No keyframes needed.
- Cameras are a list of waypoints (time, aim, azimuth, elevation, distance, lens, how much to follow the subject),
  eased between; a cut is a waypoint flagged as a cut. Keep the top 22-25 % of the frame plain for the 2D text.
- Close, moving cameras. A slow push during a question, a fast 6-frame push and a small shake on an impact.
- Objects must be big enough to read on a phone: check stills at phone size, not full screen. In wide shots give a
  small object a glowing marker that grows with the frame width.
- `--still a,b,c` writes `stills/fNNNN.png`; `--render a-b` writes `frames/NNNN.png`; `--count` reports how many
  frames are unique. Frame numbers are 1-based.

### 4.3 comp.py: everything flat is added after the render
- Upscale each 720x1280 frame to 1080x1920 with Lanczos BEFORE drawing text, so text stays sharp.
- Text: Poppins ExtraBold, all of it in the top 26 % of the frame (y < 500), over a soft dark gradient so it reads
  on any picture: a small tag (36 px at y 150: "SLOW MOTION", "REPLAY"), the headline (one line up to 112 px at
  y 265, or two lines up to 84 px at y 220 and 320) and the word captions (62 px at y 440, chunks of at most 3
  words, the spoken word in yellow). Orange for a question, green for a result, blue and orange for the two things
  being compared. The picture owns 28-84 % from the top; the bottom 14 % is under the apps' buttons. Live readouts
  ("1.73 m/s", "t = 42:18", "T = 5.0 N") are drawn from the frame's values. Reference: `work/alpha-balls/comp.py`.
- Labels that belong to a thing (v, 2v, "centre of mass", "FULL") are 3D text inside the Blender scene, so they move
  with it; headlines and captions are 2D.
- Poppins lacks some glyphs: "→" and emoji do not render; "²", "½", "÷", "−", "≈", "·" do. Test any new symbol.
- A punchy impact: a big red word that pops in at 1.3x, shakes for 0.4 s, plus a 2-frame white flash.
- Cutting a line after the render: skip a range of source frames and shift later sound times (same file).
- End card: `card(sheet_webp, title, W, H)` in `work/alpha-sat-tests/endcard.py` draws the site's dark card with the
  real sheet page; there is also a text-only card. Show it for at least 2.5 s and until the last line ends + 0.8 s.
- Sound: `mix(events, dur, wav, voice=...)` in `assets/sim-kit/simkit.py` takes (time, samples, gain) effects and
  (time, samples) voice lines; effects sit 6 dB under the voice and duck another 6 dB while a line plays. Effects are
  synthesised with numpy (creaks, pops, chimes, rumbles, a glass smash) or cut from a few CC0 Freesound files.
  Target about -16 LUFS, peak under -0.5 dB (`ffmpeg -af ebur128`).
- Mux with ffmpeg: libx264 crf 16, yuv420p, AAC 192k.

---

## 5. Rendering fast

Measured on this Mac, per frame:

| Setup | s / frame | A 60 s reel |
|---|---|---|
| Cycles, first settings (64 samples, 1080p) | ~6 | ~3 hours |
| Cycles with every fix (720p, 24 samples, denoise, fewer bounces, persistent data) | 1.1 | ~33 min |
| EEVEE, 720x1280, 16 samples, ray tracing off | 0.3-0.5 | 9-15 min |
| EEVEE at 1080p, 32 samples, ray tracing, heavy depth of field | 1.06 | ~32 min |

The settings block every scene uses:

```python
sc.render.resolution_x, sc.render.resolution_y = 1080, 1920
sc.render.resolution_percentage = 67            # 720x1280, upscaled in comp
sc.render.use_persistent_data = True
sc.render.use_motion_blur = False
for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):   # the id changed between versions
    try:
        sc.render.engine = eng
        break
    except TypeError:
        pass
ee = sc.eevee
for k, v in (("taa_render_samples", 16), ("use_raytracing", False), ("use_shadows", True)):
    try:
        setattr(ee, k, v)
    except (AttributeError, TypeError):
        pass
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = "AgX - Medium High Contrast"
```

- Metal looks black in EEVEE without ray tracing. Fix: a Sphere light probe around the action, baked from the
  script (`bpy.ops.object.lightprobe_cache_bake(subset="ALL")`), a world with a soft gradient, and a few softboxes
  that are invisible to the camera.
- Render repeated frames once. Build a signature of everything that changes in a frame (the traj record and the
  camera parameters); when it equals the previous frame's, hard-link the previous PNG and record the span in
  `frames/holds.json`. comp.py adds a slow 2D push-in over each held span so the picture is never dead. This saved
  35-55 % on reels with static cameras and almost nothing once cameras move all the time.
- Re-render only what changed: `--render 1507-2540`, then run comp again. Keep the old `holds.json` spans for the
  frames you did not touch.
- Check stills before every full render (0.3-0.5 s each). A full render is the expensive step.
- One Blender at a time on this machine; two renders at once slow each other.
- Disk: frames are about 1 GB per reel at 720p. Delete `frames/` once the video is approved; the scripts rebuild it.

---

## 6. The voice

- ElevenLabs, model `eleven_v4`, the narrator "Aarush" (Indian, young male), voice id `PGnJCOJM679NpBwi71JI`.
  Endpoint: `POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128`,
  header `xi-api-key`, body `{"text", "model_id", "previous_text", "next_text"}`. The key is `ELEVENLABS_API_KEY` in
  `.env`.
- Reference script: `work/alpha-balls/voice.py`. The pattern:
  - Plain English text, one line per sentence or pair of short sentences (10-12 lines for a 40 s reel).
  - The same tag on every line: `[brisk, clear, matter-of-fact, no pauses]`. No per-line acting tags, no "...".
  - Speed 1.0. It measures 3.3-3.5 words a second, which is the pace wanted; do not speed it up after.
  - Each line is sent with the lines before and after it as `previous_text` / `next_text`, so the tone carries.
  - Trim only the silence at the two ends.
  - Save word times from the returned character alignment (skip the bracketed tag) into `lines.json`, so pictures
    and captions land on words.
  - Write `preview.wav` with the reel's gaps and send it as mp3 for the creator's ear.
  - `--samples` voices the opening in every candidate voice, for choosing a narrator.
- Budget: about 110-125 spoken words for a 40 s reel (34-36 s of speech plus the event's own seconds).
- The old acted voice (Devanagari text, per-line delivery tags, written pauses; `work/alpha-glass/voice2.py`) is
  kept only as history. Do not use it.

---

## 7. Blender scripting notes (5.1)

- Run headless with `-b --factory-startup`; arguments after `--`. Rigs with Python drivers need `--enable-autoexec`.
- If you do keyframe, Blender 5.x actions are layered: fcurves live in
  `action.layers[].strips[].channelbags[].fcurves`. Set LINEAR (CONSTANT for visibility) or playback eases your data.
- Springs: build the coil as a tube with shape keys for stretched and squashed lengths, so the wire does not get
  fat or thin when it scales.
- Breaking glass: pre-fracture the pane into Voronoi shards by script and fly them from the traj's time since the
  impact; add a short spark flash. A thread snap: recoil both loose ends over about 6 frames and puff a few fibres.
- 3D text: a font object with Poppins, emissive, facing the camera, on a dark plate if it sits over a busy picture.
- Arrows: thick extruded emissive shapes with a label; length from the traj value; let them grow, flip, split into
  components and join head to tail.
- Transparent image planes with depth of field: use hashed (dithered) alpha; blended alpha blurs them wrongly.
- Line Art modifier width is `radius`; an inverted-hull outline material needs `use_backface_culling_shadow = True`.
  Toon shading (Diffuse -> Shader to RGB -> constant ramp -> Emission) costs about the same as plain shading.
- A procedural Earth, a cutaway with layers, dials with needles, a trapdoor with a latch, robot vacuums and a
  motorbike from primitives all exist in the reel folders; copy them.

---

## 8. How the work was split (people and models)

- The lead model wrote the story, the script, `traj.py` (physics and timeline need judgement) and checked every
  result. Two Sonnet agents then wrote `scene.py` and `comp.py` in parallel from a full written spec, each testing
  its own work (stills for the scene; fake frames for comp) and reporting in under 10 lines.
- What a good scene spec contained: the reference scene to copy helpers from, the traj fields and their meaning,
  each set and object with sizes and colours, the cameras per section, the list of still frames to check, and
  "look at every still and iterate". What a good comp spec contained: the template to copy, every on-screen line
  with size, position, colour and the time it shows, every sound, and a test on fake frames.
- Typical cost of one reel: about 110k tokens for comp, 180-220k for the scene; 10-15 min of agent time; 10-20 min
  of render; 1-2 min of compositing.
- After each render, pull about 20 frames into a contact sheet and look at them; fix text that sits on the subject,
  objects that are too small, and labels that appear before their words.

---

## 9. Free sheets and the site

- Every reel ends on a free sheet at alphaphysics.online (repo `~/Developer/alpha`, Next.js on Vercel, files in a
  private Supabase bucket). Sheet sources are 2-page HTML notes in `~/Desktop/Dabral sir physics/notes/`
  (copy `system-of-particles-and-rotational-motion/torque.html`, write a verify script for every number, build with
  `_template/build.sh`). That folder is not under git.
- Publishing a sheet: PDF + page images (`pdftoppm -r 150`, 1240x1754 webp) into `materials/sheets/` and upload to
  the bucket under `sheets/`; a 112x158 thumbnail and a blurred 600x848 preview into `public/guides/`; an entry in
  `lib/guides.ts` with the topic slug from `data/syllabus.ts`; PR and merge (Vercel deploys main).
- Sheets live on 5 Dec: orbital and escape speed, relative motion in a lift, spring force and combinations, tension
  in strings and pulleys, plus the older ones (projectile, relative velocity, circular motion, rolling, torque...).
  No sheet yet for gravity inside the Earth (the tunnel reel shows the orbital-speed sheet).

---

## 10. Starting the new repo

Suggested layout:

```
reels/<name>/voice.py, traj.py, scene.py, comp.py, out/        # one folder per reel (frames/ and voice/ gitignored)
kit/sound.py        # mix(), load_wav(), the synthesised effects         (from assets/sim-kit/simkit.py + comp files)
kit/endcard.py      # the free-sheet card                                 (from work/alpha-sat-tests/endcard.py)
kit/voice.py        # ElevenLabs call, decode, trim, word times           (from work/alpha-balls/voice.py + reelgen/voice.py)
kit/text.py         # headline, tag, word captions, top gradient, readouts (from work/alpha-balls/comp.py)
kit/blender/        # helpers: materials, arrows, dials, springs, probe bake, render settings, hold-skipping
fonts/              # Poppins-ExtraBold.ttf, Archivo-var.ttf
docs/handbook.md    # this file
CLAUDE.md           # the rules below
```

Copy first: `work/alpha-balls/`, `work/alpha-shell/`, `work/alpha-cans/` and `work/alpha-tunnel/` (scripts only),
`assets/sim-kit/simkit.py`,
`work/alpha-sat-tests/endcard.py`, `assets/fonts/Poppins-ExtraBold.ttf`, `assets/fonts/google/Archivo-var.ttf`,
the functions `_tts_request`, `decode_mp3`, `write_wav` from `reelgen/voice.py`, `docs/alpha-videos.md`,
`docs/alpha-captions.md` and the research reports.

Copy these by file, not by `git clone`: in this repo `work/` is gitignored and `assets/sim-kit/` was never committed,
so the reel scripts exist only on this Mac (`~/Desktop/remotion.nosync`). Skip `frames/`, `voice/` wavs, `stills/`
and `.blend` files; the scripts rebuild them.

The first job in the new repo is to turn the copied reel scripts into the small `kit/` above: today every reel
copies the previous reel's helpers, which is why each scene script is about 1,000 lines.

A starter CLAUDE.md:

```markdown
# Alpha Physics Blender reels
Read docs/handbook.md before any work. Standing rules:
- Intuition first: every step is shown; at most one formula, at the end. Entertaining and intuitive, never a lecture.
- Hook: frame 1 shows the objects already moving toward the event with the question on screen; the question is
  spoken in under 5 s; no rewind, no setup shot. Then: the answer most people give -> "But watch." -> the event ->
  the why as labels inside the picture -> one dry closing line -> the free-sheet card. 30-45 s.
- The payoff is the physics, never marks. No "send to a friend" line. SI units. JEE/NEET syllabus only.
- Simple English, one plain narrator, quick and flat (3-3.5 words a second): no persona, no acted pauses, no
  delivery tags like "quiet, slow". Word captions always on. Send a voice-only preview while building.
- Blender with EEVEE only (16 samples, 720x1280 upscaled). Check stills before a full render.
- No human or cartoon characters until the creator reopens that question.
- Pipeline per reel: voice.py -> traj.py -> scene.py -> comp.py. traj.json drives everything.
- Say plainly what was not checked. The model cannot hear audio.
```

---

## 11. Open problems

1. The 7 Dec shape (section 2) is approved on one reel by the creator's eye; no posted numbers yet say it holds
   viewers better than the old acted reels. Read the posts' stats before treating it as proven.
2. Sound has never been checked by ear by the model; the creator's ear is the only test.
3. Hook timing of on-screen lines is now word-accurate, but effects against the voice are balanced by rule only.
4. Characters in Blender are unsolved; options (a bought rigged pack, a commissioned design, video models) are in
   `reports/Blender cartoon character options.md`.
5. Every reel before `alpha-balls` (glass, tunnel, ditch, lift, thread, chase, cannon, loop, monkey) carries the old
   hook and voice; ditch, lift, springs and pulley also carry the send line.
6. No numbers yet on which of these reels perform; read the posts' stats before choosing what to make more of.
7. Ideas researched but not made: slow pull against a jerk on a hanging block's lower string; a spring cut in half;
   series against parallel springs with a ruler; a rope pulled straight between two posts until it snaps; magnet
   falling through copper pipes; projectile angle race; maut ka kuan.
