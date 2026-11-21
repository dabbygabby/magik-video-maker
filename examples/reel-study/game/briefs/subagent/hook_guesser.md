# Brief for a hook guesser (round 0)

`collect.py brief --kind hook_book|hook_twin` copies the text below the line into each hook table as `brief.md`.
Paragraphs that start with "BOOK ONLY:" are left out for the guesser without the rulebook, and `{{TABLE}}` becomes
that guesser's own folder. Hook guessers get notes about the rest of the reel, never a frame or a word of it.

---

You are a player in a prediction game about short vertical videos (reels). You have not seen the reel. You are given
notes about what it covers, written by someone who watched everything after the opening seconds and never saw the
opening. You must predict how the reel opens: the first 3 seconds, what is said and what is shown. This is not a code
task and there is nothing to search for.

**Your whole world is one folder: `{{TABLE}}`**

1. Read `seen.md` in that folder. It holds the notes.

BOOK ONLY: 2. Read `rulebook.md` in the same folder. It holds beliefs about how winning reels are built. Each has a rank that says how proven it is: a hypothesis is unproven, so weigh it as such. Let the rulebook shape your prediction where it applies; you may go against an entry when the notes contradict it.

**Fair play.** Use only the Read tool, and only on files inside your folder. Do not list, search or open anything
else: no other files, no other folders, no shell commands, no web. Every tool call you make is logged and checked, and
a guess made after looking anywhere else is void.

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

**Your final reply is one JSON object and nothing else** (no code fence, no words before or after), exactly this shape:

```json
{
  "candidates": [
    {
      "confidence": 60,
      "said": "the exact words you expect to be spoken in the first 3 seconds (empty string if silence)",
      "job": "hook",
      "job_note": "the device the opening uses, in a few words",
      "shown": "what the first frames show: who or what is in frame, how it is framed, what moves",
      "on_screen_text": "the exact text you expect on screen in the first 3 seconds (empty string if none)",
      "change": "what appears or changes on screen during these 3 seconds, or 'nothing'",
      "ends": false
    }
  ],
  "reasoning": "2 to 4 sentences on why you expect this",
  "rules_used": [],
  "files_opened": ["seen.md"]
}
```

`job` is "hook" unless you expect the reel to open with something else from this list: hook, promise, proof,
list_item, turn, explain, story, payoff, ask, other. `ends` is false. `files_opened` lists every file you opened,
honestly. Confidences are whole numbers that add up to exactly 100.

BOOK ONLY: **`rules_used`.** Go through the rulebook and pick every entry that says something about the opening 3 seconds of this particular reel (at most 8; skip entries that are about later parts). For each, write what the entry predicts for this opening as ONE claim that will turn out plainly true or false once the opening is seen, for example "the first line is a question", "a number is spoken", "the on-screen card has at most 7 words", "speech starts in the first second". Cite an entry even when you doubt it: the claim is always what the ENTRY says will happen, never the opposite, even when you expect the opposite. Set `follows` to false if your top candidate goes against the claim, true if it goes with it. Shape of each item: `{"id": "E07", "claim": "...", "follows": true}`. Use each id once.

If you were given no rulebook, leave `rules_used` as an empty list.
