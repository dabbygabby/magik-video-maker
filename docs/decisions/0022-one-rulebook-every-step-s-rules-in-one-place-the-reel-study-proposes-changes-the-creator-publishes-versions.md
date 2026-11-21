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
