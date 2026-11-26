# Templates: stories written on proven reels' skeletons

Decided 2026-11-26 (ADR 0048), after the creator's six picked horror reels showed that our script, hook and ask rules
worked against what winning reels do (`reports/reel-breakdowns/six-horror-winners.md`). The animation rules stay.

## The idea

The creator hands in reels that work (Instagram links). Each is read once into a **template**: the reel's skeleton,
not its story. That covers the hook type and shape, the hero's want, the beats with times, open loops, the climax, the
ending type, how it asks, what it puts on screen, who tells it and how fast. A story of that channel is then written as an
**original story on one template's skeleton**: same beats, same hook structure, same ending type, same ask, a new world,
new characters and new lines. How close is fine was decided by the creator on the first test (26 Nov 2026): a take may
retell the template's events and even its twist in our own world (Naam Mat Lena's "the elder calls the narrator's name"
became nani calling Golu); only its lines and names must never be reused. The writer sees only the skeleton's shape
(no pictures, on-screen text or quotes, `skeleton_text`); the judge sees everything and lists copied lines and names. The rules for these stories start
from zero and come only from the templates (rule ids `tpl.*`, kind `writer: template`).

A channel without templates (SpeakEZ today) is unchanged: the writers' room models on the reel study as before.

## Files

`library/templates/<id>/template.json` (local, not in git, like the rest of `library/`), with the downloaded reel and
its reading in `library/templates/<id>/media/` (`reel.mp4`, `scribe.json`, `sheet_<n>.jpg`). `<id>` is
`ig-<shortcode>` for Instagram reels and `yt-<id>` for YouTube Shorts.

```json
{
 "id": "ig-DgKnyQbIAoR",
 "url": "https://www.instagram.com/reel/DgKnyQbIAoR/",
 "name": "Naam Mat Lena",                       // a short name the creator recognises (editable)
 "account": "raatfiles", "posted": "2026-11-25",
 "duration_s": 63.2,
 "stats": {"likes": 152141, "comments": 1223, "views": null},
 "channels": ["theredriverr"],                  // which channels write on it (editable)
 "genre": "horror", "language": "hindi",        // the reel's own language (hinglish | english | hindi)
 "told_by": "first_person",                     // narrator | first_person | dialogue | text_only
 "pace_wps": 2.07,                              // measured: spoken words / duration (silences included)
 "sentence_words": 7.3, "fragment_share": 0.22, // measured: mean words a sentence; share of 1-3 word sentences
 "premise": "a folk belief says a death-messenger comes when it hears a name; the hero must not say one",
 "hook": {"type": "belief",                     // rule | belief | impossible_fact | premise | threat | question | summary | scene
          "shape": "the belief and its one rule in the first breath, as an elder said it",
          "first_picture": "close-up of a crying street dog's wet eye", "card": ""},   // card: words shown on screen at the start, "" when none
 "want": "the boy wants his sick grandmother safe",
 "beats": [{"t0": 0.0, "t1": 11.0, "role": "hook", "shape": "…", "on_screen": "…"}, …],
          // role: hook | setup | want | rules | backstory | escalation | loop | climax | twist | ask | end
          // shape: what happens in GENERIC terms (the move, not the content)
 "open_loops": ["what are the dogs looking at", "who is it for"],
 "climax": "the threat turns to the hero personally: his own name",
 "ending": {"type": "hook_turned",              // hook_turned | cliffhanger | reveal | vote | open_question | loop
            "shape": "the forbidden thing happens, said by the one person he trusted; it stops there"},
 "ask": {"kind": "send_text_after",             // none | send_text_after | spoken_vote | text_vote | spoken_follow | spoken_send
         "shape": "a send line as text over the last held frame, after the last spoken line", "text": "…"},
 "on_screen": [{"device": "keyword_colour", "use": "1-2 key words of a caption in red or yellow"}],
          // device: hud_counter | labels | keyword_colour | sfx_words | part_label | split_vote | handwritten_text |
          //         title_card | subtitles | other
 "humour": "",                                  // how it is funny, "" when it isn't
 "look": "round-headed flat 2D, dark blue night, green window glow",   // for reference only; our look stays ours
 "why_it_works": ["…"], "lessons": ["…"],       // lessons: transferable rules a writer could follow
 "transcript": [{"t": 0.1, "speaker": "narrator", "text": "…"}],      // only the judge's copy check sees it
 "made_at": "2026-11-26T15:00:00", "read_by": "claude-opus-5-5", "notes": ""   // notes: the creator's
}
```

## `reelgen/templates.py`

- `ROOT` (`library/templates`), `ENUMS` (the enum lists above)
- `list_templates(channel=None, genre=None) -> list[dict]`: newest first, without `transcript`; `channel` matches
  `channels`, `genre` matches `genre`
- `load(tid) -> dict`, `save(tid, data)`, `delete(tid)`, `update(tid, patch)` (only `name`, `channels`, `notes`)
- `for_story(channel, genre) -> list[dict]`: the channel's templates, else the genre's, excluding `told_by:
  text_only` (our reels are voiced; a text-only template is kept for later)
- `skeleton_text(t, words=False) -> str`: how a writer reads it (premise, hook, want, beats with times and roles,
  open loops, climax, ending, ask, on-screen devices, humour, who tells it, pace, lessons; no transcript); with
  `words=True` (the judge) also every line of the transcript
- `measure(transcript) -> dict`: `pace_wps`, `sentence_words`, `fragment_share`
- `add(url, channels, cfg, step=print) -> dict`: download (the reel study's `fetch.py`, Instagram through the
  Research browser profile), transcribe (ElevenLabs Scribe, audio events on), 1-frame-a-second contact sheets, one
  vision call (`prompts/template_read.md`, Opus) that writes the skeleton; measured fields come from code, not the model
- `reread(tid, cfg, step=print)`: read the kept media again (after a prompt change)
- CLI: `reelgen template add <url>... --channel <id>`, `reelgen template list [--channel]`, `reelgen template show <id>`,
  `reelgen template reread <id>`

## The writers' room on templates

A story is written on templates when it is a writers'-room story (`writer: room`) whose channel has templates and
`from_templates` is not false (New story's "Write on a winning reel's skeleton", on by default when templates exist).
`template` may force one. The story's kind gets `writer: template` (a new kind dimension `writer`: classic | room |
template, `rulebook.KIND_DIMS`), so rules can be tied to it.

| Stage | Classic room | On templates |
|---|---|---|
| Model (`model_reel.run`) | Picks a reel-study reel | `room_t_pick`: ranks the story's templates and gives 3 ids (the forced one 3 times); `model.json` `{"mode": "template", "templates": [...], "why": "...", "fit": {id: why}}` |
| Takes (`takes.run`) | 3 takes on one model | `room_t_takes`: take *i* on template *i*; each take also has `template` (id) and `map` (how this story fills the skeleton: the hook line idea, the want, the premise, the twist that turns the hook) |
| Words (`writer.write`) | `room_write` | `room_t_write` with the chosen take's template (`skeleton_text`); the checks follow the template (below) |
| Judges | Viewers + `room_vs_winner` | Viewers + `room_t_vs_template`: beat by beat against the skeleton, plus `copied` (lines, names or events taken from the template, which must be fixed) |
| Direction (`direct.run`) | `room_direct` | Same prompt with `{{template}}`: the template's first picture and each beat's on-screen devices |

Writer checks on templates (`writer.validate_words`):
- first line `hook`; last line `punchline`, or, when the template's ask is `spoken_vote`, last line `ask` (said by the
  narrator) right after the `punchline`; no other `ask` line, and none at all unless the ask kind starts with
  `spoken_`;
- `point` is optional (0 or 1);
- 3 openings with angles `skeleton` (the template's hook shape), `sharper`, `stranger`; `openings[0].line` is the first
  line; each `card` is the hook card text, "" allowed (no card) unless the template has a `hook.card`;
- `send_line` (the send text after the end) required when the ask is `send_text_after`, else ""; `vote`
  (`{"question", "yes", "no"}`, each 1-6 words) required when the ask is `spoken_vote` or `text_vote`, else null;
- `caption` required: line 1 a title hook in the template's language style, line 2 3-5 search words, at most 2
  hashtags on an optional line 3; no `twist_card`, `end_question` or `pinned_comment`;
- no fragment cap; no 5-angle openings; no `end_card` or `send_to` requirement;
- length: `seconds` from 0.6x to 1.4x the template's `duration_s` (within the auto range) unless the creator set it;
  words: `seconds x template pace_wps`, -20 % to +10 %.

## Cards on templates

`direct.build` sets on the part: `template` (id), `ask` (`{"kind", "text", "vote"}`), `hook_text` (the opening's
card, may be ""), `cta_text` = the send line (send_text_after), `cta_kind` "send" or "vote". Then:
- no black "Follow for Part N" outro on a template part (`series_part`), no twist card, no end question;
- `send_text_after`: card kind `send_after`, from just after the last line to the end, small text over the held
  last frame (the voice pads silence after the last line for its read time, like the outro);
- `spoken_vote`: card kind `vote` from the ask line's start to the end; `text_vote`: from just after the last line
  (silence padded for its read time, at least 4 s); a split card: the question on top, the two options on two halves
  (left / right, two colours), "COMMENT KARO" (in the story's language) under it;
- the hook card only when the opening has a card.
- The platform cuts make only the base cut for a template part (no question cut).
