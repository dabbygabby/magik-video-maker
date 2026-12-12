# Design study, 12 Dec 2026: our last 8 Shorts next to the 8 biggest animated Hindi horror Shorts (Sep-Dec)

Sheets: `first-frames.jpg` (frame 0 of all 16), `ours.jpg` and `winners.jpg` (0, 0.5, 1, 2, 3, 6, 10 s). Numbers:
`measures.md` / `measures.json`. Winners: one per channel, the biggest animated narrated Hindi horror story Shorts
posted since mid-September (finder shortlist + the 11 Dec legends crawl): Nirnaam 14.7M, HorrorKisse12 7.3M,
Taletrekking 6.8M, VishuHorrorTales 5.4M, Aditi Multiplex 4.5M, KahaniQStudio 2.8M, Blankstory 2.3M, Meera Chandan 2.3M.

## Measured (medians, ours vs winners)

- Brightness: the same (0.22 vs 0.20 mean luma in the first 3 s). Our frames are not darker on average.
- Near-black share of the frame: ours 27% vs 16% in the first 3 s (our figures stand on empty black; theirs in lit places).
- Picture changes in the first 20 s: about the same by the cut detector (3.5 vs 3). By eye, winners show a new picture
  every 2-5 s; ours often hold the same figure for the first 6 s.
- Length: ours 94 s vs theirs 49 s.

## Seen (by eye, on the sheets)

1. **The drawing itself.** All 8 winners are detailed illustrations (painterly, semi-realistic Indian comic look; they
   look AI-generated): real proportions, wrinkled faces, textured walls, crowds, props, moonlight/sunset/tube-light
   lighting, fog. All 8 of ours are flat vector shapes with round heads, dot eyes and stick limbs on near-empty dark
   backgrounds: it reads as a children's explainer cartoon. This is the largest and most consistent difference (8 of 8).
2. **The first frame is a place with people in it.** Winners open on a readable Indian place (village market, bus
   interior, hut corridor, haunted house, a woman behind barred window); 4 of 8 are wide. Ours open on one figure facing
   the camera against black; the place can't be read (Kuldhara, Bike, Payal, Bag, Boba).
3. **The monster is scary.** Winners' chudails have realistic pale faces, black hair, bloody hands (Meera Chandan at
   0 s, Nirnaam at 10 s). Ours is a flat red hooded shape (Gaon street light) or not on screen.
4. **Little text on the first frame.** 5 of 8 winners have no caption card at 0 s; two have a small title band or a
   time tag; Blankstory uses big word captions low-middle. 4 of our 8 open under a big coloured card plus word captions
   plus a faint title line.
5. **Little character animation.** Winners are mostly still illustrations with slow camera moves and cuts; between 0 and
   1 s almost nothing moves. The pictures carry them, not motion.

## Limits

- Correlation, not proof: the winners' channels are bigger and their stories differ; 8 vs 8.
- Inside our own channel every reel uses the same look (`dark_storybook`), so our numbers can't separate look from story.
  Our 30K Registan and 2K Chhat ka tala look alike; the story moved us between them.
- The cut detector's thresholds undercount slow zooms and crossfades in both groups.
