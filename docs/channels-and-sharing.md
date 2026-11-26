# Channels, the genre reel finder and sharing (aligned with the creator, 26 Nov 2026)

These decisions were settled in a Q&A before anything was built. The evidence behind them:
- `performance/theredriverr/2026-11-26/read.json`: retention is better, but comments are 0 and shares about 0.1%;
- `reports/instagram-growth-transcripts/lessons.md`: six growth videos, each weighed against our data.

## Channels
- **A channel is its own setup in the studio.** Each one records:
  - its language and genre (its kind of reel);
  - its Instagram and YouTube accounts;
  - its seed creators and search words for the reel finder.

  Stories inherit their language and kind from the channel.
- **More topical channels will follow.** What one channel learns must be able to carry over to the others: lessons are tagged by kind, and a lesson applies wherever its kind matches. Nothing here is built for one channel only.
- **TheRedRiverr:** horror in Hinglish (story language `hinglish`: Hindi as people actually speak it, mixed with
  English, and captions in Roman letters). When the creator says "Hindi" he means this everyday mix, not pure
  Hindi or Devanagari. Its Instagram is in our hands; its YouTube is the creator's girlfriend's and is not touched.
- **SpeakEZ:** switches to **English only**.
  - The audience is both Indian and global; each story picks its own setting.
  - The Instagram is @dabbybuilds, and the YouTube channel is Eh I Files.
  - It will later sell the creator's product, SpeakEZ.

## The genre reel finder
- **It serves every channel, both at once.** The study's reels are tagged by kind, so lessons carry across channels.
- **Sources:**
  - YouTube Shorts search, with no login;
  - the reels pages of a list of seed creators on Instagram, read slowly through **a separate research Instagram account**, never the channels' own logins;
  - no Instagram hashtag or search crawling.
- **Scope, split by lesson:**
  - any narrated reel in the genre teaches words, story and sharing;
  - only animated reels teach picture and motion.
- **Flow:**
  1. Find and screen cheaply: views against the creator's usual, shares and comments per 1,000 views, length, how recent, animated or filmed, language.
  2. The **creator approves a shortlist** in the studio.
  3. Approved reels get the full study, **up to 10 per channel a week**.
- **Comments:** collect YouTube comments first, sorted by why people wrote them (their own story, a theory, where they're from, tagging a friend, a correction). Instagram comments come later.

## Instagram profiles
The creator applies them; Claude writes the text.
- **@theredriverr:** the bio covers both the folklore and an invitation to send your own story. The creator's girlfriend answers the DMs and comments it brings in.
- **@dabbybuilds:** the bio covers both everyday AI shortcuts and real stories of AI wins. It must leave room to lead to the SpeakEZ product later.

## Sharing and commenting
- **Instagram cuts of TheRedRiverr end on the story's open question,** not on "Follow for Part 2". YouTube keeps its own ending. So every reel is rendered twice, once per platform.
- **The asks are a mix:**
  - a short on-screen question at the twist;
  - the same question in the caption;
  - a pinned first comment.

  The narration stays inside the story. A spoken ask has cost viewers every time we measured it.
- **The format test runs on both channels in parallel, one reel a day per channel.**
  - **TheRedRiverr:**
    - a story with its trigger built in;
    - a folklore rules list;
    - interactive POV or "spot it";
    - "comments decide what the character does next".
  - **SpeakEZ:**
    - a story with its trigger built in;
    - a "things I'd never do" list;
    - "guess / what would you do";
    - "comments decide next".
  - **Measures for each reel:**
    - skip rate;
    - still watching at the end;
    - sends, comments, saves and reposts per 1,000 viewers;
    - profile visits and the follows they turn into.
  - **The bar is set before the test starts.** Today sends run about 1.3 per 1,000 viewers and comments are 0, so a format has to beat that several times over to count.

## Build order (proposed)
1. **Channels in the studio.** Everything else attaches to them.
2. **These two can run side by side:**
   - **The reel finder:** search, screening, the shortlist page, the weekly cap and the comment sorting.
   - **The writers' room:** the new formats, a social trigger at the twist, separate Instagram and YouTube endings, and the caption and pinned comment written for each reel.
3. **Measuring:** per-reel KPIs per 1,000 viewers for every channel. `scripts/perf_kpis.py` does this for SpeakEZ today.

## Writers' room and measuring (aligned with the creator, 26 Nov 2026)
- **The Instagram ending** (channels whose `endings.instagram` is `question`): the last story frame holds, slightly
  darkened, with the story's open question in big text for about 2-3 s. YouTube keeps its own ending
  (`endings.youtube`). Every reel renders once per platform.
- **The twist line:** a short card, 5-9 words, for 2-3 s at the story's twist, while most viewers are still watching.
  It is styled like the hook card, e.g. "Tumhare gaon mein bhi aisa hua?". Written with the script. Never spoken.
- **Caption and pinned comment:** the studio writes both for every reel, ready to paste.
  - The caption opens with the question or send line, then 3-5 plain search words, with few or no hashtags.
  - The pinned first comment carries the debate question.
- **"Comments decide what happens next":** Claude reads the posted reel's comments through the Research browser and groups the answers. It suggests the next part, and the creator picks before it is written.
- **The daily test flow:**
  - Once a week Claude proposes 7 story ideas per channel, each with its format and mechanic, and the creator approves or edits them. Approved ideas become stories ready to make.
  - Ideas come from four places: reel-study winners (retold as our own, never copied), the creator's sources, viewers' stories (DMs and comments) and the writers' room's web research.
- **Measuring** is built in its own session now: a per-reel scoreboard for both channels.
  - Instagram numbers come from the screen recordings the creator adds daily.
  - YouTube numbers come from YouTube Studio: Chrome for TheRedRiverr, Edge for Eh I Files.
  - It records shares, comments, saves and reposts per 1,000 viewers, plus skip rate, completion and follows, against the bar set before the test.
