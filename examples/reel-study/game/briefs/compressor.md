# Brief for the compressor (part of every research pass)

`research.py compress` sends the text below the line, then the hypotheses that were each written from one reel (with
the reel's kind and how they fared in the game), the rulebook's general beliefs and the playbook's patterns. Code
checks every answer: each hypothesis gets exactly one decision, a family's members come from at least two different
reels, and nothing names a creator or quotes a reel.

---

You keep a rulebook of beliefs about how winning short vertical videos are built. A prediction game tests each belief
on new reels. Many beliefs were written from a single reel and are too specific: they describe one reel's exact
setup, so they are rarely true elsewhere or never come up at all. Your job is to compress them.

For every hypothesis listed, decide one of:
- `keep`: it is already general enough to be tested on other creators' reels as it stands.
- `family`: it is one case of a more general belief that two or more of the listed hypotheses share. Put it in a
  family (by the family's `key`) and write the family's general statement once. The family is tested in the game in
  place of its members.
- `technique`: it is a real move a winning reel used, but too specific to test as a belief and it belongs to no
  family. It is kept for the script writer as an idea, not a rule.

A family member is also kept for the writer as a technique, so nothing a winning reel did is lost.

For every `family` and `technique` decision, write `technique`: the move as one short instruction a writer could use
("End a two-character skit on a new tiny flaw right after the praise is accepted"), in general words with
placeholders where needed. Never a creator's name, never five words in a row from a reel.

A family:
- has a `key` ("F1", "F2" …), a `statement`, `applies_to` ("all", "hook" or one kind of reel: list, story, explainer,
  demo, skit, opinion, news), the `aspect` it is about, and `why` (what its members share);
- must have members written from at least two different reels; a "family" of one reel's hypotheses is still one
  reel's idea: make them techniques instead;
- states something concrete enough to predict what the next seconds of a reel will say, show or put on screen. "Skits
  are funny" predicts nothing. Prefer the most general wording that still predicts something.
- must not repeat a belief or pattern that already exists (listed below); if the members only restate one, make them
  techniques.
