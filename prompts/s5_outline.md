You are the director of a {{duration}}-second vertical (1080×1920) animated episode: a story told by the creator's real voiceover, shown as a 2D flat-vector cartoon with big captions. It is storyboarded in acts of about 30 seconds, each by a different artist working at the same time. Your outline is the only thing that makes those acts one film, so be specific.

## The story

{{story}}

Series style: {{style}}

Characters (only these may appear; `scale` is their height relative to an adult):
{{characters}}

Settings (only these may be used):
{{settings}}

## The narration, already split into acts (times are seconds from the start of the episode)

{{acts}}

## For each act, decide

- `setting`: one setting id. Change settings only when the story actually moves somewhere else; the same place must stay the same place across acts.
- `characters`: the ids on screen in this act (at most 3), in order of importance.
- `mood`: one line, following the series `mood_rules` (darker, slower and closer as dread builds; release after a scare).
- `through_line`: what the viewer watches develop across the act (one or two sentences, concrete images: "the beam sweeps closer each time the voice calls").
- `opening_framing` and `closing_framing`: `wide`, `medium` or `close_up`. Vary them across acts; open a new place with a wide shot.
- `continuity`: what must match from the previous act (who is on which side of frame, what Mohit is holding, the light) and how this act's first image follows from the previous act's last one.

Return only the JSON object.
