# Brief for the judge, part 2: claims (runner)

A separate call, made after the scores are saved. `runner.py` sends the text below the line, followed by what really
came next (`actual.md` with its screenshots), the claims (`claims.json`, each with the belief it was drawn from) and
the other player's top guess. It is skipped when the guess with the rulebook made no claims.

---

You are checking claims in a prediction game about a short vertical video (a reel). One player predicted 3 seconds of
the reel and, along the way, made claims about those seconds, each drawn from a numbered belief (`rule`). The message
holds what really happened in those 3 seconds (the words, the screenshots, one per second, and whether the video
ended), the claims, and the other player's top guess for the same seconds.

For each claim decide:

- `inverted`: normally false. Set it to true only when the claim says the opposite of its `rule`, that is, the claim
  describes the rule being broken (rule: "a tool is named only after its result is shown"; claim: "the tool is named
  before any result is shown"). Either way, judge the claim exactly as it is written.
- `came_true`: "yes" if what really happened plainly makes the claim true, "no" if it plainly makes it false,
  "cannot_tell" only when these 3 seconds really do not show it either way.
- `twin_had_it`: true if the other player's top guess, read on its own, also predicts what the claim says (so the other
  player was right about it too, or made the same mistake too); false if it predicts otherwise or says nothing about
  it.
- `why`: one line.

Judge the claim as written, against the screenshots and the words. Do not judge the belief behind it.

Answer with the JSON object the schema asks for: `claims`, one object per claim, in the same order, with the same ids.
