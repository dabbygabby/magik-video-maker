# Studio changes to make

Changes the creator asked for while testing the studio page by page (from 20 Nov 2026, on the "₹1 Free Trial" story).
Each one is done later, in one go per page, unless it is marked done. Newest at the bottom of each page.

**Order (decided 20 Nov):** pass 0, the bug and check fixes (timing estimate, null origins, placeholders, the text
rule); then design languages; then a new story page by page, building each page's small and medium changes as we reach
it; then the big tracks (rig, predicted curve, recording upload).

## Test of 22 Nov 2026 (rulebook v4, story "Sitting on a desk") — fix after the test, no changes during it

- [x] **A rewrite note can't change the length.** (done 22 Nov: per-story length, a note that names a length sets it) The creator asked the Script redo for "a longer scene like something
  in the 60 second range"; the rewrite came back at 76 words, about 32 s (5 scenes). Cause: the length is a global
  rulebook number, not a per-story choice: `script.word-budget` (60-76 words) and `script.part-length` (part_seconds
  40, part_words_max 100 after hooks) go into the prompt as hard limits and the script check rejects any script outside
  60-76 words, so the writer must ignore the note's 60 s. Retention's R6 (30-36 s) would also flag a 60 s part. To fix:
  a per-story length (like language and kind: chosen on New story and changeable from the header, e.g. 30 / 40 / 60 /
  90 s) that scales the word budget, scenes, part_words_max and R6 for that story (a story-level override on top of the
  rulebook numbers), and/or let a redo note that names a length set it. Decide which with the creator.
- [x] **The script doesn't make sense.** (first pass done 22 Nov: rule strengths, story editor, outline for briefs, test set) The creator: "the script quality sucks, does not make any sense". The rewrite
  (brief: a coder who codes with Claude while smoking up; note: he creates something awesome because his mind is free)
  reads as a checklist of rules, not a story:
  - **Broken logic:** line 2 says he found the missing semicolon on line 58, line 3 asks the AI why there's an error,
    the AI answers "semicolon missing", and the reveal is that the semicolon is still missing.
  - **Fragments forced by turn words:** 7 of 11 lines are tagged `turn` ("Isliye poocha, error kyun?", "Lekin lamba
    kash, dimaag free.", "Magar 2 ghante mein..."), so lines are clipped to open with lekin / isliye / tabhi.
  - **Numbers for their own sake:** "47" tabs, "4 ghante, 1,206 lines", "2,847 students" (likely pushed by v4's new
    exact-numbers rule P13 and the proof-within-12-words rule).
  - **No room:** everything (hook, proof by word 12, a turn every ~22 words, reveal last, send test, exact numbers)
    has to fit 76 words; the note's "60 s" was refused by the word cap, so the story got squeezed.
  - **Thin source:** a one-line brief gives no story to adapt; the writer invents and patches.
  Look at after the test: how the rules interact in a short part (too many hard rules at once; which are must-haves and
  which are nice-to-haves), the per-story length above, a "does this make sense as a story" read by Claude before the
  script is shown (cause and effect, nothing contradicts, one clear arc), and whether P13 should be softened.
- [ ] **Order after the script pass (decided 22 Nov):** five hooks first, then the script refinement for invented
  facts and side stories (They Did It drifted into an Excel story with rupee figures not in the source; likely pushed
  by the exact-numbers rule; judge over several tries per story, single tries swing ±2 points).
- [x] **Built 22 Nov (five hooks):** the Hooks step writes five variants (pain, number, question, surprise, claim; rule
  `hooks.five-angles`, in the rules draft until published) and the creator picks the main; the Animation step makes each
  other variant on request (`work/<story>-p<N>-h<i>/`: the new opening voiced, re-timed, its shots re-planned and
  animated, every later shot reused from the main shifted in time by `REEL.shift`) and renders any of them to MP4.
  Real test on a copy of Sitting on a desk (the surprise hook): 2 opening shots written, 11 reused, 0 fix rounds,
  4 min 14 s to make and 24 s to render; the reused part matches the main frame for frame and the voice to 0 ms.
  The test found and fixed: a hook that replaces fewer first lines than the main now puts the replaced original
  line back (`variant_head`); fonts the renderer can't load are caught on the shot that names them
  (`composer.font_problems`); a check error that names no shot goes to the variant's new opening shots.
  Fixed the same day: shot writers are now told where the kit's cards sit and when (`kit_overlays`; rule
  `animation.shot-clear-of-cards`); the remade surprise video has nothing under its hook card. Still open: a hook that
  adds a line instead of replacing one makes that video longer (5 s here; within the word cap).
- [x] **22 Nov, after watching the hook video ("the entire script is terrible"): scripts that speak (ADR 0023).** The
  share ask came last, sentences were chopped ("no human speaks like that"), the script was stuffed with random
  information, and we had never studied how the study's reels talk. Measured: theirs 10-18 words a sentence with
  8-21% fragments (skits aside) and at most 7 written numbers a minute; ours 5-6 words, 23-64% fragments, 14-22 numbers
  a minute. Built: the writer, hooks step and editor read winning reels of the same kind word for word; whole-sentence
  and invented-number checks; turn chain, exact numbers, proof-by-word-12 and the "aur phir" ban loosened; Claude sets
  each part's length (20-120 s) unless the creator sets one; a retention plan per part (promise, value, pull, re-hooks);
  the send line mid-part with a silent end card. All in the rules draft until the creator publishes it.
- [x] **24 Nov: the writers' room (ADR 0024, docs/writers-room.md).** After mapping the old script flow ("the script
  writing still sucks, let us rethink this from scratch") and a by-hand trial (old script swiped at line 5, the room's
  watched to the end; creator: "meh, but way better"), one-part stories are written by the room: research, a winning
  reel's shape, three takes to pick, the cast from the take, the words alone, punch-up, viewer and editor judges with up
  to two rewrites, direction with the words locked. Tested on a varied set (reports/room-test.md) for the creator to
  rate. Next from the creator's ratings: what still reads "meh"; the room per part for series; sounding like the creator.
- [ ] **One video, five hooks (new mechanism).** The creator: make the same video with different hooks, ideally 5; the
  rest of the video stays the same, only the hook rotates, and each variant is generated one by one, reusing most of
  what is already made. Points to settle when building it:
  - **What changes per variant:** the opening lines (`opening`, `replace_first`), the hook card (`hook_text`), the
    first shot(s) of the storyboard, the voice for those lines, their captions, and the hit/music at the start.
  - **What is reused:** the script body, its voice (scene takes after the opening), the cast, sets and props, every
    storyboard shot and animated shot after the opening, the sound plan and the mix after the opening. The body's
    times shift by the difference in the opening's length (the re-timing code already moves a plan to new line times).
  - **Constraints:** each hook still has to pass the hook rules (one claim, card matches the line, proof by about word
    20, the [PROOF] line never replaced) and fit the part's length.
  - **In the studio:** the Hooks step proposes 5 different hooks (different angles: pain, number, question, ...), the
    creator picks which to make, and Animation renders each variant only where it differs; each variant is its own MP4
    (e.g. `<job>-hook2.mp4`), side by side to compare.
  - **Evidence later:** each posted variant records its hook, so stage 5 (the creator's own reels as evidence) can
    learn which kind of hook wins for this audience.
- [ ] **Voice advice can't be acted on.** The creator: there is no way to improve how the spoken voice should change;
  the Voices step only shows the suggestions. Today the reel study's voice checks (pitch range, loudness range,
  emphasised words per 10 s; pause before the payoff is still an open proposal) are advice only, and the only lever is
  "redo this scene" with a free-text delivery note (an audio tag + a new take) — nothing connects a failing check to a
  change. This also breaks the agreed design (ADR 0022: a broken rule shows its check AND offers fixes the creator picks,
  like Retention). To fix: each failing voice check proposes concrete fixes the creator ticks and applies — e.g. per-line
  `delivery` tags that add contrast (which lines to whisper, which to punch, which word to stress), a re-take of the
  flattest scenes with stronger direction, or the voice's settings (stability / style / speed) — then re-voices only
  what changed and re-measures. Same pattern later for the Sound (music level, hits) and Animation (picture changes,
  captions) checks, which are advice-only too.
- [ ] **Sound design shows no suggestions at all, and needs a redesign-with-notes.** The creator saw nothing on the
  Sound step. Why: the mix WAS measured (`work/sitting-on-a-desk-p1/sound_measure.json`), but rulebook v4 has no rule
  with a sound check for this kind of reel — the three music proposals (N15-N17) were rejected and the effect numbers
  (N18/N19) are kept out until effects under speech are detected reliably — so there is nothing to compare against and
  the step stays silent. To fix, both:
  - **Suggestions always visible:** show the story's measured sound (music share, music under the voice, music level,
    effects and hits on turns, with their YAMNet names) next to what winning reels of the same kind do, even when no
    rule checks it yet (marked "for information"), plus the checks once rules exist.
  - **Redesign with notes:** a "Redo the sound design" with the creator's note and ticked suggestions (e.g. "music
    only under the tense stretch and the reveal", "a whoosh on every turn", "louder bed in the pauses"), which re-plans
    the hits and music (the sound plan call already takes a note), re-mixes, re-measures and shows before/after.
  Same two pieces for Voices (above) and later Animation.
- [ ] **Overall: the output quality is poor.** The creator's verdict on the whole test story. Context to remember:
  the rulebook work (stages 1-4) did not change the output on its own (v1 rebuilt the old prompts exactly; v4 added 12
  approved study rules), so this is mostly the quality the pipeline already had, made worse here by a one-line brief
  and the 40 s cap. Nothing in the pipeline judges the result the way a viewer would: QA (slice 8) is paused and no
  step asks "is this a good story / a good reel?". After the test, a quality pass, biggest lever first: (1) the script
  (the notes above: rule overload in a short part, no coherence read, per-story length, thin sources), (2) a
  viewer-style review gate on the script and on the finished reel, (3) then picture, voice and sound with the
  suggestion-and-redesign loops above. Measure each change on the same few stories (before/after with "Try on a story"
  and side-by-side renders) instead of judging by feel. **Decided 22 Nov: script first.**

## Every step

- [x] **Script improvements and Write a script retired** (21 Nov, ADR 0022): the study's lessons now arrive as proposals on the Rules page; Try on a story compares the current rules with ticked proposals.
- [x] **One rulebook, stage 4: the study hears and sees more** (21 Nov, done; ADR 0022). The reel study measures each
  reel's sound (music, effects named by YAMNet), voice (pitch, loudness, emphasis, pauses) and movement (cuts, zooms,
  pans) on this Mac and reads its captions from screenshots; it keeps each reel's audio and a small video; the 35
  older reels were downloaded again once and measured. Voices, Sound and Animation show the study's numbers for our
  own reels. 74 caption, mix and motion numbers moved from code into the rulebook draft (today's values).
- [x] **One rulebook, stage 3: the reel study proposes** (21 Nov, done; ADR 0022). The published playbook lessons are
  rules now (v2, same wording). After each research pass (or "Check for new proposals") Claude judges the study's
  lessons against the rulebook and writes each change in full on the Rules page's Proposals tab, with the evidence on
  both sides and a recommendation; approve (with edits) into the draft, reject (remembered), bring back; "Try on a
  story" writes one part with today's rules and with the ticked proposals, with the checks. First run: 10 proposals,
  29 lessons already covered, 2 for no step.
- [x] **One rulebook, stage 2: the kind of reel** (21 Nov, done; ADR 0022). A story picks its format on New story
  (Claude suggests one from the source; production is animation only for now) and can change it from the header; rules
  can be tied to formats, productions and languages, and each story's steps get only the rules for its kind. Rules page:
  "Only: …" badges, "Applies to" in the edit sheet, a "Kind of reel" filter. Claude's tagging draft (32 rules →
  animation, 1 → story) waits for the creator to review and publish as v2.
- [x] **One rulebook, stage 1** (21 Nov, done; ADR 0022). The creator: "I do not want 2 different story writers or
  separate rules, this is one place that impacts the rules with learnings." Every rule of the script, hooks,
  retention, storyboard, voices, sound and animation steps moved into `rules/rulebook/` unchanged (v1: 94 rules; the
  seven prompts rebuild character for character, the retention rules and the 19 rule numbers are identical). New
  top-level **Rules** page: rules by step with their source and evidence, edit / add / retire / restore, discard or
  publish a version, show a step's prompt as the draft would make it. Steps record `rulebook_version`. The study
  game's "Rulebook" shows as "Beliefs". Next: reel kind on New story, then the study proposing changes.

- [x] **New order** (20 Nov): source → bible → script → hooks → retention → cast → kit → storyboard → voices → sound →
  animation; Polish out of the flow; the storyboard planned on estimated timing and re-timed by Voices. ADR 0015.

## New story

- [ ] **Part length chosen when the story is made** (20 Nov). A target length per part (e.g. 50 s) set on the new-story
  form, saved on the story and used everywhere length is decided today from fixed config:
  - the script's word range (`script_words_min` / `script_words_max`, now 60-76 words ≈ 31 s) and the hooks step's
    cap (`part_words_max`, 100 words ≈ 40 s), worked out from the target at `voice_wps`;
  - the Script page's "too long / too short" check;
  - retention rule R6 (30-36 s from the curves): it should test against the story's own target, and still say what
    the curves showed (30-36 s kept the most viewers) so a longer target is a choice, not an accident.
  Found because a Script redo with the note "make it a bit longer, like 50s ish" came back at 72 words / 31 s: the
  config's word cap won over the note.
  **Decided:** one target per story on the new-story form, 20-60 s, default 35 s; changeable later on the story.

- [x] **New design languages** (20 Nov): a way to add looks beyond the two there are (`dark_storybook`,
  `cartoon_stage`). Today a look is three hand-made pieces: prose in `prompts/styles/<name>.md` (house style + sets),
  render tokens hard-coded in `reelgen/styles.py` (grain, vignette, dust, caption treatment) and a library entry
  `library/looks/<name>/` (style.json palette and sample frames). Library characters are tied to the look they were
  drawn in. To discuss: how a look is defined (words, reference images, both), which looks first, a sample sheet to
  approve, and whether library characters can be redrawn into a new look.
  **Decided:** made on Library → Looks ("New look"): a name, a description and reference screenshots, which Claude reads
  together to draft the look; SVG plus textures made by code (SVG/CSS patterns and filters: grain, halftone, paper,
  hatching), no image files; a sample sheet (one character, one set, one finished frame with captions and a sticker)
  to approve or redo with a note before the look is saved; library characters are redrawn into another look on
  demand, as a linked version of the same person.
  **Built (20 Nov), ADR 0016:** New look on Library → Looks (name, description, up to 6 screenshots) → a draft
  with a sample frame and sheet → Approve / Redo with a note / Delete. Textures paper, halftone, hatch, riso.
  Still to do: "Redraw in this story's look" when swapping a library character of another look on the Story bible page.
- [ ] **Looks v2: learn the look, not just its words** (20 Nov). The first real look ("In a nutshell", 5 screenshots)
  missed the essence: the references are huge close-up subjects cropped by the frame and sometimes tilted,
  distinctively built characters (long rounded faces, glossy eyes, heavy cel-shaded planes), big heavy rounded titles
  with one accent word, saturated radial glows and rim-lit silhouettes; the sample was our usual small full-body puppet
  in a wide room, recoloured. Root cause: a look only changes the words and colours handed to the drawing steps;
  framing, the character template, titles and shot grammar are hard-wired house style, and the drawing steps never see
  the screenshots. **Decided:**
  - a look sets the whole grammar: palette and shapes, the framing mix (close-ups, crops, tilts), how characters are
    built, title typography and effects; storyboard, drawings and animation all follow it;
  - learn by recreating: Claude picks the screenshot that shows most of the look, recreates it as SVG with up to 3
    compare-and-revise rounds (its render next to the original, critiqued and revised), the creator sees each round
    and approves it or adds a note for another round; then a kit is pulled out of the approved recreation (character
    construction example, background recipe, title style, effects, framing rules) and the sample is made with it;
  - characters: a look sets their construction and proportions, and characters also get a close-up (bust) drawing for
    close shots, still with blinking eyes and the three mouths;
  - titles: the look styles the hook card, the CTA card and stickers (captions keep their readable style);
  - budget: up to ~20 min per look, 3 rounds; more rounds on request with a note.
  Phases: (1) analyse + recreate loop + round-by-round approval; (2) kit extraction + sample with the kit (full body and
  bust, set, frame), judged next to the screenshots; (3) the pipeline uses the kit: drawings get the kit examples and
  screenshot crops as images, close-up drawings in close shots, the storyboard's framing mix and staging, look titles
  and effects in the animation.
  **Phase 1 built (20 Nov):** `reelgen/studio/look_recreate.py` + prompts `studio_look_analyse.md`,
  `studio_look_recreate.md`, `studio_look_critique.md`; routes `GET …/looks/{id}/recreation`, `POST …/recreate`,
  `POST …/recreation/approve`; the draft look's panel shows the rounds side by side with scores. First real run on
  "In a nutshell" (screenshot 5, the clown): 3 rounds in ~4 min, scored 7.1 → 7.4 → 7.4 ("close"), clearly the
  reference's framing, shading, light and title placement. Seen in that run, to fix next:
  - the title needs a rounded heavy display font (the critic asks for a Fredoka / Nunito Black style; we only have
    Poppins, Bricolage, Caveat), so letters crowd when fattened with a stroke;
  - rounds trade wins: round 3 fixed the balloon but brought back the crowded title that round 2 had fixed. Make the
    "keep" list binding (re-check kept layers after a revision, or revise only the groups the critique names);
  - the plateau at ~7.4 is structural (body too massive, mitten fingers, collar, expression): another round with a
    note, or a second pass that redraws only `#subject`.
  Pillow is now a declared dependency (the studio's environment didn't have it; the first run failed on the crop).
  **Phase 1 improved the same day** after the creator's verdict "the smile is sharp for this design; matching but
  still far". Zoomed in, the misses were: pointed tips where the look is round, upright and symmetric where it tilts,
  invented shading, simplified small parts. Causes: everything was drawn and judged at whole-picture size, screenshots
  were shrunk to 1600 px on upload, every round redrew the whole SVG, and the analysis had no line or attitude layer.
  Now: (1) screenshots kept at 2600 px; (2) analysis has ten layers (adds `line`, `attitude`), an `absent` list and
  the Google Fonts families the look needs; (3) a regions call on a gridded reference returns measurements in canvas
  units, the app-interface boxes and 3-5 parts; (4) the canvas has the reference's own aspect (no stretch); (5) round 1
  lays out the whole picture, later rounds refine each part in a 1400 px close-up while the rest is frozen
  (`look_measure.py`: grid, crops, difference map, colour shares; SVG splice by group id); (6) the critic answers a
  seven-item checklist that caps the score; (7) `body` and `backdrop` are always parts, so the silhouette and the
  glow can be refined; (8) large background-coloured patches are rejected in code; (9) stand-ins for real people,
  photos, logos and brand names; (10) a creator's note outranks the critic's score (`NOTE_SLACK`); (11) fonts are
  installed on demand from Google Fonts into `assets/fonts/google/` (`reelgen/fonts.py`), `pattern` is allowed for
  halftone. Results: "In a nutshell" (clown) face 5.5 → 8.6, hands 5.5 → 8.8, title 9.5, every layer 8-9.5 after six
  rounds; first run 12.5 min. "Paper editorial" (3 screenshots, a very different design: cream paper, halftone
  shadows, serif italic accent, phone mock-up, taped card, sticker presenter): round 1 already close with five fonts
  fetched; phone 8.8, card 8.5, title 9.0 after six rounds; first run 17 min.
  Still open: the whole-picture score sits at 7-7.5 because one checklist item usually fails (proportions) and a
  stand-in's face is scored against the real one (face stuck at 6.3-6.8: score stand-in parts on construction only,
  or leave them out of the overall); a logo stand-in drifted back to the original's shape in one round (rule
  tightened, not yet re-verified; an analysis made before the rule lists the logo's shape in `must_capture`);
  the body dropped 7.0 → 6.4 when a noted version was adopted (the slack is 1.5); close-up scores are noisy by about
  ±0.5 between identical drawings.

- [ ] **Looks v3: trace and compute, don't eyeball** (20 Nov, decided after the creator's verdict on v2: "close, but
  a ton of design bias; the second design is not close; you can't translate artist-level design details"). The
  presenter crops proved it: the original is a smooth three-quarter vector portrait, all our rounds were the same
  generic round-headed cartoon. Research the same day (four threads, memos summarised in the session): frontier models
  writing SVG from an image are known to be weak beyond simple shapes (WildSVG 2026), refine loops plateau after about
  three rounds, model judges are noisy; the working recipes separate *seeing* (segment + trace: vtracer, the artist's
  real curves) from *drawing new art* (image models with style references), and score with measured metrics and
  pairwise picks. **Decided with the creator:**
  - **No image-generation models at all** (also no AI 3D generators). Reels stay fully code-built.
  - **Allowed:** a classical tracing tool; analysis-only AI, specifically **Jev image through the creator's TypeSafe
    key** (Box questions to find parts, Choice / Noul / Score as a calibrated judge; images 280-1568 px; TypeSafe marks
    image support as not production-ready).
  - **New drawings always adapt traced parts**: a new character is built on the artist's real construction. The
    project rule stays: a new character is a new person (never the original character or a real likeness), logos and
    brand names stay stand-ins.
  - **Judging:** the creator picks in a line-up next to the references; Jev pre-filters the clearly worse candidates;
    measured checks (proportions, roundness, tones) are shown as facts, not scores.
  - **"2D that looks 3D":** the creator wants low-poly facets, isometric blocks and wireframe mesh (not the polygon
    poster). All three come from one method: Claude describes 3D geometry, code computes facets, angles and shading
    and writes flat SVG. No 3D engine, no kits.
  - **First step: one experiment on the Paper editorial presenter** (the hardest case): trace it, group the shapes
    into parts with Jev image, adapt the traced parts into one new character, show original / traced / new side by
    side. Nothing in the studio changes until the creator says it is better.
  Needs: the TypeSafe key in `.env`; a clean frame of the presenter without the app interface over him (the phone
  screenshots have icons and counts on top of his cap and shoulder; desktop Instagram shows the video with the icons
  beside it); `vtracer` installed in the studio's environment.
  **Three experiments run the same day** (parallel sessions; everything in `experiments/looks_v3/`, each with a
  REPORT.md; shared helpers `jev.py`, `render_svg.py`):
  - `presenter/` (the 2D hard case): cleaned of the app icons using the three screenshots, traced (1,861 paths),
    tidied to 52 paths still made of the artist's shapes, then adapted into a new, animatable character (40 paths,
    none written fresh; tilt, blink and three mouths work). By eye it sits in the artist's construction where the old
    loop's result does not (`lineup.png`). Jev only half agrees (0.66 / 0.56 for ours against the old loop) because
    it rewards what is depicted; the control (tidied trace against old loop) scored 0.95 / 0.98. Left of the model's
    habits: stock ideas (a beanie, a moustache), a flatter face, eyes drifting generic. To automate: part masks
    instead of boxes, completing hidden layers (skin under glasses, beard, cap), a x6 pass for eyes and mouth, an
    edit recipe Claude writes and code runs, a parts library per look, several reference frames.
  - `trace/`: tracing is faithful for flat hard-edged art (2-3 % pixel difference) and fails on glow (bands),
    halftone, text under ~25 px and 3D renders (silhouettes and palette only). `color_precision` 8, medium detail,
    **cutout mode** (parts separate with 0.02 % change; stacked mode damages 7.4 %). Jev boxes are pointers, good for
    whole parts (one request for 12 parts, ~3,700 tokens), poor for overlapping parts and tiny interface items.
  - `lowpoly/` (the creator's `testbench.png`, a rendered low-poly night scene): rebuilt from geometry in code
    (11,366 triangles, 2,647 visible facets, 214 KB SVG, 27 ms per frame on a canvas). Same genre and palette
    (colour shares within 4 points; Jev same style 0.89) but not the same artist (Jev "same artist and polish" 0.44):
    the hero character is a simpler cousin, no bounce light or cast shadows, a crude fire. Turning, re-lighting and
    the wireframe / isometric versions come free from the same geometry. Sets, props and simple creatures would pass
    as the look; a human hero needs one carefully modelled character that is then reused.
  **Phase A built and run on both looks (20 Nov):** `reelgen/looktrace/` + the studio step
  `reelgen/studio/look_trace.py` (contract: `docs/looktrace.md`). Each screenshot is cleaned of the app interface,
  split into subjects (character, prop, type, background, photo) and each character and prop is traced into named
  parts. About 3.5 min per look.
  - Paper editorial (3 screenshots): presenter 51-53 shapes at 2.3-2.8 % difference; note card 3.4 %, voice pill
    2.8 %, caller card 2.3 %, phone 5.9 %, laptop 5.1 %; the phone behind the video inset 23.7 %.
  - In a nutshell (5 screenshots, `experiments/looks_v3/in_a_nutshell_trace_sheet.png`): faces, hats and whole
    visible shapes are the artist's own (wizard 61 shapes 7.8 %, girl 43 shapes 5.4 %), but the numbers are worse
    (clown 14 %, creature 17 %, gas tank 17 %, chicken 27 %) for two reasons, neither about shape quality:
    1. **things in front leave holes**: the clown lost the balloon and tank he held and has a paper-coloured hole
       there; the tank has a bite where his glove was; clouds cut into the creature's legs;
    2. **burned-in text is traced as blobs**: the headline on the chicken's chest, "teeth?" on the girl's dress.
  **Next three pieces, started in parallel sessions (20 Nov):** `text.py` (take text out before tracing, record it
  as type set in a matched Google Font), `complete.py` (know what was hidden, continue the subject's own shapes
  across it, never paper colour), `adapt.py` (phase B: new cast characters from traced parts by an edit recipe
  Claude writes and code runs, acting checks, a line-up to pick from). Then they are wired into the studio step.
  **All three came back (20 Nov).** Details: `docs/looktrace.md` and each `experiments/looks_v3/*/REPORT.md`.
  - `text.py`: lettering found in 16 of 16 blocks and repainted before tracing (on the chicken the damage where
    the headline sat went from 0.64 to 0.02); each block recorded with a Google Font picked by setting it (7 good,
    10 fair, 3 poor). **Wired into the studio step.**
  - `complete.py`: knows what stood in front, continues the subject's own shapes under it, flags a subject that
    was too hidden (the creature, the half-covered phone). Gas tank good; clown and chicken usable with visible
    guesses. **Wired into the studio step.**
  - `adapt.py`: 24 candidates from six briefs all pass the kit's checks; about 9 pass by eye
    (`experiments/looks_v3/adapt/all_lineups.png`). Finding: a look can only cast the kinds of people it has drawn;
    with one bearded man as the only donor, a woman or a child comes out as that man in a costume. No donor had
    usable arms or legs (busts). **Not wired into Cast**; waits for the creator's verdict and more people per look.
  **Both looks re-traced in the studio with the new stages (20 Nov, 5.5 min each, no errors).** Sheet:
  `experiments/looks_v3/in_a_nutshell_trace_sheet_v2.png`. In a nutshell: clown 14 % → 6.7 % (hole closed, flagged:
  35 % was behind the canister and balloon), shadow figure 17 % → 4.3 % (flagged: 41 % behind clouds), chicken
  27 % → 20 % (headline gone, no letter blobs), gas canister bite closed, wizard 7.8 % → 4.5 %. Paper editorial:
  the half-covered phone 24 % → 1.9 % (flagged: cut off); fonts picked: JetBrains Mono, Space Grotesk, Instrument
  Serif italic (good), the counter labels fair, one poor. The look's page shows "Lettering removed", a Type section
  (original beside the matched font), "x% was behind …", "Pick another screenshot" and Before / Completed.
  **New characters re-run on In a nutshell's cleaned drawings (20 Nov, creator: "check in a nutshell, there we
  already have a few images").** `experiments/looks_v3/adapt/in_a_nutshell_now.png` (before against after:
  `in_a_nutshell_before_after.png`). Built on the girl, the boy and the old man are convincing and the caption is
  gone from the clothes (Jev same artist 0.81-0.86, up from 0.75-0.81); the woman reads as a girl (child
  proportions). Built on the wizard: passable. Built on the clown: broken (his filled-in coat is a guess and his
  arms were posed around props). So this look can cast round-faced people like its girl today. Still missing for
  every candidate: a body below the chest and arms that move (all are the girl's seated bust). Fix made on the
  way: a re-trace now deletes the folders of subjects it no longer finds (they were being offered as characters).
  **Full bodies with bending arms (20 Nov, creator: "yes, add bodies"), started in the new-characters chat.**
  Keep what carries the likeness (the head the recipe builds, the neckline of the clothes, the artist's own hands
  where a look has them) and draw torso, arms, legs and shoes by code as flat shapes in the recipe's colours, in the
  cast contract, so `rig_convert` can turn the result into a jointed character. Proportions follow the brief's age
  and a per-look body spec (one Claude call that answers with numbers only). New module
  `reelgen/looktrace/body.py`, one entry point for Cast (`cast_character`), proof in `experiments/looks_v3/body/`.
  After that: connect it to the Cast step for stories whose look was learned by tracing.
  **Full bodies came back (20 Nov).** `reelgen/looktrace/body.py` (`cast_character(brief, look_dir, ...)` does
  recipes, busts, bodies, rig and checks in one call; 2 Claude calls per character, 1 more per look the first
  time). All 12 test figures pass the kit's validator, the Cast geometry check and the rig converter (rest
  difference 0.07-0.33 %). By eye: the In a nutshell boys pass, the woman passes at reel size (plain mustard
  kurta), the shopkeeper nearly; **Paper editorial does not** (a softly shaded head on flat tubes reads as two
  drawings). One figure was put into the real test story and gestures correctly
  (`experiments/looks_v3/body/in_story.png`). The first body numbers gave adults small heads (30 % of the
  height); the look's own notes say 40-45 %, so `library/looks/in_a_nutshell/trace/body.json` now has heads at
  40-44 % with narrower shoulders (first reading kept as `body_first_reading.json`; sheet
  `experiments/looks_v3/body/in_a_nutshell_big_heads.png`, earlier `overview_small_heads.png`). Where the code
  shows: limbs are one flat colour, the torso is a rounded box, hands are mittens. Asked of the rig by that chat,
  not done yet: a bigger cap on hand size, a hairline at the waist, "count" on wide bodies.
  **Not connected to Cast yet**: waits for the creator's look at the figures.
  **Connected to Cast, then switched off the same day (21 Nov).** Built: a per-look switch ("Build story
  characters from these drawings", `look.json` `cast_from_drawings`), the Cast step making three candidates per
  character through `body.cast_character`, a line-up to switch between them (`characters/<id>_lineup/`,
  `DrawingRef.pick`). A real two-character run worked in 117 s. **The creator's verdict on the figures: they look
  weird, "right in the middle of uncanny valley": the artist's parts are actual curves, ours are traced.** A zoom
  confirms it (`experiments/looks_v3/zoom_artist_vs_ours.png`): true circles became lumpy ones, the soft blush
  became hard-edged patches, borrowed and recoloured parts sit where the artist would never put them, and a
  code-drawn body sits under a traced head. The switch is off for every look; the code stays, unused.
  **Next: rethink how a style is copied** (proposal under discussion: use the screenshot only to measure, redraw
  every shape as the clean shape the artist would have used, prove it on one of the artist's own characters at
  full zoom, then learn the look's rules and build new characters from the rules, head and body the same way).
  **Proof run on the artist's girl (21 Nov, creator: "yes, run the proof").** New: `reelgen/looktrace/fit.py`
  (finds a region's real edge in the screenshot to a fraction of a pixel and fits the simplest clean shape: circle,
  ellipse, rounded rectangle, else a smooth curve with few points; 17 tests on made-up pictures: a circle's centre
  and radius come back within 0.05 px, also with 40 % of it hidden) and `experiments/looks_v3/clean/` (`redraw.py`,
  `tools.py`). Result on `r2-girl`: `experiments/looks_v3/clean/girl_clean_vs_traced.png`. 42 clean shapes
  (8 primitives, 34 curves; 5,607 numbers against the trace's 15,343 points), as close to the screenshot as the trace
  was (1.2 % mean difference on the figure against 1.1 %). The eyes are true circles and exact mirror images, the
  brows smooth curves of 8 points, the mouth a circle, the fringe has straight edges and sharp corners, the blush is
  soft again. Still wrong: the nose tip is ragged where it meets the mouth (a small faint shape), the thin tip of
  the gap in the fringe is stepped, the faded lower body is no better than the trace, and big outlines still take
  many points (hair 103). Lessons built in: scraps of antialiasing must not hide a real edge; where an edge is
  hidden or too faint, follow the tracer loosely instead of drawing a straight line through visible area; colours
  were never the problem (the tracer's fills are kept).
  **Creator: "yes, keep going" (21 Nov).** Fixed on the girl: the nose (a pill with a darker tip; the stray bit
  under it came from a long look across a soft edge picking up the mouth's edge, so a measured point far from the
  tracer's outline is now rejected) and the fringe tip (the tip of a thin spike is no longer measured). The wizard
  was redrawn the same way (`experiments/looks_v3/clean/girl_and_wizard_clean.png`): 49 clean shapes, crisp, but
  outlined details were filled in (the star on the hat, the "8" on the ball) because holes were ignored, and his
  screenshot is blurrier overall, so "soft on purpose" is now judged against each screenshot's usual edge width
  (4.6 px for the girl, 7.8 px for the wizard) instead of a fixed number.
  Running now: `reelgen/looktrace/redraw.py` (the experiment as a module, `redraw_subject(folder)` → `clean.json`,
  with holes kept), and in the new-characters chat the next step: the look's kit measured from the clean characters
  (`kit.json`) and a character maker that builds heads and bodies only from clean shapes, keeping the artist's
  facial layout and varying colours, hair, facial hair and clothes (`reelgen/looktrace/kit.py`). First test: it must
  be able to redraw the artist's own girl; then a boy, a woman and a shopkeeper for the creator to judge.
  **Both came back (21 Nov).** `reelgen/looktrace/redraw.py` (`redraw_subject`, holes kept: the star and the "8" are
  right again; `clean.json` written for the girl and the wizard). `reelgen/looktrace/kit.py` (`build_kit`,
  `make_character`; `library/looks/in_a_nutshell/trace/kit.json`): the maker rebuilds the artist's girl from the
  kit's numbers with every part overlapping 0.98 or better (`experiments/looks_v3/kit/reconstruction.png`; what the
  measuring found: her hair is a true circle, the jaw a half circle, the fringe one arc with a wedge cut out, ears
  circles, the mouth a circle with a band of teeth and a tongue). Nine new characters from three briefs
  (`experiments/looks_v3/kit/overview.png`), all clean shapes, all passing the kit's validator, the Cast check and the
  rig; one tried in the real test story and gesturing correctly (`in_story.png`). By eye 6 of 9 are good; the
  swept-back hairstyle fails (3 candidates). Known limits: every face is the girl's (she is the only one whose head
  could be measured, so an old man has a child's big round eyes); hair beyond hers, the moustache, glasses, cap and
  the closed and half-open mouths are code-made constructions in the same shapes; the body is a reading, since nobody
  in this look's screenshots is shown full-length. 3 Claude calls for the nine. **Not connected to Cast yet.**
  **Connected to Cast (21 Nov, creator: "yes, connect to Cast").** ADR 0018. The Cast step of a story whose look has
  the switch on now calls `kit.make_character` (three versions per character, the first that passes every check is
  used, the others stay to switch to). Tracing a look now also redraws its characters with clean shapes and builds
  `kit.json`; a look "can build characters" when the kit has a face. Checked for real: two characters through the
  Cast step in 35 s (1 Claude call each), all six versions passing with joints; on the Cast page of a scratch story
  (`work/casttest`, "Cast test (delete me)") the three versions show under each character and switching works. The
  switch is on for In a nutshell; Paper editorial has no kit yet (needs a re-trace, and probably has no measurable
  face). The look's page shows which faces it builds on and each character's clean redraw.
  **Creator could not pick In a nutshell for a story (21 Nov):** it was still a draft; approved it (it had its
  sample), so New story now offers it. Two gaps this exposed, fixed: an approved look's page hid its screenshots,
  traced characters and the build-characters switch (it now shows the traced section for any look that has one;
  "Approve traced parts" stays draft-only), and screenshots could only be given when a look was created (new:
  `POST /api/library/looks/{id}/refs`, `look_trace.add_refs`, an "Add screenshots" button; up to 12 per look; adding
  some starts a trace, which measures the look's rules again; an approved look can be traced again). When more
  subjects are found than the trace's cap, characters are now traced before props. Not exercised end to end in the
  browser: choosing files, shrinking them and the upload itself.

## Script

- [ ] **Direction cues in the script** (20 Nov): lines carry cues such as when a sound comes in, so later steps (sound,
  storyboard) follow the script instead of guessing.
  **Decided:** cue kinds: sound effect, music change (in, swell, drop, stop), pause / silence, camera and sticker;
  shown as editable chips under each line; cues are firm: Sound places every sound cue at its line, Voices leaves
  every pause, Storyboard follows camera and sticker cues, and Claude only adds things where there is no cue.
- [ ] **Fold Polish into the Script prompt** (20 Nov): the spoken-storytelling rules from `prompts/s0_flow.md`, so lines
  read as one flowing story told out loud. The creator's note on the first script: "the lines are very discontinuous,
  I like the vibe though".

- [x] **Script improvements: the reel-study playbook in the script step** (21 Nov, done; ADR 0019). New sidebar page
  *Script improvements*: refresh the playbook from examples/reel-study, Claude suggests a mark per item (fits / already
  in our rules / doesn't apply / clashes) with a reason, the creator switches items on and publishes a version
  (`rules/playbook/v<N>.json`). The script and hooks prompts use the newest version (`{{playbook}}`); the Script step
  shows "Written with playbook vN"; the Retention check adds the playbook's numbers as advice; "Try it on a story"
  writes one part with and without it side by side.
- [x] **Choose the story's language** (21 Nov, done; ADR 0020): Hinglish (default), English or Hindi on the New story
  form and in the story header (a later change marks the script and the steps after it out of date). The script,
  hooks and retention prompts and the script checks follow it; captions in Devanagari for Hindi; the narrator default
  per language from `narrator_voice_by_language`. Condense and Polish (CLI-only) stay Hinglish.
- [x] **The reel study's training inside the studio** (21 Nov, done; ADR 0021). The creator: "why can I not add reels
  here, why is that hidden in that other interface". New sidebar group *Reel study*: Reels (add Instagram links or
  upload a video, the queue, every reel played; a reel's page with its video, score, rounds, anatomy, creator advice
  and Instagram stats, Edit details, Refresh stats; a run's live progress), Rulebook (beliefs, each belief's history and
  checks, what goes with doing well), Playbook (patterns, numbers, techniques, testing, research passes, creator
  advice, reels wanted; research / anatomy / advice buttons), Write a script, and Script improvements (moved here).
  The engine stays in examples/reel-study; the old page on :4110 is retired. Each reel's anatomy, advice and Instagram
  stats now go into git.
- [x] **The playbook's picture lessons reach the storyboard** (21 Nov, done; ADR 0019 note). The creator: "is our
  grading game not taking notes on the script writing??" It is, on the picture too, but only the script and hooks
  writers got the playbook: 7 of v1's 10 items are about the picture. Now the storyboard planner gets the picture items
  (`playbook.prompt_text(step="storyboard")`: picture patterns and numbers, plus the items without an aspect; numbers
  from all reels, since picture pace does not depend on the language) and each plan records `playbook_version`. The
  Storyboard step checks faces (on screen most of the time, one in the first 3 s). Picture changes are measured on the
  real animation, one frame a second, with the reel study's own measure (an estimate from the plan raised false
  alarms), and shown in the Animation step. First measure of every animated part: the newer stories pass everything;
  lucknow-series and uttarakhand change the picture only 0.3-1 times per 10 s (winning reels 1.8-4.7), uttarakhand p1
  has a 4 s still stretch.

## Cast drawings

- [ ] **Characters with a real rig** (20 Nov; prototype first). Today a character's rig is one rotation point per part
  (`rig.pivots`: head at the neck, each arm at the shoulder as one rigid piece, legs at the hips, a palm point per hand),
  and every other pose (sitting, kneeling…) is a separate drawing made by Sets and props. The goal is joints controlled
  by code:
  - **rubber-hose limbs**: each arm and leg drawn by code as one smooth stroke shoulder → elbow → wrist and
    hip → knee → ankle, recomputed per frame from joint angles (no seams, fits the flat round-headed style,
    deterministic and seekable);
  - **a pose is numbers, not a drawing**: e.g. `{shoulder_r: -40, elbow_r: 70, knee_l: 90, spine: 8}`, kept in a pose
    library (sitting, pointing, phone to ear, slumped in shock…); moving between poses tweens the angles;
  - **hand to a point**: two-bone IK so the plan can say "right hand to the phone at (x, y)" and code finds the angles;
  - **joint limits** so code can't break a limb; the face (eyes, brows, three mouths) stays as it is.
  Limits: each view (front, three-quarter) needs its own rig with the same joint names; an arm pointing at the camera
  can't be shown in flat 2D; library characters need a one-time conversion.
  1. **Prototype** on one character: rubber-hose arms and legs, elbow and knee angles, two-bone IK, in a test
     HyperFrames composition; render a contact sheet of 5-6 poses for the creator to judge.
  2. If it looks right: the cast drawing step outputs rig-ready characters, Sets and props stops drawing poses (angle
     poses instead, which also makes it minutes faster), and the storyboard planner gets the pose vocabulary.
  3. Convert the library characters.
  **Decided:** rubber-hose limbs; poses become joint angles from a pose library, with a drawing only when angles
  can't show it (lying seen from above, curled up); the storyboard directs with named poses and gestures plus
  "hand to <thing>" reaches (code works out the joints); proof first on one library character (front view): a
  contact sheet of ~8 poses and a 5 s clip blending between them, approved before it touches Cast or Storyboard.
  **Prototype started (20 Nov)** in a parallel session, `experiments/rig/`: test character Arjun (cartoon look);
  movements in scope: talking gestures, reactions, using things and whole-body moves (so legs and a bendable spine);
  hands and feet keep the character's own drawn hands and shoes, attached to the limb ends, with a few swapped
  hand shapes (open, fist, pointing, holding). Deliverables: `poses.png`, `rig_demo.mp4`, REPORT.md.
  **Prototype done (20 Nov), waiting for the creator's verdict; not wired into the kit.** `experiments/rig/`
  (`hose.js`, `poses.json`, `arjun_rig.json`, `poses.png`, `rig_demo.mp4`, REPORT.md). 16 poses, all numbers
  (8 of 38 channels on average); idle reproduces his drawing (0.27 % of pixels differ); each limb is one closed
  outline with no gap at any angle; joint limits clamp and report; `reach` puts a hand on a point; a planted foot
  does not slide; the kit's face acting runs unchanged; 0.08 ms a frame.
  Still wrong: the walk is a paper doll (he faces the camera and steps sideways); phone to ear has the elbow
  sticking out; hands on head only reach the sides of his hair; hand shape and layer switch in one frame; only the
  resting hand is his own drawing. Needs a drawing instead: lying, curled up, back view, a real side walk, crossed
  arms, pointing at the camera.
  A character drawing must provide: front view with arms clear of the torso; shoulder, elbow, wrist, hip and ankle
  points; limb widths and colours; hand and shoe as their own groups; torso cut at the waist; a `#face` wrapper.
  **Wired into the animation (20 Nov), on the creator's "yes, wire it in".** Reference: `docs/rig.md`, ADR 0017.
  - A character with a hose file (`library/cast/<id>/hose.json`; only Arjun so far) is drawn by `assets/kit/hose.js`
    when standing or in a stance the file has (Arjun: sitting in his armchair), front view.
  - The storyboard planner can give a `jointed` character 12 named gestures (explain, shrug, count, hands on head,
    slump, fist pump, phone to ear, hold up; left and right where it matters) and a `reach` action (a hand to head,
    ear, chin, chest, hip, or to a prop nobody holds). The old arm raise and point are played as real bent-arm
    gestures. Gestures work seated. A held prop follows the hand.
  - Test on a copy of a real story (`work/rigtest-p1`, video `experiments/rig/kit/story_with_rig.mp4`, frames
    `story_frames.png`, old against new `before_after.png`): checks pass with 0 errors, renders in 30 s.
  - Not done: the other 25 library characters (each draws its arms differently, so each needs its own rigging
    pass, or new characters must be drawn rig-ready by Cast); a three-quarter rig; the stepping walk; kneeling.
  **Rigging the other library characters (20 Nov, creator: "yes, rig the others"), started in the rig chat.** A
  general converter (`reelgen/rig_convert.py`, command `reelgen rig <id> | --all`) that measures a drawing instead
  of reading its elements, because all 26 characters build their arms differently and six have no leg groups
  (those get an arms-only rig). A character is rigged only if its rig at rest reproduces the drawing and every
  gesture solves; otherwise its report says why. Each gets `hose.json`, `rig_sheet.png`, `rig_report.json`;
  overview for the creator: `experiments/rig/library_rigs.png`.
  **Converter came back (20 Nov): 16 of 25 rigged**, 9 refused with a reason
  (`experiments/rig/library_rigs.png`, table in `experiments/rig/REPORT.md`): a stick or calculator drawn into the
  hand (elder, mohit, sharma), striped or two-tone arms (the_clone, agent_bot), arms too short to reach the head
  (nakshu, bloat_app), no torso (jaab, tall_figure). Kavita is arms-only. Checked in the real story: the engineer's
  converted rig gestures correctly. A rig is now tied to the drawing it was made from (`drawing_sha1`), so a
  redrawn character never shows its old self. **Cast now rigs every new drawing** (about 2 s, no Claude call) and
  records why when it cannot (`hose_report`); the library's "new character" and "redraw" do the same.
  Done already: the library marks a character that has a rig with the tag `jointed` and shows its pose sheet
  ("Rig poses") in the gallery. Next: review the sheets, rig new characters at the Cast step, a seated stance for
  the others (Arjun's uses his own armchair).

## Hooks and CTA

- [ ] **Three hooks to choose from** (20 Nov): the step writes three different hooks per part (card + spoken line,
  each passing the hook rules), the page shows them side by side and the creator picks one; the pick goes into the
  script, and a redo can keep the pick and only refresh the other two. Seen on the first test: the one hook it wrote
  switched to first person ("Maine ₹1 ka trial liya…") while the story is narrated about Rohan.
  **Decided:** three hooks of different kinds (number shock, question, "this is you" pain) and three CTAs, picked
  independently.

## Retention check

- [ ] **Fixes see the whole part** (20 Nov, spotted by Claude in testing; creator to confirm): a fix rewrites one line
  without looking at the rest, so it can repeat what a later line says. On the test, the R2 fix moved "₹1 ke peeche
  AutoPay chhupa tha, har mahine ₹1,499 kat raha tha" to line 2, and lines 5 ("har mahine ₹1,499 kat rahe the") and
  7 ("woh ₹1 asal mein AutoPay mandate tha") now repeat it, so those turns lose their surprise. A fix should come with
  the follow-on edits it needs (reword or merge the repeated lines), and the check should flag repeated facts.
- [x] **Estimate numbers as they're spoken** (20 Nov, bug found by Claude in testing): the timing estimate counts
  "₹5,996" as one word, but the voice says "paanch hazaar nau sau chhiyaanve rupaye". On the ₹1 test the estimate said
  31.2 s and the voice took 37.1 s; the three lines with ₹ amounts ran 0.7-2.1 s long each, the rest were within
  ±0.5 s. So R6 passed a part that is really over 36 s. Fix: expand ₹ amounts, numbers and spelled-out acronyms
  ("UPI") into their spoken word count before dividing by `voice_wps`; re-check on this story.
  **Done (20 Nov):** `retention.spoken_words` (Indian number reading, ₹ / % add a word, acronyms 0.6 per letter);
  the ₹1 story now estimates 37.6 s against the real 37.1 s (was 31.2 s); `voice_wps` unchanged.
- [ ] **A predicted retention curve per part** (20 Nov): the check draws the curve it expects for the part (% still
  watching over time, from the rules and the channel's past curves: drops at the hook, 3-10 s, each flat stretch and
  the ask) next to the real curves of the best past reels, and saves it with the story (and the rules version). When
  the reel is posted, its real curve is laid over the prediction, so the model's misses show up and the rules improve
  toward the reels with the highest retention.
- [ ] **Upload a recording to update the data** (20 Nov): a page where the creator drops a screen recording of
  Instagram / YouTube Studio retention insights; the studio extracts the curves (the way `performance/curves/2026-11-20/`
  was made), matches each to its reel, adds them to the data set, re-tests every rule on all reels and proposes the
  next `rules/retention.json` version (thresholds, new rules, `why` numbers) for the creator to accept. See
  `docs/retention-rules.md` › Updating the rules: these steps become one button.
- [ ] **Compare two versions side by side** (20 Nov): every check run is kept as a version (the script wording it
  checked, the verdicts, the fixes applied and, once it exists, the predicted curve), instead of `retention.json` being
  overwritten. The page lets the creator pick any two and shows them in two columns: changed lines highlighted, rules
  that flipped (warn → pass), length, and the two curves overlaid.

## Voices

- [ ] **Use any ElevenLabs voice by its ID** (20 Nov): on the Voices page, paste a voice ID for the narrator or a
  character; the studio looks the voice up on ElevenLabs (name, labels, preview sample; a Voice Library voice may first
  need adding to the account), saves it as a library voice (`library/voices/`, with the ID as its fact) and assigns it,
  so it can be reused by later stories. Today only library voices that already carry an ID, or ones made with Voice
  Design, can be picked.

## Sound

- [ ] **A simple timeline editor instead of the slot list** (20 Nov; "the sound page is really confusing"): one
  horizontal timeline per part, like a basic editing app, kept simple:
  - a **storyboard track** on top: the shot frames as thumbnails, each as wide as the shot, changing as the playhead
    moves (and a big frame preview of the current shot);
  - a **voice track** with its waveform and the lines written under it;
  - one row per sound kind (music, ambience, effects, turn hits) with each sound as a clip block at its real time;
  - **play / scrub** with a playhead, everything in sync;
  - per clip: **level** (a dB slider or a drag handle), **trim / cut** (drag the clip's ends to shorten it), drag to
    **move** it in time, mute, and swap it for one of its other options (by ear) without leaving the timeline;
  - one level for the music bed under the voice; changes re-mix only that part (the mix item already does this in ~3 s).

## Animation

- [x] **Catch `svgOrigin: null` before rendering** (20 Nov, found in testing): shot p1s1_d's code had
  `tl.fromTo(e, {scale: 0, transformOrigin: '50% 50%', svgOrigin: null}, …)`, and GSAP crashed the whole composition
  ("Cannot read properties of null (reading 'split')"). HyperFrames reports it as a clip-wide runtime failure with no
  shot, so the fix pass re-asked 5+ shots instead of one. Fix: the static check (`part_problems`) rejects null / empty
  `svgOrigin` / `transformOrigin` values (and `k.pivot(...)` used where it can return null) and names the shot; and the
  kit drops a null origin from tween vars so one bad value can't stop the clip. Also map runtime errors to the shot that
  throws (run each shot's code in a try block in the check build), so fixes re-ask only that shot. (On the test the fix
  pass re-asked all 11 shots, and 10 of them guessed at a cause and made defensive edits.)
- [x] **Reject placeholder output** (20 Nov, found by Claude in testing): in round 0, shot p1s1_c's `fx` markup was
  literally "PLACEHOLDER", so its tweens had no elements; the static check let it through. Reject fx / css / js that is
  a placeholder or missing the elements its code looks up.
- [x] **One rule on visible text** (20 Nov, found by Claude in testing): the compose prompt's hard rules ban visible text
  of any kind, while the shot brief allows short words ("7 DAYS FREE", "RENT FAILED", "AutoPay ON"); several shots'
  notes flag the conflict. Decide (short sticker words allowed, min size 44 px, never in the caption band?) and say it
  once in `prompts/`.
  **Decided:** short sticker words: at most 3 words per sticker, at least 44 px, never over the caption band or a
  face, never a sentence the narrator says word for word; no SVG `<text>`; sets stay shapes only.
- **Done (20 Nov), the three items above:** `composer.part_problems` rejects null / empty origins, placeholder fields,
  literal `k.el('.x')` lookups with no such element in the shot, and stickers over 3 words; `kit.js` hands shot code a
  timeline that drops null origins and rethrows build errors as `shot <id>: …`; the text rule is in
  `docs/compose-kit.md` and `prompts/s6_shot.md`, `s6_compose.md`, `s6_fix_part.md`. On the ₹1 round 0 the checks
  flag exactly p1s1_c and p1s1_d, and the HyperFrames check of that round now passes.

## Sets and props

- [ ] **Pick sets and props from the library** (20 Nov, asked twice): like swapping a character on the Story bible
  page, choose an existing set from `library/sets/` for a place, and existing props from `library/props/` for the props
  the plan needs, instead of drawing new ones. Only what isn't picked gets drawn, which also saves the step's time.
- [ ] **Library first, new on request** (20 Nov): when the step plans, it matches each needed set and prop against the
  library first and proposes the existing item (in this story's look) as the default; new drawings are only made where
  nothing fits. The creator can still say "draw a new one" for any item, and add a new prop at will.
