## Context

The reel study (`examples/reel-study`) learns from winning reels, but on 26 Nov 2026 it held 39 reels, all pasted in by
hand: 11 animated, 1 in Hindi, none horror. Our channels' retention improved while Instagram shares and comments stayed
near zero, and the creator wants to learn sharing and commenting from each genre's own audience
(`docs/channels-and-sharing.md`). Channels (ADR 0043) gave every story a genre; the study's reels had none, so nothing
it learnt could be filed by genre.

The creator decided, in the 26 Nov Q&A:
- **sources:** YouTube Shorts search plus an Instagram seed list read through a separate research account;
- **scope, split by lesson:** any narrated reel in the genre teaches words and sharing; only animated reels teach picture;
- **the creator approves a shortlist**, and up to 10 reels per channel a week go into the full study;
- **YouTube comments first**, sorted by why people wrote them.

## Decision

**Every studied reel has a genre.** The anatomy's schema and brief gain `genre` (the base list is ReelGen's
`rulebook.GENRES`; a channel may add one), judged from the subject, not the style. The 39 older reels were backfilled by
one Sonnet call each (`game/genres.py backfill`), written into each `anatomy.json` with an audit list in
`runs/genres.json`. The database's `reels` and `anatomies` tables carry the genre; an older `game.db` is rebuilt once on
first use. The Reels table shows it next to the format.

**Picks prefer the story's genre.** `voice_examples.pick`, `camera_playbook.pick_reels` and the sound reference
(`sound_profile.study_reels`) put reels of the kind's genre first when the study has enough of them (2 for voice and
sound, `MIN_REELS` for the camera playbook). With no genre in the kind, or too few reels of it, every pick is exactly as
before (tested against copies of the old code).

**The genre reel finder** (`game/finder.py`) reads each channel's `finder` settings from `library/channels/<id>.json`
and keeps a shortlist per channel in `examples/reel-study/finder/<channel>/candidates.json`:
- **Sources.** YouTube Shorts search with no login (yt-dlp does not parse Shorts results, so the finder reads the result
  pages it saves); YouTube seed channels' Shorts tabs; Instagram seed creators only through an Edge profile named
  "Research" (found by name; folder "Profile 1", the creator's own login, is refused). Instagram lists a creator's reels
  only inside its web app (its profile and reels-tab endpoints answered 404 to plain requests on 26 Nov), so each seed's
  reels page is read in the Research browser (the grid gives plays, likes and comments of the latest 12) and recorded
  (`finder.py ig-page`); the run reads each reel above the creator's median through yt-dlp with the Research login, 8 s
  apart. Without the profile Instagram is skipped and the page says why. No Instagram hashtag or search crawling.
- **Cheap screening:** 20-120 s, the last 12 months, 10K views or more, not below 0.7× the creator's usual views (median
  of their latest 30 Shorts), not a compilation or repost, not already studied.
- **Two quick checks in one Sonnet call** on the three frames YouTube makes of every Short (no download), with the title,
  description and caption tracks: animated or filmed, narrated, spoken language, genre and fit with the channel. A reel
  outside the genre, or neither narrated nor animated, is screened out.
- **What it teaches:** narrated → words, story, sharing; animated → picture and motion too.
- **Score** with its reasons: views against the creator's usual, likes, comments and shares per 1,000 views (against the
  channel's other candidates), fit, language, animation for an animated channel, recency, narration.

**The Shortlist page** (Reel study › Shortlist) shows each channel's candidates with thumbnail, creator, views and
×usual, rates, length, look, language, genre, what it can teach, score and why, and the comments summary. The creator
ticks reels; approving asks to confirm (each costs a full study) and queues them as link jobs, at most the channel's
`weekly_cap` a week (Monday to Sunday). The study queue now takes YouTube Shorts links as well as Instagram ones.

**Comments** (`game/comments.py`): a YouTube reel's top ~100 comments are read when it is approved (or by *Read
comments* on the shortlist) and sorted by one Sonnet call: their own story, a theory or question, where they're from,
tagging or sending to a friend, a correction, asking for a part 2, praise, other; plus a short summary and what viewers
ask for. They are copied to `runs/<reel>/comments.json` when the reel is played, and the reel's page shows them. No author
names are kept. Instagram comments come later.

## Consequences

- The study can now be filled by genre, per channel, without pasting links; the creator still decides what is studied.
- Lessons learnt from horror reels can reach horror stories first, and every older pick is unchanged until the study has
  reels of a story's genre.
- YouTube needs a recent yt-dlp (`--js-runtimes node`); `REEL_STUDY_YTDLP` points at one when the one on PATH is older.
- YouTube rarely gives a Short's comment count, so comments per 1,000 views is often empty for YouTube candidates.
- An Instagram seed's reels page must be read in the Research browser (by a Claude session or by hand) before a run
  can use it; reads older than 14 days are ignored. Automating that read needs a browser in the loop.
