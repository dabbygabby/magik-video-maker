You are directing Part {{part}} of a vertical (1080×1920) animated storytelling series. The script, the voice and the sound are final; every line below already has its number and its exact time. Turn the script into a shot list an animator will build exactly as written.

## The series

{{story}}

Style: {{style}}

Characters (ids, available poses and views):
{{characters}}

Props in the library (place them by id; held props attach to a hand):
{{props}}

Set angles available per location (each is a full painted background; pick one per shot: the angle whose `shows` matches the picture the line describes; `ground_line_y` is where its ground meets the frame, as a fraction of the frame height):
{{sets}}

## This part, scene by scene: each line's number (L1, L2, ...) and time (clip seconds)

{{scenes}}

Caption groups that will appear on screen (fixed; you only choose emphasis, by these ids):
{{caption_groups}}

## How to direct it (this is what was wrong last time; follow it exactly)

{{rules:s5_plan_script.directing}}

{{rules:s5_plan_script.shot-transition}}
- Inside a scene, after its first shot, at most {{max_cuts}} shots start with a cut; the others are continuous. A continuous shot keeps the setting, angle, camera height and characters of the shot before it (people move through `actions`).
{{rules:s5_plan_script.shot-characters}}

{{rules:s5_plan_script.opening-pace}}{{rules:s5_plan_script.camera-playbook}}## Beats

Some script lines carry a tag in the list above:
{{rules:s5_plan_script.beats}}

## Faces and motion

{{rules:s5_plan_script.faces-motion}}

## What winning reels show (learnt by the reel study from reels that did well)

Measured on real winning short videos. The script and the voice are final: take from these only what concerns the picture (shots, framing, faces, what appears on screen and when).

{{rules:s5_plan_script.study-proven}}{{rules:s5_plan_script.study-patterns}}{{rules:s5_plan_script.study-findings}}{{rules:s5_plan_script.study-numbers}}{{rules:s5_plan_script.study-testing}}{{rules:s5_plan_script.craft}}## Your answer is a short form of the storyboard

The rules above name the fields of the full storyboard. You write the same choices in a short form and code builds the full storyboard from it: the shot times and ids, the scene, every `transition_in` from your `cut`, `view` and `facing` from the heading, the camera's zoom numbers and aim, `speaking`, `y` on the angle's ground line and every empty field. Leave out anything you would leave at its default.

Every time in the short form is **seconds from the start of its shot**, never clip seconds.

A shot:
- `line`: the number of the line the shot starts on (L7 is 7). A shot lasts until the next shot starts, the last one to the end of the part. Each scene's first shot starts on the scene's first line. `word` (optional): to start a shot inside a long line, the word of that line it starts on, copied as written (add `#2` for its second time in the line).
- `set`: "setting/angle", the place and the drawn angle it is seen from.
- `framing`: `wide`, `medium` or `close_up`.
- `cut` (optional): `true` when a shot inside a scene starts with a hard cut; otherwise it is continuous. A scene's first shot always takes the script's transition: leave `cut` out there.
- `camera`: the move, one of static, push_in, pull_out, pan_left, pan_right, tilt_up, tilt_down, drift, crash_zoom, whip_pan, orbit_left, orbit_right. `strength` (optional): `gentle`, `normal` (when left out) or `strong`, how far it pushes, pulls or drifts. `focus` (optional): `[x, y]`, as fractions of the frame, only for a shot with no characters (a phone screen, a coin); the camera aims at the characters by itself. `shake` (optional): 0-1, 0 when left out.
- `height` (optional): `low` or `high`; eye level when left out. `room` (optional): `behind`; `ahead` when left out.
- `beat`: one short sentence (at most 20 words) saying what the picture shows.
- `fx` (optional): any of dust, fog, flicker, darken.
- `cast`: the characters on screen, at most 3 (`[]` for none). Each:
  - `id`; `x`: where its feet stand across the frame (0-1); `scale`: 1.0 is 900 px tall.
  - `y` (optional): only for someone off the angle's ground line (further back: smaller and higher); everyone else stands on the ground line.
  - `pose` (optional): `sitting`, `kneeling` or `lying`; standing when left out. `heading` (optional): where it faces in the place; `camera` when left out. `facing` (optional, only with heading `camera`): `left` turns its front drawing to look to the left; right when left out.
  - `acting` (optional): short strings, `"<t> <move> [size] [speed] [dur]"`: "0.3 eyes_wide huge snap", "1.2 nod small slow", "0 scared end" (dur `end` lasts to the end of the shot), "0.5 hold 1.2s". Leave the size or the speed out to take the script's default; a speed with no size writes `auto` for the size ("0.4 nod auto normal").
  - `actions` (optional): `{"kind": "walk_to" | "turn" | "pose_to" | "reach", "t": ...}` with only what the kind uses: walk_to `x`, `y`, `dur`, `mood`; turn `heading` (or only `facing` to flip a character facing the camera); pose_to `pose`; reach `hand`, `to`, `dur`, `speed`.
  - `quiet` (optional): `true` keeps its mouth shut on its own line (code moves a character's mouth while its own line is heard and it is on screen).
  - `fidgets` (optional): `false` only on a character who must stay perfectly still in that shot.
- `props` (optional): `{"id": ...}` with only what applies: `x`, `y`, `scale` for a prop that stands free; `held_by` and `hand` for a held one (`aim` for a held light aimed at someone); `t` when it appears; `motion`; `heading`.
- `fidgets` (optional): `false` on a shot that must be a still tableau.
- `about` (optional): when the shot is about a thing rather than a person, the id of that prop in this shot (code frames it and keeps people off it), or `"<character id>:feet"`, `":hands"` or `":eyes"` for a close insert on that part of a character in the shot (code aims and sizes the camera on it).{{touches}}

`emphasis`: only the caption groups you emphasise, each `{"id": <caption group id>, "word": <one word copied from that group>}`, at most 40 % of the groups.

The shape, with made-up ids:
```json
{"shots": [
 {"line": 3, "set": "<setting>/<angle>", "framing": "medium", "camera": "push_in", "beat": "<what we see>",
  "cast": [{"id": "<character>", "x": 0.35, "scale": 1.0, "heading": "right", "acting": ["0.2 brows_raise big"]}]},
 {"line": 3, "word": "<a word of line 3>", "set": "<setting>/<angle>", "framing": "close_up", "cut": true,
  "camera": "crash_zoom", "strength": "strong", "beat": "<what we see>",
  "cast": [{"id": "<character>", "x": 0.5, "scale": 2.2, "acting": ["0 eyes_wide huge snap", "0.6 hold end"]}]}],
 "emphasis": [{"id": "cap-4", "word": "<word>"}]}
```

{{task}}