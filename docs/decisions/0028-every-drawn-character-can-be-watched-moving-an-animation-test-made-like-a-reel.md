## Context

The Cast step showed a character as still pictures: the front drawing, its poses and, for a look that casts from its own
drawings, a sheet of the candidates gesturing. The creator couldn't see how a character actually moves (blinks,
mouth, face acting, the rig's gestures, walking) until a whole reel was animated.

## Decision

**Every drawn character can be watched moving, from the Cast step.** "Watch it move" starts a `character_test` task
(`reelgen/character_demo.py`, `story_design.start_character_test`, `POST
/api/stories/{id}/design/characters/{cid}/test`). It renders a labelled clip of the character doing every move the kit
can play with it:
- breathing and blinks;
- looking around;
- surprise and suspicion;
- talking (a synthetic loudness curve drives the mouth);
- scared, alone and while talking;
- nods, tilts, flinch, steps;
- every rig gesture for a jointed character, or the old arm swings for a drawing;
- a walk and turns;
- any three-quarter view or extra stance it has.

**It is made exactly like a reel.** It goes through the same `composer.assemble` and HyperFrames render, on a plain
stage in the story's colours (the stage's `sky` and `ground` layers are named so the kit never paints it over the
actor). The camera is zoomed so the figure is large, and the labels sit below the feet. The clip is saved as
`characters/<id>_test.mp4` in the design folder and shown in the Cast step (`DesignCharacter.test_video`).

## Consequences

- A 30–46 s test renders in about 20 s, with no model calls and no voice cost.
- A character's rig, face acting and mouth can be checked before the storyboard and animation are paid for.
- The test shows only what the kit does. Per-shot choreography (the creative layer) and props aren't in it.
