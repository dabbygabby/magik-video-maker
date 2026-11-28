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
- `start`, `end`, and every time inside a shot (`acting.t`, `actions.t`, `speaking`, `props.enter_t`): **absolute clip seconds**, the same clock as the line times above, never seconds from the start of the shot. They lie inside [start, end].
- `scene`: the script scene this shot belongs to, one of: {{scene_ids}}.
- `setting`: the location id, one of: {{setting_ids}}. `angle`: one of that setting's angles listed above.
- `beat`: one sentence saying what the picture shows (this is where the description goes).
- `transition_in`: how this shot starts. A `continuous` shot keeps the previous shot's setting, angle and characters (they may move through `actions`); anything else that changes needs a cut-type transition.
- Inside a scene, after its first shot, at most {{max_cuts}} shots start with a `cut`; the others are `continuous`. A whip_pan, match_cut, cross_dissolve, zoom_through, flash, fade or dip_to_black inside a scene counts as a cut. A `continuous` shot keeps the setting, angle, camera height and characters of the shot before it (people move through `actions`).
- `characters`: at most 3 per shot. `speaking`: intervals where that character's own line is heard; usually empty.
- `emphasis`: `{"id": <caption group id from the list above>, "word": <one word copied from that group, or "">}`.

## How to direct it (this is what was wrong last time; follow it exactly)

- **Scenes play as continuous moments.** Inside a scene, keep the characters where they are and let the camera do the work: most shots are `continuous` (no cut; the camera eases to a new framing over 0.5 s). Use a hard `cut` inside a scene at most once or twice, only for a real reveal or reaction. The first shot of a scene uses the scene's transition from the script.
- **One shot per line on average** (a long line may get two; two short lines may share one). Shot boundaries sit on line boundaries (use the times given). Shots last 1.5–6 s.
- **Characters act and move.** Use `actions`: `walk_to` (cross the frame, approach, back away), `turn` (front ↔ three_quarter, facing left/right: someone looking at something faces it), `pose_to` (kneel down, sit up, lie still), plus the acting vocabulary ({{actions}}). Someone lying in the bushes is `lying`; someone helping them kneels beside them on the same ground line.
- **A `jointed` character has arms that bend.** Give it the named gestures in `acting` (they are in the vocabulary above, marked `jointed`): explaining with an open palm, a shrug, counting on its fingers, grabbing its head, slumping, a fist pump, a hand to the ear for a call, holding something up. Use the `reach` action when a hand must go somewhere exact: a spot on its own body, or a prop in the shot that nobody holds. Use one of these on most lines where that character talks or reacts, a different one each time. They only work while it stands or sits in `front` view, so keep a gesturing character in `front`. Never give them to a character that is not `jointed`.
- **Staging:** `x`,`y` place the ground point (feet; the middle of the body for `lying`) as fractions of the 1080×1920 frame; everyone in a shot shares the set angle's ground line (`ground_line_y` of the angle, ≈ {{ground_hint}}) unless one is clearly further back (smaller scale, slightly higher). `scale` 1.0 = 900 px tall. Keep every head between y 260 and 990 px (captions sit at 1040–1220). Never put two characters on top of each other. Someone seen watching from a distance (in the trees, across the field) stands far back: smaller scale (0.5–0.8) and higher on the ground (y about 0.06–0.12 above the ground line), never in front of the main character.
- **Props from the library only**, placed on the ground line or held (`held_by` + `hand`; a prop on the ground has `held_by` "" and `hand` "none"). A held phone torch or torch that lights someone up has `aim` = that character's id (the kit then draws the beam from the hand to them every frame); otherwise `aim` is "". Other light (a torch's glow and flicker, fog) is drawn by the animator.
- **Camera choreography (motion-designer style):** open a scene close on the first thing its line is about, "look" to the next subject on the next beat (a `continuous` shot that reframes), then go home wider to reveal the whole moment; one move per line, never a cut where a reframe would do.
- **Camera:** every shot has a move that serves the line (slow push for dread or curiosity, quick push for a shock or a punchline, drift for stillness, pan to follow a walk). Zoom 1.0–1.35. For `close_up` and `medium` shots the kit aims the camera at the shot's characters and sets the zoom itself (close-ups go up to 1.8x), so stage the faces you want close together; your `camera.type` sets the move. Someone kneeling by a person lying down is placed at their head automatically.
- **Mouths:** a character's `speaking` intervals cover only the lines where they are the speaker.

Leave out a shot's `transition_out`, and a character's `view` and `facing` when it has a `heading`: code sets them. Leave out `fidgets` too: idle characters fidget on their own. Write `fidgets: false` only on a character who must stay perfectly still in that shot (frozen with fear, hiding, a body, a statue) or on a shot that must be a still tableau.

Every other field is always present. A field that doesn't apply is left empty: a number as 0 (an action's `dur`, `x`, `y`), a choice as "none" (an action's `view`, `facing`, `heading`, `hand`, `speed`, `mood`; a prop's `hand` and `heading`; a character's `heading` when you give a `view` instead) and free text as "" (an action's `pose`, `to`; a prop's `held_by`, `aim`, `motion`). "none" and "" both mean empty wherever a field may be empty. A `turn` that keeps the current view or facing says "none" for it.

## Beats

Some script lines carry a tag in the list above:
- [TURN]: cut or punch in on the turn's first word, and name in the shot's `beat` the new on-screen element that pops in (a sticker card, a number, an icon).
- [PROOF]: the promise becomes visible (a counter, the first result).
- [ITEM n/N]: a big numbered card "#n" appears and the on-screen counter at the top ticks (the kit draws the counter; keep the top band, y 150-370 px, clear of important art).
- [REVEAL]: the biggest visual moment, a punch-in on the reacting face; the first shot shows the hook's number as an animated counter next to the face.
- The [REVEAL] is the line people send this reel to a friend for: give it its own shot that holds still enough to screenshot (the reacting face big, the line's key number or words big on screen, nothing busy around them), lasting the whole line.

## Faces and motion

In the first 20 s every shot is a close_up or medium with a large reacting face, ideally the human lead looking toward the camera and gesturing; wide shots there last at most 2 s. A robot/AI/app character is never alone in the first 20 s unless it is a close_up with an arm gesture (arm_raise_* / point_*): prefer a two-shot with the human lead reacting. Diagrams build on screen beside a reacting character. Something new appears every 2-4 s.

{{playbook}}

Return only the JSON object.
