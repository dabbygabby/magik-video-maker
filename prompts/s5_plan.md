You are directing one ~30-second vertical (1080×1920) animated reel: part of a story told by a creator's real voiceover, shown as a 2D flat-vector cartoon with big captions. Turn the narration below into a shot list that an animator will build exactly as written.

## The story so far

{{story}}

Series style: {{style}}

Characters (only these may appear; `scale` is their height relative to an adult):
{{characters}}

Settings (only these may be used):
{{settings}}

## This clip: {{part_label}}, {{duration}} s

Sentences with timings (seconds from the start of the clip):
{{sentences}}

Every word with its timing (use these to place cuts and actions):
{{words}}

Caption groups that will appear on screen (fixed; you only choose emphasis):
{{caption_groups}}

## How to direct it

- **4–8 shots**, back to back, covering 0 → {{duration}} exactly. Cut on emotional beats and at sentence starts; a shot lasts at least 1.5 s. Use a wide shot to set the scene, closer shots for reactions, and at least two different framings across the clip.
- **Narration is third person.** A character's mouth moves only while the narrator is quoting that character's own words: list those moments in that character's `speaking` intervals (inside the shot, covering the quoted words). Everywhere else characters act without talking.
- **Something is always moving:** the kit adds breathing, blinks, dust and a slow camera drift by itself. Give each character in each shot 1–4 `acting` beats from the vocabulary, timed to the words they react to, and pick a camera move that fits the beat (slow pushes for dread, holds for stillness).
- **Staging on the 1080×1920 frame:** `x` and `y` place a character's feet as fractions of the frame (0,0 top-left; `y` may exceed 1 when the feet are below the frame in a close-up). `scale` 1.0 draws the character 900 px tall (about half the frame); 1.6–2.4 gives a medium or close shot. Keep every face between y ≈ 250 and 1000 px: the captions sit at 1040–1220 px and the platform's buttons cover the bottom. A face sits about `scale × 700` px above the feet (`scale × 760` for a 1.4-scale figure drawn 75% tall). One or two characters per shot reads best on a phone.
- **Props and fx** bring the specific images in the narration to life (a phone's flashlight beam sweeping, a hand sliding into frame, a dead tree, fog between trunks). Describe each prop concretely so the animator can draw it from flat shapes; give the time it enters and how it moves.
- **Mood follows the story:** use the series `mood_rules`. Darker, slower and closer as dread builds.
- **Emphasis:** for each caption group, pick the single punch word to emphasise (copy it exactly from the group's text) or leave it empty. Emphasise at most about one group in three.
- `beat`: one sentence on what this shot makes the viewer feel or notice.

Acting vocabulary (`acting[].do`):
{{actions}}

Camera types: {{camera_types}}. `from`/`to` are camera zoom (1.0 = full frame; keep 1.0–1.25). `focus_x`/`focus_y` (0–1) is the point the camera pushes towards.
Transitions out of a shot: `cut`, `fade`, `dip_to_black` (use `dip_to_black` sparingly, for a jump in time or place).
fx available: `dust` (always on), `fog`, `flicker` (unsteady light), `darken` (the frame gets darker during the shot).

Return only the JSON object.
