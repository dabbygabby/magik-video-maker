# The writers' room: how a script is written (decision 0024)

Replaces the one-call script writer (`scriptgen.make_script`, the story editor, the hooks punch-up and the retention
rewrites) for stories that use it. Agreed with the creator on 23-24 Nov 2026 after a by-hand trial
(`reports/hand-trial-sitting-on-a-desk.md`): the old pipeline's script was swiped at line 5 by a viewer judge (3/10);
the room's was watched to the end (7/10, creator: "meh, but way better").

**Principles.** Story first, words alone, one owner of the words. A real winning reel of the same kind gives the
shape; real research gives the material. Judges read it like a viewer and next to the winner; the creator's rating is
the measure. Rules start from zero (only the winners' moves and the creator's decisions). ReelGen is a general system:
nothing here is tuned to one brief or one kind of reel.

## Stages and files

Everything lives in `work/<story>/room/`. Each stage reads earlier files and writes its own; LLM calls are logged to
`work/<story>/room/llm/`. Package: `reelgen/room/`.

| # | Stage | Module / prompt | Writes |
|---|---|---|---|
| 1 | Research (web) | `research.py` / `room_research` | `research.json` |
| 2 | The model reel | `model_reel.py` / `room_model` | `model.json` |
| 3 | Three takes (the creator picks one) | `takes.py` / `room_takes` | `takes.json` |
| 4 | Cast and sets from the chosen take | the studio's bible step (unchanged call, the take as its source) | `bible.json` |
| 5 | Words only, one writer | `writer.py` / `room_write` | `words_r<n>.json` |
| 6 | Key moments: many options, keep the best | `writer.py` / `room_punchup`, `room_pick` | `words_r<n>.json` (updated), `punchup_r<n>.json` |
| 7 | Judges (viewer reads + next to the winner); the same writer rewrites, at most `room_rounds` times | `judges.py` / `room_viewer`, `room_vs_winner`; `writer.py` / `room_write` with notes | `judged_r<n>.json`, `words.json` (the best round) |
| 8 | The creator's rating | studio | `ratings.json` (the test set) |
| 9 | Direction: scenes, pictures, delivery, Devanagari, beats, sound; **words locked** | `direct.py` / `room_direct` | `../script.json`, `../hooks.json` |

`reelgen/room/run.py` runs 1-3 (`plan_story`) and 5-9 (`write_script`) for the CLI and the test set; the studio runs
them as steps.

## Inputs (`RoomInput`, a plain dict)

```
{"story": "<id>", "source": "<transcript text or brief>", "source_kind": "transcript" | "brief",
 "telling": "<the creator's rough telling, optional, may be ''>",
 "kind": {"format", "production", "language"},          # rulebook.kind_of(...)
 "audience": "<who watches; story setting, else config audience>",
 "length_s": int | None,                                  # None: the writer decides (length_auto_min_s..max_s)
 "exclude_reels": [ids]}                                  # study reels that may not be the model (a source reel)
```

## 1. research.json

```
{"topic": str,
 "facts": [{"fact": str, "source": url, "use": str}],          # only what was found; `use` = how a story could use it
 "situations": [{"situation": str, "source": url | ""}],       # real moments the audience lives ('' = common life)
 "terms": [{"term": str, "meaning": str}],                     # words/memes/jokes this audience uses about the topic
 "risks": [{"risk": str, "source": url | ""}],                 # platform reach, legal, wrong facts to avoid
 "searched": [str]}                                            # the queries it ran
```
One call, `web=True`, model `room_model_research` (default `model_default`), effort `room_research_effort`
(`medium`). Validate: ≥3 facts each with an http(s) source; every list present.

## 2. model.json

Candidates: `voice_examples.load_reels()` joined with each run's `anatomy.json` (`read.topic`, `read.format_detail`,
`read.structure`, `format`, `production`, `measured.language`, views); not in `exclude_reels`; at least 40 words.
Ranked by (same format, same language, views); the top `room_model_candidates` (12) go to one call (model_default,
effort low) that picks the closest by **subject, tone and shape** for this story, with a reason, and up to 2 runners-up.
```
{"reel": id, "why": str, "also": [ids],
 "views": int, "format": str, "language": str, "duration": float,
 "transcript": str,                                  # every word, from voice_examples
 "beats": [{"t0", "t1", "role", "what"}],            # anatomy read.beats, verbatim
 "structure": str, "payoff": str, "notable": [str], "devices": [str]}
```

## 3. takes.json

One call (model `room_model_write` = `model_compose`, effort `room_write_effort` = high): **three very different
takes** (angle, tone, ending), each a story paragraph a person could tell in 30 seconds, built on the research and the
model reel's shape, and the creator's rough telling when there is one.
```
{"takes": [{"title": str, "angle": str, "tone": str,
            "story": str,                     # 5-9 sentences: who, what happens, why it matters, how it ends
            "point": str,                     # the one thing it says, in one sentence
            "value": str,                     # what the viewer leaves with
            "send_to": str,                   # the one person a viewer sends it to, and why
            "uses": [str],                    # which research facts/situations/terms it uses
            "shape": str}],                   # how it follows the model reel's beats
 "recommended": 0..2, "why": str,
 "chosen": int | None, "edited": str | None}  # the creator's pick (the CLI/test set takes `recommended`)
```
Validate: exactly 3 takes, distinct titles, every field non-empty.

## 5. words.json (the writer)

```
{"title": str, "seconds": int, "seconds_why": str,
 "speakers": [{"id": str, "name": str, "who": str}],      # 'narrator' allowed as a speaker id without an entry
 "lines": [{"speaker": str, "text": str, "beat": str}],   # beat: '' | hook | turn | rehook | point | punchline | ask
 "openings": [{"angle": "pain"|"number"|"question"|"surprise"|"claim", "line": str, "card": str}],  # exactly 5;
                                                          # openings[0].line == lines[0].text
 "end_card": str,                                         # silent CTA card, 2-5 words
 "send_to": str}
```
Only the spoken words: no pictures, delivery, Devanagari, scenes or sound. `text` is in the story's caption script
(Roman Hinglish, English or Devanagari Hindi, `language.py`). A spoken `ask` line only where the kind allows it
(rulebook); otherwise the ask is the silent end card. Validate: every line has a known speaker and non-empty text;
exactly one `point`; the last line is the `punchline`; 5 openings with distinct angles; the words fit the chosen
length (at most 15% short, `WORDS_SLACK`, and 5% long, `WORDS_OVER`: the narrator reads about `part_words_max` words in the length); and the
speech checks from decision 0023 (`scriptgen.speech_problems`: fragments only count in narration, not dialogue).

## 6. Punch-up (writers' room for the key moments)

`room_punchup` (writer model): for the `hook`, the main `turn` (or `point`) and the `punchline`, write
`room_punchup_options` (6) alternatives each, different in kind (not rewordings). `room_pick` (judge model, effort
medium, as a viewer of the audience) picks the best per moment, or keeps the original, with a reason. The chosen ones
replace their lines; `punchup_r<n>.json` keeps the options and the picks.

## 7. Judges

- `room_viewer` × `room_viewer_reads` (2), in parallel, fresh each time: a viewer from the audience reads the words
  only and answers: per line `watching | losing | swiped` + a note; `swiped_at` (line or null); `confusing`;
  `not_spoken` (lines); `send` {`yes`, `to`, `why`}; `remember`; `score` 1-10; `biggest_fix`.
- `room_vs_winner`: next to the model reel (its transcript and beats): `hold_up` yes | almost | no; `beats`; `drag`;
  `missing`; `scores` {hook, clarity, laughs, pace, point, ending} 1-5; `fixes` (top 5).
- A round **passes** when the mean viewer score ≥ `room_pass_score` (8; a 7 read as "meh" in the trial) and no viewer swiped. Otherwise the writer
  rewrites from both judges' notes (`room_write` with `note` + `previous`), up to `room_rounds` (2) rewrites. The kept
  version is the best by (no swipe, mean viewer score, hold_up), the earlier one on a tie. Judges model
  `room_model_judge` (= `model_compose`), effort `room_judge_effort` (medium).
- `judged_r<n>.json`: `{"round", "viewer": [reads], "winner": {...}, "mean": float, "swiped": bool, "passed": bool}`.

## 9. Direction (words locked)

`room_direct` (writer model, effort medium) turns `words.json` + the bible into the existing `script.json` part shape
(`scriptgen.SCHEMA` part: scenes with place, characters, transition_in, ambience, sfx; lines with speaker, hinglish,
devanagari, delivery, picture, beat) and the part fields (seconds, plan, hook, send_to, send_reason, takeaway, hud,
cliffhanger). Validate: the lines, in order, are exactly the words' lines (same speaker, same text after whitespace
normalisation; no line added, dropped, merged or split); speakers are bible ids or `narrator`. Beats map: hook→hook,
turn→turn, rehook→rehook, point→proof... (see `direct.BEAT_MAP`). Then `hooks.json` is written from `openings`
(each a variant replacing line 0) and the end card, so the Hooks step, five hooks and variants keep working.

## Config (config.yaml)

`room_model_research`, `room_research_effort`, `room_model_write`, `room_write_effort`, `room_model_judge`,
`room_judge_effort`, `room_viewer_reads`, `room_rounds`, `room_pass_score`, `room_punchup_options`,
`room_model_candidates`, `audience`. Rule texts and rule numbers live in the rulebook (`{{rules:room_*}}` slots).

## In the studio

A one-part story is written by the room (`raw["writer"] == "room"`, `reelgen/studio/story_room.py`); series and older
stories keep the classic writer. Its steps run in their own order (`stories.ROOM_STEPS`): Source → **Story** (the
`outline` key: research, model reel, three takes; the creator picks or edits one) → Story bible (from the take) →
**Script** (the room; a redo note goes to the same writer with the words the creator saw) → Hooks (pick among the five
openings; no call) → Retention (not used: `stories.NOT_USED`, approved, never stale, passed over) → cast and on. The
Script step shows the judged rounds and takes the creator's keep / meh / bad (`room/ratings.json`).
