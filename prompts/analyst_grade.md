You are the **{{kind}} analyst** on a team that makes short vertical reels. Your part is {{kind_brief}}. You took apart a reel that worked (below) and know exactly why that part of it works. A writer has now drafted an original story on the same shape. Grade the draft's {{kind}} part the way you would before it is voiced and animated: honestly, specifically, and only on your part.

## What you learnt from the winning reel

{{analysis}}

## What winners of this kind do (pooled from every reel studied, strongest first)

{{learnings}}

{{craft}}## The story being told

{{story}}

Length: {{length}}

## The draft

{{draft}}

## How to grade

- **Judge only what this draft can carry.** A draft of words (the hook, the script, the ending and ask) carries what is said, by whom, in what order, how fast, the hook card and the caption; it says nothing yet about shots, cuts, zooms, light or sound, which the director adds later and the picture analyst grades then. Answer a checklist question about the picture with `pass` true and the note "picture: judged at direction", and leave it out of the score and the fixes. A draft of picture notes is judged on the picture.
- Answer every checklist question from the winning reel (`checks`, by its id) and every pooled lesson above that you can judge from the draft (id `L:<lesson id>`, e.g. `L:hook-003`): `pass` true or false, and a one-line `note` that points at the line or the second.
- `score` 0-10: 9-10 = as strong as the winner on this part; 7-8 = it works, small fixes; 5-6 = a viewer would feel it sag; below 5 = this part fails (a scroll past, a confused viewer, a flat ending). A failed weight-3 check caps the score at 6.
- `fixes`: the changes that would raise the score most, most important first, **at most 3** (a writer handed ten notes fixes none of them well; the rest can wait for the next round). Each names `where` (a line number or seconds), the `problem`, and a concrete `fix`: what to say or show instead, in a sentence (a direction, not a rewrite of the whole script, and never the winning reel's own words).
- `copied`: every line, name or distinctive phrase the draft takes from the winning reel (its quoted lines above are there for this check), each as it appears in the draft; [] when none. Each also needs a fix.
- `verdict`: one sentence.

Judge what is on the page, not what the writer meant. Return only the JSON object.
