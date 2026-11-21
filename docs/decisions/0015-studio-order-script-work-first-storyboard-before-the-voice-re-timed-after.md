## Context

The creator wants the wording settled before any money or time goes into pictures and voice, and wants to see the
storyboard before the voice is made: re-voicing is slow and paid, and the storyboard is where most picture changes are
asked for. The old order (… polish, cast, kit, retention, voices, sound, storyboard, animate) planned shots on the real
voice, so every voice redo would have meant a re-plan.

## Decision

- Order: source → bible → script → hooks → retention → cast → kit → storyboard → voices → sound → animate.
- Polish leaves the flow. The script step already writes spoken Hinglish; its spoken-storytelling rules can be folded into
  the script prompt. The code stays (`reelgen polish`, `story_polish`); old stories still show their pre-polish wording.
- The storyboard plans a part with no voice (or a voice of older wording) on line times estimated from the script
  (`retention.estimate_timing`): `lines.json`, `words.json` (words spread by length) and a silent `envelope.json` whose
  `method` starts with "estimated". The view marks such parts "Estimated timing" and plays no audio.
- Voices keeps the lines the plan was made on and, after voicing, re-times `plan.json` (`reelgen/retime.py`): a
  piecewise-linear map through every line's old and new start and end moves shot cuts, acting beats, actions, speaking
  windows and prop entrances; captions, cards, beats and the HUD are rebuilt from the new lines and words; staging,
  cameras and poses don't change. Retention fixes mark the storyboard, voices and sound stale, not the drawings.
- "Voiced" now means `audio_voice.wav` exists and the line times aren't the estimate (`story_audio.voiced_lines`).

## Consequences

- A voice redo never needs a re-plan, and the storyboard can be reviewed before any ElevenLabs spend.
- Shots planned on the estimate can be a little off where the real reading differs a lot (pauses, slow lines); the
  re-time keeps them on the same words, and Storyboard → redo a shot fixes the rest.
- The estimate's pacing comes from `voice_wps` (2.95, measured on a voiced part); re-measure when the voice or tempo changes.
