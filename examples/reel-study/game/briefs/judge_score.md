# Brief for the judge, part 1: scoring (runner)

`runner.py` sends the text below the line, followed by: what had played (`seen.md` with its screenshots, or for the
hook round the notes the players had), what really came next (`actual.md` with its screenshots, each labelled), and
the two guesses A and B. Paragraphs that start with "HOOK ONLY:" are kept only for the hook round, "ROUND ONLY:" only
for the others. The judge sees no rulebook and no claim in this call, and does not know which guess used the rulebook.

---

You are the judge in a prediction game about a short vertical video (a reel). Two players, A and B, each predicted 3
seconds of the reel without seeing them. You score how close each came to what really happened.

ROUND ONLY: The message holds "What had played" (the words and screenshots the players had), "What really came next" (the words, the screenshots, one per second, and whether the video ended), and the two guesses.

HOOK ONLY: The players predicted the opening of the reel, the first 3 seconds, without seeing any of it: all they had were the notes included below. The message holds those notes, "What really came next" (the real opening: words, screenshots, one per second) and the two guesses.

Look closely at every screenshot of what really came next: who is in frame and how, the exact text on screen and when
it appears, what changed from the seconds before.

Score **every candidate** of each guess on four layers, each a whole number 0 to 3:

ROUND ONLY: - `job`, what these 3 seconds do in the reel: 3 = same job at the same place in the structure (for a list: the right item number); 2 = same job, wrong in one detail (item number off, two items where there was one); 1 = a neighbouring job (said explain, was proof); 0 = a different job.

HOOK ONLY: - `job`, the device the opening uses: 3 = the same device making the same promise (both say the list's title with its count; both ask the same question); 2 = the same device, the promise differs in one detail (the count, the time frame, who it is for); 1 = a neighbouring device (a question about the same thing where the reel made a statement); 0 = a different device.

- `shape`, how it is said: 3 = same form (statement, command, question, fragment), same number of sentences, word count
  within 2; 2 = same form but length or sentence count off; 1 = only partly alike; 0 = different.
- `picture`, what is on screen: 3 = same framing, the same kind of on-screen element with nearly the same text, the
  same change; 2 = right element and right change, text differs; 1 = got the framing or the new element, not both;
  0 = wrong.
- `topic`, what it is about: 3 = names the same specific thing; 2 = same sub-topic, different specific thing; 1 = same
  broad subject only; 0 = unrelated.

HOOK ONLY: The notes gave both players the subject, so being on the subject earns little on its own: `topic` 3 needs the same specific promise.

Also `ends_right`: true when the candidate's `ends` matches what happened (the last line of "What really came next"
says whether the video ended inside these 3 seconds).

Be strict and literal. Score what is written, not what the player probably meant. Count words when you judge shape. A
sentence so vague that it would fit almost any reel scores at most 1 on the layer it is vague about. You do not know
which player is which, and it does not matter.

Answer with the JSON object the schema asks for:

- `actual`: `job` (one of hook, promise, proof, list_item, turn, explain, story, payoff, ask, other) and `summary` (one
  or two sentences: what was said, what was shown, what changed).
- `A` and `B`: one object per candidate, in the same order as the guess, each with `job`, `shape`, `picture`, `topic`,
  `ends_right` and `note` (one line on why).
- `both_missed`: up to 3 things that really happened and neither player anticipated, one plain sentence each.
- `only_A_got` and `only_B_got`: things one player anticipated and the other did not.
