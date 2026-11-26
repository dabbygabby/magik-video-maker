## Context

On 26 Nov 2026 retention had improved, but on Instagram comments were 0 and shares about 0.1 % (about 1.3 sends per
1,000 viewers). Instagram ranks reach on connection: sends, comments and reposts. YouTube ranks on retention. So the
creator started a daily format test on both channels (`docs/channels-and-sharing.md`):
- a story with share triggers built in;
- folklore or "never do" lists;
- interactive POV or spot-it reels;
- guess reels;
- "comments decide what happens next".

The test can't be judged without each posted reel's numbers next to its story and format, measured against a bar set
before it starts. Until now every read was done by hand, under `performance/<channel>/<date>/`:
- Instagram: from the creator's screen recordings of Reel insights;
- YouTube: from YouTube Studio in the right browser;
- SpeakEZ: from CSVs.

## Decision

**A scoreboard per channel, kept in `performance/` (data, untracked) and shown on the studio's Scoreboard page.**
The code is `reelgen/scoreboard/`: `store`, `instagram`, `youtube`, `board`, `backfill`, `jobs`, and a CLI,
`python -m reelgen.scoreboard`. The router is `reelgen/studio/scoreboard.py` (`/api/scoreboard`).

**Files**
- `performance/<channel>/posts.json`: every posted reel, linked to its studio story (or an older CLI job), with its
  Instagram link and covers, its YouTube id, and the format and mechanic when they differ from the story's.
  `stories.py` is unchanged: a story's `format` and `mechanic` are read from its `story.json`.
- `performance/<channel>/scoreboard.json`:
  - the accounts: the Instagram handle, the YouTube channel id and its browser;
  - the test's start date;
  - the bar.
- Every read is kept. Each one is a file, so growth over time shows:
  - Instagram: `instagram/<read_id>/read.json`, with its frames, covers and LLM logs;
  - YouTube: `youtube/<read_id>.json`.

**Instagram from screen recordings** (`instagram.read_recording`)
1. ffmpeg takes 2 frames a second at 720 px.
2. Near-duplicate frames are dropped, but a frame is kept when one small patch changes. Scrubbing the retention chart
   moves only its "53% · 0:05" label, and a whole-picture measure dropped every scrub frame.
3. Haiku reads every kept frame, 4 to a call, at low effort, into a strings-only schema: fields, values and labels.
4. Sonnet takes a second, focused look at the frames that show the retention chart, for the touch label. The general
   pass read the axis and missed every label.
5. Frames are grouped into reels by what identifies them:
   - the post screen's cover text. The insights thumbnail shows another frame of the reel, so its text is compared only
     with other thumbnails;
   - views and viewers;
   - the icon row, compared position by position;
   - the length.
6. Every value is the most common reading. Disagreements are kept as conflicts.
7. The reel is checked against Instagram's own numbers:
   - each stated rate equals its count / viewers;
   - the icon row equals the labelled counts;
   - views are at least viewers;
   - the skip rate matches the curve at 3 s;
   - sources, ages and followers add up;
   - the average watch is under the length.
8. Frames with a conflict or a failed check are read again by Sonnet.
9. The channel comes from the account in the recording. Each reel is matched to a post by its cover text, or becomes a
   new post the creator links to its story.

On the 26 Nov recording, every number matched the hand read and every check passed: 87 frames, 2 minutes, $0.25.
Recordings are added on the page, by upload or from a watched folder (default `~/Downloads`,
`ScreenRecording_*.MP4`). They are read one at a time as studio tasks (`scoreboard_read`).

**YouTube from Studio** (`youtube.snippet`)
- A script runs inside a signed-in Studio tab and only reads. It calls Studio's own API (`list_creator_videos` and
  `yta_web/join`), signed as Studio's page signs it:
  - each Short's totals since publishing: VIEWS, EXTERNAL_VIEWS, SHARINGS, RATINGS_LIKES, COMMENTS,
    SHORTS_FEED_IMPRESSIONS_VTR, AVERAGE_WATCH_TIME, AVERAGE_WATCH_PERCENTAGE, SUBSCRIBERS_NET_CHANGE;
  - its retention: AUDIENCE_WATCH_RELATIVE and organic AUDIENCE_RELATIVE over AUDIENCE_INDEX. These are 100-point
    curves, so nothing is digitised.
- The totals matched what Studio shows. Chalawa: 2,102 views, 57.3 % stayed, 17 likes, +3 subscribers.
- A page on studio.youtube.com can't call localhost, and Claude in Chrome cuts a script's answer at about 1,000
  characters. So the data travels one of two ways:
  - **Bookmark / pasted script:** the script opens the studio's import page (`/api/scoreboard/youtube/import#<data>`),
    which saves the read and closes itself.
  - **"Refresh YouTube" task** (`scoreboard_youtube`): a headless `claude -p --chrome` picks the right browser
    (Chrome for TheRedRiverr, Edge for SpeakEZ), checked by user agent and by the Studio channel id. It runs the script
    and reads the data back 700 characters at a time. The worker rebuilds it from the tool results, so the model never
    copies numbers, and this also works when that browser is on another computer.
- Claude in Chrome needs the CLI's own login. A setup-token is inference-only and can't use the browser, so until the
  creator logs the CLI in, the task says so and the bookmark is the way.

**The board** (`board.board`)
- **Per reel:**
  - Instagram: viewers and views, skip rate with Instagram's Higher/Lower label, still watching at the end (the curve at
    95 % of the length), and average watch;
  - sends, comments, saves and reposts per 1,000 viewers, each with its count;
  - profile visits and the follows they turned into;
  - YouTube: views, stayed to watch, shares and subscribers;
  - history across every read.
- **Formats:**
  - The reels posted before the test form the "Before the test" row, which is the baseline.
  - The test's reels are grouped by mechanic, or by format when the mechanic is none. Counts are pooled, so the
    sample grows with each reel.
- **The bar:** frozen when the creator starts the test (`set_bar`). The target is 3× the baseline, and at least 1.0 per
  1,000 viewers, so a zero baseline still sets a bar.
- **Verdicts** compare each format's pooled rate with the target, using a one-sided 90 % Poisson lower bound against
  the baseline. At about 2,000 viewers one or two sends is noise.

  | Verdict | When |
  |---|---|
  | beats the bar | the rate reaches the target and its lower bound is above the baseline |
  | above the bar · could be noise | the rate reaches the target, but its lower bound isn't above the baseline |
  | better · below the bar | |
  | no better | |
  | too few viewers | fewer than 500 viewers |

**Backfill** (`backfill.backfill`): it imports the hand reads and is idempotent.
- TheRedRiverr: 25 Nov (6 reels and 6 Shorts with curves), Chalawa's 25 Nov reads, and 26 Nov.
- SpeakEZ: both CSVs of 19 Nov, and the 20 Nov stated numbers.

A machine read of the same recording replaces its hand read.

## Consequences

- The writers' room can add `mechanic` to stories; the board picks it up from `story.json` with no change here.
- The test-copy studio is started by the app's preview tool, and macOS asks before it may list `~/Downloads`. Listing
  times out after 4 s with that message, and Upload still works. The creator's own `reelgen studio` from a terminal
  isn't affected.
- Still to build: Instagram comments by reason (the Research browser), digitising the whole Instagram curve, and a
  daily reminder when a channel's last read is old.
- Tests: `tests/test_scoreboard_instagram.py`, `tests/test_scoreboard_board.py` and `tests/test_scoreboard_api.py`.
