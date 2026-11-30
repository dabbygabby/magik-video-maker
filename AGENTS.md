# AGENTS.md

Guide for coding agents (Claude Code, Codex, Cursor) working in this repo. Humans: see [README.md](README.md).

## What this is
`reelgen` (package in `reelgen/`) turns a YouTube story into vertical animated reels. Main mode: **series mode** (script-first, a 3 x ~60 s series, cloned-voice narration, Freesound SFX, design kit, deterministic staging). Original mode: the 30 s "cut the creator's own audio" reel. Renderer: HyperFrames (HTML + GSAP -> MP4), only reachable through `reelgen/render.py`.

## Read order
1. `README.md`: setup and the end-to-end commands.
2. `CLAUDE.md`: original spec (stages S1-S8, house style, config). The "Decided ..." blockquotes record later changes and win over older text.
3. `docs/series-mode.md`: current main workflow and file contracts (voice, sound, design kit, plan v2, staging, "A new story").
4. `docs/compose-kit.md`: contract between the deterministic composer/kit and the model-written creative layer.
5. `docs/hyperframes-notes.md`: renderer rules. Re-read `.claude/skills/hyperframes*` and `gsap-*` before touching renderer code; do not guess HyperFrames flags.

## Stage and caching model
- Stages (`reelgen/job.py: STAGES`): `select, audio, words, bible, plan, compose, qa, render`. Each reads earlier files from `work/<job>/`, writes its own, and is skipped if its output exists.
- `reelgen make ... --job <id> --from-stage <stage>` redoes from that stage onward. Series jobs (`job.extra["story"]`) swap select/audio/words for `series_part`, `series_audio`, `series_words` (`reelgen/pipeline.py`).
- Job id for series parts is `<story>-p<N>` (+ `-<scene ids>` for `--scenes` slices). State lives in `work/<job>/job.json`.
- Every LLM prompt/response is logged to `work/<job>/llm/`; read those first when model output looks wrong.
- Story bibles are reused across parts (`--bible work/<design-job>/bible.json`); a fresh clone has none (`work/`, `input/`, `out/` are git-ignored).

## Hard rules
- **Deterministic and seekable compositions.** All animation on a paused GSAP timeline the renderer controls. No `setTimeout`/`setInterval`, no `Date.now()`/real clock, no unseeded `Math.random` (use the seeded PRNG), no network requests, no `repeat: -1`, no CDN/web fonts (only `assets/fonts/`, GSAP is vendored in `assets/vendor/`).
- **Prompts live only in `prompts/*.md`.** Never inline a prompt in Python.
- **Never commit** `.env`, `input/`, `work/`, `out/`, `.venv/`. Never print, log or copy values from `.env`.
- **Don't spend API money without asking the human.** `reelgen make`, `script`, `poses`, `scripts/design_kit.py`, `scripts/voice_part.py` and the S4/S5/S6/S7 stages call Anthropic, ElevenLabs and/or Freesound. Prefer tests, `reelgen doctor`, `reelgen hello` and cached reruns. Say what a run will cost (about $2.5-4 per part, $2-3 per design kit) and wait for a yes.
- Characters, captions, mouth sync, transitions and staging are deterministic Python/kit code (`composer.py`, `kit.js`, `staging.py`); the model writes only the creative layer. Don't move that boundary casually.
- Keep the renderer behind `reelgen/render.py`; keep the HyperFrames CLI version pinned and telemetry off. Never run HyperFrames `share`/`publish`/`cloud`.
- Run `.venv/bin/python -m pytest -q` after every code change (about 420 pass; 5 `render` tests are deselected by default, run them with `-m render` only when touching rendering).
- When a decision changes, update `CLAUDE.md` (add a dated "Decided ..." note) and the relevant doc in `docs/`, and this file if the layout changes.
- Series-mode lip sync is real quoting only: mouths move only while a character is quoted (`speaking: true`).

## Where to change what
| To change ... | Edit |
|---|---|
| CLI commands / flags / summary output | `reelgen/cli.py`, `reelgen/pipeline.py` |
| Models, durations, voice pacing, QA rounds, fonts | `config.yaml` (keys documented inline) |
| Any LLM instruction (script, bible, plan, compose, QA, sound pick) | `prompts/<name>.md` |
| How Claude is called (API key vs a headless Claude Code session on the subscription token, fallback order) | `reelgen/llm.py` (`mode`, `backends`, `_call_cc`, `_call_api`); `REELGEN_LLM_MODE` in `.env` (token_only / token_then_api / api_only) wins over `llm_backend` in `config.yaml` |
| Script adaptation (word counts, schema) | `reelgen/scriptgen.py`, `prompts/s0_script.md`, `script_words_*` in `config.yaml` |
| Reels hooks, hook card, CTA line/card (`reelgen hooks`) | `reelgen/scriptgen.py` (`punch_up`), `prompts/s0_hooks.md`; cards: `plan_cards` in `s5_plan.py`, `_cards_html` + CSS in `composer.py`, the cards block in `kit.js` |
| Voice / TTS / timing of lines (scene takes, tempo, voice id) | `reelgen/voice.py`, `reelgen/stages/series_audio.py`, `voice_*`/`narrator_voice_id` in `config.yaml` |
| Local Chatterbox voices (`chatterbox:<name>`: echo, puck, michael), their take checks | `reelgen/chatterbox.py`, worker `tools/chatterbox/speak.py` + `textprep.py` (own env: `cd tools/chatterbox && uv sync`), recordings `assets/voices/chatterbox/`, `chatterbox_*` in `config.yaml` (ADR 0055) |
| Natural spoken wording of the script (`reelgen polish`) | `reelgen/scriptgen.py` (`polish_flow`), `prompts/s0_flow.md` |
| Freesound search, mixing | `reelgen/sound.py`, `prompts/s_sound_pick.md` |
| Characters, props, set angles, poses (design kit) | `reelgen/design.py`, `reelgen/poses.py`, `reelgen/svgkit.py`, `prompts/s4_*.md` |
| A story's look (style directions: house style, set rules, grain/vignette/dust, caption card vs scrim) | `prompts/styles/<name>.md`, `reelgen/styles.py`; living set props: kit.js (`data-motion`) |
| Shot plan structure and validation | `reelgen/stages/s5_plan.py`, `prompts/s5_*.md` |
| Actor positions, framing, camera aim, overlaps | `reelgen/staging.py` (see `docs/series-mode.md` > Staging) |
| Page structure, captions, mouths, blinks, transitions, walk cycle, dust/grain | `reelgen/composer.py`, `reelgen/captions.py`, `assets/kit/kit.js` (contract in `docs/compose-kit.md`) |
| What the model writes per setting/shot | `reelgen/stages/s6_compose.py`, `prompts/s6_*.md` |
| Motion helpers for the creative layer (`k.m`: say/pop/slam/fly/fall/drawOn/count…) | `assets/kit/kit_motion.js`, `docs/compose-kit.md` › Motion helpers |
| Visual QA and fix strategy | `reelgen/stages/s7_qa.py`, `prompts/s7_qa.md` |
| HyperFrames invocation, snapshots, render, ffprobe checks | `reelgen/render.py`, `reelgen/stages/s8_render.py` |
| Environment checks | `reelgen/doctor.py` |
| Cut mode (30 s, `--start`/`--auto`) | `reelgen/stages/s1_select.py` ... `s3_words.py`, `prompts/s1_select.md`, `s3_transliterate.md` |

## Known gotchas
- QA often ends "NOT clean" because it measures caption brightness on frames lacking the caption scrim; check frames in `work/<job>/qa/` by eye.
- Freesound returns HTTP 429 if two parts pick sounds at once: run parts' audio stage sequentially.
- Legless characters need `data-hand="x y"` on `#arm-l`/`#arm-r` if they may hold props.
- New stories: `scripts/new_story_bible.py` (bible) and `scripts/design_from_spec.py <spec.json>` (design kit; example spec in `docs/example_design_spec.json`). `scripts/design_kit.py` and `design.STORY_PROPS/STORY_EXTRAS/STORY_ANGLES`, `RIG_CHARACTERS`, `VIEW_CHARACTERS` are the Lucknow defaults. `ensure_poses` goes last because it rewrites `bible.json` without the design lock; check a seated pose is shorter than standing.
- Prompts are story-neutral: genre and mood come from the bible's `story` block, so don't hard-code "horror" into prompts.
- `doctor` does not check `FREESOUND_API_KEY`.
- `config.yaml: narrator_voice_id` is "Bunty", a public ElevenLabs Voice Library voice usable by id; voice changes invalidate the TTS cache (new voice = new billing).

## How to verify a change
1. Tests: `.venv/bin/python -m pytest -q` (must stay green).
2. Environment: `.venv/bin/reelgen doctor`.
3. Renderer, no API calls: `.venv/bin/reelgen hello --job <existing job id>` (needs that job's `audio.wav`, `envelope.json`, `words.json`, `select.json`); `--no-render` to only build, check and snapshot.
4. Composition changes on an existing job: re-run from the compose stage on a slice, e.g. `reelgen make --story <id> --part 1 --bible <bible> --scenes p1s4,p1s5 --from-stage compose` (this calls Claude: ask first). `scripts/render_iterations.py <job>` re-assembles and renders cached compose rounds without new LLM calls, and `scripts/preview_parts.py <job>` snapshots from logged parts.
5. Look at the output: contact sheets / `work/<job>/qa/*.png` and the MP4, not only the logs. Check captions stay out of the top 8% and bottom 15%, nothing is clipped, and motion never freezes.
