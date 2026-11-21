## Context

ReelGen's rules were scattered: written into 7+ prompts, as numbers in config.yaml, as checks in code, and as the
retention rules in rules/retention.json. The reel study's playbook (decision 0019) sat on top as an extra paragraph in
the script, hooks and storyboard prompts, with "our rules win where they clash", so the study could add lessons but
never change or retire one of ReelGen's rules; 11 lessons sat switched off as clashes and 22 as "already covered".
On 21 Nov 2026 the creator asked for the study to cover every part of a reel (script, pacing, sound design, movement,
what to say, how and when) and to reach every step: "I do not want 2 different story writers or separate rules, this
is one place that impacts the rules with learnings."

Agreed in a question-by-question discussion (21 Nov 2026):
1. **One rulebook.** Every rule any step follows lives in one place, tagged with the steps it steers and where it
   came from; the reel study proposes adding, changing or retiring rules there; prompts and checks read only from it.
2. **Claude suggests, the creator approves.** Nothing reaches the steps until the creator publishes a version.
3. **Stronger evidence wins** when the study disagrees with a rule from the channel's own numbers (number of reels
   and creators against the posts behind the old rule); the creator still approves.
4. **The study learns more:** sound design, voice delivery, movement, captions and text (measured on this Mac or read
   from the screenshots it already takes).
5. **All reels count, tagged by kind** (format, production, language). ReelGen is a general system: never design
   around today's animated Hinglish story parts.
6. **A reel picks its kind** on the New story form, Claude suggesting one from the source.
7. **The creator's own posted reels**, hits and flops, feed the same study, each recording the rulebook version that
   made it.
8. **Old stories:** a step made with an older rulebook says so and offers to regenerate; nothing updates by itself.
9. **A broken rule** shows its check and offers fixes the creator picks (like the Retention step).
10. **A top-level Rules page**; Script improvements and Write a script fold into it; the study game's "Rulebook" is
    shown as "Beliefs".
11. **The creator's own rules** are marked "your decision"; the study may still propose a change, said plainly.
12. **One script writer** (the reel study compares rulebook versions with ReelGen's own writer).
13. **Build order:** (1) the rulebook and Rules page with every step's current rules moved in unchanged, (2) reel kind,
    (3) the study proposes changes, (4) the new study measures, (5) the creator's own reels as evidence.

## Decision (stage 1, built 21 Nov 2026)

- `reelgen/rulebook.py`, data in `rules/rulebook/` (`v<N>.json` published and never edited, `draft.json` the working
  copy, both in git). A rule: `id` (`<step>.<slug>`), `title`, `source` (creator | channel_data | research |
  reel_study), `evidence`, `kinds` (empty = every kind; stage 2), `status` (active | retired), `placements`
  (`{section, order, text}`: prompt text), `settings` (`{key, value, step, label, unit}`: numbers the code reads from
  the config), `check` (`engine: retention` today), `history`.
- **Prompts are templates.** The rule text of `s0_script`, `s0_hooks`, `s5_plan_script`, `s6_compose`, `s6_shot`,
  `studio_retention` and `studio_sound_plan` moved into the rulebook; each prompt keeps `{{rules:<section>}}` slots
  that `LLM.render_prompt` fills (before the prompt's own variables) with the section's active rules in order, joined
  by the section's joiner. Rulebook v1 rebuilds every one of them character for character
  (`tests/test_rulebook.py` against `tests/fixtures/before_rulebook/`).
- **Rule numbers** (part length, word budget, scenes, turn spacing, proof, vote ask, turn hits, shot length, voice
  speed and pauses: 19 keys) left config.yaml; `load_config` merges the newest version's settings in.
- **Retention rules** R1-R11 are rules with a retention check; `rules/retention.json` is gone and
  `retention.load_rules()` rebuilds the same data from the rulebook (`rulebook.retention`).
- v1: 94 rules (79 with prompt text in 22 sections, 11 retention checks, 19 settings in 13 rules), sources from the
  decisions in CLAUDE.md and the docs.
- **Steps record the version** they used: `rulebook_version` in script.json (and `hooks_rulebook_version`),
  plan.json, the retention result, the sound plan and compose.json.
- **Rules page** (`/rules`, top-level in the sidebar; API `/api/rules`, `reelgen/studio/rules.py`): every rule by
  step (prompt text by section, numbers, checks), its source and evidence; edit, add, retire, restore; discard or
  publish the draft (publishing stamps each changed rule's history); show a step's prompt filled with the draft. The
  published playbook shows read-only next to the steps it reaches until stage 3.

## Consequences

- One place to read and change what every step does; a prompt edit that changes scaffolding must update its fixture.
- Not in the rulebook yet (later stages): rules held in code (`{{language_rules}}` and other language wording in
  `reelgen/language.py`, `{{motion_rules}}`, staging and face-first limits, caption chunking), the bible, cast and
  look prompts, QA, and the CLI-only condense/flow prompts. The playbook stays its own layer until stage 3.
- `scripts/rulebook_migrate_check.py` checks a future prompt's move the same way (template + fragment == git HEAD).

## Stage 2 (built 21 Nov 2026): the kind of reel

- A reel's kind is `{format, production, language}` with the reel study's names (`rulebook.FORMATS`, `PRODUCTIONS`;
  languages hinglish, english, hindi). A rule's `kinds` lists the values it is tied to per part; empty = every value.
  `rulebook.applies` / `active(book, kind)` pick the rules for a kind; prompts (`expand`), numbers (`settings`, the
  rule tied to more of the kind wins) and retention checks (`retention`) all follow it.
- The kind travels in the config: `cfg["reel_kind"]`. The command line uses config.yaml's `reel_kind` (story,
  animation, hinglish); a studio story's steps get `rulebook.for_kind(cfg, stories.reel_kind(raw))` in
  `story_steps.run_story_step`, and `LLM.render_prompt` fills the rule slots for `self.cfg["reel_kind"]`. Steps record
  `reel_kind` next to `rulebook_version`.
- Stories: `raw["kind"] = {format, production}` (language stays `raw["language"]`); stories made before default to
  story / animation. The New story form picks the format, pre-filled by Claude from the source
  (`POST /api/stories/suggest-kind`, prompt `studio_kind_suggest`, `reelgen/studio/story_kind.py`); production is
  animation only for now (the others show as "not yet"). The story header changes it later (`PUT
  /api/stories/{id}/kind`); after the script exists that marks the script and the later steps out of date.
- Rules page: "Only: …" badges, an "Applies to" block in the edit sheet, and a "Kind of reel" filter that lists the
  rules for one kind and shows the prompt as that kind would get it.
- The creator's call (21 Nov): today's rules keep applying to every kind; only clearly kind-bound ones are tagged, as a
  draft the creator reviews and publishes. Claude's draft ties 32 rules to animation (the animation prompts' rules and
  the storyboard's drawn-character, staging and camera rules, and the shot-length numbers) and one ("adapt the story
  freely") to the story format; scenes, lines and "no intros, flashbacks or recaps" stay general.

## Stage 3 (built 21 Nov 2026): the reel study proposes, the creator approves

Agreed with the creator (21 Nov): the study's proven rules, patterns, confirmed beliefs and measured numbers become
proposals (techniques and hypotheses stay ideas until they prove themselves); proposals are made after each research
pass and on a button; Claude drafts each change in full; the published playbook v1 lessons move in as rules; trials run
on demand; a rejected lesson comes back only when its evidence grows.

- **The 10 published lessons are rules** (`study.<lesson>`, source reel_study), published as rulebook **v2**. The
  script, hooks and storyboard prompts lost `{{playbook}}`; each has sections `<prompt>.study-proven / -patterns /
  -findings / -numbers / -testing` whose heading (`header`) shows only when the section has rules for the reel. Every
  lesson's wording is unchanged; the old closing line ("where an item clashes with the rules above, the rules above
  win") is gone, and the script and hooks prompts now cite the 38-reel picture numbers instead of the 3-reel Hinglish
  rows. The four measured lessons carry `check: {engine: "measure", measure, pass, row}`; `reelgen/rule_checks.py`
  evaluates them (Retention: script numbers; Storyboard: faces; Animation: picture changes on the frames), replacing
  the playbook's own checks.
- **Proposals** (`reelgen/studio/proposals.py`, prompt `studio_rule_proposals`, state `rules/rulebook/proposals.json`
  in git): one Claude call judges the pending lessons against the draft and returns, per lesson, add / change /
  retire / covered / no_step with the full rule text, section, kinds, numbers (only keys the code reads) and measured
  check, a recommendation (stronger evidence wins; tie a lesson to the kinds it was seen in instead of fighting a
  general rule) and a plain why. Code checks every answer (targets, sections, kinds, keys, measures, one item per
  asked lesson). Approving applies it to the draft (`apply`); a changed rule becomes source reel_study with its old
  source kept in the evidence; "overturns your decision" is flagged for the creator's own rules. Decisions are kept
  per lesson with its support (read from the evidence: reels, checks or wins+losses); a rejected lesson returns at
  1.5x its support and at least 5 more, saying so; an approved one returns only if the study rewrites it.
- **When:** `GET /api/rules` and `/api/rules/proposals` start a run when the study's `playbook.json` version (one per
  research pass) differs from the last one judged; a failed run waits for the next pass or the button.
- **Try on a story** (task `rules_trial`): writes the story as one part with the published rulebook and with the
  ticked proposals applied (`rulebook.for_kind(cfg, kind, book)` → `cfg["rulebook"]`, read by `render_prompt`), then
  the retention checks and the study's script numbers for each side.
- **Retired:** the Script improvements page (its draft, marks and trials) and the reel study's Write a script page;
  `reelgen/playbook.py` only reads the study's export now.
- First run (21 Nov, 41 lessons): 10 proposals (e.g. a fast talking pace for English explaining reels only, skit timing
  and endings, list items that run straight on, the payoff at about 80% as a check; Claude recommends keeping ~40 s
  parts against the study's 63 s because the creator's own curves are stronger), 29 already covered, 2 no step.

## Stage 4 (built 21 Nov 2026): the study hears, sees movement and reads captions

Agreed with the creator (21 Nov): re-download the reels studied so far once and measure them; from now on keep each
reel's audio and a small low-resolution video; name sounds with Google's free YAMNet model (downloaded with the
creator's approval: the official TFLite file from storage.googleapis.com, its class map from tensorflow/models, and the
ai-edge-litert 2.4.0 runtime from PyPI); move the numbers still fixed in code into the rulebook.

- **Engine** (examples/reel-study/game): `media.py` measures, locally and free, a reel's sound (speech, silence and
  music shares, music under the voice, music level, sound effects with YAMNet names, hits on turns), voice (loudness
  and pitch per word, ranges, emphasised words, speed by third, pauses, the pause before the payoff) and movement
  (6 fps phase correlation: cuts, zooms, pans, camera-move share) into `runs/<reel>/media.json`; `captions.py` reads
  caption position, size, words at once, case, highlight and outline from ~8 frames (one Claude call) into
  `captions.json`. Both run as the `media` stage of every new reel; `cleanup_job` keeps `media/audio.wav` and a 360 px
  12 fps `media/small.mp4` (ignored by git; the JSON files are tracked). `backfill.py` re-downloads the older reels
  once. Numbers N15-N30 join the export (except N18 sound effects per 10 s and N19 turns with a hit: effects under
  speech are found only ~1 in 6 times, ~40% precision, so they stay out of lessons until detection improves), and
  research passes read each reel's media and captions.
- **Calibration** on 5 rendered ReelGen reels whose plans give the truth: cuts 85-100% found; zoom counts within ±0.8
  per 10 s on 3 of 5; false pans mostly gone; effects as above.
- **ReelGen measures its own reels** the same way (`rule_checks.measure_audio` imports the engine's media module;
  skipped when it can't load): Voices writes `voice_measure.json` (pitch and loudness range, emphasis, pause before the
  payoff), Sound writes `sound_measure.json` (music shares and level, effects, hits on turns), Animation adds caption
  words, band and letter height; their steps show the study's checks as advice. New `rulebook.MEASURES` entries.
- **Code numbers into the rulebook**: 74 settings in three rules (`animation.caption-style` 21, `sound.mix-levels` 19,
  `animation.motion-timing` 34) with today's values; the code reads them from the config (kit.js through
  `REEL.settings`, only values that differ from the defaults are sent, so a default page is byte-identical). Left in
  code: colours from the look's palette, the hook/CTA card and HUD timings, idle sways, legacy fades.

## Script quality pass (built 22 Nov 2026)

After the creator's test ("the script quality sucks, does not make any sense"), agreed question by question:
- **Per-story length** (`raw["length_s"]`, presets 30/45/60/90 s, Claude suggests it with the format; changeable in
  the header; a redo note that names a length sets it). `reelgen/story_length.scale` scales the word budget, scenes and
  part_words_max from the rulebook's 40 s baseline; Retention's R6 scales too.
- **Rule strengths**: a rule is `must` (a hard check that sends a script back), `should` (guidance; the prompt adds
  "a clear story that makes sense comes first") or `idea` (optional). Missing = must, so old versions behave as
  before. Each check in the script and hooks validators names its rule; only must failures are sent back, the rest
  become `advice` in script.json. Claude's suggested split is a draft for the creator: must = length and word budget,
  scenes and lines, one-claim hook, reveal last, the send test, the fields later steps need, hooks and CTA basics;
  should = proof by word 12, the turn chain, context only inside a conflict, tracked lists, the study's lessons, the
  channel-number hints; idea = the unproven "act the problem out first".
- **Story editor** (`reelgen/story_editor.py`, prompt `studio_story_editor`): every script is read like a viewer (makes
  sense, no contradictions, one arc, cause and effect, every line earns its place, the ending pays off the hook, would
  post; 1-5 each); it passes when every score is at least 3 and the first two at least 4; otherwise the writer rewrites
  from the editor's notes (`editor_rounds`, 2) before the creator sees it; the best version is kept and the verdict is
  shown on the Script step.
- **Outline first for briefs**: a new step `outline` between bible and script (skipped for transcripts) writes 3 angles;
  the creator picks or edits one, and the script is written from it.
- The script writer and the editor run at high effort (config `script_effort`, `editor_effort`).
- **Test set** (`scripts/script_bench.py`): two winning reels from the study (with the original creator's words), one
  of the creator's transcripts and the test brief, each written the old way and the new way and scored by the same
  editor; the creator judges "would I post this?".
