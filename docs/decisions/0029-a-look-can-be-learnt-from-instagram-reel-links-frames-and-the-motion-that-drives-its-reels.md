## Context

A look was learnt only from screenshots the creator took by hand. The reel study already downloads Instagram reels
(yt-dlp with the creator's browser login) and measures how their picture moves. The creator asked for a look to start
from reel links instead, and for the look to learn its motion as well as its stills.

## Decision

**New look takes 1-3 Instagram reel links, alone or with screenshots.** `NewLookRequest.links`;
`look_source.parse_links` accepts reel and post links only.

**make_look learns from the reels before it writes the look** (`reelgen/look_source.py`):
1. **Download.** The reel study's `fetch.py` downloads each reel to `source/ig-<code>.mp4`. It is kept, so a redo
   never downloads again.
2. **Measure.** The reel study's `media.py` (6 frames a second, phase correlation) gives cuts, zooms, pans and the
   share of time the camera moves or holds. Saved to `motion.json`, per reel and pooled by length.
3. **Pick frames.** Candidate frames are taken twice a second, away from the ends and cuts, and never too dark,
   washed out or blurry. Up to 18 distinct ones per reel go to `source/frames/`, and 6 are picked, taking turns
   between the reels and each as different in colour from the others as possible.
4. **References.** The picked frames, at full size, plus the screenshots are the look's `refs`. The look is written
   and traced from them as before (decisions 0018 and 0027). Video frames carry no app interface.

**Level 1: the writer gets the numbers.** The `studio_look` prompt's `{{motion}}` states the measured shot length,
cut pace and camera use (`look_motion.prompt_text`). The look's Motion rules and its style block's `motion` are
written from them.

**Level 2: the numbers drive reels made in the look** (`reelgen/look_motion.py`, applied in `story_cfg` after the
voice pace):
- **Shot length:** the measured average shot (clamped 1-8 s) sets `series_shot_min/max` and `shot_min/max` (0.6x and
  1.7x of it).
- **Camera energy:** the share of time the camera moves (0-1) places the kit's push, drift and static-drift amounts
  between a calm end and a busy end. Today's defaults sit at about 0.35.

A look without reels changes nothing.

**The look page shows where it came from** (`GET /api/library/looks/{id}/source`): the links and their status, the
measured motion, what reels in the look will use, and the candidate frames. While the look is a draft, the creator
can pick other frames (`POST .../frames`). The look is then written and traced again from them.

## Consequences

- A creator can learn a look from a few reels in minutes, without taking screenshots.
- Reels made in a reel-learnt look cut and move like the reference: a fast-cut reference gives short shots and a busy
  camera.
- Downloads depend on yt-dlp and the browser login, like the reel study: private reels fail, and Instagram changes
  need a yt-dlp update. A failed link is shown, and the look is made from the rest. When nothing downloads, the task
  fails.
- Only Instagram links for now. Transitions and how things enter the frame are not measured yet.
