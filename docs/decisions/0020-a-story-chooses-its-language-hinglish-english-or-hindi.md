## Context

Every story was Hinglish: the script, hooks, polish, condense and retention prompts said "easy spoken Hinglish", the
script checks required Hinglish turn words (lekin / isliye / tabhi), a jo/jis clause in `send_to`, "bhejo" in send CTAs,
and the default narrator ("Bunty") is a Hinglish voice. On 21 Nov 2026 the creator asked to choose the language per
story: English, Hinglish or Hindi.

## Decision

- A story has `language`: `hinglish` (default; every existing story), `english` or `hindi`, chosen on the New story
  form and changeable later (`PUT /api/stories/{id}/language`). After the script exists, a change marks script, hooks,
  retention, storyboard, voices, sound and animate stale; the drawings stay.
- The script's two text fields keep their names: `hinglish` is always what the captions show, `devanagari` what the
  voice reads. Hinglish = Roman captions + Devanagari voice text; English = the English line in both; Hindi = the
  Devanagari line in both (captions in Devanagari; the caption font stack already falls back to the Devanagari face).
- `reelgen/language.py` holds each language's wording (the language rules, turn words, banned openers, examples for
  send_to, hooks, cards and CTAs, the Voice Design note) and fills the prompts' language placeholders in `s0_script`,
  `s0_hooks` and `studio_retention`.
- The checks accept the words of all three languages (a turn may open with "lekin", "but" or "लेकिन"; send lines
  "bhejo", "send" or "भेजो"; relative clauses jo/jis/who/जो), and their messages use the story's own examples.
- English gets 15% more words per part (spoken faster); `script_words_min_<language>` / `script_words_max_<language>`
  override. The narrator default per language comes from `narrator_voice_by_language` in config.yaml (else
  `narrator_voice_id`).

## Consequences

- `prompts/s0_condense.md` and `prompts/s0_flow.md` (CLI-only: condense, and polish, which left the studio flow in
  decision 0015) stay Hinglish.
- An English or Hindi story needs a fitting narrator voice: add one in Library > Voices and pick it in Voices, or set
  `narrator_voice_by_language`.
