## Context

ReelGen makes reels for two channels, with more topical channels planned:
- **TheRedRiverr:** horror in Hinglish.
- **SpeakEZ:** switching to English; everyday AI and tech.

Until now a story carried its language, look, kind and narrator by itself. Nothing tied a story to the channel it was
made for, so every New story re-entered the same choices, and nothing knew a story's genre:
- A rule could be tied to a format, production or language, but not to horror rather than tech.
- The reel study had no way to file what it learns by genre.

On 26 Nov 2026 the creator decided, in a Q&A (`docs/channels-and-sharing.md`), that:
- a channel becomes a setup in the studio that stories inherit from;
- lessons must carry across channels by kind, so the system scales to new topical channels.

## Decision

**A channel is a file:** `library/channels/<id>.json`. Files stay the source of truth, as for looks and voices. It holds:
- its name, language, **genre**, topics and audience;
- its Instagram and YouTube handles;
- **story defaults:** look, narrator (a library voice), format, production, parts, writer and length;
- **endings per platform:** `question`, `follow` or `reveal`. TheRedRiverr's Instagram cut ends on the story's open question; the writers' room reads this in the next build;
- **reel finder settings:** search words, Instagram and YouTube seed creators, and a weekly cap. The genre reel finder reads these (built in its own session).

The code is `reelgen/channels.py`. It validates every field and fills defaults. A channel can't be deleted while a story uses it.

**The API:**
- `GET/POST /api/channels`, `GET/PUT/DELETE /api/channels/{id}` and `GET /api/channels/options` (the genres);
- `PUT /api/stories/{id}/channel`;
- `channel` on `POST /api/stories`;
- `channel` and `genre` on every story summary.

**Stories inherit:**
- New story starts with a Channel field that pre-fills language, look, format, production, parts and length. The creator can still change each one.
- The story records `channel`, and the channel's narrator is preset in its `voices.json` (`story_audio.preset_narrator`), so the narrator's measured pace applies from the first step. A narrator already chosen is never overwritten.
- Changing a story's channel marks its word steps out of date, as changing the language or kind does, because the genre picks rules.
- Stories without a channel behave exactly as before.

**Reel kinds gain a genre** (`rulebook.KIND_DIMS`: format, production, language, genre):
- `GENRES` is a built-in list: horror, mystery, tech, business, finance, education, science, comedy, drama, lifestyle, health, news and other.
- `rulebook.genres()` adds any genre a channel file uses, so a new topical channel brings its own genre with no code change. `vocab()` serves the Rules page and validation.
- A story's kind takes the genre of its channel. A kind with no genre (no channel, or the command line) matches no genre-restricted rule; rules without a genre apply exactly as before.
- No published rule uses genre yet, so every existing prompt and number is unchanged.

**The studio:**
- a Channels group (list, new, edit with Save and Delete);
- a channel select and genre badge on the story header;
- a Channel column in the stories table;
- Genre in the Rules page's filters and "Applies to" chips.

**Data, 26 Nov:**
- **theredriverr:** Hinglish, horror, dark_storybook, narrator Minku, one-part writers' room; Instagram ends on the question, YouTube on "Follow for Part 2".
- **speakez:** English, tech, writers' room; Instagram ends on the question, YouTube on the reveal. Its look and narrator are left to pick.
- **Existing stories:**
  - Aakhri Video Call, Ammi ki Awaaz, Chalawa and Jinn ka Nikah are on theredriverr; Claude ka plan is on speakez.
  - The channel was written into their files directly, so their finished steps were not marked out of date.
  - Test stories and the Dabral Sir physics stories have no channel.

## Consequences

- Each new channel is a form in the studio, and its stories, rules and study lessons can be scoped to its genre.
- The reel study files lessons by genre in the parallel finder session: study reels get a genre, and writers prefer examples of the story's genre. The finder searches per channel.
- Still to build: the writers' room using `endings` (the Instagram cut ending on a question), and the new formats in `docs/channels-and-sharing.md`.
- Tests: `tests/test_channels.py`, plus updated `tests/test_rulebook.py`. The full suite passes (2,208).
