# Kallaway's methods in ReelGen: the phased plan

**Source.** `reports/kallaway-study.md`: all 207 reels of @kallawaymarketing (Jan-Nov 2026), read, tagged and counted.
The per-reel notes, tags and numbers are in `reports/kallaway/`.

**Goal.** Every method of his that fits our reels is built into the step it belongs to:
- the idea
- the hook
- the story beats
- the characters
- the picture
- the sound
- the ending
- the loop

**How each is built:**
- each one is a rule the creator can see and switch off;
- each is graded by the analysts and checked in code where it can be measured;
- each is tested blind against the old way before the next phase builds on it.

**Status (30 Nov 2026):** phases 0-3 are published.
- Phase 1 is rulebook v36, after winning its blind test 3 of 3 (`reports/compare-craft_on.md`).
- Phase 2 is v37: it lost its first test, was trimmed, then won 2 of 3 and tied 1 (`reports/compare-phase2-run*.md`; the keys are in `reports/compare-key-*.json`).
- Phase 3 is v39: it won 2 of 3 on copies of made stories (`reports/compare-picture-result.md`).

Phase 4 was dropped (it lost 0 of 3). Phase 5, the loop, is built (ADR 0053): it adds machinery, not writing rules, so it has no blind test; it is proven when our first winner is remade through it.

| Phase | What | Status |
|---|---|---|
| 0 | The ground every phase stands on (a rule source, precedence, the graders, a compare switch) | Done |
| 1 | The opening: triple hook, contrast, desire hook, alignment, the first 2 seconds, the lock-in zone | Done (v36) |
| 2 | Story beats: the intensifier, the question chain, but/so, an ending you can't guess, novelty (start at 70 and broad to narrow dropped) | Done (v37) |
| 3 | The picture: every line shows what it says, a new picture for a new idea, inserts on a body part, the check before and after the render | Done (v39) |
| 4 | Characters and sound: a want you can see (dropped, lost 0 of 3); sound already covered | Done, nothing published |
| 5 | The loop: posts linked to stories, our winners become templates, templates wear out, an idea's pull, being first | Built (ADR 0053), waiting on the first remake |

---

## Phase 0: the ground

> **Done (29 Nov 2026, rulebook v36).**
> - **The source:** `rulebook.SOURCES` has `advice`, `rulebook.ADVICE`, and the Rules page labels it "A teacher's method".
> - **The switch:** `rulebook.advice_on(cfg)` is true unless `craft_on: false`.
>   - `rulebook.active(book, kind, cfg)` leaves advice rules out when it's off, and so do the prompt slots (`section_text`) and the rule strengths (`scriptgen.strengths_of`): one switch turns off the prompts, the checks and the grading.
>   - `craft_on` is in `config.yaml` and `COMPARE_SWITCHES`.
> - **Precedence:** his rules sit in their own `<prompt>.craft` sections, whose header ranks them last ("where the template's skeleton, the analysts' must-keep lists or the rules above say otherwise, follow those"). The slots come after every other rule in `room_t_write`, `room_write`, `room_t_takes`, `room_direct`, `s0_hooks` and `s5_plan_script`.
> - **The graders:** `reelgen/craft.py` maps a rule's area to its analyst (hook; story or script → script; ending or cta → cta; picture, cast or sound → composition).
>   - `analysts.grade` adds `{{craft}}`: the rules in force as `K:<id>` checks, graded last and left out of the score. A fix from one may never undo a must-keep.
>   - The picture analyst now sees the hook card (`analyst_room.picture_text`).
> - **The bench:** `scripts/room_bench.py --compare <switch>` plans and casts each input once, writes it with the switch off and on, and labels the two A and B at random (`compare.md`, the key in `key.json`).
>   - Its three inputs: a TheRedRiverr horror brief on the four analysed templates, a SpeakEZ English tech brief, and a Hinglish comedy brief (the "They Did It" transcript went in the clean-up).
> - **Tests:** `tests/test_craft.py`.
> - **Testing a later phase:** `--compare rulebook` writes the published rulebook ("off") against the rules draft ("on"), so each new phase is tested on top of the ones already published.

**A rule source of its own.**
- His methods enter the rulebook as rules with a new source, `advice` (`rulebook.SOURCES`), with ids `craft.<area>-<name>` (one dot: the Rules page's id pattern).
- Each rule's `evidence` names the reels of his that teach it, and what his own numbers say about it. Where his account doesn't back his advice, the evidence says so.
- They're `should`, never `must`, and tied to kinds of reel where they only fit some (`kinds`).
- They're published as a new rulebook version per phase, and each runs only while it is published (`scriptgen.rule_on`).
- The source is generic: another teacher's methods could join it later.

**Precedence.** This is written into every prompt where his rules meet others:
1. The creator's own rules and edits.
2. The copied reel's analysis and our own measured numbers:
   - the template's skeleton;
   - the four analysts' `must_keep` and checklists;
   - the genre pool;
   - the scoreboard.
3. His rules (`advice`).

Where the winning reel does otherwise, the writer follows the reel. This changes ADR 0048: template stories have followed only rules from their templates (`tpl.*`); now his rules apply to them too, under the template.

**The graders.**
- `prompts/analyst_grade.md` gets a `{{craft}}` block: the published `craft.*` rules of that analyst's kind, as extra checklist items with ids `K:<rule id>`.
- They're scored and reported like the others, but:
  - a fix from a `K:` item may never undo a `must_keep` of the reel;
  - a `K:` item alone never fails a draft. Only the reel's checklist and pooled lessons decide `analyst_pass`.
- The same block reaches the room's own judges where it fits: the viewer reads in phase 2, and the director's check in phase 3.

**A compare switch.**
- `craft_on` (config default true) joins `analysts_on` in `COMPARE_SWITCHES` (`reelgen/studio/stories.py`).
- A story can then be written with and without his rules, for the blind tests.

**Testing every phase:**
- Three varied stories:
  - a TheRedRiverr horror story on a template;
  - a SpeakEZ English tech story;
  - a story by the room without a template.
- Each is written old (`craft_on: false`) and new, through `scripts/room_bench.py`. The bench gets a `--compare <switch>` mode that writes each input with the switch off and on and shuffles the labels; it also gets inputs for a template story, because today's six inputs are all room stories without templates.
- The creator picks blind. A phase stays when the new way wins at least 2 of 3 and breaks nothing in the third.
- Then the phase is committed with an ADR and the rulebook version, and its reels' numbers on the scoreboard decide whether its rules strengthen or go.
- Tuning to one trial is not allowed.

## What we don't take, and why

| His advice | Why not |
|---|---|
| A specific number in every hook | His breakouts have one less often (27 %) than his ordinary reels (38 %). Our "no invented numbers" rule stays. |
| A new picture every 1.5-2 s | Fits talking heads and explainers. Our horror winners hold the scare (about 1.6 cuts per 10 s). Each template's measured pace wins. |
| "Comment KEYWORD for the freebie" | It raises comments, not reach: the rank correlation of comments with his breakouts is 0.18. The 19 Nov ban stays. A SpeakEZ lead funnel is a separate decision (at the end). |
| Post more ("internet echo") | When he posted more, reach per reel rose, but his share rate halved and fewer reels beat his own usual. |
| His big claims ("impossible to skip", "25x") | Claims, not shown data. Never used as evidence. |

> **Changed 30 Nov 2026 (ADR 0054):** fast cuts and "comment KEYWORD" asks are now a reel's own choice. Selling reels
> want comments and leads more than reach, and his fast cuts come from explainers. Each reel picks a goal (story,
> educate or sell), its asks (a send ask, a keyword ask or both, each in the middle or at the end) and its pace. A
> channel only gives defaults and its offers. A template story keeps its template's pace unless the creator picks fast.

---

## Phase 1: the opening

> **Done (29 Nov 2026, rulebook v36).** Seven rules, all `should`, for every kind of reel:
> - **In the writers' `.craft` sections** (`room_t_write`, `room_write`, `s0_hooks`):
>   - `craft.hook-triple`
>   - `craft.hook-contrast`
>   - `craft.hook-desire`: the `sharper` or `stranger` opening on a template; one of the five elsewhere.
>   - `craft.hook-lock-in`
>   - `craft.hook-card`: the room writers only, since the classic hooks step has `hooks.hook-text`.
> - **In the takes:** `room_t_takes.craft` asks each take's `map` to name the hook's context, lean and snapback.
> - **In direction:**
>   - `craft.picture-first-two-seconds` in `room_direct.craft` and `s5_plan_script.craft`;
>   - `craft.picture-alignment` in `room_direct.craft`.
> - **The blind test** (`reports/compare-craft_on.md`; the same plan, take and cast written with and without the rules; judged blind by Claude, the creator agreeing): the version with the rules won all three.
>   - **Horror on a template:** a tighter hook and ending, and a first shot already moving with faces readable instead of a held wide.
>   - **SpeakEZ:** a cleaner hook, and a card that makes its line's claim; the version without had the funnier ending.
>   - **Comedy:** a one-line contrast hook.
>   - It's one draft per side, and the analysts' hook scores barely moved (5-5.5 / 10 both ways on the horror story), so the posted numbers decide whether the rules stay.
> - **The card:** both room writers already asked for 3-7 words with the same claim. While `craft.hook-card` is in force, `writer.card_number_problems` also sends back a card whose number its opening's line doesn't say as digits. A template whose reel had no card still gets none: the reel wins.

**What he teaches:**
- **Triple hook** (DZZ-Lj6uwM5, De_5mQ0R8PE):
  - *context*: the first line says what this is about, in words, text and picture at once;
  - *lean*: make them curious in that direction;
  - *snapback*: turn against what they expect.
- **Contrast** (DbQgNloOigA): the gap between where it starts and where it ends is the most important part.
- **Desire hook** (Dac3WJ-Ov3b, Dfc59rPsETD): lead with an outcome the viewer secretly wants, tied to someone like them.
- **Alignment** (DY4l4A5u4UG): the spoken line, the text on screen and the first picture say one thing. If you improve one, improve the text.
- **Visual stun:** the first 2 seconds of picture decide more than the words.
- **Lock-in zone** (DcqiQesO_R9, DfzlY0XMeeN): the 2-3 lines after the hook confirm its promise before anything else, and he calls it the most underrated part.

**What we have:**
- **One-question hooks.** `tpl.hook-premise`, `script.hook-line`.
- **The line after the opening moves it forward** (`room.line-after-opening`, must).
- **A face first,** on the older writers only (`room.face-first`).
- **A hook card that makes the same claim as the first line,** in the older hooks step only (`hooks.hook-text`). Template stories may have no card ("" allowed unless the template's reel had one). Do Maa went out with none.

**Build:**
- **Rules** (placed in `room_t_write.rules`, `room_write.rules`, `room_t_takes.rules`, `s0_hooks.write-per-part`):
  - `craft.hook-triple`: the opening carries context, lean and snapback within about 5 s. For a story:
    - the situation and who;
    - the threat or want that makes them lean in;
    - the turn against what they expect.
  - `craft.hook-contrast`: the hook states or implies the gap between the start and the end state.
  - `craft.hook-desire`: when the story has a want the viewer shares, one of the non-skeleton openings (`sharper` or `stranger`) leads with it, tied to a person like the viewer.
  - `craft.hook-lock-in`: the lines after the hook confirm and raise its promise before any new thread. This is no backstory, and it widens `room.line-after-opening` from one line to the lock-in, about 2-3 lines.
  - Takes (`room_t_takes`): each take's `map.hook` names its context, lean and snapback.
- **Card on every template story:**
  - every opening gets a `card` of 3-7 words making the same claim as its first line, numbers only those spoken (as `hooks.hook-text`);
  - a template whose reel shows no text in its first 3 s keeps no card, because the reel wins;
  - `writer.validate_words` checks this;
  - `direct.build` already shows the card when there is one.
- **The first picture** (`room_direct.rules`, `s5_plan_script.directing`):
  - `craft.picture-first-two-seconds`: the first shot shows the first line's subject doing or facing what the line says, moving from frame 0, readable on a phone;
  - the template's first picture wins where it says otherwise.
- **Graders:**
  - the hook analyst gets the five `K:` items;
  - the composition analyst checks alignment on the director's notes: card, line 1 and shot 1 say one thing.

**Check:**
- **In code:** the card's length and numbers, and that the first line is `hook`.
- **Grading:** the `K:` items in the hook grade.
- **Blind test:** as phase 0.

**Done when:** the new openings win the blind test, and every template story carries an aligned card unless its reel had none.

## Phase 2: story beats

> **Done (29 Nov 2026, rulebook v37; v38 fixed the but/so rule, which had named Hinglish linking words in every language, so it now uses the language's own `{{turn_words}}`).**
> - **The first set of seven rules lost its blind test** against the published Phase 1: one narrow win (the comedy), one loss (the SpeakEZ explainer got longer and opened on a setup line), and one horror script that couldn't pass validation.
>   - The writer's teacher section had grown to 12 rules (about 800 words), and some pulled against Phase 1's lock-in.
>   - So `craft.story-start-at-70` and `craft.story-broad-to-narrow` were dropped.
> - **What's left** (in `room_t_write.craft`, `room_write.craft` and `s0_script.craft`, a new slot):
>   - `craft.story-intensifier`
>   - `craft.story-question-chain`
>   - `craft.story-but-so`
>   - `craft.ending-not-obvious`: graded by the ending analyst, for story and skit reels only.
>   - `craft.story-novelty`: news only, and inside the hook line, never as a setup line.
> - **The second test** (against the published v36):
>   - **Comedy: won.** No backstory before the mishap, and a funnier hook.
>   - **Horror: a tie.** The template kept both scripts close.
>   - **SpeakEZ: won, on a re-run.** The first time, the version without the rules failed the word count. The winner hooks on a picture and moves by questions, and its habit ties back to the hook.
>   - Judged blind by Claude, keys opened after.
> - **The guess read:** it never guessed the horror endings, but it guessed both comedy endings, and that comedy still won. A feel-good story may land where you hope, so limiting the read to horror and mystery is an open idea.
> - **The horror failure:** cutting words pushed the fragment share over 20 % three times in a row. Every word-count problem now also reminds the writer to keep whole sentences (`writer._WHOLE_SENTENCES`), for both arms.
> - **The `intensify` beat:**
>   - the room writers may tag one line `intensify` (`writer.BEATS`), never the first or the last line (`writer.intensify_problems`);
>   - direction maps it to a turn (`direct.BEAT_MAP`), so the storyboard and the sound treat it like one, and `room_beat` keeps it;
>   - `room_direct.craft` gives it a new picture.
> - **The guess test** (`judges.guess_ending`), while `craft.ending-not-obvious` is in force:
>   - a fresh viewer reads up to the middle of the story (`room_guess`) and guesses the ending;
>   - a second read says whether the real last lines are that guess (`room_guess_match`);
>   - it's recorded as `guess` in `judged_r<N>.json`, and a guessed ending goes into the writer's notes.
> - **The question chain in the viewer reads:** while `craft.story-question-chain` is in force, `room_viewer.craft` asks viewers to tag a line that raises nothing "losing", and those lines go into the notes.
> - Neither read decides `passed` (ADR 0052).

**What he teaches:**
- **Modern arc** (DY2BBsIuFcC, Dewd5EDO-16):
  - start at about 70 of 100, inside the tension;
  - spike to 90 within 5-10 s with a contrast or a shock;
  - release, and peak again every 20-30 s.
- **Triple loop** (DeaG6ajs8Mf): a hook loop in the first 5 s, an *intensifier* that doubles the question through 15 s, and a re-hook about halfway.
- **Question chain** (DgJoQL2BlwV): every line answers the question the last one raised and opens the next.
- **But / therefore, never "and then"** (South Park).
- **Dopamine ladder** (DY4l4A5u4UG, DaiCxAkOpNb): stimulation, captivation, anticipation, then validation, and the answer must not be the obvious one.
- **Comprehension maxing** (DclT2X8OLZU): broad first, then narrow, and nothing the viewer has to work out.
- **Illusion of novelty** (Db-zJhiuXP3), for a known story: a new reveal set against what people already believe.

**What we have:**
- **Open on what happened.** `room.open-on-what-happened`.
- **Open questions every ~10 s.** `tpl.open-loops`, on template stories.
- **Re-hooks.** `script.rehooks`, with no timer.
- **Real turns.** `script.real-turns`.
- **Every line understood on first hearing.** `room.understood`, from the viewer reads.
- **Something new every beat.** `room.move-new-every-beat`.

No intensifier, no question chain, and no check that the ending can't be guessed.

**Build:**
- **Rules** (in `room_t_write.rules`, `room_write.rules`, `s0_script.structure`):
  - `craft.story-start-at-70`: the spike comes within about 10 s, then a release and a new peak before attention drops. On a 60 s reel that is about every 20-30 s, but it's guidance, not a timer (ADR 0023: the length follows the story).
  - `craft.story-intensifier`: within about 15 s, one line doubles the hook's question (a detail that makes it worse). It gets the beat tag `intensify`.
  - `craft.story-question-chain`: each line answers or sharpens the question left by the last, and raises the next.
  - `craft.story-but-therefore`: beats link by "but" or "so", never "and then". This reinforces `script.real-turns` for every writer.
  - `craft.ending-not-obvious`: the payoff must not be the ending a viewer would guess from the hook.
  - `craft.story-broad-to-narrow`: the situation first, then the one detail.
  - `craft.story-novelty` (kinds: retold stories and explainers): set the telling against the version people already know.
- **A new beat tag** `intensify` (`reelgen/room/writer.py` `BEATS`):
  - the director treats it like a turn: a new element on screen and a sound hit;
  - template checks accept it.
- **Viewer reads** (`room_viewer.md`):
  - a fresh viewer reads the first half and writes the ending they expect, before seeing it;
  - a match fails `craft.ending-not-obvious`;
  - a line that raises nothing and answers nothing is listed (the question chain).
- **Grader:** the script analyst gets the `K:` items.

**Check:**
- **Viewers:** the guess-the-ending test.
- **In code:** the `intensify` tag, with at most one before 15 s.
- **Grading and blind test.**

**Done when:** the blind test is won, and the guess-the-ending test fails no more than one draft in five.

## Phase 3: the picture

> **Done (30 Nov 2026, rulebook v39).**
> - **Rules:** `craft.picture-show-the-line` and `craft.picture-new-idea-new-picture` are in `room_direct.craft` and `s5_plan_script.craft`.
>   - The short-form storyboard prompt (`s5_plan_slim.md`, which Make it uses) had no craft slot, so Phase 1's first-two-seconds rule never reached it. It has one now.
> - **Inserts:** a shot's `about` may be `"<character id>:feet"`, `":hands"` or `":eyes"`.
>   - `staging.part_boxes` measures the arms and eyes with the head, and takes the feet from the bottom of the body box (legs aren't measured yet).
>   - `_frame_insert` aims and sizes the camera on that part (0.30 of the frame height, eyes 0.22), never moving anyone.
>   - `repair_part_about` drops an `about` that names someone not in the shot.
> - **The line check** (`reelgen/line_check.py`, `prompts/line_check.md`, `reelgen line-check <story>`):
>   - one still per spoken line of the made MP4, at the line's middle, judged by a vision call: yes / partly / no;
>   - for each miss, what's shown and what's missing, whether the fix is the plan or the drawing, and whether it `matters`;
>   - off-screen voices count as shown by who hears them;
>   - the result is `line_check.json`, shown per line on the storyboard step.
> - **In Make it:** a `line_check` node between the page and the render (`make_nodes.check_lines`, while the rule is in force).
>   - A key line whose drawing misses something that matters gets its shot reanimated once with the note, then the video is rendered and checked again.
>   - A wrong place, cast or framing is reported, not replanned.
> - **The replay on our three failures:** the check saw all three, but rated only some of them as mattering.
>   - The backward feet ("9 Baje") were rated as mattering.
>   - The cowshed ("Do Maa") and the quote card (the Microsoft reel) were rated minor, so they show on the storyboard step but trigger nothing.
>   - It also found misses we hadn't noticed: the dhaba shutter, the hand that never reaches Chinu's wrist, and the right-click menu.
> - **Tests:** `tests/test_line_check.py`, `tests/test_staging_inserts.py`, `tests/test_storyboard_line_check.py`, `tests/test_make_line_check.py`.
> - **The blind test** (`scripts/picture_bench.py`): each story was copied twice and re-made from the storyboard on, one copy with the published v38 and one with the draft. A fresh judge saw only the contact sheets, because Claude had seen from the logs which copy was which. Phase 3 won 2 of 3 (`reports/compare-picture-result.md`).
>   - **9 Baje: won.** The backward feet are shown, and Maa stays outside the shutter.
>   - **mindblowing: won.** The face stays visible, and the line check's redraw added the "8 Copilot actions" chip.
>   - **Do Maa: lost.** A murkier ending, and the reveal lands on the wrong face, though its redrawn wrist grab was a little better.
> - **The line check costs 114-180 s per reel** with its one redraw and re-render: watch that against the ten-minute target. `line_check_fix_rounds: 0` keeps the check and drops the redraw.

**What he teaches:**
- **Comprehension maxing:** what's on screen matches exactly what is said, and he says MrBeast's team plans that for months.
- **A new picture for a new idea,** which his own reels do every 1.5-2 s.
- **A picture you can screenshot** for the line people send.

**What we have, and the failures behind this phase:**
- **Our last three reels showed something other than the line:**
  - the Microsoft quote cards were never drawn;
  - the backward feet were cropped out on "ulte";
  - the cowshed voice played over a wide of the room.
- **The storyboard aims close-ups and mediums at faces.** There is an `insert` angle but no insert on a body part.
- **The reveal gets a screenshot shot** (`storyboard.reveal-screenshot-shot`).
- **Read-back grades the composition after the render,** but never line by line.

**Build:**
- **Rules** (`room_direct.rules`, `s5_plan_script.beats`):
  - `craft.picture-show-the-line`: each line's shot shows what the line names (who, what, the detail), above all on the hook, turns, the intensifier and the reveal. When the thing named is an object or a body part, the shot is on it.
  - `craft.picture-new-idea-new-picture`:
    - a line that brings a new idea (a new person, place or object, a turn) gets a new picture: a cut, a push, an insert or a card, at the template's measured pace;
    - one picture never holds across two ideas.
- **Inserts on a body part** (`reelgen/staging.py`, `reelgen/faces.py`):
  - an `insert` shot may name a character's part (feet, hands, eyes, a held prop);
  - staging aims and sizes the camera on that part's measured box (its SVG group, or the rig's limb) instead of the face.
- **The line check before the render:**
  - once the animation is written, headless Chrome seeks the composed page (as the geometry check does) and takes one still per line, at the line's middle;
  - the still and its words go to a vision call, which asks whether the frame shows what the line says: yes, partly or no, and what's missing;
  - a "no" on a hook, turn, intensifier or reveal line sends that shot back once, to the planner or the shot writer, with the note;
  - the rest is shown on the storyboard step.
  - The storyboard step draws no pictures today, so this is the earliest point a picture exists.
- **The same check after the render:**
  - it joins read-back (`analysts.read_back`) on the finished video, frame per line;
  - it's shown on the story page, so we see it before posting.
- **Grader:** the composition analyst gets the `K:` items on the director's notes.

**Check:**
- **The line checks** before the render and after it.
- **Replaying our three failures:** the checks must catch them (the quote cards, the feet, the cowshed).
- **Blind test,** on the rendered reels this time.

**Done when:** the replay is caught, the blind test is won, and no posted reel has a "no" on a key line.

## Phase 4: characters and sound

> **Done (30 Nov 2026): nothing new is published.**
> - **Characters:** `craft.cast-want-you-can-see` lost its blind test 0 of 3 against the published v39 (`reports/compare-phase4.md`), so it was dropped.
>   - It made the lead's `role` name what they want and could lose, the acting show it, and direction open on it.
>   - Each time the version without it was tighter. Asking for the want made the writer spell it out (Papa's fear for his job, Sonu's photo of Bauji) at the cost of lines, in reels whose template already carries the stakes.
>   - The empty `room_cast.craft` and `s4_bible.craft` slots stay for a later rule.
> - **A bug the test found:** since v38, the analysts' grading of template stories failed on an unfilled `{{turn_words}}`, because the but/so rule's writer text reached the grading prompt. `craft.grading_text` now fills placeholders from the story's language, and a test renders the grading prompt with every rule, in every language, for each analyst. No real story ran in that window.
> - **Sound: nothing to add.**
>   - Lines tagged as turns already get the shared hit (`sound.py`, `turn_hits`), and Phase 2's intensifier is directed as a turn.
>   - Re-hooks are already hit candidates when the mix follows a reference reel (`sound_match.BEATS`).
>   - Kallaway teaches nothing about sound, so no rule was written for it.

He teaches little here. What there is:
- **Characters:** his "champion" step is stakes, a problem, someone to care about. The desire hook ties the want to a relatable person.
- **Sound:** nothing specific. His reels hit sound on card changes.

**Build:**
- **Characters** (`room_cast.md`, the bible):
  - `craft.cast-want-you-can-see`: the lead has a `want` and a `risk`, written into the bible;
  - the director opens on the lead wanting it, readable from the first shot (pose, prop, face).
- **Sound** (`studio_sound_plan.hits`, `reelgen/sound_match.py`):
  - `craft.sound-loops`: the `intensify` line and each re-hook get a hit, like turns, as often as the reference reel allows;
  - the drop before the reveal stays.

**Check:**
- **Bible fields** are present.
- **The hits** land on those lines, measured as now.

**Done when:** both are in and the blind test is not worse.

## Phase 5: the loop

This phase comes from his account's numbers, not his advice. ADR 0053; the code is `reelgen/loop.py`.

**What his numbers show:**
- **Remakes work.** His first remakes of a winner, 2.5-5 months later, beat his usual every time, and broke out again in 5 of 9. Takes days later didn't.
- **New things wear off.** The first Claude reels broke out; of the 18 since August, one reached 2.3x.
- **Wide topics win.** Storytelling, AI tools and hooks broke out; strategy and business rarely did.

**Built (30 Nov 2026), after a design talk with the creator:**
- **1. Posts linked to stories.**
  - The story page's **Mark posted** takes the Instagram link and/or the YouTube link and the date, then links or creates the channel's scoreboard post (`store.mark_posted`).
  - It links, in this order: the post you pick from the closest titles, the one already linked to the story, the one with the same link, else a new post.
  - Archived stories (removed on 28 Nov, text kept) count too, so old posts can get their story back.
- **2. Our winners become templates.**
  - **The usual:** a channel's usual is the median Instagram sends per 1,000 of its last `usual_posts` (20) posts with at least `usual_min_viewers` (500) viewers, never below `usual_floor_per_1k` (1.0).
  - **A winner:** at least `remake_min_x` (2.5) times the usual, with its lower bound above the usual too, so one or two lucky sends don't count.
  - **On the scoreboard:** every post shows its x usual. A winner gets **Make it a template**, which reads our reel from its own link (YouTube first) as an `own: true` template; the analysts and the pool run as usual.
  - **Remakes:** waves and the weekly plan must put one idea on it once it's due, `remake_after_days` (60) after it went up, and never within `remake_min_gap_days` (14) of its last use. Until then it's hidden from every picker.
- **3. Templates wear out.**
  - A template's uses are worked out from the files: the stories written on it, posted or not, with their sends per 1,000 and x usual.
  - The Templates page shows them take by take.
  - After `template_rest_after` (2) judged takes in a row below the usual, the template rests for `template_rest_days` (30): `room_t_pick`, the weekly plan and waves skip it. You can still force it.
- **4. An idea's pull.**
  - Takes, wave angles and weekly ideas each say who wants them: everyone, most viewers, or a niche, with a reason.
  - It's shown on the take picker, the weekly plan and the waves.
  - The scoreboard's "Who it's for, against how it did" grades it once a post is `pull_grade_days` (7) old.
- **5. Being first** (news channels).
  - **The reel finder** scores a news reel by its age (`news_fresh_days` 3) and by the rival creators who covered the same item before it (`news_covered_max` 3).
  - **The weekly plan** asks the web search when each story broke and how many rival videos covered it, and ranks the week by that.

All numbers are config keys (`config.yaml`) or finder settings.

**The data on 30 Nov:**
- SpeakEZ's usual is 1.4 sends per 1,000. "They Did It" part 1 got 8.5 (6.1x) and is the only winner.
- TheRedRiverr's usual is 2.0; its best post, "Jawab Mat Dena", is 2.0x.

**Check:**
- The Templates page shows each template's yield over its takes.
- The pull is compared with the posted numbers after a month.

**Done when:** our first winner is remade through the loop, and every template shows its uses. "They Did It" part 1 went up on 18 Nov, so at 60 days its remake is due on 17 Jan 2027.

## Later, a decision: SpeakEZ lead capture
His "comment KEYWORD" funnel sends a freebie by DM (ManyChat). For SpeakEZ, a business, that could capture leads; it
needs a DM tool and a freebie, and it won't add reach. Decide before building anything.
