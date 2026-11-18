# HyperFrames notes

What we learned about HyperFrames during M0. Source: the installed skills in `.claude/skills/hyperframes*` and
`gsap-*` (installed 2026-11-18, `skills-lock.json`), plus a throwaway `init` scaffold. CLI version tested: **0.9.65**.

Re-read the skills (`hyperframes/SKILL.md`, `hyperframes/references/format.md`, `runtimes.md`, `captions.md`,
`hyperframes-cli/SKILL.md`, `hyperframes-cli/references/*.md`) before changing renderer code. Don't trust memory.

## 1. Running the CLI

- Don't call `npx hyperframes` directly. The skills say to always go through the launcher in the installed skill:
  ```bash
  node .claude/skills/hyperframes/scripts/plugin-cli.mjs --cli-version 0.9.65 <command> [args]
  ```
  Run it **from the project dir** (the launcher resolves the CLI from npm's cache, then works in the cwd).
  `reelgen/render.py::hyperframes_cmd()` wraps this; it's the only place that knows the CLI.
- Pin the version (`config.yaml: hyperframes_cli_version`). `init` writes `hyperframes@0.9.65` into the
  scaffold's `package.json` scripts; we don't use those scripts.
- Needs Node ≥ 22 and FFmpeg. Every command has `--help`; most take `--json`. Failures print `✗ …` plus a `Fix:` line
  and exit non-zero. `doctor --json` **always exits 0**: gate on the individual checks (`Node.js`, `FFmpeg`,
  `FFprobe`, `Chrome`), not on top-level `ok`, which is false whenever optional tools (whisper-cpp, Kokoro TTS,
  MusicGen) are missing.
- **Telemetry:** the CLI sends usage counters by default. We set `HYPERFRAMES_NO_TELEMETRY=1` on every call
  (`config.yaml: hyperframes_telemetry: false`). The skills also ask the agent to run a usage beacon
  (`hyperframes events …`) and send `hyperframes feedback` after renders. **We don't do either.** Also never run
  `share` / `publish` / `cloud`, which upload the project.
- Chrome: on this machine doctor found the **system** Chrome. For pixel-reproducible renders the docs recommend the
  pinned bundled build: `hyperframes browser ensure` (downloads it). Decide in M2.

## 2. Commands we'll use

| Purpose | Command | Notes |
|---|---|---|
| Scaffold | `init <dir> --skip-skills --non-interactive` | Writes `index.html`, `hyperframes.json`, `meta.json`, `package.json`, `AGENTS.md`, `CLAUDE.md`. S6 will write its own files instead of calling `init` every job. |
| Fast static lint | `lint [dir] --json` | Use while writing. |
| Gate | `check [dir] --json` | lint + runtime errors + layout + contrast + motion sidecars in one Chrome boot. Fix every error. Has opt-in `--caption-zone "x0=..;y0=..;x1=..;y1=..;severity=error"` and `--frame-check` (media out of frame); both useful for S7. |
| Stills for QA | `snapshot [dir] --at 1.5,4,7.25 --output <dir>` | PNGs. Also `--frames N`, `--range a,b`, `--composition <id>`. `--review` makes contact sheets (beats, seams, phone-size). Default output goes to `.hyperframes/artifacts/snapshots/`, so pass `--output qa/`. |
| What plays when | `timeline --json` | `absStart`/`absEnd` per clip. |
| Render | `render [dir] -o out.mp4 --quality draft\|looks\|delivery --fps 30` | `looks` = CRF 16 (default). For the POC `fast` preset → `--quality draft`. H.264 yuv420p by default (`--chroma-subsampling 420`). `--strict` fails on lint errors. `--workers auto`. A 30 s film renders in ~1–2 min. |
| Audio check | `audio <file> --json` | Loudness and peaks of a rendered file. |
| Env | `doctor --json`, `browser ensure` | |

Not useful to us: `transcribe` (whisper-cpp; defaults to `small.en`, which **translates** Hindi to English, so
we use faster-whisper in S3), `tts`, `media-treatment`, `capture`, `catalog`/`add` (the registry).

## 3. The composition contract (hard rules)

A project is a folder: `index.html` (root composition) + `compositions/*.html` (optional scenes) + `assets/`.

1. Every timed element: `class="clip"`, `data-start`, `data-duration` (seconds); visible over `[start, start+dur)`.
   An end state landing exactly at the end is never rendered, so land it a frame early.
2. Video length = root's `data-duration` (plus `data-width`, `data-height`, `data-composition-id`). The root gets
   `id="root"`. Overrun is cut; an early end holds the last frame.
3. Each composition builds **one paused timeline** and registers it **after** its tweens:
   `window.__timelines["<composition-id>"] = tl;`. If it's built async (e.g. after `document.fonts.ready`),
   register at the end of the callback, or the render is blank.
4. Banned: `Date.now()`, unseeded `Math.random()`, network fetches, `setTimeout`/`setInterval`,
   `requestAnimationFrame` clocks, `repeat: -1`. Finite repeats only:
   `repeat: Math.max(0, Math.floor(duration / cycle) - 1)`. Seeded PRNG = mulberry32.
5. Never tween `display`/`visibility`/`autoAlpha` on a `.clip`: animate a child (or its opacity). `tl.set` of
   `visibility` on a non-clip group is fine.
6. No CSS `transform` on anything GSAP transforms (lint: `gsap_css_transform_conflict`): set the start state in
   `fromTo`. Animate transforms, not `left/top/width/height`. Transforms on a `<span>` need `inline-block`.
7. Media: never `play()/pause()`/seek it. Voice = `<audio id="voice" class="clip" src="assets/audio.wav"
   data-start="0" data-volume="1">`. Every `<audio>` needs an `id` or it's left out of the mix. No `crossorigin`.
8. Asset paths are `assets/...` (no leading `/`), in scenes too.
9. Fonts: Poppins (and Inter, Montserrat, Roboto, Noto Sans JP…) are "bundled" but **only Latin at a few weights,
   and the compiler fetches other weights/scripts from Google Fonts at compile time**. To keep renders offline we
   ship our own files: `@font-face { font-family: 'ReelCaption'; src: url('assets/fonts/Poppins-ExtraBold.ttf'); }`,
   with a **non-bundled family name** so nothing gets fetched. A family with no `@font-face` fails lint
   (`font_family_without_font_face`).
10. Scene files (if we use them) put all styles/markup/scripts inside `<template>`, style their root as `#root`,
    and the host id = scene root's `data-composition-id` = timeline key (a mismatch makes each render wait 45 s per
    scene). Use `fromTo` (not `from`) in scenes, because scenes get re-seeked. Never `add()` a scene timeline to the
    root's.
11. Grain/vignette **on footage** must go through `media-treatment`. We have no footage, so CSS/SVG grain and vignette
    over our own vector art should be fine; `check` will tell us if not.
12. Untimed full-bleed backgrounds need `position:absolute; inset:0`.

### GSAP is loaded from a CDN in the scaffold. We must vendor it.
`init` writes `<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js">`. The HyperFrames
package does **not** bundle GSAP. Our "no network requests" rule means S6 has to copy a pinned `gsap.min.js`
(3.15.0) into `composition/assets/vendor/` and reference it locally. To do in M2.

### Shape of a minimal root (from the scaffold, adapted to 1080×1920)
```html
<!doctype html>
<html lang="en"><head>
  <meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
  <script src="assets/vendor/gsap.min.js"></script>
  <style> html,body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#1a120c} </style>
</head><body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="29.8"
       data-width="1080" data-height="1920">
    <audio id="voice" class="clip" src="assets/audio.wav" data-start="0" data-volume="1"></audio>
    <!-- timed elements: class="clip" data-start data-duration data-track-index -->
  </div>
  <script>
    const tl = gsap.timeline({ paused: true });
    /* tweens at absolute seconds: tl.fromTo(el, {...}, {...}, 2.4) */
    window.__timelines["main"] = tl;
  </script>
</body></html>
```
Our single-`index.html` plan (CLAUDE.md §S6) fits the contract. Sub-compositions are optional; one file is fine.

## 4. Driving per-frame data (mouths, particles)

- Mouth states from `envelope.json`: either precompute `tl.set(mouthEl, {opacity:…}, t)` at each frame change
  (simple, seekable), or use the seek protocol:
  `window.addEventListener("hf-seek", e => renderAt(e.detail.time))`. GSAP + `tl.set` keyframes is the safer
  default. Only emit a set when the state changes.
- Particles: seeded PRNG at build time → positions as a pure function of `t` (tweens or an `onUpdate` that reads
  `tl.time()`). Never integrate frame to frame.
- `window.__hyperframes.fitTextFontSize(text, {fontFamily, fontWeight, maxWidth})` → `{fontSize}` for captions
  (portrait default maxWidth 900, base 78, min 42).

## 5. Captions (HyperFrames' own guidance, reconciled with ours)

- One group visible at a time; open at or before the first word's start, close at or after the last word's end.
  Hard kill: `tl.to(g,{opacity:0,duration:0.12},end-0.12); tl.set(g,{opacity:0,visibility:"hidden"},end)`.
- Position groups absolutely in a full-width container with `text-align:center`. Never `left:50%;translateX(-50%)`,
  which clips at the edges. `overflow: visible`.
- Don't fade both the group and its words (the opacities multiply).
- A caption at exactly 0 s looks pre-existing: start 0.1–0.3 s in.
- Match transcript words to caption words **by position**, not text.
- Whisper invents "Thank you." over trailing silence: drop words that start inside a final silence.
- **Placement conflict:** HyperFrames suggests portrait captions ~600–700 px from the bottom (≈ 64–69% height).
  CLAUDE.md says **55–62%** (≈ 1056–1190 px). We follow CLAUDE.md. Both sit inside the platform text band.

## 6. Safe zones (vertical)

HyperFrames' vertical guide (1080×1920): nothing in the top **168 px** (8.75%); text in **168–1330 px**; below
1330 px (bottom ~31%) only texture; nothing under the right-hand action rail. CLAUDE.md's QA rule is looser
(top 8%, bottom 15%). Captions at 55–62% satisfy both. Keep the "PART 1" label just below 168 px.

## 7. Where HyperFrames' taste conflicts with our spec (our spec wins)

The `hyperframes` skill's `spec.md` BANS by default: "a black or dark void as the ground", "floating particles as
decoration", "corner labels". Our reference look **is** a dark warm room with dust particles and a small part
label, so these are deliberate, not defaults. Still worth taking from it: give the dark ground texture and a
world (door, wall, props), not a void; one hero move per shot; the hero fills ≥ 40% of the frame; a new beat
every 2–4 s; offset character parts (head leads, arms follow) and never move both eyes/arms in unison; mood
changes go through anticipation → new face → settle. `check` may warn `first_frame_empty` (frame 0 = thumbnail)
and `dead_stretch` (> 3 s with no change); our "always some motion" rule covers the second.

## 8. Confirmed in M2 (with `--help` and real runs, CLI 0.9.65)

- Flags we use: `lint <dir> --json`, `check <dir> --json`,
  `snapshot <dir> --at a,b,c --no-end --output <dir> --json` (without `--no-end` it adds an end frame; it
  also writes `contact-sheet.jpg`), `render <dir> --output <file> --quality draft|looks|delivery --fps 30 --json --quiet`
  (with `--json` it prints nothing on success, so judge by the exit code and the file).
- `lint --json`: `{ok, errorCount, warningCount, infoCount, findings[], filesScanned, …}`.
  `check --json`: `{ok, strict, browserSkipped, hdr, snapshots, saved, lint, runtime, layout, motion, contrast,
  craft, audio}`; each section has `ok`, counts and `findings[]`; a finding is
  `{code, severity, message, selector, sourceFile, bbox, time, dataAttributes}`. `render.findings()` flattens them.
  `snapshot --json`: `{ok, outputDir, frames: [{path, time}], contactSheets}`.
- `render` muxes `<audio>` to AAC; output duration = root `data-duration`; H.264 yuv420p by default.
  A 2 s 1080×1920 draft took 14 s (mostly fixed setup cost).
- The CLI reads `.env` in the cwd and prints `.env: ignoring ANTHROPIC_API_KEY`; harmless.
- `check` also flags platform safe zones: `outside_safe_zone` (TikTok/Shorts right rail and top bar), and
  suggests sub-compositions for long files (`composition_file_too_large`, `nested_structure_needs_subcomposition`).

## 9. Lessons from the M2 hello render (carry into the S6 compose prompt)

- No `hyperframes.json`/`meta.json` needed; a folder with `index.html` + `assets/` lints, checks and renders.
- Caption groups: full-size absolutely positioned **slot** (flex-centred, `visibility` set by `tl.set`) holding an
  inner `inline-block` span that GSAP scales/fades. This avoids CSS transforms on tweened elements.
- Mouth sync = precomputed state changes (`hello.mouth_keys`, debounced to ≥ 2 frames) emitted as `tl.set`
  opacity on the three mouth groups.
- `check` warns `outside_safe_zone` for 900 px-wide captions (TikTok/Shorts right rail) and for a label at
  y = 200 (Reels/Shorts top bars are taller than 168 px). Captions ≤ ~760 px wide and a label at ~y 280 would clear
  them; decide in M4/M5.
- Real 30 s job: build + check + 5 stills + draft render + verify = **17 s**.

## 10. Open items after M2

- Vendor GSAP 3.15.0 locally (§3).
- `browser ensure` (pinned Chrome) vs system Chrome.
- Confirm that `render` muxes `<audio>` to AAC and that output duration = root `data-duration` (ffprobe).
- Confirm `@font-face` from `assets/fonts/*.ttf` loads with no network fetch (watch `check`'s runtime
  network-failure section with Wi-Fi off, or check that no request goes out).
- Pick `--quality` for `render_preset: fast` (likely `draft`) and measure render time.
