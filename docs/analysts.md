# Analysts: learning from every reel we copy (decided 2026-11-29)

Why: scripts written on a template (ADR 0048) still came out with weak hooks, flat lines, dragging structure and little
of the reference's feel. One vision call read each winning reel into a skeleton and nothing was learnt across reels.
The creator's loop: **find outliers -> analyse -> mostly copy (changes need understanding) -> make -> post -> analyse
our reel -> repeat.**

## The loop

1. **Find**: the reel finder's outliers (views against the creator's own median Short, `views_vs_usual`).
2. **Analyse**: when a reel becomes a template, four analysts read it on their own, in parallel: **hook**, **script**,
   **cta**, **composition**. Each gets the material its job needs (below) and returns findings with times, a generic
   recipe, what a copy must keep and may change, transferable lessons and a checklist to grade a draft. The skeleton
   reader (`template_read`) then reads the four reports too.
3. **Pool**: each reel's lessons merge into its genre's learnings (`library/learnings/<genre>.json`), tagged with the
   channel. A lesson seen in more reels grows stronger (weighted by how far each reel beat its creator's usual); a
   lesson that clashes with another is kept with `depends_on`.
4. **Write**: the template writer reads the chosen template's four reports and the genre's strongest lessons.
5. **Grade**: the same four grade our draft against their checklists and the pooled lessons (hook, script, cta on the
   words; composition on the director's picture notes) and send exact fixes; the writer rewrites (at most
   `room_rounds`), the best round is kept. The fresh-viewer reads stay; the four replace `room_t_vs_template`'s
   beat-by-beat judge when `analysts_on` is true (false = the old room, for comparisons).
6. **Read back**: after a render, the four read our reel exactly like a winner, next to its template
   (`work/<job>/analysis/`); after posting, the scoreboard's numbers confirm or weaken the lessons it used.

## Files

```
library/templates/<id>/analysis/
  measures.json        measured, no AI: cuts, camera, sound design, voice pace, comments (cached)
  sheet_hook.jpg       the first 3 s at 10 frames a second (30 frames, 10x3, 216 px)
  sheet_open.jpg       the first 10 s at 3 frames a second (30 frames)
  sheet_end.jpg        the last 12 s at 2.5 frames a second (30 frames)
  hook.json  script.json  cta.json  composition.json
library/learnings/<genre>.json
work/<job>/analysis/    the same four (and measures) for our own rendered reel; readback.json compares it to its template
```

## An analysis (`<kind>.json`)

Every kind has the same envelope; `details` differs per kind.

```json
{
 "kind": "hook",                    // hook | script | cta | composition
 "subject": "yt-LxwOdHFgzks",       // a template id, or our job id on a read-back
 "whose": "winner",                 // winner | ours
 "summary": "one paragraph: how this part of the reel works",
 "findings": [{"t0": 0.0, "t1": 1.2, "what": "what happens, concretely", "why": "why it matters to a viewer"}],
 "recipe": ["generic move, in order, followable with a different story"],          // 3-8
 "must_keep": ["what a copy cannot lose without losing the effect"],              // 2-6
 "free_to_change": ["what a copy can swap safely"],                                // 2-6
 "risks": ["how a copy usually goes wrong here"],                                  // 1-5
 "lessons": [{"text": "a transferable rule, one sentence", "evidence": "what in this reel shows it, with seconds"}],  // 2-6
 "checklist": [{"id": "h1", "question": "a yes/no question a grader can answer from a draft", "weight": 2}],  // 4-8, weight 1-3
 "details": {},
 "made_at": "2026-11-29T14:00:00", "read_by": "claude-opus-5-5"
}
```

`details` per kind:

- **hook**: `first_frame`, `first_words` (what is said in the first ~3 s, with times), `card` (on-screen words at the
  start, "" if none), `first_sound`, `moments` ([{`t`, `viewer_thinks`}] at about 0.5, 1.5 and 3 s), `mechanism` (what
  stops the scroll), `question_planted`, `promise` (what the viewer expects for staying), `payoff_at` (seconds, or
  null), `hook_type` (templates.ENUMS hook_type).
- **script**: `beats` ([{`t0`, `t1`, `role` (ENUMS beat_role), `move`}]), `setups` ([{`setup_t`, `payoff_t`, `what`}]),
  `turns` ([{`t`, `how`}]), `rhythm`, `register` (how it talks: person, tense, dialect, slang), `carrying_lines`
  ([{`t`, `line`, `why`}]: the 3-5 lines that carry it, quoted for study; never shown to the writer), `dips`
  ([{`t`, `risk`, `save`}]).
- **cta**: `ending_type` (ENUMS ending_type), `ending`, `ask_kind` (ENUMS ask_kind), `ask` (where, how, its words),
  `comment_drivers` ([{`why`, `share` 0-1, `trigger`}]; `why` is one of comments.WHY), `share_trigger`, `loop` (does
  the end lead back into the start), `follow_reason`.
- **composition**: `shots` ([{`t0`, `t1`, `size` (extreme_close | close | medium | wide | insert | text_card | other),
  `subject`, `move`}]), `cut_rhythm` (with the measured numbers), `opening` (the first 5 s, visually),
  `text_on_screen` ([{`t0`, `t1`, `text`, `place`, `style`}]), `faces`, `palette`, `characters`, `sound`, `sync` (how
  pictures and sounds change on words).

What each analyst gets (`reelgen/analysts.py`, prompt `prompts/analyst_<kind>.md`, variables `meta`, `whose`,
`transcript`, `words`, `measures`, `comments`; a prompt uses the ones it needs):

| kind | images | measured | text |
|---|---|---|---|
| hook | sheet_hook, sheet_open | first cut, first sound hit, first word time | words with times for the first 12 s, the transcript |
| script | the 1-a-second sheets | pace, sentence length, pauses | the transcript with times and speakers |
| cta | sheet_end, the first 1-a-second sheet | where speech ends, the ending's sound | the transcript, sorted comments (YouTube) |
| composition | the 1-a-second sheets, sheet_open | cuts, shot lengths, camera moves, sound design (bed, hits, what they land on) | the transcript |

## Grading a draft (`prompts/analyst_grade.md`)

Variables: `kind`, `kind_brief`, `analysis` (the template's report for that kind, with its checklist), `learnings` (the
genre's lessons of that kind, with ids), `story` (the take), `draft` (our words or picture notes), `length`.
Answer: `{"score": 0-10, "checks": [{"id", "pass", "note"}], "fixes": [{"where", "problem", "fix"}], "verdict"}`;
`checks` covers the checklist ids and any lesson ids it judged (`L:<lesson id>`). A draft passes when every analyst
scores at least `analyst_pass` (config, 7).

A teacher's methods in force for the story (rulebook source `advice`, ADR 0052) are added as `{{craft}}`: `K:<rule id>`
checks, graded last, left out of the score, and never a fix that undoes a must-keep (`reelgen/craft.py`).

## The pool (`library/learnings/<genre>.json`, `reelgen/learnings.py`)

```json
{"genre": "horror", "updated_at": "...",
 "lessons": [{"id": "hook-001", "kind": "hook", "text": "a transferable rule", "how": "a generic example",
   "evidence": [{"subject": "yt-LxwOdHFgzks", "channel": "theredriverr", "views": 3856647, "x_usual": 266.0,
                 "where": "0-3 s: ...", "added_at": "..."}],
   "strength": 3.42, "depends_on": "", "status": "active",
   "creator": {"edited": false, "pinned": false, "note": ""},
   "results": []}]}
```

- strength = sum over evidence of `1 + log10(max(1, x_usual))` (x_usual unknown counts as 1), plus `results` later.
- Merging a reel: one call (`prompts/learnings_merge.md`, variables `genre`, `reel`, `existing`, `new`) returns one op
  for every new lesson: `reinforce` (same idea as an existing id: add evidence), `add` (new: a generic text and how) or
  `clash` (contradicts an existing id: add it with `depends_on` saying when each holds, and link both).
- The creator's edits stick (`creator.edited`); `pinned` lessons always reach the writer; `retired` ones never.
- The writer and graders get the strongest active lessons per kind (`learnings_per_kind`, 6), pinned first, then
  lessons with evidence from the story's own channel, then by strength.

## Waves

A wave's proof reels that beat their creator's usual by at least `wave_template_min_x` (biggest first, at most
`wave_templates`; when none does, the biggest one) become templates through `templates.add`, so they are analysed and
pooled before the angles are planned (`waves.learn_from_proofs`, saved as `wave["templates"]`). The angles prompt gets
the analysts' line for each template and the genre's pooled lessons; when the biggest proof became a template, the
retell (angle 1) is written on it. Every made reel of a wave is read back (`story_readback` task, `reelgen readback`):
the four analysts read our video and grade it next to its template, `<job>/analysis/readback.json`. The Waves page shows
what the wave learnt from, each angle's analyst scores and its read-back; New wave can pick proof reels straight from
the reel finder's shortlist.

## Learnt on the first test (29 Nov, reports/analysts-old-vs-new.md)

- Counts are trimmed, not failed: an analyst that gives 7 risks where 5 are asked keeps the first 5 (three failed Opus
  reads over one extra bullet were the alternative).
- Word graders judge only what words carry; picture items wait for the director's notes. At most 3 fixes a grader.
- The writer is told "same move, different words": the reel's phrasing came back through the beat descriptions.
- Open: the storyboard has no insert on a body part (close-ups and mediums are re-aimed at faces), so a reveal like
  "her feet were backwards" needs a label or a tilt; the read-back caught it (picture 4/10).
