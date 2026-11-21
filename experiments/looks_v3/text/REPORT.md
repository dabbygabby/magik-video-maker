# Lettering in a reference: find it, repaint it, record it as type (20 Nov 2026)

Module `reelgen/looktrace/text.py`, prompt `prompts/studio_trace_type.md`, tests `tests/test_looktrace_text.py`
(29, no network). Data: the 16 `type` subjects of `in_a_nutshell` (7) and `paper_editorial` (9). Spend: 21 Claude
calls, 49 Jev requests. Scripts here run from the repo root with `.venv/bin/python`; answers are cached in `cache/`.

## What works

- **Finding the letters** (`find_ink`, code only): 16 of 16 found, 0.01-0.33 s each. Fill, outline colour and width
  are measured (white in black 3-10 px, white in pink 8 px, plain black, grey, green). Letters are followed past the
  box: a missed second line ("On The Moon!"), a clipped "Good", an accent digit. See `masks_sheet.png`.
- **Removing them** (`remove_text`): 0.2-1.9 s per picture, 0.5-12.9 % of the picture repainted. See
  `removed_sheet.png`.
- **The two characters**, cut into parts and traced again by the studio's own code from the text-free picture:

| | lettering on the figure | difference where it was | elsewhere on the figure | studio `diff` |
|---|---|---|---|---|
| r4-chicken | 23.8 % | 0.636 → 0.022 | 0.035 → 0.023 | 0.274 → 0.214 |
| r2-girl | 0.6 % | 0.371 → 0.007 | 0.011 → 0.010 | 0.054 → 0.053 |

  (Difference = traced drawing against the text-free crop, 0-1.) `before_after_r4-chicken.png`,
  `before_after_r2-girl.png`. The studio's own number moves little because it also counts the scenery around
  the figure, which is never drawn.
- **Type records** (`read_type`): one Claude call reads the words and proposes five fonts per style; code sets
  each candidate in the same words and takes the best ink overlap. 20 styles: **7 good, 10 fair, 3 poor**.
  Known-answer check with local fonts: the true font won 4 of 4. `types_sheet.png`, `types.json`,
  `<look>/<subject>/type.json` and `compare.png`.
- A second pass that also tries the fonts picked elsewhere in the same look changed 7 of 20 picks, all for the
  better: "its own" 0.74 → 0.85 and "Hey" 0.52 → 0.88, both now Space Grotesk like the other headline.

## What is still wrong

1. **A display face Google Fonts does not have**: the chicken headline gets Bowlby One at 0.45 and looks
   nothing like the original. It is marked `"match": "poor"`; keeping such lettering as traced shapes is not built.
2. **Damaged letters score poorly**: "// 04 - the call" (smeared by the cleaning step) 0.29, and "phone" (caught
   mid-fade) 0.27 although it is the face of "Christian," (0.81). No rule yet says "same role, same font".
3. **Capitals in a monospace cannot tell the families apart**: the three counter labels got Roboto Mono, IBM Plex
   Mono and IBM Plex Mono within 0.03 of JetBrains Mono, which the lower-case labels pick clearly.
4. **The rounded headline** is Fredoka 700 at 0.69 with visibly wider letter-spacing: the real face is wider.
5. **Claude's candidates change from call to call** (Outfit was offered once and not the next time).
6. **The repaint is not closer to the truth than the old one.** Masks moved onto text-free art: mean error 21.0
   against 18.0 of 255 for `clean.directional_fill`; pixels off by more than 30: 15.4 % against 17.1 %. It is
   flatter (87 colour regions against 104 where the lettering was) and has hard edges, but they run along
   bisectors, not along the art's own edges. Thin lines and texture under letters are lost: the gold symbols
   under "How long", and the paper's dots, which leave a ghost. Jev still sees lettering after removal in
   **0 of 7** nutshell subjects and **6 of 9** paper ones.
7. **Jev cannot judge fonts**: shown the candidates as rows it picked the first row (7 of 7 agreed with the code
   when the best was first, 1 of 7 when it was last). Not used for that.
8. Not handled: letters with a gradient or texture fill, letters with no contrast to their ground, an offset
   drop shadow (only a soft edge is measured), a second line further away than 0.9 letter heights, slant per style
   (a block with one italic word reports one slant).
9. 18 font files were added to `assets/fonts/google/`; 6 of them won only a first pass and are not final picks
   (M PLUS Rounded 1c 800, Outfit 800, DM Sans 500, Roboto Mono 700, Plus Jakarta Sans 600, Nunito 900).
