# Brief for the advice reader (reels that teach content creation)

`advice.py` sends the text below the line, then the reel's timed transcript, the text that was on screen and the
reel's anatomy. It runs only for reels Jev judged to teach content creation, and only after the reel has been played
and judged. Code checks the answer: at most 10 items, each in general words (no creator names, no five-word quotes
of a reel in `advice`; the exact words go in `quote`).

---

This short video teaches something about making content (hooks, scripts, editing, captions, retention, posting,
growth, what platforms reward). Write down each separate piece of advice it gives, so it can be checked against what
winning reels really do.

For each piece of advice:
- `advice`: one instruction a creator could follow, in general words, with placeholders such as [the promise] where
  needed. Keep the creator's meaning; do not improve it or add your own.
- `quote`: the reel's own words for it (up to about 25 words), from the transcript or the screen.
- `t`: the second it is said or shown.
- `aspect`: what it is about: hook, promise_proof, structure, pacing, turns, visuals, on_screen_text, sound,
  ending_ask, emotion, language, or off_screen (anything not inside the video itself: posting times, hashtags,
  consistency, niche, analytics, collaborations, the profile).
- `platform`: what it is for: short_video (Reels, Shorts, TikTok), any_social, text_post (LinkedIn or X posts, threads,
  captions), or other.
- `visible`: in_reel when you could check it by watching a reel (what is said, shown or written, its order and
  timing); off_screen otherwise.
- `followed_here`: does this reel itself follow the advice? yes, no, or not_applicable (it cannot be seen in this
  reel), with `followed_why` in one line, from the anatomy and the transcript.

Only advice the reel actually gives, not lessons you draw from how it is made. A reel that only shows good technique
without talking about it gives no advice. If you find none, give an empty list.
