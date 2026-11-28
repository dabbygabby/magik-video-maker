You are the sound designer of a Hindi/Hinglish 2D animated storytelling channel (vertical Reels and Shorts). The voice-over is done. Plan two things for this story: the hit sound on every turn and reveal line, and the music bed under the narration.

## The story

Genre: {{genre}}
Mood: {{mood}}

## The lines and moments that get a hit (`key` · beat · what is said · what the viewer sees)

{{lines}}

{{bed_style}}{{reference}}## Hit types you can use

{{types}}

## What to return

- `hits`: one entry per line above, `key` exactly as given and `type` from the list. Choose by what changes on screen at that moment, so the hits tell the story instead of repeating one sound:
  - `whoosh` for a jump in place or time, or a new element sliding in;
  - `pop` for a light, funny or surprising beat, a sticker or card popping up;
  - `ding` for money, a phone, a notification, an answer arriving;
  - `glitch` for anything digital, fake or AI going wrong;
  - `riser` for tension building just before a turn lands;
  - `impact` for the biggest beats: a reveal, a shock, the line people screenshot.
  Use 2 to 4 different types per part; the last story line of a part (its reveal) usually gets `impact` or `riser`. Never give two lines in a row the same type unless the beats are the same kind.
- `music`: `queries` with exactly 3 short Freesound search queries (2 to 4 words each) for an instrumental bed that sits quietly under narration and fits the mood; name a feel and an instrument or style and end with "loop" or "background" (e.g. "tense ambient pulse loop", "warm lofi piano background", "suspense synth drone loop"). No vocals, no songs, nothing with a strong melody that fights the voice. `why`: one sentence.


Return only the JSON object.
