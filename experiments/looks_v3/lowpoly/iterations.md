# Iterations against the reference

Each row: the picture kept, the mean difference to the 9:16 crop of the reference (`look_measure.diff_map`, app
interface masked, lower is closer), and what was most wrong and got fixed next. Side-by-side sheets: `cmp_iter_<n>.png`.

| # | file | mean diff | note |
|---|------|-----------|------|
| 1 | `iter_1.png` | 0.122 | First render. Hair a thick helmet, legs thin sticks, everything over-lit and pale, tent and moon blown out yellow, conifers twice too tall and hiding the moon, embers all over the boy. |
| 2 | `iter_2.png` | 0.093 | Darker ambient, fire light with a reach, thinner hair, thick slanted legs, jacket bulk, shorter trees, fewer embers, glow only from flagged meshes. Still: glasses too high, creature turned too far, trousers too light. |
| 3 | `iter_3.png` | 0.097 | Glasses, eyes and brows moved down to measured positions, capsule eyes and blush re-placed on the creature, dark trousers and laptop, second low fire light for the snow. Worse on the numbers: log and snow cap over-lit, fire slid out of frame. |
| 4 | `iter_4.png` | 0.090 | Lights turned down, darker bark, fire back in frame with bigger flames, smaller snow cap, darker cloud. |
| 5 | `iter_5.png` | 0.099 | Softer facets on the face (normals bent towards the head's middle), hair tufts to break the outline, collar, finer snow cap, birch in the sharp layer, contrast grade. Worse on the numbers: the grade crushed the sky to near black and the snow cap turned spiky. |
| 6 | `iter_6.png` | 0.088 | Sky lifted, grade almost off, snow cap rebuilt as a mound with a duller white, calmer birch bands. |
| 7 | `iter_7.png` | 0.089 | Side hairline raised (more temple and ear showing), deeper jacket blue, brighter flames and fire wash. Kept as `final.png`. |

## Colour shares, final against reference (`look_measure.colour_masses`)

Dark navy `#0F183A` 16 % → 12 %, dark brown `#4B2314` 13 % → 16 %, near black `#1F0E0C` 16 % → 13 %, mid blue
`#1D244E` 9 % → 11 %. Every other palette colour is within 2 points.

## Jev image as the judge ("which attempt is closer to the reference", asked in both orders)

Probability that the LATER iteration is the closer one:

| pair | later shown second | later shown first |
|------|--------------------|-------------------|
| 1 vs 7 | 0.88 | 0.86 |
| 1 vs 4 | 0.79 | 0.81 |
| 3 vs 7 | 0.64 | 0.53 |
| 4 vs 7 | 0.72 | 0.65 |
| 5 vs 7 | 0.72 | 0.63 |

Final against the reference, yes/no probabilities: same scene content 0.95, same visual style 0.89, "could pass as
another frame by the same artist, same tool, same polish" 0.44. Raw answers: `judge.json`, `judge_look.json`
(14 Jev requests in all).
