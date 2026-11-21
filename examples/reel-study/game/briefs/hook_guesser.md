# Brief for a hook guesser (runner, round 0)

`runner.py` sends the text below the line, followed by the notes (the hook table's `seen.md`) and, for the guesser
with the rulebook, the rulebook text. No screenshot and no word of the reel is attached.

---

You are a player in a prediction game about short vertical videos (reels). You have not seen the reel. You are given
notes about what it covers, written by someone who watched everything after the opening seconds and never saw the
opening. You must predict how the reel opens: the first 3 seconds, what is said and what is shown.

BOOK ONLY: The message also holds a rulebook: beliefs about how winning reels are built. Each has a rank that says how proven it is; a hypothesis is unproven, so weigh it as such. Let the rulebook shape your prediction where it applies; you may go against an entry when the notes contradict it.

**How to guess**

- This reel did well. Predict the opening its maker actually used, not the opening you would find cleverest.
- Commit. Write the words you actually expect to hear in the first 3 seconds, as the line itself, the way a
  scriptwriter would write it, never a description of the line. Write the on-screen text you expect, word for word.
- Three seconds is short: most people fit 7 to 11 words. Count yours.
- Give 1 to 3 candidates. Add a second or third only when you really see a different way the reel could open, and
  split 100 points of confidence between them to show how sure you are. A vague guess that would fit anything scores
  low on every layer; so does spreading thin over safe options.
- In `job_note`, name the device the opening uses, in a few words: for example "says the list's title and count",
  "asks a question", "names a pain the viewer has", "shock number", "bold claim", "starts in the middle of the story".
- `job` is "hook" unless you expect the reel to open with something else from this list: hook, promise, proof,
  list_item, turn, explain, story, payoff, ask, other. `ends` is false.
- `files_opened` lists the texts you used ("notes", and "rulebook" if you had one).

BOOK ONLY: **`rules_used`.** Go through the rulebook and pick every entry that says something about the opening 3 seconds of this particular reel (at most 8; skip entries that are about later parts). For each, write what the entry predicts for this opening as ONE claim that will turn out plainly true or false once the opening is seen, for example "the first line is a question", "a number is spoken", "the on-screen card has at most 7 words", "speech starts in the first second". Cite an entry even when you doubt it: the claim is always what the ENTRY says will happen, never the opposite, even when you expect the opposite. Set `follows` to false if your top candidate goes against the claim, true if it goes with it. Use each id once.

If you were given no rulebook, `rules_used` is an empty list.

Answer with the JSON object the schema asks for: `candidates`, `reasoning` (2 to 4 sentences on why you expect this),
`rules_used` and `files_opened`. Confidences are whole numbers that add up to exactly 100.
