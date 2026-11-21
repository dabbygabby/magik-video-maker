# Rubber-hose rig on Arjun: report (20 Nov 2026)

Rebuild (repo root): `.venv/bin/python experiments/rig/rig_arjun.py`, then `.venv/bin/python experiments/rig/build.py` (10 s). `build.py checks` re-runs the measurements.

## What works
- Idle reproduces his drawing (0.27 % of pixels differ); torso, head and face are his shapes.
- 16 poses, all numbers: 8 on average, 11 at most, of 38 channels, plus words (hand shape, layer).
- Each limb is one closed outline: no gap at shoulder or hip at any angle.
- Limits clamp and report. Knees bend one way. On a front view a hanging arm folds both ways, so the elbow limit closes to "towards the head only" as the arm rises.
- `reach` picks the elbow side, stretches up to 8 %, reports the miss.
- A foot planted in both poses does not move: 0 units per frame through the walk.
- The kit's face acting ran unchanged. Frames are identical in any seek order.

## What still looks wrong
- The walk is a paper doll: he faces the camera and steps sideways.
- Phone to ear: the elbow sticks out at shoulder height (his head is a third of his height). Hands on head only reach the sides of his hair.
- Hand shape, held thing and layer switch in one frame mid-blend.
- Big arm moves get an elbow tuck; the hand's path is not directed.
- A front-view crouch shortens the legs; lean is a rigid hip tilt.
- Only the resting hand is his. Fist and point are adapted from it; open and hold are drawn new.

## Needs a drawn fallback
Lying, curled up, back view, a real side or three-quarter walk, crossed arms, anything pointing at the camera.

## Cost
0.07 ms a frame for the maths, 0.08 ms in Chrome with the SVG updates. 267 frames at 1080x1920 render in 5 s.

## What a drawing must provide
Front view, arms hanging clear of the torso, flat fills. Per arm: shoulder, elbow and wrist points, sleeve and skin colours and widths, the hand as its own group. Per leg: hip and ankle points, widths, colour, the shoe as its own group. Torso cut at the waist; accessories grouped with the part they ride on; a `#face` wrapper. Arjun's file lacked only the waist cut and the wrapper, but `rig_arjun.py` reads by element order: Cast and the traced looks should name these groups.

## Plugging in
- `kit.js`: a character with rig data mounts through `Hose.create(rig, poses).mount(g)`; the others keep today's path. `pose_to` becomes a key in a per-actor track, drawn with the kit's onUpdate pattern. `walk_to` uses the contact and pass poses (`demo_track.js`). Face ids are untouched, so `k.act` face actions still work; `arm_raise` and `point` must map to poses.
- Storyboard: named poses plus `reach: {hand, to: <prop or anchor>}`; the kit calls `rig.reach`.
- Each view needs its own rig. Pose numbers are per character unless stored as reaches to anchors (seven here are).

# General converter: the library through `reelgen rig` (20 Nov 2026, later)

`reelgen/rig_convert.py` measures a drawing instead of reading its elements. Each limb is rendered alone and unrolled along its axis; joints, widths, colour stretches and outline come from the rows; hands, shoes and torso halves are the original drawing shown through clips. Rebuild: `.venv/bin/python -m reelgen.cli rig --all --force` (41 s), then `.venv/bin/python experiments/rig/library_sheet.py` for `library_rigs.png`. Arjun's comparison: `experiments/rig/arjun_compare.py`.

16 of 25 rigged; Arjun's hand-made file was left alone. Rest difference is the share of the 600x900 picture that differs visibly from the drawing.

| character | rest diff % | limbs | verdict |
|---|---|---|---|
| aarav | 0.61 | arms and legs | rigged |
| aaru | 0.79 | arms and legs | rigged |
| aashi | 0.44 | arms and legs | rigged |
| agent_bot | 0.45 | arms only | NOT rigged: two-tone robot arm (26 % of an arm changes); arms too short to reach the head |
| alyssa | 0.23 | arms and legs | rigged |
| arjun | 0.38 | arms and legs | passes; the library keeps his hand-made rig (0.27) |
| arjun-they-did-it | 0.43 | arms and legs | rigged |
| bloat_app | 1.88 | arms only | NOT rigged: arms of different length (91 and 74 units), cards drawn into the hands, arms too short |
| elder | 0.34 | arms only | NOT rigged: right hand holds a walking stick drawn inside the arm |
| engineer_kabir | 0.25 | arms and legs | rigged |
| jaab |  |  | NOT rigged: no torso: 41 units between shoulders and hips |
| juden | 0.21 | arms and legs | rigged |
| kavita | 0.37 | arms only | rigged |
| lodge_man | 0.63 | arms and legs | rigged |
| meera | 0.20 | arms and legs | rigged |
| mohit | 0.35 | arms only | NOT rigged: left hand holds a stick drawn inside the arm |
| nakshu | 0.33 | arms only | NOT rigged: arms too short: 9 poses cannot reach head, ear or chin |
| rakesh | 0.36 | arms and legs | rigged |
| riya | 0.69 | arms and legs | rigged |
| sharma | 0.48 | arms and legs | NOT rigged: right hand holds a calculator with a paper roll |
| snehal | 0.65 | arms and legs | rigged |
| sunita | 0.29 | arms and legs | rigged |
| tall_figure |  |  | NOT rigged: stick figure: no torso on the middle line at the waist |
| the_clone | 1.23 | arms only | NOT rigged: arms are stripes (39 % of an arm changes when drawn flat) |
| villager_1 | 0.63 | arms and legs | rigged |
| villager_2 | 0.89 | arms and legs | rigged |

A rig is kept only if all of these hold:
- rest difference at most 1.2 % (the rigged ones are 0.20-0.89; the two that fail on it are 1.23 and 1.88);
- outline moved at most 0.5 %;
- no single limb differs over more than 20 % of its own area (good limbs are under 15 %, striped or two-tone ones 26-39 %);
- every library pose solves and every reach lands within 3 units;
- the ids the kit looks up exist exactly once.

## What defeats the converter
- **A long or big thing drawn inside the arm group** (elder, mohit, sharma). It travels with the hand, so a stick would cross the face in "hands on head". These three measure cleanly otherwise: draw the thing as a prop, or set `rig_allow_held` in the config to accept them as they are.
- **Limbs that are not flat colour in stretches** (the_clone, agent_bot): stripes, a two-tone tube. A hose cannot carry a pattern along its length.
- **Arms too short for the body** (nakshu, agent_bot, bloat_app): the library's reaches to head, ear and chin cannot land.
- **No torso between shoulders and hips** (jaab, tall_figure): nothing to bend.

## What gets through but loses something
- Detail inside a limb: fold lines, a watch face (it becomes a plain band), ragged sleeve edges.
- A hand that holds a phone or a paper keeps that drawn hand in every gesture (aaru, alyssa, meera, rakesh, riya: one hand each). villager_2's outlined hands are kept too, out of caution.
- kavita has no leg groups, so she is arms-only: the lower body stays as drawn and a lean bends at the waist.
- There is no seat filler behind the legs and no sitting stance yet.
