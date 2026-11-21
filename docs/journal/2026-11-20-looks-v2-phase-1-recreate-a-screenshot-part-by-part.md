Looks v2 phase 1, built and then reworked the same day on two real designs.

- Recreate-a-screenshot loop: analyse (ten layers, absent list, Google Fonts families) → measure on a gridded reference
  (measurements, overlays, parts) → whole round → close-up rounds per part with the rest frozen → critique with a
  checklist. `reelgen/studio/look_recreate.py`, `look_measure.py`, `reelgen/fonts.py`, six prompts
  `prompts/studio_look_*.md`. See docs/studio-changes.md › New story › Looks v2 for what each fix answered.
- Verified on "In a nutshell" (flat violet explainer; face 5.5 → 8.6 in close-up) and "Paper editorial" (cream paper,
  halftone, serif italic; five fonts fetched, round 1 already close).
- Found by running, not by tests: Pillow missing in the studio's venv (tests ran under pyenv); the Next.js proxy's
  10 MB body cap (500 on upload); a prop's pass painting a background-coloured patch; the body and the backdrop being
  nobody's part; a stand-in drifting back to the real person; a note losing to the critic's score.
- Tests must run in `.venv` (`.venv/bin/python -m pytest -q tests/`): 690 pass. A test reached Google Fonts once
  before the fixture faked the installer.

friction: The skill's discuss-first gate fit well (two rounds of questions before each build). Friction: the skill assumes docker + Postgres and one test command; this project's studio runs from .venv while my shell's python3 is pyenv, so 'tests pass' was true in the wrong environment until a real run failed. A line in the skill about confirming the interpreter the app actually runs under would have caught it.
