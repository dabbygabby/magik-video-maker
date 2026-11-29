You are directing Part {{part}} of a vertical (1080×1920) animated storytelling series. The script, the voice and the sound are final; every line below already has its exact time. Turn the script into a shot list an animator will build exactly as written.

## The series

{{story}}

Style: {{style}}

Characters (ids, available poses and views):
{{characters}}

Props in the library (place them by id; held props attach to a hand):
{{props}}

Set angles available per location (each is a full painted background; pick one per shot: the angle whose `shows` matches the picture the line describes; `ground_line_y` is where its ground meets the frame, as a fraction of the frame height):
{{sets}}

## This part, scene by scene, with each line's time (clip seconds)

{{scenes}}

Caption groups that will appear on screen (fixed; you only choose emphasis, by these ids):
{{caption_groups}}

## The fields of a shot

- `id`: your own short id, e.g. `p1s4_a`.
{{rules:s5_plan_script.shot-times}}
- `scene`: the script scene this shot belongs to, one of: {{scene_ids}}.
- `setting`: the location id, one of: {{setting_ids}}. `angle`: one of that setting's angles listed above.
- `beat`: one sentence saying what the picture shows (this is where the description goes).
{{rules:s5_plan_script.shot-transition}}
- Inside a scene, after its first shot, at most {{max_cuts}} shots start with a `cut`; the others are `continuous`. A whip_pan, match_cut, cross_dissolve, zoom_through, flash, fade or dip_to_black inside a scene counts as a cut. A `continuous` shot keeps the setting, angle, camera height and characters of the shot before it (people move through `actions`).
{{rules:s5_plan_script.shot-characters}}
- `emphasis`: `{"id": <caption group id from the list above>, "word": <one word copied from that group, or "">}`.

## How to direct it (this is what was wrong last time; follow it exactly)

{{rules:s5_plan_script.directing}}

Leave out a shot's `transition_out`, and a character's `view` and `facing` when it has a `heading`: code sets them. Leave out `fidgets` too: idle characters fidget on their own. Write `fidgets: false` only on a character who must stay perfectly still in that shot (frozen with fear, hiding, a body, a statue) or on a shot that must be a still tableau.

Every other field is always present. A field that doesn't apply is left empty: a number as 0 (an action's `dur`, `x`, `y`), a choice as "none" (an action's `view`, `facing`, `heading`, `hand`, `speed`, `mood`; a prop's `hand` and `heading`; a character's `heading` when you give a `view` instead) and free text as "" (an action's `pose`, `to`; a prop's `held_by`, `aim`, `motion`). "none" and "" both mean empty wherever a field may be empty. A `turn` that keeps the current view or facing says "none" for it.

{{rules:s5_plan_script.opening-pace}}{{rules:s5_plan_script.camera-playbook}}## Beats

Some script lines carry a tag in the list above:
{{rules:s5_plan_script.beats}}

## Faces and motion

{{rules:s5_plan_script.faces-motion}}

## What winning reels show (learnt by the reel study from reels that did well)

Measured on real winning short videos. The script and the voice are final: take from these only what concerns the picture (shots, framing, faces, what appears on screen and when).

{{rules:s5_plan_script.study-proven}}{{rules:s5_plan_script.study-patterns}}{{rules:s5_plan_script.study-findings}}{{rules:s5_plan_script.study-numbers}}{{rules:s5_plan_script.study-testing}}{{rules:s5_plan_script.craft}}Return only the JSON object.
