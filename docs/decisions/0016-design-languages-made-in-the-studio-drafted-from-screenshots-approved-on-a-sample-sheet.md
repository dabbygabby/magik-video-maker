## Context

Every reel was drawn in one of two hand-made looks (`dark_storybook`, `cartoon_stage`), and the creator felt the reels
overfit one design language. A look was three hand-made pieces: prose in `prompts/styles/<name>.md`, render switches
hard-coded in `reelgen/styles.py`, and a library entry whose `style.json` only existed once a story had used the look.

## Decision

- Looks are made in the studio: Library → Looks → New look takes a name, a description and up to 6 reference
  screenshots. One Claude call with vision (`prompts/studio_look.md`, model `model_look` → `model_compose`) writes the
  look's prose (House style, Sets, Motion), its bible style block, palette and render switches; the description wins
  where it and the screenshots disagree.
- A studio look lives in `library/looks/<id>/` (`look.json` status draft | ready, `look.md`, `style.json`,
  `render.json`, `refs/`, `sample/`). `styles.py` reads built-ins from `prompts/styles/` and studio looks from there;
  only ready looks can be picked for a story (`styles.names()`), drafts are readable so their sample can be drawn.
- Looks stay SVG; texture comes from code: `composer.texture_layer` lays a generated, tileable PNG (paper, halftone,
  hatch, riso) over the frame at the look's strength, scale and blend. Built-in looks have none, so their output is
  unchanged.
- Before a look is saved it draws a sample sheet (a sample character, a sample set, one finished frame with the
  caption treatment, a sticker and the texture) for the creator to approve, or redo with a note (the previous draft
  goes with the note). Drafts can be deleted; ready looks are retired like any library item.
- Library characters are redrawn into another look on demand (the existing redraw with a look), as a linked version.

## Consequences

- A new look costs one vision call plus one character, one set and a render (a few minutes), and never touches a story
  until approved.
- The textures are an overlay on the whole frame, not per-shape materials; looks that need per-object texture are out
  of reach for now.
- `library/` is gitignored, so studio looks live with the library data, not in version control.
