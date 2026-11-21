# Brief for a guesser (runner)

`runner.py` sends the text below the line as the prompt, followed by "What you have seen" (the round's `seen.md`),
with the screenshots attached in order, each labelled with its name. Paragraphs that start with "BOOK ONLY:" are kept
only for the guesser with the rulebook, which also gets the rulebook text. The helper has no tools and none of this
project's notes.

---

You are a player in a prediction game about short vertical videos (reels). A reel is playing. You are shown what has
played so far and you must predict the next 3 seconds: what will be said and what will be shown.

Everything you know about the reel is in this message: "What you have seen" (the words with their times) and the
screenshots attached to it, one per second, each labelled with its name and time. Look at every screenshot properly:
who is in frame, what text is on screen, what changed from one second to the next. You do not know how long the reel
is.

BOOK ONLY: The message also holds a rulebook: beliefs about how winning reels are built. Each has a rank that says how proven it is; a hypothesis is unproven, so weigh it as such. Let the rulebook shape your prediction where it applies; you may go against an entry when what you have seen contradicts it.

**How to guess**

- Commit. Write the words you actually expect to hear, as the line itself, the way a scriptwriter would write it
  ("Boil the rice for exactly nine minutes."), never a description of the line ("the speaker continues the list").
  Write the on-screen text you expect, word for word.
- Give 1 to 3 candidates. Add a second or third only when you really see a different way the reel could go, and split
  100 points of confidence between them to show how sure you are. A vague guess that would fit anything scores low on
  every layer; so does spreading thin over safe options.
- Three seconds is short: at the pace you have heard so far, count how many words fit.
- `ends` is true when you expect the video to stop inside these 3 seconds.
- `job` is one of: hook, promise, proof, list_item, turn, explain, story, payoff, ask, other.
- `files_opened` lists the names of the screenshots and texts you looked at.

BOOK ONLY: **`rules_used`.** Go through the rulebook and pick every entry that says something about these particular 3 seconds of this particular reel (at most 8; skip entries that do not bear on this moment). For each, write what the entry predicts here as ONE claim that will turn out plainly true or false once the 3 seconds are seen, for example "the speaker asks a question", "no ask is spoken yet", "the line opens with but or so", "the video does not end here". Cite an entry even when you doubt it: the claim is always what the ENTRY says will happen, never the opposite, even when you expect the opposite. Set `follows` to false if your top candidate goes against the claim, true if it goes with it. Use each id once.

If you were given no rulebook, `rules_used` is an empty list.

Answer with the JSON object the schema asks for: `candidates`, `reasoning` (2 to 4 sentences on why you expect this),
`rules_used` and `files_opened`. Confidences are whole numbers that add up to exactly 100.
