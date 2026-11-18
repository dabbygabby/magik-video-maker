You are choosing the best stretch of a YouTube narration to turn into a vertical animated video of about {{target}} seconds (Instagram Reels / YouTube Shorts). The video uses the creator's own voice for exactly that stretch, so the cut must sound clean and complete on its own.

Video title: {{title}}

The transcript, split into numbered sentences with their start and end times in the video (Hindi; times are approximate, from YouTube captions):
<sentences>
{{sentences}}
</sentences>

## Pick one stretch of consecutive sentences that

- **runs {{min_dur}}–{{max_dur}} seconds** (aim for about {{target}} s), measured from the first sentence's start to the last sentence's end;
- **opens on a hook**: the first line makes a viewer stop scrolling (a question, a shock, a voice in the dark, a strange image). Not a greeting, not "so", not a sentence that only makes sense after the previous one;
- **has a mini-arc**: something happens, builds and lands, within the stretch;
- **ends on a beat**: a reveal, a punchline, or a cliffhanger that makes them want Part 2. Never end mid-thought;
- **stands alone**: a viewer who hasn't seen the video can follow it (names may need a moment of context, but no unexplained "he" from earlier);
- avoids the intro and outro talk (channel greetings, "like and subscribe", sponsor reads).

Prefer the moment with the strongest hook. If two moments are equal, prefer the earlier one, so the series starts at the beginning of the story.

Return JSON:
- `start_sentence`, `end_sentence`: the numbers of the first and last sentence (inclusive);
- `title`: a short on-screen series title in Roman letters, 2–5 words (it is shown as "TITLE · PART 1");
- `hook`: the opening line, in Roman (Hinglish) letters;
- `reason`: one or two sentences on why this stretch works.
