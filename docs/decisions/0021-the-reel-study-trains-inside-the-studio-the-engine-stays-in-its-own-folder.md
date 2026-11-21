## Context

Decision 0019 brought the reel-study playbook into ReelGen through the Script improvements page, but the training
itself stayed on the experiment's own page (examples/reel-study/game/server.py + web/index.html on 127.0.0.1:4110):
adding reels by Instagram link, playing them through the prediction game, the reel pages with their stats, the
rulebook, research passes, anatomy, creator advice and the script writer. On 21 Nov 2026 the creator asked why adding
reels was still hidden in that other page: moving "all" meant the training part too.

## Decision

- **The studio is the only place to work.** A sidebar group *Reel study* holds: Reels (`/reel-study/reels`: add links
  or upload a video, the queue, the reels played; each reel's page with its video, score, rounds, anatomy, creator
  advice and Instagram stats, Edit details, Refresh stats; each run's live progress at `/reel-study/jobs/<id>`),
  Rulebook (beliefs, each belief's history and checks, what goes with doing well), Playbook (patterns, numbers,
  techniques, what is being tested, research passes, creator advice, reels wanted, and buttons for a research pass,
  missing anatomies and the advice check), Write a script (any material, with and without the playbook, versions
  compared) and Script improvements (moved here from Stories, unchanged).
- **The engine stays in examples/reel-study.** Its logic moved out of the old page's HTTP handler into
  `game/service.py` (plain functions raising `ApiError(status, message)`); the old `server.py` keeps only HTTP and calls
  the same functions, so its tests still cover them. The studio's `reelgen/studio/reel_study.py` routes
  (`/api/reel-study/...`) import that module (its folder is appended to `sys.path`, so it never shadows anything) and
  pass the engine's JSON through unchanged; the contract stays `examples/reel-study/game/web/api.md`. Only the request
  bodies have studio schemas (`Study*Request`).
- Long work keeps running in the engine's own processes (queue worker, runner, research, anatomy, advice, script
  writer), so restarting the studio never stops a game. The studio polls while something runs.
- **The old page retires:** it is no longer started (its launch entry is gone); its files stay until the creator says
  to remove them.
- **Each reel's key records go into git** (examples/reel-study/.gitignore): its anatomy and creator advice
  (`runs/<reel>/anatomy.json`, `advice.json`) and its Instagram stats (`jobs/<id>/job.json`, `jobs/<id>/instagram/`,
  `jobs/creators.json`), about 3.6 MB, so the playbook's numbers and further research passes survive another machine.
  Round-by-round play logs, Claude call logs, screenshots and videos stay on this machine. The rulebook, playbook,
  research passes and the published versions (`rules/playbook/v<N>.json`) were already in git.

## Consequences

- The studio API reloads on changes under `reelgen/` only: after editing `examples/reel-study/game/*.py`, restart
  `reelgen studio` so the API imports the new engine code.
- Script writing in ReelGen still reads only published playbook versions (decision 0019); training in the studio never
  changes production scripts until the creator publishes on Script improvements.
