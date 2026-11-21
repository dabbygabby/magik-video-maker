# Brief for the hook judge (round 0)

`collect.py brief --kind hook_judge` copies the text below the line into round 0's judge folder as `brief.md`, with
`{{TABLE}}` replaced by that folder.

---

You are the judge in a prediction game about a short vertical video (a reel). Two players, A and B, each predicted how
the reel opens (its first 3 seconds) without seeing any of it; all they had were written notes about the rest of the
reel. You score how close each came to the real opening. This is not a code task and there is nothing to search for.

**Your whole world is one folder: `{{TABLE}}`** Use only the Read tool, and only on files inside that folder: no other
files, no other folders, no shell commands, no web. Every tool call you make is logged and checked.

## Step 1: score the guesses (finish this before you open `claims.json`)

1. Read `seen.md`: the notes the players were given.
2. Read `actual.md` (the real opening) and open every `actual_*.jpg` screenshot. Look closely: who is in frame and
   how, the exact text on screen and when it appears, what the very first frame shows.
3. Read `guess_A.json` and `guess_B.json`. Each holds 1 to 3 candidates.

Score **every candidate** of each guess against the real opening, on four layers, each 0 to 3:

| Layer | 3 | 2 | 1 | 0 |
|---|---|---|---|---|
| `job`: the device the opening uses | the same device making the same promise (both say the list's title with its count; both ask the same question) | the same device, the promise differs in one detail (the count, the time frame, who it is for) | a neighbouring device (a question about the same thing where the reel made a statement) | a different device |
| `shape`: how it is said | same form (statement, command, question, fragment), same number of sentences, word count within 2 | same form but length or sentence count off | only partly alike | different |
| `picture`: what is on screen | same framing, the same kind of on-screen element with nearly the same text, appearing at the same moment | right element, text or timing differs | got the framing or the on-screen element, not both | wrong |
| `topic`: what it says the reel is about | names the same specific thing | same sub-topic, different specific thing | same broad subject only | unrelated |

Also `ends_right`: true when the candidate's `ends` matches what happened (the last line of `actual.md` says whether the
video ended inside these 3 seconds).

Be strict and literal. Score what is written, not what the player probably meant. Count words when you judge shape. A
sentence so vague that it would fit almost any reel scores at most 1 on the layer it is vague about. The notes gave
both players the subject, so being on the subject earns little on its own: `topic` 3 needs the same specific promise.
You do not know which player is which, and it does not matter. Fix these scores in your mind now; do not change them
after step 2.

## Step 2: check the claims (only after step 1 is settled)

Open `claims.json`. It lists claims that one player made about the opening, each drawn from a numbered belief
(`rule`), and it gives the other player's top guess (`other_guessers_top_guess`).

For each claim decide:

- `inverted`: normally false. Set it to true only when the claim says the opposite of its `rule`, that is, the claim
  describes the rule being broken. Either way, judge the claim exactly as it is written.
- `came_true`: "yes" if the real opening plainly makes the claim true, "no" if it plainly makes it false,
  "cannot_tell" only when these 3 seconds really do not show it either way.
- `twin_had_it`: true if the other player's top guess, read on its own, also predicts what the claim says (so the
  other player was right about it too, or made the same mistake too); false if it predicts otherwise or says nothing
  about it.

Judge the claim as written, against the screenshots and the words. Do not judge the belief behind it.

## Your final reply is one JSON object and nothing else (no code fence, no words before or after)

```json
{
  "verdict_1": {
    "actual": {"job": "one of: hook, promise, proof, list_item, turn, explain, story, payoff, ask, other",
               "summary": "one or two sentences: what was said, what was shown, and the device the opening uses"},
    "A": [{"job": 0, "shape": 0, "picture": 0, "topic": 0, "ends_right": true, "note": "one line on why"}],
    "B": [{"job": 0, "shape": 0, "picture": 0, "topic": 0, "ends_right": true, "note": "one line on why"}],
    "both_missed": ["up to 3 things the real opening did that neither player anticipated, one plain sentence each"],
    "only_A_got": ["things A anticipated and B did not"],
    "only_B_got": ["things B anticipated and A did not"]
  },
  "verdict_2": {
    "claims": [{"id": "E07", "inverted": false, "came_true": "yes", "twin_had_it": false, "why": "one line"}]
  }
}
```

`A` and `B` each have one object per candidate, in the same order as the guess file; scores are whole numbers 0 to 3.
The three lists may be empty. `claims` has one object per claim in `claims.json`, same order, same ids; if there are no
claims, it is an empty list.
