"""The blind judge (ADR 0056, docs/judge.md): a script is hidden, unlabelled, among real clips whose views are known, and a
model that sees only the words guesses for each how likely it was a hit. A judge belongs to a kind of reel (language,
genre, dialogue or narration), is tested on clips held back from it, and gets a vote only when it passes that test."""
