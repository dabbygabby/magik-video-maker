# The writers' room before and after the analysts (29 Nov 2026)

One idea ("9 Baje Ka Live", TheRedRiverr horror) written twice on the same winning reel (yt-LxwOdHFgzks, "The Seven
O'Clock Curfew", 3.9M views, 266x its creator's usual), same telling, same channel, same length rule: story `·2` by the
room as it was (`settings: {"analysts_on": false}`), story `·1` by the room with the four analysts. Which was which was
hidden until the creator had picked.

## What changed in the system

| Step | Before | Now |
|---|---|---|
| Reading a winning reel | One vision call: a skeleton (premise, hook type, beats, ending, ask, lessons) | Four analysts first, each with its own material (hook: the first 3 s at 10 fps; script: timed transcript; ending and ask: the last 12 s and the sorted comments; picture: measured cuts, camera and sound), then the skeleton reader on top of their reports |
| What a reel teaches | Its lessons stay with its template | Pooled per genre (`library/learnings/horror.json`): 34 lessons from 2 reels, 6 already confirmed by both, 2 clashes kept with when each holds |
| What the takes and the writer see | The skeleton | The skeleton, each analyst's recipe, **must keep / free to change**, risks, rhythm and register, and the genre's strongest pooled lessons |
| Judging the words | 2 fresh viewer reads + one "next to the template" judge | 2 fresh viewer reads + the hook, script and ending analysts grading against their own checklists (yes/no questions with weights) and the pooled lessons, each with exact fixes |
| Judging the picture | Nothing until the render | The picture analyst grades the director's notes; a direction under 7 is redone once with its notes and the better one kept |

## What came out

| | Old room (·2) | New room (·1) |
|---|---|---|
| **The creator's blind pick** | | **picked** |
| Length | ~66 s, 19 lines | ~58 s, 16 lines |
| Opening | The shopkeeper's first line gives the twist away ("chahe maa hi kyun na ho") | Three short panicked lines, the time and the vanishing by 5 s; the mother's voice is held back |
| After the reveal | Six more beats: a second scare, the mother's account commenting, a foot inside, two Rohans | One line of him obeying the rule, then the twist on people (the internet asks which filter makes the feet backwards) |
| Analysts' grades (same four graders, final scripts) | hook 4.5, script 4, ending 4.5, picture 6 | hook 7, script 6, ending 5.5, picture 8 |
| Fresh viewer reads (best round) | 8, 8 | 7, 7 |
| Rounds | 3, the last one best | 3, **the first one best**; rewrites did not raise the scores |
| Time from approved cast to script | ~10 min | ~12.5 min |

Read the analysts' row with care: the new script was written to the same checklists those graders use, so it is partly
a circular measure. The creator's blind pick is the real test, and the viewer reads (which were not told about the
template) preferred the old script slightly.

## What did not work yet

1. **Rewrites did not help.** Round 0 scored best; the hook dropped from 7.5 to 6 after the notes. The word graders also
   asked for picture things ("the draft never says what we see", "no push-in on the threat line"), which a script of
   words cannot carry, so the writer chased notes it could not satisfy. Fix: word graders judge only what words can
   carry; picture items go to the picture analyst at direction; send the writer at most the top three fixes per analyst.
2. **Close echoes of the reel's phrasing.** The graders flagged "Kuch der baad shutter ke bahar se awaaz aayi" (the reel:
   "कुछ देर बाद बाहर से आवाज आई") and the closing vow's build. The writer never sees the reel's lines, so these come
   through the beat descriptions; the writer prompt should say "same move, different words".
3. **The weakest stretch the graders found in the chosen script:** two lines between the mother's voice and the reveal
   (lines 12-13, ~10 s where the reel takes 7) and line 8 ("shutter gira diya") reads as obeying rather than breaking
   the rule.
4. **Cost.** Reading one reel is five Opus calls (four analysts and the skeleton, about 2-5 min); each round adds three
   grades. Counts that were too strict (an analyst giving 7 risks where 5 were allowed) failed whole reads three times
   before the counts were made to trim instead.

## Reading the made reel back

The four analysts read our rendered reel exactly like a winner and graded it next to the template: hook 6, script 5,
ending 6, **picture 4**. The picture analyst caught what the scripts could not show: "it shows the backward feet before
the line and crops them out on 'ulte', which throws away the twist". The storyboard has no insert on a body part (it
aims every close-up and medium at a face), so the fix for this reel was a re-planned shot where the whole figure, feet
and a pointing "edi aage" label land on "ulte the". A real body-part insert is still missing from the storyboard.

## The loop from here

find outliers (the reel finder) → the creator picks → four analysts → the pool → write on the template with its
reports → grade and rewrite → make → post → read our reel back next to its template (`reelgen readback <story>`) →
the scoreboard's numbers confirm or weaken the lessons it used → repeat. Waves are next: a wave's proof reels that beat
their creators' usual become analysed templates, and its angles are planned with the pooled lessons.
