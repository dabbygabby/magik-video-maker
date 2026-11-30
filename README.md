# magik-video-maker

Turns a long-form YouTube story (a video plus its transcript) into short, vertical (1080x1920, 30 fps) **2D flat-vector animated reels**. The visuals are HTML/SVG/CSS/GSAP rendered deterministically with [HyperFrames](https://github.com/heygen-com/hyperframes) (not a generative video model); Claude invents the characters, settings, staging and the per-shot choreography; captions are word-synced, big and bold. The Python package and CLI are called `reelgen`.

There are two modes:

- **Series mode (script-first, the main workflow).** Adapt a whole story into a **3-part series of ~60 s reels** in easy spoken Hinglish. Narration is your own ElevenLabs voice clone, with Freesound music/SFX, a reusable design kit (rigged characters, poses, props, set angles) and deterministic staging. Contract: [docs/series-mode.md](docs/series-mode.md).
- **Cut mode (the original 30 s POC).** Cut 30 s of the creator's own audio from the video (the picture is never used) and animate it. Spec: [CLAUDE.md](CLAUDE.md).

If you drive this with a coding agent, point it at [AGENTS.md](AGENTS.md) first.

## Requirements

- Python 3.11+
- Node 22+ (HyperFrames is fetched and run through Node; no global install needed)
- `ffmpeg` and `ffprobe` on your PATH
- Chrome for rendering: HyperFrames downloads its own headless build on first use; `reelgen doctor` shows what it found
- API keys: Anthropic (all LLM stages), ElevenLabs (voice and word timing; not needed for English stories read by the local Chatterbox voices), Freesound (series-mode music/SFX)

## Setup

```bash
git clone <repo-url> magik-video-maker && cd magik-video-maker
python3.11 -m venv .venv
.venv/bin/pip install -e '.[dev]'
cp .env.example .env
```

Fill in `.env` (never commit it):

```bash
# .env
ANTHROPIC_API_KEY=...
ELEVENLABS_API_KEY=...
FREESOUND_API_KEY=...
```

Check the environment:

```bash
.venv/bin/reelgen doctor
```

**Use your Claude subscription instead of (or before) the API key** (optional): create a long-lived token and add it to `.env`. Every LLM call then runs in a headless Claude Code session (`claude -p`, tools and project settings off) on your subscription, and falls back to `ANTHROPIC_API_KEY` if a session fails (for example a usage limit). Needs the `claude` CLI (`npm i -g @anthropic-ai/claude-code`). `config.yaml: llm_backend` picks `auto` (default), `claude_code` or `api`; session calls show up as "(Claude session)" in the cost summary and are not counted as API spend.

```bash
claude setup-token
```

```bash
# .env
CLAUDE_CODE_OAUTH_TOKEN=...
REELGEN_LLM_MODE=token_then_api   # token_only | token_then_api | api_only
```

`REELGEN_LLM_MODE` (wins over `config.yaml: llm_backend`): `token_only` runs every Claude call in a session on the token in `.env` and never touches the API key (no API client is even created); `token_then_api` tries the token first and falls back to the API key; `api_only` uses only the API key. `reelgen doctor` shows the active mode.

**When the subscription runs out mid-run (token_only):** the run does not fail. It prints `⏸ Claude subscription limit reached…`, writes `work/CLAUDE_TOKEN_WAITING.txt`, and pauses; put a new token in `.env` (`CLAUDE_CODE_OAUTH_TOKEN=...`, e.g. from another account's `claude setup-token`) and it continues by itself within 15 s, on the same call (`claude_token_wait` in `config.yaml` = how long it waits, default 6 h). If a run is killed instead, every stage is cached: `reelgen make ... --job <id> --from-stage <stage>` resumes, and compose reuses every shot it already finished.

Optionally verify the keys over the network:

```bash
.venv/bin/reelgen doctor --online
```

`doctor` checks Python, ffmpeg/ffprobe, Node, faster-whisper (only used if you set `words_engine: whisper`), the HyperFrames skills and CLI, the Anthropic and ElevenLabs keys and the fonts. It does not check `FREESOUND_API_KEY`, so make sure that one is set yourself.

Run the tests (offline, about 10 s; the slow `render` tests are deselected by default):

```bash
.venv/bin/python -m pytest -q
```

Free local voices (English): `chatterbox:echo` (the English default), `chatterbox:puck` and `chatterbox:michael` are read by Chatterbox on this machine, no ElevenLabs key or credits. Set it up once with `cd tools/chatterbox && uv sync --python 3.12` (the first take downloads about 3 GB of models); see `tools/chatterbox/README.md` and ADR 0055. A 60 s part takes roughly 5-15 minutes to voice on an M1 Pro.

Voice: `config.yaml: narrator_voice_id` is "Bunty" (`ibbx9zDYGvLgtYzRbqqG`), a public ElevenLabs Voice Library voice (Hinglish, hi-IN) that any ElevenLabs API key can use by id; add it to My Voices in ElevenLabs so it stays available, and check its terms for commercial use. `voice_take: scene` voices one scene per call for natural flow; `voice_tempo` (1.1) speeds it up slightly after synthesis.

## Make your first series

A fresh clone has no videos, jobs or story bibles (`input/`, `work/`, `out/` are git-ignored). The walkthrough below is the one used for the "They did it" story: bible job `they-did-it-design`, story `they-did-it`, part jobs `they-did-it-p1` to `-p3`. Swap in your own ids.

**1. Put the video and its subtitles in `input/`.**

```bash
cp ~/Downloads/my-story.mp4 ~/Downloads/my-story.srt input/
```

`.srt`, `.vtt` and YouTube-style `.json` transcripts are accepted.

**2. Create the story bible (characters + settings).** Runs only S1 (select) and S4 (bible) on the whole transcript; **calls the Anthropic API** (about $1–2, ~3 min):

```bash
.venv/bin/python scripts/new_story_bible.py --video input/my-story.mp4 --transcript input/my-story.srt --job my-story-design --style cartoon_stage
```

`--style` picks the look: `dark_storybook` (the original dark sepia storytelling style) or `cartoon_stage` (bang-motion's bright, flat, living stages for tech and idea stories); see `prompts/styles/`. Result: `work/my-story-design/bible.json` and `work/my-story-design/characters/` (SVGs, `preview_<id>.png`, `lineup.png`). Look at the lineup before going on.

**3. Write the script.** One Claude call adapts the whole transcript into a 3-part script:

```bash
.venv/bin/reelgen script --transcript input/my-story.srt --bible work/my-story-design/bible.json --story my-story
```

Review `work/my-story/script.md` (readable) and edit `work/my-story/script.json` if you want changes. Word count per part is set by `script_words_min/max` in `config.yaml`.

**3b. Punch it up for Reels** (recommended): rewrites each part's opening into a 1–2 s scroll-stopper, adds an on-screen hook card, and appends a CTA line (follow for the next part / comment) with a pulsing CTA card. The body of the script is kept; the original is saved as `script_before_hooks.json`, and re-running redoes it from that original:

```bash
.venv/bin/reelgen hooks --story my-story --bible work/my-story-design/bible.json
```

**3c. Polish the wording for the voice** (recommended): rewrites every line so it sounds like natural spoken storytelling (connectors, questions, "..." beats, numbers written out for the voice), keeping scenes, lines and pictures:

```bash
.venv/bin/reelgen polish --story my-story --bible work/my-story-design/bible.json
```

**4. Draw the design kit** (rigged characters with legs, three-quarter views, poses, props, one painted angle per setting). Write a spec, `work/my-story-design/design_spec.json`; [docs/example_design_spec.json](docs/example_design_spec.json) is the one used for "They did it" (rig/views for characters with legs, a custom sitting-on-a-chair pose brief, a prop with a grip anchor, one `wide` angle per setting with a `description`, `ground_y` and `brief`). Read the script's `picture` lines first so the sets and props cover what the story needs. Then (**calls the Anthropic API**, roughly $0.25–0.5 per drawing):

```bash
.venv/bin/python scripts/design_from_spec.py work/my-story-design/design_spec.json
```

A setting needs at least one drawn angle or the planner refuses to use it. To add a setting later, append it to `bible.json`'s `settings` (id, name, description, palette, lighting, layers) and run a spec with just its angle. Keep set briefs compact: a busy brief can hit the 32k output limit. `scripts/design_kit.py` is the older driver hard-wired to the Lucknow story. Poses can also be drawn from the CLI (`reelgen poses --bible ...`).

Review sheets: `work/my-story-design/design/*.png` and `work/my-story-design/characters/poses_<id>.png`. A seated pose must be visibly shorter than standing. Characters without legs skip the rig upgrade; if they may hold a prop, add `data-hand="x y"` (the palm point) to their `#arm-l` / `#arm-r` by hand.

**5. Make the parts.** The audio stage of two parts must not run at the same time (Freesound rate-limits, HTTP 429); once a part's audio is done, the rest of the parts can run in parallel:

```bash
.venv/bin/reelgen make --story my-story --part 1 --bible work/my-story-design/bible.json
```

```bash
.venv/bin/reelgen make --story my-story --part 2 --bible work/my-story-design/bible.json
```

```bash
.venv/bin/reelgen make --story my-story --part 3 --bible work/my-story-design/bible.json
```

Output: `out/my-story-p1.mp4` (and p2, p3). To try a slice first, add `--scenes p1s4,p1s5`; the job is then named `my-story-p1-p1s4-p1s5`.

## Where things go

- `out/<job>.mp4`: the final reel. With QA render rounds on (`qa_render_rounds`), draft MP4s of each reviewed round are kept as `out/<job>_qa<n>.mp4`.
- `work/<job>/`: every intermediate of a job (`select.json`, `audio.wav`, `words.json`, `bible.json`, `plan.json`, `composition/`, `qa/`, `llm/`, `error.log`). Series jobs also have `part.json`, `voice/`, `sound/`, `sound.json`, `credits.txt`, `lines.json`. Every LLM prompt and response is logged in `work/<job>/llm/`.
- `work/<story>/script.json` and `script.md`: the approved script.
- `work/<design-job>/`: bible, design kit drawings and review sheets, reused by all parts.

Credits: Freesound clips under CC BY need attribution. Each part writes `work/<job>/credits.txt`; paste it in the video description.

## Redo a stage

Every stage caches its output in `work/<job>/` and is skipped if it exists. Stages in order: `select, audio, words, bible, plan, compose, qa, render`. Redo from one onward:

```bash
.venv/bin/reelgen make --story my-story --part 1 --bible work/my-story-design/bible.json --job my-story-p1 --from-stage compose
```

Cut-mode equivalent: `reelgen make --video ... --transcript ... --start 00:04:12 --duration 30 --job <id> --from-stage plan`. Use `--auto` instead of `--start` to let Claude pick the best segment. `--model haiku|sonnet|opus|<id>` overrides the model for a whole job (handy for cheap trial runs). Run `reelgen make --help` for the full list.

## Costs and runtimes

Rough, per part: about $2.5 to $4 of Claude calls (plan, compose, QA), about 700 ElevenLabs characters, a few Freesound downloads (free). The design kit costs about $2 to $3 per story. A part takes roughly 10 to 15 minutes end to end, mostly LLM calls and the render. Models: `claude-opus-5-5` for bible/design/planning/compose, `claude-sonnet-5-5` elsewhere (see the `model_*` keys in `config.yaml`). Voice is ElevenLabs `eleven_v4`, sped up after synthesis by `voice_tempo` (1.3) because v4 ignores the speed setting.

## Repo map

- `reelgen/`: the Python package. `cli.py` (commands: `doctor`, `make`, `script`, `hooks`, `polish`, `poses`, `hello`), `pipeline.py` (runs the stages), `job.py` (job state, paths, stage list), `config.py`, `llm.py` (Anthropic wrapper, logging), `render.py` (the only module that talks to HyperFrames), `composer.py` (deterministic composition shell), `staging.py` (positions/framing fixes), `scriptgen.py` (script mode), `voice.py` / `sound.py` (ElevenLabs TTS, Freesound), `design.py` / `poses.py` / `svgkit.py` (design kit), `captions.py`, `costs.py`.
- `reelgen/stages/`: `s1_select` to `s8_render` (cut mode) plus `series_part`, `series_audio`, `series_words` (series-mode replacements for select/audio/words).
- `prompts/`: one `.md` prompt per LLM step. Prompts live here, never inline in Python.
- `assets/`: `kit/kit.js` (runtime animation kit), `fonts/` (local fonts, no network fonts), `vendor/` (GSAP), `textures/`.
- `docs/`: `series-mode.md`, `compose-kit.md`, `hyperframes-notes.md`.
- `scripts/`: helpers (see below).
- `tests/`: pytest suite.
- `.claude/skills/`: the vendored HyperFrames and GSAP agent skills; `render.py` launches the pinned HyperFrames CLI through the launcher in there.
- `input/`, `work/`, `out/`: git-ignored; your media, per-job intermediates and final MP4s.
- `config.yaml`: models, fps/resolution, durations, QA, voice and script knobs. `.env.example` lists the API key names.

Helper scripts (all run as `.venv/bin/python scripts/<name>.py`):

- `new_story_bible.py`: step 2 above, a new story's bible (calls Claude).
- `design_from_spec.py`: step 4 above, the design kit from a spec JSON (calls Claude).
- `design_kit.py`: the older design-kit driver, hard-wired to the Lucknow story (calls Claude).
- `make_test_clip.py`: builds a synthetic Hindi test video + `.srt` with macOS `say` (no API).
- `voice_part.py`: voice and sound for one part (calls ElevenLabs and Freesound).
- `preview_parts.py`: live preview snapshots while S6 compose is still running.
- `render_iterations.py`: re-assembles and renders every compose round of a job for comparison.

## Troubleshooting and gotchas

- **QA says "NOT clean"**: it often measures caption brightness on frames rendered without the caption scrim. Look at the frames in `work/<job>/qa/` yourself before reacting.
- **Freesound HTTP 429**: two parts choosing sounds at once hit the rate limit. Run the audio stage of parts one after another.
- **Legless characters holding props** need `data-hand="x y"` on `#arm-l` / `#arm-r`.
- **Resume after interruption**: the message prints the exact `reelgen make --job <id> --from-stage <stage>` to run.
- **Failed stage**: the error names a hint and writes the traceback to `work/<job>/error.log`; add `--verbose` to print it.
- **Debugging model output**: read `work/<job>/llm/`.
- **HyperFrames**: the CLI version is pinned (`hyperframes_cli_version`) and telemetry is off. Never run its `share`, `publish` or `cloud` commands (they upload the project).
- **Prove the renderer works without any API**: `reelgen hello --job <job>` builds a hand-written composition from an existing job's `audio.wav`, `envelope.json`, `words.json` and `select.json`.

## More docs

- [AGENTS.md](AGENTS.md): guide for coding agents (rules, where to change what).
- [CLAUDE.md](CLAUDE.md): original spec, stages S1 to S8, house style; its "Decided ..." notes record later changes.
- [docs/series-mode.md](docs/series-mode.md): series-mode contract and the new-story steps.
- [docs/compose-kit.md](docs/compose-kit.md): the composition contract between the deterministic kit and the model-written creative layer.
- [docs/hyperframes-notes.md](docs/hyperframes-notes.md): renderer notes.
