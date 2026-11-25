## Context

The creator liked the first JEE explainer ("Dabral sir: lift mein wajan") and asked for the next topic (Kirchhoff's
loop rule) with the same scene and characters. A recurring teacher (and his students) is how an educational channel
builds a face viewers come back to, so this is a general need, not a one-off. The studio could only swap one library
character into a bible after it was made; sets could not be reused at all, and the story bible step always invented a
fresh cast. The library was built so stories stop reusing one bible by accident; this is reuse on purpose.

The earlier story's drawings are generic (the classroom board is drawn blank), but its bible's text is not: the
classroom's description says the board shows N − mg = ma, the angles say what they were used for, the roles say who
stood on the scale. Reused as is, that text would steer the direction, storyboard and animation back to the old story.

Also measured on that reel: the writers' room allowed the words to run 15% past the length's word range, the judges'
rewrite grew the script from 152 to 171 words, and the narrator (about 2.5 words a second) took 69 s for a "60 s" reel.

## Decision

- **New story → Cast and sets** (`cast_from`, a story id): an earlier story in the same look whose whole cast is drawn.
  `stories._check_cast_from` checks it; the story records `cast_from` (shown on every story summary).
- **The takes are written for that cast** (`story_reuse.cast_text` → the room's `cast` input → `{{cast}}` in
  `room_takes`): who they are, their personality and the places, with "add no new characters or places; what was
  written or shown in a place belonged to that reel".
- **The story bible step copies, then rewrites only the story's own text** (`reelgen/studio/story_reuse.py`, prompt
  `studio_bible_reuse`): the earlier design folder's characters/, sets/ and props/ are copied into this story's; one call
  rewrites the story block, each character's role and acting notes, and each place's description, lighting, layers and
  camera-angle descriptions (same view, this story's use), or leaves a place out (`keep: false`). Looks, outfits,
  palettes, drawings and rigs never change; the earlier story is never touched. A redo with a note starts from this
  story's bible (its redrawn pictures stay) and offers the left-out places again. `bible.reused_from` names the source.
- **The kit keeps pictures that came drawn**: a set angle or prop is redrawn only when it isn't drawn or this story
  planned it before with another brief (the rule poses and library views already followed).
- **The takes' `recommended` counts from 0, said in the prompt and checked**: a `why` that names "Take N" must name
  take `recommended + 1` (the first Kirchhoff run praised "Take 2" and stored 2, so the third take was made).
- **The room's words may run at most 5% past the length** (`writer.WORDS_OVER`; 15% short is still fine,
  `WORDS_SLACK`).

## Consequences

- A series of explainers with one teacher costs no drawing calls for the cast and the reused set angles; the kit draws
  only new angles, props and poses.
- The cast is fixed: a story that needs a new character or place needs a new cast (or, later, a "add to the cast"
  option in the bible step).
- The writer may need an extra retry to trim a long script; reels land near the length the creator set.
