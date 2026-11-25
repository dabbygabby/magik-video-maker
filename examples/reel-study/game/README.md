# The rulebook game (experiment, not part of ReelGen)

A rulebook of beliefs about how winning reels are built, tested by prediction. A reel is played 3 seconds at a time; the
rulebook has to say what the next 3 seconds will say and show; the gap between the guess and the reel moves each belief
up or down. Reels come from many creators and formats, winners only. Later the surviving rules feed ReelGen's script
writer; nothing here touches ReelGen yet.

## Adding reels by link

On **Play a reel**, paste one or many Instagram reel links and press **Add to queue**; nothing else is asked. The queue
worker (`game/queue_worker.py`, started by the page server when there is work) downloads each reel with yt-dlp under
the creator's Instagram login in Edge (`game/fetch.py`), two at a time, reading the creator's handle and name, likes,
comments, post date and caption with it. It then plays the reels one at a time in the order they were added, because
each reel moves the rulebook the next one is played against. The reel's type is taken from the note-taker's notes.
yt-dlp does not pass on Instagram's view counts, but it fetches them: `fetch.py` saves the responses it reads
(`--write-pages`, nothing extra is asked of Instagram) and takes the play count (views) and the share count from
them. **Edit details** on a reel's page still lets you correct anything by hand.

Every Instagram response is kept in full (`jobs/<job>/instagram/media-<time>.json`), and the page and database show the
shortlist: views, likes, comments, shares, reposts, post date, age, views per day, share / like / comment rates per
1,000 views, language, account type, audio (original or music, title, how many reels use it), collab and paid labels.
**Refresh stats** on a reel's page reads them again (no download) and adds a timestamped snapshot, so growth shows.
Follower counts are not in Instagram's media response and the game does not call its profile API, so they are typed
in once per creator with **Edit details** and applied to every reel of that creator (`jobs/creators.json`). The caption is kept for the creator to read and never given to any helper.

**Storage.** When a reel is done, the runner deletes what was only needed to play it (`runner.cleanup_job`): the
downloaded or uploaded video copy, the breakdown's audio and full-size screenshots, the guessers' screenshot copies and
the judges' copies of earlier screenshots, and shrinks the judges' screenshots of what really happened to 540 px wide.
Everything the page and the analysis use is kept: transcripts, notes, guesses, verdicts, reports, Instagram responses
and those screenshots. Videos placed in `input/` by hand are never touched. Set `REEL_GAME_KEEP_FILES=1` to keep
everything; `python game/runner.py cleanup --all-done [--dry-run]` cleans reels played before this existed.

## Playing a reel from the page

Open the ReelGen studio (`reelgen studio`, http://localhost:4100) and go to **Reel study › Reels** (decision 0021 in
`docs/decisions/`): **Add reels** takes Instagram links (they play by themselves, in the order added) or an uploaded
video (press Start on its page).
`game/runner.py` then does every step below by itself and the page shows it live: the stages, every round's two
guesses as they arrive, what was really said once it is judged, and the result. One reel at a time; a stopped or
failed reel resumes where it was.

The runner's helpers are headless Claude sessions (`game/claude_call.py`: `claude -p` on the subscription token in
`.env`, Opus, at most 8 at once). Each gets its folder's content attached to one message and has no tools, no files and
none of this project's notes, so it cannot look anywhere else even if it wanted to. Judging (from reel 4 on) is done by **Jev**, TypeSafe's typed-judgment
model (`game/jev_judge.py`, key `TYPESAFE_API_KEY` in `.env`): one request scores every candidate on the four layers
(probability-weighted, so a score can be 2.4), a second request checks the rulebook's claims, so the claims cannot sway
the scores. Jev is a different model family from the guessers, so Claude is not grading Claude. Claims Jev is less than
80% sure of are re-checked by one Opus call per round (on reels 1-3, Jev agreed with Opus on 92% of the claims it was
sure of and on about half of the rest). Word and sentence counts are worked out in code and handed to Jev. Reels 1-3
were judged by Opus; `game/compare_judges.py <reel>` puts the two judges side by side
(`runs/<reel>/judge_compare.md`). After scoring, a last call
proposes up to 3 new hypotheses from what neither guess saw coming; they are added born from that reel. A proposal that quotes five or more words in a row from its own reel's transcript, or names its creator, is sent back to be rewritten in general words, and dropped if it still does (added after reel 5, whose hypotheses E33-E38 all quoted their reels). Briefs:
`game/briefs/` (the ones used for reels 1-2, played by helpers reading their folders from the chat, are in
`game/briefs/subagent/`). Every call is kept in `jobs/<job>/calls/`.

## Writing scripts with the playbook

The page's **Write a script** tab turns anything (a topic, notes, an article, a transcript) into a reel script in
English, Hindi or Hinglish, with every spoken line, the on-screen text and director's notes per beat (picture,
camera, sound, delivery), plus the cover text and notes for the whole reel. Opus writes it twice from the same
request, once with the playbook (below) and once without, so you can see what it changes; the version with the
playbook names the items each beat follows and the rules it chose not to follow. `game/scriptwriter.py` does the
writing (brief: `game/briefs/writer.md`); the script only uses the material given plus common knowledge, and code
checks timing, pace, language and cited ids, sending problems back up to twice.

Every run is kept as a version in `scripts/<script>/v<N>.json` with the rulebook version it was written against, so
the same request can be written again after the rulebook moves and the versions compared side by side. Scripts are
also copied into `game.db`.

## The playbook: what the writer learns from every reel

The prediction game ranks a belief only when it helps a player beat plain Claude, so true-but-obvious beliefs earn
nothing (E10 held in 75% of 293 checks and was still retired). The writer needs those too, so it reads a **playbook**
with two kinds of knowledge kept apart (`game/playbook.py`):

1. **Proven rules**: entries the game ranks rule or core rule.
2. **What good reels do**: patterns found across many reels (P…, from the research passes), beliefs the game
   confirmed (common sense, and retired entries that held in at least 70% of at least 20 checks), numbers measured on
   every reel (N…, median and middle half, all reels and per format) and the most common choices.
3. **Being tested**: active hypotheses.

Where it comes from:
- **One format label.** The anatomy names every reel's format (list, story, explainer, demo, skit, opinion, news) from
  the whole reel; the runner uses it for scoring, the rulebook, the playbook and the page. The note-taker's word,
  guessed from the opening, is kept as `format_notes`. A format set by hand stays. (Unified 21 Nov 2026: six of the
  first 16 reels changed label, e.g. reel-012 explainer → opinion.)
- **Anatomy** (`game/anatomy.py`, the job's `anatomy` stage): after a reel is judged, the whole reel is taken apart in
  a fixed shape. Code measures speech, pauses and picture changes; Opus reads the timed transcript and one screenshot a
  second for the hook, beats, turns, payoff, faces and text on screen, sound and ending. It never sees stats or the
  caption. `runs/<reel>/anatomy.json`; `python game/anatomy.py all` makes any that are missing.
- **Research pass** (`game/research.py`, the job's `research` stage, every 5 new anatomies, or the page's button): one
  Opus call reads every anatomy, the numbers and what the players kept missing, and works through a checklist of 11
  aspects (hook, promise and proof, structure, pacing, turns, visuals, on-screen text, sound, ending and ask, emotion,
  language). It keeps, changes or drops patterns (each names the reels that show it; code keeps it only if it holds
  for at least half of the reels in its scope) and adds up to 5 general hypotheses to the rulebook for the game to
  test on later reels (`source: research pass N`). `game/playbook.json`, `game/PLAYBOOK.md`,
  `game/research/pass_<n>.json`.

- **Creator advice** (`game/advice.py`, the job's `advice` stage, after the anatomy): Jev judges whether the reel
  teaches content creation. If it does, Opus writes down each piece of advice (aspect, platform, whether it can be
  seen inside a reel, whether the reel follows it itself) and Jev compares it with every pattern and belief. Advice
  that agrees shows on the page as "creators say so too"; new or clashing in-reel advice becomes a **lead** that the
  next research pass checks against the anatomies (verdict: pattern, hypothesis to test, or not seen in winners);
  off-screen advice (posting times, hashtags) is kept to read. Advice is never evidence on its own: what the winning
  reels do decides. `python game/advice.py all` checks any reel not yet checked.

**ReelGen reads it through an export** (`python game/playbook.py export`): one JSON of every item (proven rules,
patterns, confirmed beliefs, numbers per format and language, techniques, hypotheses) that ReelGen's studio page
*Script improvements* pulls in, has Claude mark against ReelGen's own rules, and publishes as `rules/playbook/v<N>.json`
(ADR 0019 in docs/decisions). The experiment itself stays separate and keeps learning.

The script writer's "with" half now gets the playbook, and every version is checked against the winners' numbers
(first word, first proof, words a second, beat length, turns a minute, where the payoff lands). Words a second is
measured only on reels in the script's language and skipped when fewer than 3 are taken apart (all 16 so far are
English; Hindi and Hinglish are spoken slower). When the playbook half misses a number it is sent back once with the
misses listed; the rewrite is kept only if it passes the timing and language checks and misses fewer numbers. The
half without the playbook is never sent back, so it stays a fair comparison.

## Sound, voice and movement (media.json)

`media.py` measures how a reel sounds, how it is voiced and how its picture moves, all locally (no paid AI), and saves
`runs/<reel>/media.json` (in git, like `anatomy.json`). The runner does it in the `media` stage after the anatomy; a
failure there is logged and never fails the reel. By hand: `python game/media.py <reel>` or `python game/media.py all`
(every reel whose audio and video are still available and has no media.json; `--force` measures again). The clean-up
keeps `runs/<reel>/media/audio.wav` and `small.mp4` (360 px, 12 fps, no sound; not in git) so this can be redone later.
Sound names need `game/models/yamnet.tflite` and `yamnet_class_map.csv` (Google's YAMNet); without them the names are null
and every timing and loudness measure still runs.

**sound**: `speech_share` (how much of the reel the words cover), `silence_share` (share of 50 ms frames quieter than
-45 dBFS), `music_share` (share of 0.48 s hops where YAMNet hears music or an instrument at 0.2 or more),
`music_under_voice` (share of the speaking hops that also have music at 0.15 or more), `music_level_db` (how much louder or
quieter the music-only moments are than the speech; null when there is not both), `music_labels` (the 5 music, genre or
instrument names with the highest summed score, not the plain word "Music"), `sfx` (sudden sounds, spectral-flux peaks at
least 0.25 s apart that are not a word starting; each with the most likely non-speech, non-music YAMNet name),
`sfx_per_10s`, `sfx_labels` (counts), `hit_on_turn_share` and `hit_on_beat_share` (share of the anatomy's turns and
beats with a sound effect within 0.5 s; null without an anatomy).

**voice**: per word, loudness (dB) and pitch (YIN, 70-400 Hz, null when unvoiced); `loudness_range_db` (loud words minus
quiet words, 90th minus 10th percentile), `pitch_median_hz`, `pitch_range_st` (the same spread in semitones),
`emphasised` (words 4 dB louder than the median of the 3 words either side, or 3 semitones higher; the first 20) and
`emphasis_per_10s`, `speed_by_third` (words a second in each third of the speech), `pauses` (gaps over 0.4 s between
words), `pause_before_payoff_s` (the gap right before the anatomy's payoff; null without one).

**movement**: the video at 6 frames a second, grey and small; each step between two frames is a `cut` (mean grey
difference 40 or more), `still` (under 2), `zoom_in` / `zoom_out` (scale change of 0.6% a step or more, found by phase
correlation on a 3x3 grid and a least-squares fit), `pan` (sideways or up-down motion of 1.5% of the width a step or
more) or `moving`. `labels` has one dominant label per second (a second with a cut is a cut); `cuts_per_10s`,
`zooms_per_10s` and `pans_per_10s` count runs, `camera_move_share` is the share of seconds with a zoom or pan,
`still_share` the share that does not move, `mean_motion` the average grey difference between steps.

## How the sound is designed (sound_design.json)

`sound_design.py` measures how a reel's sound is mixed and where it lands, so ReelGen's Sound step can match it with its
own royalty-free sounds (ReelGen decision 0036); it never copies the audio. Saved as `runs/<reel>/sound_design.json` (in
git). By hand: `python game/sound_design.py <reel>` or `python game/sound_design.py all [--force]`; it needs the kept
media like media.py. It reads K-weighted loudness (LU against the voice) in voice-free pauses (the words and Silero VAD
together), the bed's kind, level between lines and under the voice, its ducking (40-110 Hz), tempo with a beat-clarity
score, YAMNet mood and genre, brightness and level per tenth; every hit's kind, loudness and what it lands on (cut, line
start, pause, hook, turn, payoff, CTA, start, end); risers into a moment, drops of the bed before a hit, silences; and the
ending (sting, cut to silence, fade, music tail, voice to the end).

## One reel, start to finish (what the runner does; the same steps can be run by hand)

1. **Break it down** (`breakdown.py`): audio, a screenshot per second, a transcript with word times → `out/<name>/`.
2. **Deal** (`game/deal.py deal out/<name> --creator … --views …`): the reel becomes `runs/reel-NNN/`. It is cut into
   3-second pieces and one *table* folder is built per round and guesser, holding only what that guesser may see.
   Everything else is locked.
3. **Guess**: for every round two fresh Claudes predict the next 3 seconds, one with the rulebook, one without.
   `collect.py brief` puts each one's brief (`game/briefs/guesser.md`) in its table; `collect.py save` takes its
   answer out of the helper's own saved transcript, untouched, into `guess.json`, and logs every file it opened in
   `audit.json`.
4. **Lock** (`deal.py lock reel-NNN`): the guesses are checked, fingerprinted and copied; only then is the reel
   unlocked.
5. **Reveal and judge** (`deal.py reveal reel-NNN`): a third fresh Claude per round scores both guesses against what
   really happened, without knowing which is which, then checks each claim the rulebook made. Brief:
   `game/briefs/judge.md`, handed out and collected the same way.
6. **Score** (`game/ledger.py score reel-NNN --format list`): wins and losses land on the entries, entries move, and
   `runs/reel-NNN/report.md` and `game/RULEBOOK.md` are written.
   Creator and views learned later: `ledger.py reel reel-NNN --creator A --views 14000` records them on the reel,
   its report and the page, and re-labels the wins that reel gave (they count per creator).
7. **New hypotheses**: at most 3 per reel, written from the report's surprises (`ledger.py add …`). They start at the
   bottom and can only earn rank on reels played after they were written.

## The hook round (round 0)

The opening 3 seconds cannot be predicted from what came before, because nothing came before. So the hook round is
played the way our own hooks step works: the writer knows the story and has to open it.

1. **Notes.** `deal.py deal` (or `deal.py add-hook reel-NNN` for a reel dealt before this existed) builds a note-taker
   folder holding everything AFTER the opening: the words of every later piece and up to 20 screenshots. A fresh Claude
   (`briefs/briefer.md`) writes neutral notes from it: subject, format, length, what is on screen, what it delivers in
   order, how it ends. It never sees the opening, and it is told not to quote any title or write anything that reads
   like a hook. Saved with `collect.py save … --kind brief`.
2. **Hook tables.** `deal.py hook reel-NNN --briefer <folder>` makes two tables from the notes alone (no screenshot,
   no word of the reel). The rulebook guesser's copy leaves out entries born from this reel.
3. **Guess, lock, reveal, judge** as for any round, with `briefs/hook_guesser.md` and `briefs/hook_judge.md`. The
   judge's `job` layer scores the device the opening uses (says the title and its count, asks a question, names a
   pain…).
4. **Score**: `ledger.py score reel-NNN` scores round 0 with the rest; for a reel scored before its hook round,
   `ledger.py score reel-NNN --rounds 0` adds just that round without touching the others. The report quotes the notes
   the guessers were given, so anyone can check they did not give the opening away.

What a hook round can and cannot tell: the notes carry the subject (a list reel's subject is close to its title, and the
title often stays on screen for the whole reel), so being on topic earns little. What it really tests is the device,
the wording and the first frame.

## What a guesser sees

- Up to 9 seconds in, everything that has played. After that only the last 9 seconds (three pieces).
- Per piece: the words with their times and one screenshot per second.
- Never: the reel's length, its file name, its creator, its views, anything later than "now".
- The rulebook guesser also gets the active rulebook. The other gets nothing extra.

The rulebook is frozen while a reel is played: every round of a reel is guessed against the same version, and entries
move once, after the last round. That keeps rounds comparable and lets a reel's rounds run side by side.

## Fair play

- **Helpers start clean.** Guessers and judges are the read-only kind of helper Claude, which does not receive this
  project's notes (checked on 21 Nov 2026: an ordinary helper does get `CLAUDE.md`, with our script beliefs in it, so it
  could not play the guesser without the rulebook). Use `subagent_type: Explore` for all three roles.
- **Every file a helper opens is logged** from its own transcript (`audit.json` in its folder); anything outside its
  folder, or any tool other than reading, is flagged.
- **The lock is physical.** While guesses are written, the breakdown folder, the video file and the run's vault are set
  to no-access file permissions, and the tables folder cannot be listed. A guesser would have to change permissions on
  purpose to peek.
- **Guesses are fingerprinted** (SHA-256) before the reel is unlocked; the report lists the fingerprints, the time, and
  the files each guesser says it opened.
- **The judge is blind** to which guess used the rulebook, and scores before it sees the rulebook's claims.
- **The arithmetic is code** (`ledger.py`), with the thresholds in `rulebook.json`. Nobody decides a promotion by hand.
- **A belief cannot score on the reel it came from**: new hypotheses are added after scoring, a hook round played
  later hides them from the rulebook guesser, and the ledger refuses any claim an entry makes about the reel it was
  born from.
- **Known gap:** a file name is not hidden. Give reels neutral file names if the name would give the topic away.

## How a guess is scored

Four layers, each 0 to 3, per candidate: the line's **job** (hook, list item, turn, payoff, ask…), its **shape** and
pace, the **picture**, the **topic**. A guess may hold up to 3 candidates with 100 points of confidence split between
them; its score is the confidence-weighted average, so hedging over safe options costs points. The number that matters
is the **lead**: the rulebook guess minus the guess without it, on the same seconds. Raw scores rise and fall with how
guessable a reel is; the lead does not.

## How an entry moves

Each claim the rulebook guesser draws from an entry is checked against the reel and against the other guesser:

| The claim | The guesser without the rulebook | Result | Worth |
|---|---|---|---|
| came true | did not have it | win | +1 |
| came true | had it too | obvious | 0 |
| was false | did not make that mistake | loss | −1 |
| was false | made the same mistake | shared miss | 0 |

Net is wins minus losses: only the claims where the two guessers differed say whether the belief beats plain Claude.
Obvious hits and shared misses still count as checks of whether the belief holds (the playbook uses that).
**Recent form** is counted per reel, not per claim: over the entry's last 6 reels with a win or a loss, reels won minus
reels lost.

- Hypothesis → rule: 3 wins, net +3, wins on 2 creators, and recent form at least 0.
- Rule → core rule: 8 wins, net +8, wins on 4 creators, losses at most a quarter of its wins and losses.
- Down one rank when recent form is −2 or worse.
- A hypothesis is retired when it has lost on at least 3 reels and on more reels than it won, at net −3 or worse; or
  at once when it is plainly wrong (net −10 or worse, or −6 or worse without winning on a single reel) and has lost on
  2 reels. (Changed 21 Nov 2026 from "net −3 with a loss on any 2 reels", which retired new research hypotheses such as
  E73 after 4 losses on two reels; the five research hypotheses retired that way came back.)
- A hypothesis that makes no claim on 5 reels of its kind in a row is retired: it never applies.
- 5 obvious hits on 2 reels and no win: moved to "common sense" (true, but Claude guesses it anyway, so it adds
  nothing).
- One reel alone never retires, demotes or shelves an entry: the rounds of one reel repeat the same structure, so they
  are not independent evidence.
- At most 40 active entries; beyond that the weakest hypotheses wait on the bench.
- New hypotheses come only from the research passes (`max_new_per_reel` is 0), never from one reel alone.
- **Compression** (end of every research pass): each hypothesis written from one reel is kept, folded into a
  **family** (one general hypothesis the game tests in place of its members, which must come from at least 2 reels),
  or kept as a **technique**: a move a winning reel used, too specific to test. Techniques leave the game and go to
  the writer as ideas ("Techniques seen in winning reels"); family members become techniques too, so nothing is lost.
- **Waiting**: a hypothesis for one kind of reel that no reel of its kind has met since it was written stays in the
  guessers' rulebook but takes no place under the cap. The page lists the kinds that are short as **reels wanted**
  (also kinds with fewer than 3 reels taken apart for the playbook's numbers).

Changed on 21 Nov 2026 (rulebook version 19). Until then a shared miss cost half a loss and recent form was the last 6
claims; that retired E10 (46 wins, 31 losses on 14 creators) after one talking-head reel gave it 15 losses. Every entry
was judged again on its record (`ledger.rerank`): seven retired entries came back and E10 is a rule again. No claim
was re-scored; each reel's `runs/<reel>/rulebook_before.json` still holds the rulebook as that reel saw it.

The numbers live in `rulebook.json` → `thresholds`.

## Genres, the genre reel finder and comments (ReelGen decision 0044)

**Genre.** Every studied reel has a `genre` (horror, mystery, tech, business, finance, education, science, comedy, drama,
lifestyle, health, news, other; the same list as ReelGen's `rulebook.GENRES`, and a channel file may add its own), so
lessons carry across channels by kind. New reels get it from the anatomy (`genre`, judged from the subject, not the
style). Reels taken apart before that got it from `python game/genres.py backfill [--runs DIR] [--out DIR] [--force]`:
one Sonnet call per reel reads its anatomy and first 250 words, writes `genre` into `runs/<reel>/anatomy.json` (right
after `production`) and keeps an audit list in `runs/genres.json` (genre, why, model, when). A reel whose anatomy has
no genre falls back to the audit list. The database's `reels` and `anatomies` tables carry it (an older game.db is
rebuilt once on first use), and so do the reel rows of the API. ReelGen's voice examples, camera playbook and sound
reference prefer reels of the story's genre once the study has enough of them.

**The finder** (`game/finder.py`, the studio's *Reel study > Shortlist* page) finds winning reels in each channel's
genre and keeps a shortlist per channel in `finder/<channel>/candidates.json` (in git). A channel's settings come from
ReelGen's `library/channels/<id>.json` → `finder` (search words, YouTube and Instagram seed creators, `weekly_cap`; the
folder can be pointed elsewhere with `REEL_STUDY_CHANNELS`). One run (`python game/finder.py run <channel>`, or *Find
reels* on the page) does this:
1. **Sources.** YouTube Shorts search with no login, one search per search word (Shorts filter; yt-dlp does not parse
   Shorts results, so the finder reads the result pages yt-dlp saves with `--write-pages`); each YouTube seed channel's
   Shorts tab (the shorts above its own median); each Instagram seed creator's reels through the **separate research
   Instagram account**, logged in in an Edge profile named "Research" (found by name in Edge's Preferences; the
   creator's own login, folder "Profile 1", is never used). Instagram no longer lists a creator's reels to a plain HTTP
   client (its profile and reels-tab endpoints answer 404 outside its web app; tested 26 Nov 2026), so the creator's
   reels page is read in that browser (Claude in Chrome on the Research profile, slowly; `finder.IG_GRID_JS` reads the
   grid's plays, likes and comments for the latest 12 reels) and recorded with `python game/finder.py ig-page <channel>
   <handle> <file>` into `finder/<channel>/instagram_pages.json`; a read older than 14 days is not used. The run then
   takes the reels above the creator's median plays and reads each one through yt-dlp with the Research profile's login
   (8 s apart: views, likes, comments, shares). Without the Research profile the Instagram part is skipped, and a seed
   whose page has not been read is named on the page. No hashtag or search crawling on Instagram.
2. **Cheap screening**, first on the search data, then on each Short's details (one yt-dlp call, 1 s apart): 20-120 s
   long, posted in the last 12 months, at least 10K views, not below 0.7× the creator's usual views (the median of their
   latest 30 Shorts, remembered for 7 days), not a compilation or a repost, not already in the study.
3. **Two quick checks in one cheap call** (Sonnet) per survivor, on three frames YouTube makes of every Short
   (`hq1-3.jpg`, no download), its title, description and caption tracks: animated, filmed, mixed or slides; narrated;
   the spoken language (YouTube's own language and speech-caption track come first); its genre and whether it fits the
   channel. A reel that does not fit, or is neither narrated nor animated, is screened out.
4. **What it can teach:** a narrated reel in the genre teaches words, story and sharing; only an animated one also
   teaches picture and motion.
5. **Score** (the page shows why): views against the creator's usual, likes, comments and shares per 1,000 views (against
   the channel's other candidates), fitting the channel, the channel's language, animated for an animated channel, how
   recent, narrated. YouTube rarely gives a Short's comment count, so comments per 1,000 is often empty there.

The creator ticks reels on the Shortlist page; approved reels join the study queue as link jobs (`source.platform`,
`channel`, `finder_id`), at most the channel's `weekly_cap` a week (Monday to Sunday). The queue now takes YouTube
Shorts links as well as Instagram ones (`fetch.find_links`, `fetch.fetch_youtube`; codes `yt-<id>`). YouTube needs a
recent yt-dlp with node (`--js-runtimes node`): set `REEL_STUDY_YTDLP` to its path when the one on PATH is older.

**Comments** (`game/comments.py`): for a YouTube reel, the top ~100 comments (`yt-dlp --write-comments`, top-level only,
no author names kept) are sorted by one Sonnet call by why people wrote them (their own story, a theory or question,
where they're from, tagging or sending to a friend, a correction, asking for a part 2, praise, other), with a short
summary of what made people write and what they ask for. They are read when a reel is approved (or with *Read comments*
on the Shortlist page) into `finder/<channel>/comments/<id>.json`, and copied to `runs/<reel>/comments.json` (in git) once
the reel is played; the reel's page shows the summary. `python game/comments.py fetch <url> --out <file>`. Instagram
comments come later.

## The page

The studio's Reel study pages show every reel round by round (guess against what really happened, with the
screenshots) and every belief with its record and moves; they call `game/service.py` through
`reelgen/studio/reel_study.py`. (The old page, `game/server.py` on http://127.0.0.1:4110, is retired but still runs on
the same functions.) It reads `game/game.db`, a SQLite
database rebuilt in full from the files after every `deal.py` and `ledger.py` step, when the server starts and when
the page's Refresh button is pressed. The files stay the record the game trusts; the database is a copy for reading.
A reel that is being played is kept out of the database until its guesses are locked. Tables and API:
`game/web/api.md`.

## Files

| Path | What |
|---|---|
| `game/rulebook.json` | The rulebook: every entry with its rank, tally, log and history |
| `game/RULEBOOK.md` | The same, to read (rewritten after every reel) |
| `game/deal.py` | Dealer: pieces, tables, the lock, the judge's folders |
| `game/ledger.py` | Bookkeeper: scoring, promotion and demotion, reports |
| `game/briefs/` | What the guessers, the judges and the note-taker are told |
| `game/collect.py` | Hands out the briefs; saves a helper's answer untouched and logs what it opened |
| `game/db.py` | Builds `game/game.db` from the files |
| `game/service.py` | The game's API as functions, used by the studio (`/api/reel-study`) and the old page |
| `game/server.py`, `game/web/` | The old local page (retired; the studio replaces it) |
| `game/anatomy.py`, `game/briefs/anatomist.md` | Whole-reel anatomy (`runs/<reel>/anatomy.json`) |
| `game/research.py`, `game/briefs/researcher.md` | Research passes across all anatomies |
| `game/playbook.py`, `game/playbook.json`, `game/PLAYBOOK.md` | The playbook the writer reads |
| `game/genres.py`, `game/finder.py`, `game/comments.py` | Genres of studied reels, the genre reel finder, YouTube comments sorted by why |
| `game/tests/` | Tests for the dealer, the ledger, the database, the playbook and the page's routes |
| `runs/reel-NNN/report.md` | One reel's game: every round, guess against reality, what moved |

## Not built yet

- The **contrast test**: once the rulebook settles, check that winners follow it more than weak reels do.

**Captions and on-screen text** (`game/captions.py`): after `media`, one Claude call reads about 8 screenshots (kept
`small.mp4`, else the breakdown's or judge screenshots; never stats or the caption) and fills a fixed form (where the
captions sit, letter height, words at once, case, highlight, outline, emoji, other text) into `runs/<reel>/captions.json`;
a failure is logged, never fatal. **Backfill** for reels played before this: `python game/backfill.py [--limit N]
[--reels reel-004,reel-005] [--dry-run]` downloads each Instagram reel again (as the fetch stage does), measures it, reads its
captions, keeps `media/audio.wav` and `small.mp4`, deletes the download; sequential, resumable, ~10 s between downloads.
`anatomy.load_all` attaches both files to every anatomy as `media` and `captions`, so the playbook's numbers N15-N30 and the
research pass use them; the page's reel data carries them as `media` and `captions`.
