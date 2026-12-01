# The blind judge

A script is hidden, unlabelled, among nine real clips whose views are known (4 hits, 5 flops). A model that sees only the
words guesses, for each of the ten, how likely it was a hit (0-100). Decision 0056.

## What it is not

Not a view forecast. It hears words only: no voice, face, picture or timing. A few points are noise.

## A judge belongs to a kind of reel

Language, genre, and how it is told (dialogue, narration). It is never borrowed by another kind (`store.for_kind`).

    reelgen judge new <id> --channel <channel> --told dialogue     # or --language --genre --creator ...
    reelgen judge build <id>          # each creator's hits AND flops; public lists and captions, no login
    reelgen judge clips <id>          # read every clip, take out what isn't this kind:
    reelgen judge remove <id> <ids>   # (best with the labels hidden: choosing clips must not choose the result)
    reelgen judge practice <id> --question "..."   # optional, on the practice half only; every try is counted
    reelgen judge ask-as <id> --question "..."     # the question you settled on
    reelgen judge calibrate <id>      # the test, taken once (a test that is dropped still counts: test.json)
    reelgen judge bar <id>            # fixed once, before any script is scored

    reelgen judge add <id> NAME words.txt [--control | --anti]     # one spoken line per line
    reelgen judge score <id> A B C                                 # 5 fresh juries each
    reelgen judge score <id> A --stage confirm                     # words frozen, 10 juries nobody has used
    reelgen judge score <id> A --stage second                      # another model
    reelgen judge resume <id> <run>                                # a run that stopped asks only what is missing
    reelgen judge words judged.txt heard.txt                       # is what was voiced what was judged?
    reelgen judge rate <id> A keep|meh|bad                         # the creator's verdict
    reelgen judge verdicts <id>                                    # does it agree with them?

## What the code guarantees

- **No test, no vote.** Scores are `advice` unless the model that gave them, on clips held back from it and not
  recognised, picks the hit at least 70% of the time, on 20 or more of them (10 of each kind), with a 90% range above a
  coin, and better than the best dumb guess (length, speaker changes) on the same clips. Each model earns its own vote.
  The report also says how likely it is that the dumb guess does as well; that number decides nothing.
- **The test is taken once.** No second test with other rounds or another question, and clips that one judge was
  asked about, in its test or in practice, can't test another. `practice` never asks about the held-back ones. A test that was
  started on one machine is finished there.
- **The bar can't move.** It is written before any score and refuses to be written again, and a run is read by the bar and
  the controls it was made with. The clips, their words, the models and the question are fingerprinted: change one and it
  is another judge.
- **Fresh juries.** A seed is used once, even by a run that died. Every run is kept, failures included, and listed in git.
- **Words are confirmed once,** whatever their name: the first confirmation decides, and a confirmation in which the hated
  script passes confirms nothing.
- **Changed words are another script.** A scored script's words can't change under its name, on any machine.
- **The loved and the hated script** (`--control`, `--anti`) are judged in every run; their words are in git.
- **Ours looks like the others:** [directions] and one-line-per-line are taken out before a jury reads it.
- **The creator's verdicts test it, they never train it,** and belong to the words they were given for.
- Calls run on the Claude subscription only; the paid key is never used.

What code can't guarantee: someone can still build judge after judge from new clips until one passes, or edit the files by
hand. Git shows both.

## Where things are

In git, `judges/<id>/`: what it judges, clip ids, titles, views and labels, the test and its result, the bar, the list of runs,
the controls. On each machine only,
`library/judges/<id>/`: what the clips say (other people's words), answers, scripts, runs, verdicts. `reelgen judge fetch`
reads the words again elsewhere; if a caption changed, the fingerprint says so.

## What was measured (1 Dec 2026)

| Judge | Clips | Held back, unrecognised | Best dumb guess | May vote |
|---|---|---|---|---|
| `founder-talks` (English, 3 creators) | 61 | 0.785 (0.61-0.93) | 0.728 (speaker changes) | yes |
| `english-skits` (7 other creators) | 62 | 0.643 (0.45-0.81) | 0.610 | no |
| `hinglish-horror` (7 creators) | 105 | 0.510 (0.37-0.65) | 0.515 | no |

- The engine rebuilds all 420 of the original juries' prompts byte for byte (`tests/test_judge_golden.py`).
- Horror: two other questions, tried by hand on the practice half before `practice` existed, did no better (0.40, 0.45). The words of these clips
  don't separate their hits from their flops.
- **Its lead over counting speaker changes is small:** 0.785 against 0.728 on 28 clips; the chance that counting does as well
  is 0.33. It votes by the rule above, and the rule is generous.
- `founder-talks` agreed with the creator on 10 of 10 verdicts (4 keep, 6 bad). Three of the four keeps had been picked by
  it, so the six rejects are the stronger half.
- It can't see the top tier: 10M+ clips against 1-10M clips, 0.247.

## Not built yet

Drafts judged inside takes, waves and the weekly plan; hooks, series and pasted scripts; judging what was heard after
voicing; a studio page; checking the judge against posted numbers. Instagram clips (their words need a transcription).
