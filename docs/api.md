# API

Served by `reelgen/studio/server.py` on :4101, reached through the Next rewrites on :4100. Shapes are in
`studio/src/lib/api/types.ts` (mirrored by `reelgen/studio/schemas.py`). Errors are `{"detail": ...}`:
400 bad input, 404 missing, 422 validation, 502 an upstream service (ElevenLabs, Freesound, Claude).

| Method | Path | Returns |
|---|---|---|
| GET | /api/health | `{ok: true}` |
| GET | /api/library | LibrarySummary: counts per kind, looks, harvested_at |
| GET | /api/library/{kind}?include_retired= | LibraryItem[], newest first (unused studio items by creation time) |
| GET | /api/library/{kind}/{id} | LibraryItem |
| PATCH | /api/library/{kind}/{id} | ItemPatch (name, summary, tags, retired) -> LibraryItem, stored in user.json |
| POST | /api/library/harvest | LibrarySummary after re-scanning work/ |
| POST | /api/library/cast/draw | DrawCharacterRequest -> Task (worker process, 1-3 min) |
| POST | /api/library/cast/{id}/redraw | RedrawCharacterRequest -> Task; the result is a new item with derived_from |
| POST | /api/library/looks | NewLookRequest (name, description, up to 6 PNG/JPEG/WebP screenshots, 5 MB each) -> Task `recreate_look` when screenshots are attached (looks v2), `make_look` (drafts the look and a sample sheet) when not; 400 on a non-image |
| POST | /api/library/looks/{id}/redo | RedoLookRequest (note) -> Task; drafts only, the worker passes the current draft with the note |
| POST | /api/library/looks/{id}/approve | -> LibraryItem (status ready; the look can now be picked for stories and characters); drafts with a finished sample only, else 400 |
| GET | /api/library/looks/{id}/recreation | -> LookRecreation: stage none / review / approved, the cropped reference, the look's breakdown (summary, layers, palette, must_capture) and the rounds (render, compare, svg, critique scores, differences) oldest first, best_round |
| POST | /api/library/looks/{id}/recreate | RecreateLookRequest (note?) -> Task `recreate_look`; the first run analyses the screenshots and draws up to `look_recreate_rounds` rounds, later runs add one; drafts with screenshots only, else 400 |
| GET | /api/library/looks/{id}/trace | LookTrace (looks v3): stage none / review / approved, refs (original + cleaned), traced subjects with crop, tidy PNG / SVG, compare, parts sheet, paths, diff, error; 404 unknown look |
| POST | /api/library/looks/{id}/trace | optional `{fresh: bool}` -> Task `trace_look` (clean screenshots, find subjects, cut into parts, trace; `fresh` redoes the cleaning); drafts with screenshots only, else 400. `POST /api/library/looks` with screenshots now starts this task too |
| POST | /api/library/looks/{id}/trace/approve | -> LookTrace; 400 until at least one subject was traced without error |
| POST | /api/library/looks/{id}/recreation/approve | ApproveRecreationRequest (round) -> LookRecreation (stage approved); 400 when the round doesn't exist |
| DELETE | /api/library/looks/{id} | -> {"ok": true}; drafts only (a ready look is retired with PATCH) |
| GET | /api/tasks, /api/tasks/{id} | Task[] newest first / Task |
| POST | /api/library/voices | AddVoiceRequest (ElevenLabs voice ID) -> LibraryItem with a TTS sample |
| POST | /api/library/voices/{id}/sample | VoiceSampleRequest -> LibraryItem (audio override in user.json) |
| GET | /api/freesound/search?q=&page= | FreesoundSearch (CC0 / CC BY only, 20 per page) |
| POST | /api/library/sounds | AddSoundRequest -> LibraryItem (downloads the HQ preview) |
| GET | /files/library/{kind}/{id}/{file} | the item's SVG / PNG / MP3 |
| GET | /api/sources | SourceFile[]: transcripts in input/ (.srt, .vtt, .json) |
| POST | /api/sources | UploadTranscriptRequest -> SourceFile (validated, at most 2 MB) |
| GET | /api/stories | StorySummary[] newest first: studio stories and stories made with the CLI |
| POST | /api/stories | CreateStoryRequest -> Story (source approved; the bible runs next). `language`: hinglish (default) / english / hindi |
| PUT | /api/stories/{id}/language | SetLanguageRequest `{language}` -> Story. Before the script exists it just changes; afterwards script, hooks, retention, storyboard, voices, sound and animate are marked stale (the drawings stay); 409 while a step runs |
| GET | /api/stories/{id} | Story: its steps (source, bible, script, hooks, retention, cast, kit, storyboard, voices, sound, animate) with their status |
| POST | /api/stories/{id}/steps/{step}/run | RunStepRequest `{note?, item?}` -> Task. 409 unless the previous step is approved and nothing runs; `item` (DrawingRef) redraws one picture on the cast or kit step once it has run |
| POST | /api/stories/{id}/steps/{step}/approve | Story (409 unless the step is waiting for approval) |
| GET | /api/stories/{id}/bible | StoryBible (character previews: the story's drawing, else the swapped-in library item's) |
| POST | /api/stories/{id}/bible/characters/{cid}/swap | SwapCharacterRequest -> StoryBible; keeps the character's role, marks later steps out of date |
| GET | /api/stories/{id}/script | StoryScript with checks, send test (and the pre-polish wording on stories polished before Polish left the flow) |
| PATCH | /api/stories/{id}/script/lines | LineEdit -> StoryScript |
| GET | /api/stories/{id}/design | StoryDesign: cast drawings, set angles, props, poses and views, drawn (src with ?v=mtime) or planned (src null) |
| GET | /files/work/{path} | a story's own drawings (work/<id>-design/...) |
| POST | /api/stories/{id}/steps/{step}/skip | Story: an optional step (retention) marked approved without running |
| GET | /api/stories/{id}/voices | StoryVoices: narrator, speaking characters with their voices and Voice Design previews, voiced parts and scenes |
| PUT | /api/stories/{id}/voices/narrator | SetVoiceRequest -> StoryVoices |
| PUT | /api/stories/{id}/voices/characters/{cid} | SetVoiceRequest (`library_id` null = the narrator reads them) -> StoryVoices |
| POST | /api/stories/{id}/voices/characters/{cid}/design | DesignVoiceRequest -> Task (ElevenLabs Voice Design, 3 previews) |
| POST | /api/stories/{id}/voices/characters/{cid}/keep | KeepVoiceRequest -> StoryVoices (saves the preview as a studio library voice and assigns it) |
| GET | /api/stories/{id}/retention | StoryRetention: checks and suggested rewrites per voiced part |
| GET | /api/stories/{id}/sound | StorySound: music bed, hit palette, per-part slots with up to 3 Freesound candidates |
| PUT | /api/stories/{id}/sound/slots/{slot_id} | ChooseSoundRequest -> StorySound (marks the mix out of date) |
| GET | /api/script-improvements | ScriptImprovements: the reviewed playbook draft (`source` = the reel-study export's metadata, `items` with Claude's or the creator's `mark` and `reason` and the `on` switch, `counts`), published `versions` newest first, `current` version, the `running` playbook task if any, and `trials` |
| POST | /api/script-improvements/refresh | ScriptImprovements after re-exporting the playbook from examples/reel-study (items whose text is unchanged keep their mark and switch; new or changed ones come back unmarked and off, `changed` true) |
| POST | /api/script-improvements/marks | Task `playbook_marks`: Claude marks every item fits / covered / not_applicable / clashes with a one-line reason and switches on what fits; never overrides a mark or switch the creator set |
| PATCH | /api/script-improvements/items/{id} | SetPlaybookItemRequest `{on?, mark?}` -> ScriptImprovements (the creator's own switch or mark); 404 unknown item |
| POST | /api/script-improvements/publish | PublishPlaybookRequest `{note}` -> ScriptImprovements with the new version (rules/playbook/v<N>.json); 400 when nothing is switched on |
| GET | /api/script-improvements/versions/{n} | PlaybookVersion (the switched-on items as published); 404 unknown version |
| POST | /api/script-improvements/trials | PlaybookTrialRequest `{story_id, part}` -> Task `playbook_trial` (one part written with and without the newest published playbook); 400 until a version is published and the story has its bible |
| GET | /api/script-improvements/trials/{id} | PlaybookTrial: `with_playbook` / `without_playbook`, each the written part, its estimated duration, ReelGen's own retention checks and the playbook's number checks |

The script step writes the newest published playbook into the script and hooks prompts (`{{playbook}}`, filtered for
the story's language); `StoryScript.playbook_version` and `hooks_playbook_version` say which version each was written
with (null: none published). The Retention check adds the playbook's number checks to each part (`id`
`playbook-N03` etc., status pass or warn, advice only: never offered as an automatic fix).

Every StorySummary / Story has `language` (hinglish | english | hindi). A script line's `hinglish` field is always what
the captions show and `devanagari` what the voice reads: Hinglish = Roman captions + Devanagari voice text; English =
the English line in both; Hindi = the Devanagari line in both (decision 0020).
