# Night runs: reels made while you sleep

Agreed with the creator on 12 Dec 2026 (TheRedRiverr growth chat). Every night a scheduled task makes a channel's
next reels with nobody watching. In the morning two finished reels of **two different stories** wait in
`~/Desktop/Reels/<channel>/<date>/`, best first, each with a note. The creator posts one, and uploading stays
manual. TheRedRiverr runs alone for the first week, at 1 post a day. Alpha Physics and Dabby Builds join after that,
each with its own taste list; Alpha's "make" step is Blender.

## What a night does

`python -m reelgen.night run --channel theredriverr` (`reelgen/night/run.py`) does the following.

1. **Housekeeping** (`reelgen/night/housekeeping.py`):
   - It reads back yesterday's pick, from `performance/<cid>/posts.json` or from the channel's public YouTube Shorts.
     It matches by title and needs no login.
   - It deletes the heavy files of reels finished more than 24 h ago: the line-check and night stills, QA frames,
     renders and the platform-cut copies. The final mp4, words, drawings, plan and numbers stay.
   - It moves unpicked Desktop reels older than 7 days to the Trash.
2. **Ideas, fresh each night.**
   - The weekly planner's prompt (`plan_week`, web search on) writes 5 ideas.
   - The ideas use only templates the taste list allows: no rule-hook template, and none from the last 5 posts.
   - The judge checks the ideas, and the best 2 that break no veto rule and differ in template and hook type become
     studio stories in the night's look.
   - If fewer than 2 survive, 5 more ideas are asked for once. If still fewer survive, the night makes fewer reels and
     says why.
3. **Each reel in its own process** (`python -m reelgen.night one ...`):
   - **Takes.** The room writes three takes and the judge checks them. If all three break a veto rule, the room
     writes three new ones once with the judge's notes; if those fail too, the reel is dropped. Otherwise the
     best-scoring take is chosen (ties go to the room's recommendation).
   - **Bible.** It is approved, and the cast's fronts are drawn early.
   - **Words.** The judge checks the finished words. Any failed rule sends them back to the room with the notes, up to
     twice. If a veto rule is still broken after that, the reel is dropped.
   - **Make it.**
   - **Picture.** One still per shot of the rendered reel is judged on rules 10, 11 and 13. Up to 3 shots that break
     a rule are reanimated once with the judge's note, then the reel is rendered and judged again. Whatever is still
     wrong is flagged in the reel's note, with the frame.
4. **Delivery.**
   - The made reels are ranked by their taste score and copied to the Desktop folder: `1 - <title>.mp4` and
     `2 - <title>.mp4`, plus a YouTube cut when it differs.
   - Each reel gets a `.txt` with the post title (the picture title of the chosen take), the caption, why the idea
     was picked, every rule's verdict and the flags.
   - `night.txt` sums up the night: the ideas considered, why any were thrown out, and the times.

Everything decided, and why, is in `library/night/<cid>/<date>/night.json`. Each reel's process log is
`<sid>.log` beside it, and the idea and judge calls are in `llm/`.

## The taste list

`library/night/<cid>/settings.json` holds the night settings (`look`, `count`, `ideas`, `deliver_dir`,
`keep_heavy_hours`, `keep_desktop_days`) and `taste`, the creator's own rules. The first copy comes from
`reelgen/night/seeds/<cid>.json`.

Each rule has an id, says where it is checked (`at`: idea, take, words, frames), whether it **vetoes**, and whether
**code** checks it:
- `strong_template`: the template's views;
- `variety`: the last 5 posts' templates, the last 2 posts' hook types, and tonight's other reel;
- `narrator_reads_quotes`: the voice setting;
- `template_hook_types` on rule 4: a template that opens on a rule is out.

Claude judges the rest (`prompts/taste_judge.md`, `prompts/taste_frames.md`; `taste_model`, default the compose
model).

Scoring: a failed veto rule throws the item out. Every other rule that passes, or that the judge is unsure of, adds
a point, and the bonus (the last turn lands on a person) adds half a point.

TheRedRiverr's list (12 Dec):
- Rules 4, 5, 6 and 9 veto: no elder's-rule hook; no fake-relative twist or money punchline; the story completes;
  variety.
- Checked on takes: rules 1-5, 8 and 9.
- Checked on words: rules 4, 6, 7 and 12.
- Checked on the picture: rules 10, 11 and 13.

## How the list learns

Every pick is logged in `library/night/<cid>/picks.json` with the judge's first choice. Once a week a scheduled
task reads `python -m reelgen.night report --channel <cid>`, which lists the picks, the agreement and the rules where
the picked reel and the other differed. It proposes changes to the list in a file next to the reels. **The list
changes only when the creator says yes.**

## Where it runs

- **The task.** A Claude desktop scheduled task ("TheRedRiverr night reels", 1:00 every night) runs it on this Mac.
  It runs only while the app is open and the Mac is awake; the runner keeps the Mac awake with `caffeinate`.
- **The code.** Runs use their own copy of the code, `~/Developer/reelgen-night`, refreshed each night by
  `scripts/night_copy.sh` from committed code: `origin/main`, or the `claude/night-scheduler` branch until it is
  merged. A prompt being edited in the main folder therefore never changes a run mid-way.
- **Shared with the main folder.** The copy links `.env`, `work/`, `library/`, `performance/`, `input/`, `out/`,
  the reel study's `game.db` and its models, and any rulebook version published but not committed. The night's
  stories show up in the studio like any other.
- **Running it by hand.** Pass `--label` to name the Desktop folder (a test run, a second batch). Only one night
  runs per channel at a time (`library/night/<cid>/night.lock`).

## Paid API: never at night

Nobody is awake to approve spending, so a night run uses the Claude subscription only (`REELGEN_LLM_MODE=token_only`
for the run and everything it starts). If the subscription hits its usage limit, the night stops and says so instead
of moving on to `ANTHROPIC_API_KEY`. `"api_fallback": true` in the settings turns the fallback back on.

## Measured

The first full run was on 12 Dec 2026 (a daytime test, ink_horror, Desktop folder "2026-12-12 scheduler test").

- **Time.** 100 min for two reels made side by side:
  - "Parchhai Bina Sar Ki" (Dow Hill): 64 min, 93.5 s long;
  - "Ledger Mein Aapka Naam" (Begunkodor): 97 min, 114.6 s long.
- **The idea step** took about 3 min. Each judge call took 13-38 s.
- **The room's words** take 15-19 min a round, and the judge sent words back three times in all:
  - Dow Hill once, for the threat after 10 s;
  - Begunkodor twice, because the story didn't complete.
  That is where the extra time went.
- **Model use.** About $82 at API list prices for the night: about $38 and $42 a reel, and $1.7 for the ideas and
  every judge call. It all ran on the subscription. For comparison, last night's Bhangarh came to about $30 in the
  new look and $17 in the flat look. The drawings (s4) are the biggest part.
- **What the judge caught.**
  - It threw out one take for a fake-relative twist, which is a veto.
  - The words fixes are listed above.
  - On the picture it flagged both reels on rules 10, 11 and 13:
    - props drawn far too big (a phone as tall as a torso, a ledger as tall as a cabinet);
    - calm faces in scary moments;
    - the title's picture coming late.
- **The one redraw per shot fixed none of the picture problems.** Reanimating a shot rewrites its movement, but a
  prop's size and a face's acting come from the storyboard and the drawings. Both reels went out flagged, with the
  frames.
- **Disk.** 128-164 MB per reel before the 24 h clean-up.
