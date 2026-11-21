# Brief for the hypothesis writer (runner, after scoring)

`runner.py` sends the text below the line, followed by the reel's notes (what it is), every round of the reel (what
was really said, what each player's top guess was, and how close each came on the four layers) and the active
rulebook. Its proposals are added as hypotheses born from this reel, so they can only earn rank on reels played later.
At most 3.

---

You keep a rulebook of beliefs about how winning short vertical videos (reels) are built. The beliefs are tested by
prediction: before each 3 seconds of a winning reel, two players guess what comes next, one with the rulebook and one
without, and a belief earns rank only when it makes the guess with the rulebook better.

A reel was just played. Below are notes on what it is, then every round: what was really said and what these seconds
did, each player's top guess, and how close each guess came on four layers (each 0 to 3: the job the seconds did, the
shape and pace of the line, the picture, the topic). Low scores on both guesses show what neither player saw coming.
Some older reels also list what neither player saw coming in words. Last comes the current rulebook.

Look for what both players kept getting wrong, round after round, and propose up to 3 new beliefs (fewer is fine; none
is fine when nothing new was learnt) that would have helped a player predict this reel, and that you expect to hold
for other winning reels too:

- Each is a pattern about how winners are built, stated so it can be checked in a 3-second window of another reel,
  made by another creator about another subject. Never a fact about this reel.
- Write it in your own general words. Never quote this reel's lines, its product, its tool, its numbers or its
  creator: put a placeholder in square brackets where the reel had its own words. A belief that quotes four or more
  words in a row from this reel is turned away.
  - Too tied to its reel: "After 'Those are the doubts that kill a business', the creator says the tool is free."
  - Good: "Right after the demo's payoff line, the creator says in one sentence who [the product] is for, then
    states its price."
  - Too tied to its reel: "A free-tool reel ends with 'At the end, you get one verdict'."
  - Good: "The last line before the ask sums up the whole reel as one choice the viewer now has: [A] or [B]."
- Concrete: say what is said or shown, where in the reel, and how long or how many when it matters.
- New: not a restatement of an active belief. If an active belief failed here, a narrower or corrected version is
  welcome; say in `source` which one it corrects.
- `applies_to`: the kind of reel it is for: all, list, story, explainer, hook (the opening only) or another short
  word.
- `source`: one line: which rounds showed it and what both players expected instead.

Answer with the JSON object the schema asks for: `proposals`, a list of 0 to 3 objects with `statement`, `applies_to`
and `source`.
