## Context

The creator watched the four TheRedRiverr horror shorts made on 25 Nov 2026 (Jinn Ka Nikah, Ammi Ki Awaaz, Chalawa,
Aakhri Video Call) and found six things wrong:

- the narrator and the character voices took turns on every quote;
- Chalawa showed a "GADBAD KE NISHAAN 1/3" counter banner;
- the silent end card covered the jump scare;
- "60 s" scripts ran 59-68 s, because the narrator clone Minku reads 2.55 words a second where the budget assumed 2.95;
- Chalawa showed the spirit's own face from the first frame, and Ammi Ki Awaaz showed the fake Ammi 35 s before her
  reveal;
- characters looked calm or smiling in the scariest moments, because their resting mouth is drawn as a smile and their
  open mouths as laughs.

On top of that, the animation step drew the scripted jump scares weakly and twice put titles half off the frame.

## Decision

**The narrator leads.** Minku reads every quote. A character's own voice is kept for the punch: the quoted punchline,
else the part's last quote, at most `character_voice_lines` lines a part (1). A script line's `own_voice` decides for
itself. Code: `voice.own_voice_lines`. lines.json records which voice read each line.

**No counter banner.** The rulebook setting `show_counter` is false, and `series_part` drops the part's `hud`.

**Every reel ends on black.** After the last line comes "Follow for Part {next}" (`outro_seconds` 2,
`outro_text`). The last part of a finished multi-part series doesn't get it. Each part carries an `outro_text`, and the
voice step adds the silence the card needs. `plan_cards` adds an `outro` card, which replaces the silent end card. The
composer draws it full-frame above everything.

**The word budget follows the narrator.** Every voicing records that narrator's measured pace in
`library/voice_pace.json` (`reelgen/voice_pace.py`). A story's config (`stories.story_cfg`) scales `voice_wps` and the
word numbers to the pace of its chosen narrator once 60 words have been measured. For Minku that means 129 words for
60 s instead of 150. A story that reuses another story's cast also copies its voice choices.

**Disguises.** The director lists a character who passes as someone else in `disguises` (`character`, `looks_like`,
`until_line`). The storyboard then draws it as that person in every shot that starts before that line
(`s5_plan.apply_disguises`), unless the real person is already in the shot.

**Scared faces.** The planner's new `scared` acting holds wide eyes and raised, pinched brows. It also shows a small open
"o" mouth that the kit draws from the resting mouth's position, and that mouth opens with the voice when the character
talks. The rule `storyboard.scared-faces` asks for `scared` whenever a character is afraid, from frame 0 when the
opening is frightening.

**Scares and words in the animation.** The rule `animation.build-the-scare` says that when a line's picture asks for a
jump scare, the face comes at the camera and fills the frame, a white flash lands on the last word, then black. The rule
`animation.words-inside-frame` keeps every sticker and title inside the frame.

## Consequences

- Rulebook v9-v11 carry these rules.
- A slower narrator now gets fewer words for the same length. The pace is measured only after a voice has read at least
  60 words, so a new narrator is first budgeted at the default pace.
- Disguises come only from the room's director. Classic-writer scripts don't have them.
- The gasp mouth needs a drawing whose resting mouth is a simple shape. When the shape can't be read, the drawing's
  own mouth stays.
