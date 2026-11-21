# Retention rules: how they stay current

The studio's **Retention check** (right after Hooks and CTA, before anything is drawn or voiced) tests every part of a script against rules learned from
the channel's own retention curves. The rules are data, not code: `rules/retention.json`. Every check reads the
file fresh, so an edit applies to the next check without a restart.

## What lives where

| Piece | File | Changes when |
|---|---|---|
| Rules: thresholds, regex patterns, pass/fail or warn, confidence, the evidence ("why") and how a rewrite should fix it | `rules/retention.json` | new data says so (most updates) |
| The questions Claude answers about a part (is line two a proof, what kind of hook, which line names the tool) | `rules/retention.json` → `labels` | a rule needs a new judgement |
| What the curves showed, as told to Claude | `rules/retention.json` → `summary` | with every update |
| Check kinds (`beat_after_hook`, `label`, `no_patterns_before`, `length_range`, `label_line_outside`, `max_beat_length`, `last_body_beat`, `no_beat_after`, `max_beat_gap`) | `reelgen/retention.py` → `KINDS` | only when a rule needs a new *kind* of test |
| Prompt wording around the rules | `prompts/studio_retention.md` | rarely |
| Pacing used to estimate line times before the voice exists | `config.yaml` → `voice_wps`, `voice_*_gap`, `voice_lead_in`, `voice_tail` | when the voice or tempo changes (re-measure on a voiced part: words ÷ seconds). Words are counted as spoken (`spoken_words` in `reelgen/retention.py`): numbers and ₹ amounts in the Hindi reading (₹5,996 = 6 words), acronyms letter by letter (UPI = 1.8). |
| Raw curves and analysis | `performance/curves/<date>/` (local, gitignored) | every new recording |

Every check saves the rules version it used in `work/<story>/retention.json` (`rules_version`), so a posted reel can
later be traced back to the rules it was made under.

## Updating the rules after new data

1. **Record the curves.** Screen-record the Instagram app's reel insights (and YouTube Studio's audience-retention
   graphs), then digitise them like `performance/curves/2026-11-20/` (frames → traced curves checked with overlays →
   `curves.json`, joined with each reel's timeline).
2. **Re-test every rule** on all reels gathered so far, not only the new ones: for each rule, compare the reels
   that pass with the reels that break it (retention at 3 s, at 10 s, at the ask, skip rate). Note how many reels back
   each rule; with fewer than ~5 on each side, keep it `low` confidence and `warn`.
3. **Edit `rules/retention.json`:** adjust thresholds, patterns, `broken` and `confidence`; rewrite `why` with the new
   numbers; add or disable rules (`"enabled": false` keeps a rule on record without testing it); update `summary`.
   Bump `version`, set `updated` and `source`, and add a `history` line saying what changed and why.
4. **Run the tests** (`python3 -m pytest -q tests/test_retention_rules.py`): the file must load, every kind must
   exist and every label a rule names must be defined.
5. **Check a known story** in the studio (Retention check → Run again) and read the verdicts and rewrites before
   relying on the new version.

A rule that needs a new kind of test (say, something about the shot list once the storyboard exists) needs a new
function in `KINDS` and a test; everything else is a data edit.

## Version history

See `history` in `rules/retention.json`. Version 1 (20 Nov 2026) came from the Instagram curves of 9 reels: They
Did It 1–3, Build It Bin It 1–3 and Ramp 1–3.
