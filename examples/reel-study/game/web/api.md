# The game's database and page: the contract

`game/db.py` builds `game/game.db` (SQLite) from the game's files; `game/server.py` serves `game/web/index.html` and a
read-only JSON API on `http://127.0.0.1:4110`. The files (`game/rulebook.json`, `runs/reel-*/`) stay the source of
truth: the database is rebuilt from them in full after every step of the game (`deal.py` and `ledger.py` call
`db.sync()`), and when the server starts or the page's Refresh button is pressed.

**Fair play:** a run whose `runs/<reel>/seal.json` says `"sealed": true` is being played. Nothing of it goes into the
database except its id and `status: "in_play"`, and the server serves none of its pictures.

## Tables

```sql
meta(key TEXT PRIMARY KEY, value TEXT)          -- built_at (ISO time), rulebook_version, rulebook_updated
entries(id TEXT PRIMARY KEY, statement, applies_to, rank, status, source, born_from, added, note,
        wins INT, obvious INT, losses INT, shared_misses INT, cannot_tell INT, net REAL,
        reels_count INT, win_creators TEXT)     -- win_creators: JSON list
entry_log(entry_id, reel, round INT, t, claim, result, why)
entry_history(entry_id, date, reel, from_state, to_state, why)
reels(id TEXT PRIMARY KEY, source, creator, views INT, url, format, duration REAL, played, rulebook_version INT,
      status,                                   -- scored | dealt | in_play
      rounds INT, scored_rounds TEXT,           -- scored_rounds: JSON list
      book_total REAL, twin_total REAL, lead REAL, book_ends REAL, twin_ends REAL,
      hook_book REAL, hook_twin REAL, hook_lead REAL)
layer_scores(reel, guesser, layer, value REAL)  -- guesser book|twin; layer job|shape|picture|topic
rounds(reel, round INT, is_hook INT, scored INT, t0 REAL, t1 REAL, actual_said, actual_job, actual_summary,
       notes,                                   -- hook round only: what the guessers were told (Markdown)
       book_expected REAL, twin_expected REAL, lead REAL, locked_at, sealed_when_locked INT,
       book_sha, twin_sha, book_reasoning, twin_reasoning, PRIMARY KEY (reel, round))
candidates(reel, round INT, guesser, idx INT, confidence INT, said, job, job_note, shown, on_screen_text, change,
           ends INT, s_job INT, s_shape INT, s_picture INT, s_topic INT, total INT, ends_right INT, note)
claims(reel, round INT, idx INT, entry_id, claim, follows INT, inverted INT, came_true, twin_had_it INT, result, why)
surprises(reel, round INT, kind, text)          -- kind: both_missed | only_book | only_twin
shots(reel, round INT, t INT, file)             -- file name inside runs/<reel>/rounds/round_<n>/judge/
audits(reel, round INT, role, files_read INT, outside TEXT)   -- role book|twin|judge|briefer; outside: JSON list
```

`result` is one of `win`, `obvious`, `loss`, `shared_miss`, `cannot_tell`, `not_counted`.

## API (all GET except /api/sync; JSON; booleans are true/false, missing values null)

### `GET /api/overview`
```json
{"meta": {"built_at": "2026-11-21T07:10:00+05:30", "rulebook_version": 3, "rulebook_updated": "2026-11-21"},
 "counts": {"active": 26, "core_rule": 0, "rule": 0, "hypothesis": 26, "bench": 0, "common_sense": 0, "retired": 0,
            "reels_scored": 1, "reels_in_play": 0},
 "reels": [REEL, ...],
 "movements": [{"date": "2026-11-21", "reel": "reel-001", "entry_id": "E04", "statement": "...",
                "from_state": "hypothesis", "to_state": "rule", "why": "..."}]}
```
`counts.core_rule/rule/hypothesis` count active entries only. `reels` is newest id first. `movements` are the latest
20 entry moves, newest first (moves made by hand, with no reel, are included).

REEL:
```json
{"id": "reel-001", "source": "Video-81942.mp4", "creator": "", "views": null, "url": "", "format": "list",
 "duration": 17.39, "played": "2026-11-21", "rulebook_version": 1, "status": "scored", "rounds": 6,
 "scored_rounds": [0, 1, 2, 3, 4, 5], "book_total": 8.51, "twin_total": 8.54, "lead": -0.03,
 "book_ends": 0.83, "twin_ends": 0.97, "hook_book": 8.4, "hook_twin": 10.25, "hook_lead": -1.85}
```
A reel that is `in_play` or `dealt` has nulls for everything it does not have yet.

### `GET /api/entries`
A list of ENTRY, ordered: active first (core_rule, rule, hypothesis), then bench, common_sense, retired; by id inside.
```json
{"id": "E04", "statement": "...", "applies_to": "list", "rank": "hypothesis", "status": "active", "source": "...",
 "born_from": null, "added": "2026-11-21", "note": "", "wins": 0, "obvious": 5, "losses": 0, "shared_misses": 0,
 "cannot_tell": 1, "net": 0.0, "reels_count": 1, "win_creators": []}
```

### `GET /api/entries/<id>`
`{"entry": ENTRY, "log": [{"reel", "round", "t", "claim", "result", "why"}], "history": [{"date", "reel", "from_state", "to_state", "why"}]}`
(log in the order it happened; 404 `{"error": "no such entry"}`).

### `GET /api/reels/<id>`
```json
{"reel": REEL,
 "layers": {"book": {"job": 2.51, "shape": 2.14, "picture": 1.8, "topic": 2.06},
            "twin": {"job": 2.41, "shape": 1.93, "picture": 2.08, "topic": 2.12}},
 "rounds": [ROUND, ...]}
```
`layers` is null and `rounds` empty unless the reel is scored. Rounds in order, the hook round (0) first.

ROUND:
```json
{"round": 0, "is_hook": true, "scored": true, "t0": 0.0, "t1": 3.0,
 "actual_said": "Ten things to do...", "actual_job": "hook", "actual_summary": "...",
 "notes": "# What you know about the reel\n...",
 "book_expected": 8.4, "twin_expected": 10.25, "lead": -1.85,
 "locked_at": "...", "sealed_when_locked": true, "book_sha": "0c924af2cb2e...", "twin_sha": "...",
 "book_reasoning": "...", "twin_reasoning": "...",
 "candidates": {"book": [CANDIDATE, ...], "twin": [CANDIDATE, ...]},
 "claims": [{"entry_id": "E21", "claim": "...", "follows": false, "inverted": false, "came_true": "no",
             "twin_had_it": false, "result": "loss", "why": "..."}],
 "surprises": {"both_missed": ["..."], "only_book": ["..."], "only_twin": ["..."]},
 "shots": [{"t": 0, "url": "/shots/reel-001/0/actual_0m00s.jpg"}],
 "audits": [{"role": "book", "files_read": 3, "outside": []}]}
```
CANDIDATE (highest confidence first):
```json
{"idx": 0, "confidence": 50, "said": "...", "job": "hook", "job_note": "...", "shown": "...", "on_screen_text": "...",
 "change": "...", "ends": false, "s_job": 3, "s_shape": 2, "s_picture": 2, "s_topic": 3, "total": 10,
 "ends_right": true, "note": "the judge's line"}
```
404 `{"error": "no such reel"}`.

### `GET /shots/<reel>/<round>/<file>`
A screenshot from `runs/<reel>/rounds/round_<round>/judge/<file>`. Only `reel` like `reel-001`, a whole-number
round and a file like `actual_0m03s.jpg`; never for a sealed run. 404 otherwise.

### `POST /api/sync`
Rebuilds the database now. `{"ok": true, "built_at": "..."}`, or `{"ok": false, "error": "..."}` with status 500.

## Playing a reel from the page (jobs)

A **job** is one reel being played from the page. Its folder is `examples/reel-study/jobs/<job-id>/` (`job-YYYYMMDD-HHMMSS`).
`server.py` creates it on upload and starts `game/runner.py start <job-id>` as its own process (so a server restart does
not stop a game); the runner does every step and rewrites `job.json` after each event (written to `job.json.tmp`, then
`os.replace`). The server never writes `job.json` after creating it: it asks the runner to stop by creating the empty
file `jobs/<id>/cancel`. Only one job runs at a time.

Files in a job folder: `job.json`, `runner.log` (the runner's stdout and stderr), `cancel` (only when asked to stop),
`calls/<name>.json` (one per Claude call: the prompt text, the names of the attached images, the answer, seconds taken,
the model that served it and the cost the CLI reports).

### job.json
```json
{"id": "job-20261121-093000", "created": "2026-11-21T09:30:00+05:30",
 "status": "ready",              // ready | running | done | failed | cancelled
 "video": {"original_name": "my reel.mp4", "file": "input/upload-20261121-093000.mp4", "size": 10600250,
           "duration": 45.0},
 "meta": {"creator": "C", "views": 50000, "format": "list", "url": ""},
 "estimate": {"rounds": 14, "calls": 62, "minutes": 9},
 "reel": null,                   // "reel-003" once dealt
 "pid": null,                    // the runner's process id while it runs
 "stage": null,                  // key of the stage now running
 "stages": [{"key": "breakdown", "label": "Breaking the reel down", "status": "pending", "done": 0, "total": 1,
             "started": null, "ended": null}],
 "rounds": [{"round": 0, "hook": true, "t0": 0.0, "t1": 3.0,
             "book": "pending", "twin": "pending", "judge": "pending",   // pending | running | done | failed
             "book_said": null, "twin_said": null, "actual_said": null,
             "book_total": null, "twin_total": null, "lead": null}],
 "log": [{"t": "2026-11-21T09:30:02+05:30", "text": "Breakdown done: 45.0 s, 45 screenshots, 120 words"}],
 "error": null,
 "result": null,                 // when done: {"lead", "hook_lead", "book_total", "twin_total", "movements": [...], "new_entries": [{"id", "statement"}]}
 "calls_made": 0, "cost_usd": 0.0}
```
Stage keys, labels and totals, in order: `breakdown` "Breaking the reel down" (1), `deal` "Locking the reel away" (1),
`notes` "Note-taker writes notes for the hook round" (1), `guesses` "Guessing every round" (2 per round, hook included),
`lock` "Fingerprinting the guesses and unlocking the reel" (1), `judges` "Judging every round (Jev; Opus re-checks the claims Jev is unsure of)" (1 per round),
`score` "Scoring and moving the beliefs" (1), `propose` "Writing new hypotheses" (1).
`rounds` is filled once the reel is dealt (empty before). `log` keeps the last 200 lines. `estimate.calls` (Opus runs) = 1 + 2 ×
(rounds + 1) + (rounds + 1) + 1 (notes, guesses, at most one re-check of unsure claims per round, new hypotheses);
`estimate.jev_requests` = 2 × (rounds + 1); `estimate.minutes` = ceil(calls / 8). The job also counts `jev_requests`,
`jev_tokens` and `jev_cost_usd` (Jev: $0.042 per million input tokens).

### Routes (all JSON)
- `POST /api/upload?filename=<name>&creator=<s>&views=<n>&format=<s>&url=<s>` with the raw video as the body (not
  multipart; `Content-Length` required, at most 300 MB; .mp4 .mov .m4v .webm .mkv). Saves it as
  `input/upload-<stamp>.<ext>`, reads its length with ffprobe, creates the job with status `ready` and its estimate,
  returns the job. 400 with `{"error"}` for a bad file.
- `POST /api/jobs/<id>/start`: starts (or, for `failed` / `cancelled`, resumes) the job. 409 `{"error"}` if another
  job is running or this one is not startable. Returns the job.
- `POST /api/jobs/<id>/cancel`: creates the `cancel` file. Returns the job.
- `POST /api/jobs/<id>/discard`: only for `ready`: deletes the uploaded video and the job folder. `{"ok": true}`.
- `GET /api/jobs`: the jobs, newest first, each without `log` and `rounds` (add `"rounds_done"`: rounds whose judge is
  done).
- `GET /api/jobs/<id>`: the whole job.json. 404 `{"error": "no such job"}`.
A job whose status is `running` but whose `pid` is no longer alive is reported as `failed` with error
"the runner stopped unexpectedly" (the server reports it so; the runner fixes job.json when resumed).

## Writing scripts with the rulebook (the "Write a script" tab)

A **script** is a creator's request (any material: a topic, notes, an article, a transcript) turned into a reel script
by Opus, twice: once **with** the current rulebook and once **without** it, so the creator can see what the rules
change. Every run is a **version**; running again adds a version, never overwrites one, so versions can be compared
(the same request under different rulebook versions, or two runs of the same version).

Files are the source of truth, in `examples/reel-study/scripts/<script-id>/` (`script-YYYYMMDD-HHMMSS`):
- `request.json`: `{"id", "created", "title": "" | <the first version's title>, "material": str, "language":
  "english" | "hindi" | "hinglish", "seconds": int (10-180), "format": "auto" | "list" | "story" | "explainer" | "demo"
  | "opinion" | "news" | "skit" | <free text>, "production": "any" | "talking head" | "2D animation" | "screen
  recording" | "b-roll and voiceover" | <free text>, "audience": str, "notes": str}`
- `v<N>.json` (N = 1, 2, …), written by `game/scriptwriter.py write <script-id> <N>` in its own process
  (`.tmp` + `os.replace`):
```json
{"version": 2, "created": "...", "status": "writing",          // writing | done | failed
 "request": {<a copy of request.json as it was when this version was written>},
 "rulebook_version": 7, "rulebook_active": 18, "rulebook_rules": ["E10"],   // ids at rank rule or core rule
 "model": "claude-opus-5-5",
 "with_rules": SCRIPT | null, "without_rules": SCRIPT | null,   // null while writing or if that half failed
 "metrics": {"with_rules": METRICS | null, "without_rules": METRICS | null},
 "error": null, "seconds": 61.2, "cost_usd": 0.41, "pid": 12345}
```
SCRIPT (also the JSON schema the writer answers with; `briefs/writer.md` explains every field):
```json
{"title": str, "logline": str, "cover_text": str,
 "beats": [{"t0": 0.0, "t1": 3.0, "job": "hook", "said": str, "said_roman": str, "on_screen": str, "picture": str,
            "camera": str, "sound": str, "delivery": str, "note": str, "rules": ["E10"]}],
 "rules_followed": [{"id": "E10", "how": str}], "rules_not_followed": [{"id": "E23", "why": str}],
 "director_notes": str}
```
`job` is one of the game's jobs (hook, promise, proof, list_item, turn, explain, story, payoff, ask, other). For the
version without the rulebook, `rules`, `rules_followed` and `rules_not_followed` are empty.
METRICS (computed in code): `{"beats": n, "words": n, "seconds": <last t1>, "spoken_seconds": <words / pace: 2.8 words
a second for English, 2.5 for Hindi and Hinglish>, "words_per_second": x, "first_words": "<the first 8 spoken words>",
"rules_cited": {"E10": 5, ...}, "jobs": {"hook": 1, "list_item": 6, ...}, "problems": [str]}` where `problems` lists
checks that failed after the retries (beats not in order, a gap or overlap over 0.3 s, the last beat ending more than
15% away from the asked length, a cited id that is not an active rulebook entry, a Hindi line without Devanagari or
without `said_roman`, a Hinglish line in Devanagari).

### Routes (all JSON)
- `POST /api/scripts` with a JSON body `{"material", "language", "seconds", "format", "production", "audience",
  "notes"}` (material required, 20 to 20,000 characters): creates the script folder, `request.json` and `v1.json`
  (status writing), starts the writer, returns the script (as GET below). 400 `{"error"}` on bad input.
- `POST /api/scripts/<id>/versions`: writes another version of the same request (optionally a JSON body with any of
  the request fields to change first; the change is saved to request.json and copied into the new version). 409 if a
  version of this script is still writing. Returns the script.
- `GET /api/scripts`: newest first: `[{"id", "created", "title", "language", "seconds", "format", "versions": n,
  "latest": {"version", "status", "rulebook_version"}}]`.
- `GET /api/scripts/<id>`: `{"request": ..., "versions": [<every v<N>.json, oldest first>]}`. A version whose status
  is writing but whose `pid` is dead is reported as failed with error "the writer stopped unexpectedly".
- Ids must match `^script-\d{8}-\d{6}(-\d+)?$`.

## Adding reels by link (the queue)

The creator pastes Instagram reel links; nothing else is asked. Each link becomes a job with
`"source": {"kind": "link", "url": "<canonical https://www.instagram.com/reel/<code>/>", "shortcode": "<code>"}`
(uploaded videos get `"source": {"kind": "upload"}`; old jobs without `source` are uploads). A link job starts with
`"status": "queued"`, `"video": null`, `"estimate": null`.

**The queue worker** (`game/queue_worker.py`, one process at a time, pid in `jobs/queue.pid`; the server starts it
whenever there is work and it is not running) loops until there has been nothing to do for 60 s:
1. **Fetch** up to 2 queued link jobs at a time (`runner.fetch_job`): `game/fetch.py` runs yt-dlp with the creator's
   Edge login (`--cookies-from-browser "edge:Profile 1"`, overridable with the env `REEL_GAME_COOKIES`), downloads the
   reel to `input/ig-<shortcode>.mp4` and reads its details. The job gets `video` (as for uploads), `estimate`, and
   `meta` = `{"creator": <the account handle, e.g. "adilet.fndr">, "creator_name": <display name>, "views": null,
   "likes": int|null, "comments": int|null, "posted": "YYYY-MM-DD"|null, "caption": str, "format": "auto",
   "url": <canonical url>}`; the `fetch` stage is done and the status becomes `waiting`. Failures (private reel, login
   needed, not a video) set status `failed` with a plain error.
2. **Play** the oldest `waiting` job (by `created`) when no job is `running` with a live pid: `runner.py start <id>`,
   and wait for it. One reel plays at a time, in the order added, because each reel moves the rulebook the next one
   is played against.

**The caption is never shown to the game** (it gives the content away): it lives in job.json and on the page only.
**Views** stay null until the creator types them in (or a later browser agent reads them).

**Stages.** Every job now begins with `fetch` "Downloading the reel and its stats" (1); for uploads it is done at
creation. After the note-taker's notes, a job whose `meta.format` is "auto" (or empty) gets the format from the
notes: list, story, explainer, demo, skit, opinion or news when the notes' `format` says so (by keyword), otherwise the
notes' own words; the log says which.

### Routes
- `POST /api/links` with `{"links": "<any text containing links>"}`: finds every instagram.com `/reel/<code>`,
  `/reels/<code>` or `/p/<code>` link (other text ignored), skips ones already in a job (same shortcode) and repeats,
  creates a queued job per new link (`runner.new_link_job(url)`), makes sure the worker runs, and returns
  `{"added": [<job ids>], "skipped": [{"url", "why"}]}`. 400 if no link is found.
- `POST /api/jobs/<id>/start`: for `ready`, `failed` or `cancelled` jobs, sets status `waiting` (a failed link job
  with no video yet goes back to `queued`) and makes sure the worker runs. 409 if the job is running. Returns the job.
- `POST /api/jobs/<id>/details` with any of `{"creator", "views", "url", "format"}`: updates the job's meta; when the
  job's reel is already scored, also records them on the reel (`ledger.update_reel_info`), which re-labels its wins
  under the new creator and rewrites its report and the rulebook page. Returns the job.
- `GET /api/queue`: `{"worker": {"running": bool, "pid": int|null}, "queued": n, "waiting": n, "playing": <job id or
  null>, "fetching": [<job ids>]}`.
- `GET /api/jobs` rows also carry `source`, `meta.creator`, `meta.likes`, `meta.views` and `meta.format`.

## Instagram stats (kept for every link job)

`fetch.py` reads Instagram's own media details (the `api/v1/media/<id>/info/` response yt-dlp fetches anyway, saved
with `--write-pages`). Nothing else is asked of Instagram: follower counts are not in that response, and the game does
not call Instagram's profile API itself. Followers are typed in once per creator with **Edit details** (or, later, read
off the profile page by a browser agent) and remembered in `jobs/creators.json`
(`{handle: {"followers", "set_at"}}`), so every reel of that creator gets them.

**Kept in full:** every raw media response, as received, in `jobs/<id>/instagram/media-<YYYYMMDD-HHMMSS>.json`.

**The shortlist** goes into `meta` (what the page and the database show), and the game never sees any of it:
```json
{"creator": "adilet.fndr", "creator_name": "Adilet", "creator_id": "26455618998", "verified": false,
 "account_type": "creator",                // personal | business | creator | null
 "followers": 210000,                       // from jobs/creators.json; null until typed in for this creator
 "views": 1652776, "likes": 37212, "comments": 7096, "shares": 32963, "reposts": 1207,
 "counts_hidden": false,                    // the creator hid like/view counts
 "posted_at": "2026-10-18T09:06:42+00:00", "posted": "2026-10-18",
 "age_days": 34.1,                          // at stats_fetched_at
 "views_per_day": 48470, "share_rate": 19.9, "like_rate": 22.5, "comment_rate": 4.3,   // per 1,000 views
 "views_per_follower": 7.87,
 "language": "en", "has_audio": true,
 "audio": {"kind": "original" | "music" | null, "title": str, "artist": str, "reels_using_it": int|null,
           "trend_rank": int|null},
 "collab_with": ["handle"], "paid_partnership": false, "affiliate": false, "ai_label": str|null,
 "remixed": bool|null, "from_template": bool,
 "caption": str, "url": str, "format": "auto" | <label>, "stats_fetched_at": "<ISO time>"}
```
**History:** `job["stats_history"]` is a list of snapshots, oldest first, one per fetch or refresh:
`{"fetched_at", "views", "likes", "comments", "shares", "reposts", "followers"}`.

### Routes
- `POST /api/jobs/<id>/refresh`: for a job with an Instagram link (`source.url`, or a typed-in `meta.url` of an old
  upload): reads the media details again (no download), saves the raw file, updates `meta` (followers from
  `jobs/creators.json`), appends a snapshot. When the job's reel is scored, the reel's creator (the
  handle) and views are recorded on it too (`ledger.update_reel_info`). The work runs in a short background process
  (`python game/runner.py refresh <job-id>`); the route returns the job at once with `"refreshing": true` set in
  job.json, which the process clears. 400 when the job has no Instagram link.
- `POST /api/jobs/<id>/details` also accepts `followers` (int ≥ 0 or null): saved for the job's creator in
  `jobs/creators.json`, then every job of that creator gets `followers` and `views_per_follower` recomputed.
- REEL rows in `/api/overview` and `/api/reels/<id>` gain, from the reel's job (latest snapshot): `likes`, `comments`,
  `shares`, `share_rate`, `views_per_day`, `followers`, `views_per_follower`, `posted`, `language`, `verified`
  (nulls when unknown). `views` keeps coming from the rulebook record.

## What goes with doing well

`GET /api/performance?metric=<share_rate | views_per_day | views_per_follower>` (default `share_rate`; 400 with
`{"error": "unknown metric"}` for anything else). It does not change the game; it reads each belief's claims against how
the reels did.

- Scored reels with a value for the metric are sorted by it and split at the median: the top half is "better", the
  bottom half "worse" (with an odd count the middle reel is in neither). Fewer than 4 such reels gives
  `"enough_reels": false`, `"beliefs": []`, `"reels": []`.
- Beliefs: active, common sense and retired (not the bench). From `entry_log` on the reels used, a claim **held** when its
  result is win or obvious and **failed** when loss or shared_miss; cannot_tell and not_counted are ignored.
- Per side (`better`, `worse`): `held`, `scored`, `reels` (with at least one scored claim), `held_rate` (0-1, 2 decimals,
  null when nothing scored). `difference` is better minus worse (null when either side has no rate).
- `verdict`: "not enough data" unless each side has at least 2 reels and 5 scored claims; otherwise "goes with doing
  well" at a difference of +0.20 or more, "goes with doing worse" at -0.20 or less, else "no difference". Beliefs with a
  data-backed verdict come first, by difference, highest first.
- Also returned: `metric`, `label`, `reels_with_metric`, `reels_scored`, `median`, `reels` (`id`, `creator`, `value`,
  `side`, `lead`, `hook_lead`) and `lead_by_side` (`better`, `worse`: the rulebook's average lead on each half).

## The playbook (anatomies, patterns, research passes)

After a reel is played and judged, the runner's `anatomy` stage takes the whole reel apart (`anatomy.py`): part
measured in code (speech, pauses, picture changes), part read by Opus from the timed transcript and one screenshot a
second (hook, beats, turns, payoff, faces and text on screen, ending). Opus never sees stats, the caption or the
game's results. Every 5 newly taken-apart reels the `research` stage runs one research pass (`research.py`) across
all anatomies with a fixed checklist of aspects: it keeps, changes or drops the playbook's patterns (each names the
reels that show it; code keeps it only if it holds for at least half of the reels in its scope) and adds up to 5
hypotheses to the rulebook for the game to test. `playbook.py` puts it together for the writer. Files:
`runs/<reel>/anatomy.json`, `game/playbook.json` (patterns and passes), `game/research/pass_<n>.json`,
`game/PLAYBOOK.md`.

Two new stages at the end of every job: `anatomy` ("Taking the whole reel apart for the playbook") and `research`
("Research pass across all reels (every 5 reels)"). Neither can fail a played reel: a problem is logged and the stage
is marked done.

### `GET /api/playbook[?format=list]`
`format` is one of list, story, explainer, demo, skit, opinion, news (omit for all reels).
```json
{"version": 1, "updated": "2026-11-21T15:00:00+05:30", "format": "all", "reels": 16,
 "formats": [{"format": "list", "reels": 6}, {"format": "skit", "reels": 3}], "min_format_reels": 3,
 "proven": [ENTRY], "patterns": [PATTERN], "dropped": [PATTERN], "confirmed": [ENTRY], "testing": [ENTRY],
 "numbers": NUMBERS, "numbers_all": NUMBERS,
 "choices": [{"label": "Hook type", "counts": [["story_in_motion", 4], ["bold_claim", 3]], "reels": 16}],
 "passes": [PASS],
 "research": {"due": false, "new_reels": [], "every": 5, "reels": 16, "passes": 1, "wait_for": 5,
              "running": null, "aspects": [["hook", "Hook: the first 3 seconds; ..."], ["promise_proof", "..."]]},
 "anatomy": {"made": ["reel-001"], "missing": [], "running": null},
 "writer_view": "# The playbook (version 1; ...)\n...", "citable": ["P01", "E09", "N01"]}
```
- `proven`: active rulebook entries ranked rule or core rule. `confirmed`: common-sense entries plus retired entries
  checked at least 20 times that held (win or obvious) at least 70% of the time. `testing`: active hypotheses.
  With a format, only entries for all, hook or that format.
- `patterns`: active ones (for the format, or all). `dropped`: every dropped pattern. `passes`: newest first.
- `numbers` is for the chosen format (all reels when none); `numbers_all` is always all reels.
- `running` (research and anatomy): null, or `{"pid": 123, "started": "ISO time"}`.

ENTRY: `{"id", "statement", "applies_to", "rank", "status", "source", "born_from", "added",
"tally": {"wins", "obvious", "losses", "shared_misses", "cannot_tell"}, "checks": 293, "held_share": 0.75}`

PATTERN: `{"id": "P01", "aspect": "hook", "applies_to": "all", "statement", "number": "first word by 0.5 s" or "",
"evidence": ["reel-003"], "against": ["reel-009"], "scope_reels": 16, "support": 0.81,
"strength": "nearly all" | "most" | "about half", "status": "active" | "dropped", "added": "2026-11-21", "pass": 1,
"last_pass": 1, "history": [{"pass": 1, "what": "added" | "changed" | "dropped", "was"?: "old statement", "why"?: "..."}]}`

NUMBERS: `{"scope": "all" | "<format>", "reels": 16, "rows": [{"id": "N01", "label": "First spoken word starts at",
"unit": "s" | "%" | "", "n": 16, "median": 0.27, "low": 0.14, "high": 0.38, "min": 0.0, "max": 0.9}]}`. `low`/`high`
are the middle half (25th and 75th percentile). A `%` value is a share from 0 to 1 (show `round(100 * v)%`). A row
with `n` 0 has no median, low or high.

PASS: `{"n": 1, "at": "ISO", "reels": ["reel-001"], "attempts": 1, "left_out": ["problems the last answer still
had"], "model", "seconds", "cost_usd", "findings": [{"aspect": "hook", "finding": "..."}], "kept": ["P01"],
"changed": [], "new": ["P02"], "dropped": [], "hypotheses": ["E70"]}`

### `GET /api/reels/<id>/anatomy`
The reel's `anatomy.json`, or 404 `{"error": "no anatomy yet"}` (also while the reel is being played).
```json
{"reel": "reel-007", "version": 1, "made": "ISO", "model": "claude-opus-5-5", "seconds": 27.8, "cost_usd": 0.0,
 "screenshots_sent": 30, "format": "list", "production": "talking_head",
 "measured": {"duration_s": 29.33, "words": 94, "words_per_second": 3.2, "words_per_second_by_third": [3.07, 2.97, 3.58],
              "first_word_s": 0.32, "hook_words": "Before you build ...", "words_in_first_3s": 9, "silences": 0,
              "longest_silence_s": 0.0, "silent_share": 0.0, "silent_tail_s": 0.4, "speakers": 1,
              "speaker_switches": 0, "sound_tags": [{"t": 28.6, "tag": "[laughs]"}], "language": "eng",
              "picture": {"seconds": 30, "big_changes": 2, "change_seconds": [4, 9], "changes_per_10s": 0.67,
                          "longest_still_s": 3, "mean_difference": 6.1}},
 "read": {"format", "format_detail", "production", "topic", "audience",
          "hook": {"said", "on_screen", "picture", "type", "promise", "promise_clear_at": 1.0},
          "first_proof": {"t": 4.0, "what"}, "beats": [{"t0": 0, "t1": 3.3, "role": "hook", "what", "picture"}],
          "turns": [{"t": 3.5, "kind": "so", "what"}], "payoff": {"t": 23.4, "what"},
          "retention_devices": [{"t": 4, "device": "list_counter", "what"}],
          "frames": [{"t": 0, "face": true, "text": "Building a Startup?", "framing": "close"}],
          "on_screen_text_style": "mixed",
          "sound": {"music": "unknown", "sound_effects": "unknown", "voice": "one_narrator", "notes"},
          "ending": {"type": "ask", "last_line", "ask": "comment_keyword", "ask_text", "loops": false},
          "emotions": ["aspiration"], "structure", "notable": ["..."]},
 "derived": {"face_share": 1.0, "face_in_first_3s": true, "text_share": 0.93, "text_in_first_3s": true,
             "framing_changes": 0, "beats": 8, "beat_length_s": 3.66, "roles": {"list_item": 5},
             "turns": 3, "turns_per_min": 6.14, "devices_per_min": 18.4, "promise_clear_s": 1.0,
             "first_proof_s": 4.0, "payoff_position": 0.8}}
```
Beat `role` is one of hook, promise, proof, list_item, turn, explain, story, payoff, ask, other.

### `POST /api/research` and `POST /api/anatomy`
Start a research pass now (even if none is due), or make the anatomies that are missing, in the background.
202 `{"ok": true, "kind": "research", "pid": 123}`; 409 `{"error": "..."}` when one is already running or (research
only) while a reel is being played.

### Scripts written with the playbook
The "with" half of every new script version is written with `playbook.writer_view` instead of the bare rulebook. A
version also holds `playbook_version`, `playbook_reels` (anatomies it was built from), `playbook_patterns` (ids), and
`checks`: `{"scope": "all" | "<format>", "reels": 16, "pace_note": "pace measured on 16 english reels" | "pace not
checked: only 0 hinglish reels taken apart (...)", "with_rules": [CHECK] | null, "without_rules": [CHECK] | null,
"retry": null | {"missed_before": ["N03", "N06"], "missed_after": ["N03"] | null, "problems_after": [], "kept":
"rewrite" | "first"}}`. Words a second (N04) is measured only on reels in the script's language and not checked when
fewer than 3 such reels are taken apart. When the playbook half misses any number, it is sent back once with the misses
listed (the half without the playbook never is); the rewrite is kept only if it passes the timing and language checks
and misses fewer numbers (`missed_after` is null when it failed those checks).
CHECK `{"id": "N04", "label": "Words a second", "script": "3.1", "winners": "3.08 to 3.68 (median 3.38)",
"ok": true, "verdict": "in line" | "lower than most winners" | "higher than most winners" | "later than most winners" |
"fewer than most winners" | "none in the script"}`. Citable ids in a beat's `rules` are now any id in the playbook
(E…, P…, N…).

## Families, techniques and the waiting shelf (21 Nov 2026)

Every research pass ends with a **compression** call (`research.compress`, brief `briefs/compressor.md`): each
hypothesis written from one reel (`born_from` a reel) is kept, folded into a **family** (a new general hypothesis the
game tests in place of its members; code requires members from at least 2 different reels), or kept as a
**technique** (too specific to test; the writer gets it as an idea). Family members also become techniques. A pass
with no new reels since the last one proposes no new hypotheses.

- New entry status `technique` (in `game.db` `entries.status`, between common sense and retired). Entries carry
  `technique` (the move as one line for the writer), `merged_into` (the family's id) and, on a family, `family_of`
  (member ids).
- **Waiting** is computed, not stored: an active hypothesis for one kind of reel (not all or hook) with no checks, that
  no reel of its kind has met since it was written. It stays in the guessers' rulebook (tagged with its kind) but
  takes no place under the cap of 40.
- `GET /api/entries` and `/api/entries/<id>`: every ENTRY gains `waiting` (bool), `technique`, `merged_into`,
  `family_of` (list or null).
- `GET /api/playbook` gains `techniques` ([ENTRY + `technique`, `merged_into`]), `families` ([ENTRY + `family_of`]),
  `wanted` (as below), and each `testing` item gains `waiting`. Each PASS gains `compress`: null or
  `{"families": [{"id": "E75", "statement", "members": ["E58", "E59"]}], "techniques": ["E58", …], "kept": ["E44"],
  "left_out": [...], "attempts", "seconds", "cost_usd"}`. The writer view has a section "Techniques seen in winning
  reels (ideas, not rules)" before "Being tested".
- `GET /api/wanted` → `[{"format": "skit", "waiting": ["E58", "E60"], "played": 1, "taken_apart": 3, "why": "2
  hypotheses wait for a skit reel to be tested; the playbook needs 3 skit reels for its own numbers (has 1)"}]`, the
  kinds the game and the playbook are short of, most needed first; `[]` when nothing is short.

## Creator advice (reels that teach content creation)

After the anatomy, the job's `advice` stage (`advice.py`) asks Jev whether the reel teaches making content (one yes/no
judgment). If it does (probability ≥ 0.5), Opus writes down each piece of advice (`briefs/advisor.md`) and Jev
compares each in-reel piece with every pattern and belief (agrees / contradicts / unrelated, kept when ≥ 0.7).
`status`: `backs` (agrees with something we have), `clashes` (contradicts something), `new`, or `off_screen`
(posting times, hashtags: kept to read, used by nothing). New and clashing in-reel advice are **leads**: the next
research pass gives each a verdict from the anatomies: `pattern` (most reels do it), `hypothesis` (worth testing in
the game; the hypothesis carries `from_advice`), or `not_seen`. Files: `runs/<reel>/advice.json`,
`game/playbook.json` → `advice_verdicts`.

- `GET /api/reels/<id>/advice` → `{"reel", "made", "teaches_p": 0.93, "teaches": true, "items": [ITEM], "jev_tokens",
  "extract": {"model", "seconds", "cost_usd", "attempts", "left_out"} | null}`; 404 `{"error": "no advice yet"}`.
- ITEM: `{"id": "reel-012#2", "advice", "quote", "t", "aspect", "platform": "short_video" | "any_social" |
  "text_post" | "other", "visible": "in_reel" | "off_screen", "followed_here": "yes" | "no" | "not_applicable",
  "followed_why", "agrees": ["P05"], "contradicts": [], "status"}`.
- `GET /api/playbook` gains `advice`: `{"checked": 24, "missing": ["reel-025"], "teaching": [{"reel", "teaches_p",
  "items"}], "items": [ITEM + "reel" + "verdict": null | {"pass", "verdict", "why", "hypothesis": "E80" | null}],
  "backing": {"P05": ["reel-012#1"]}, "leads_waiting": ["reel-012#3"], "running": null | {"pid", "started"}}`.
- `POST /api/advice` checks every reel that has an anatomy and no advice yet, in the background (202, or 409 when
  already running).
- A hypothesis that came from advice has `from_advice` (the ITEM id) and the source "research pass N (creator advice
  …)".
