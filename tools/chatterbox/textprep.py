"""Text helpers for the Chatterbox worker, with no torch import so reelgen's test suite can load and test them.

- `words(text)`: the take's words exactly as reelgen splits them (whitespace), so word i here is word i there.
- `aligner_word(word)`: the letters the forced aligner (torchaudio MMS_FA: a-z and ') can match against the audio.
  Digits become English number words ("40" -> "forty", "1987" -> "nineteen eighty seven"); non-Latin script (Devanagari) is romanized with uroman.
- `chunks(text)`: a long text's words in pieces of whole sentences, voiced one at a time.
- `judge(...)`: whether a take is usable, from how fast its aligned words had to be spoken and how sure the aligner
  was: Chatterbox sometimes skips the end of a take (the words left over get squeezed) or babbles after it (trimmed).
"""
from __future__ import annotations

import re
import unicodedata

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = [(1_000_000_000, "billion"), (1_000_000, "million"), (1000, "thousand"), (100, "hundred")]

# Letters per second of aligned speech: a calm storyteller reads about 11-14, a fast one about 16. Far outside this
# range the alignment is wrong: too fast means words were squeezed into too little audio (Chatterbox skipped them),
# too slow means the words were stretched over babble.
RATE_MIN = 5.0
RATE_MAX = 24.0
SCORE_MIN = 0.35      # mean aligner confidence over the take's last few words; skipped words score near zero
TAIL_WORDS = 3
MEAN_MIN = 0.70       # mean confidence over the whole take: garbled speech (words said wrong) scores ~0.6
# Measured 30 Nov 2026 on Chatterbox takes: clean English and Hindi takes read 13-20 letters/s at 0.85-0.97 mean
# confidence; a take cut short read 27 letters/s with its last words at 0.22; Hinglish fed as Latin letters (words
# said wrong) 0.59 mean. Babble after the words is absorbed by the aligner's "*" token: it only shows as audio after
# the last word (trimmed), not as a failed check.


def number_words(n: int) -> str:
    """English words for a whole number: 40 -> "forty", 1999 -> "one thousand nine hundred ninety nine"."""
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    for size, name in _SCALES:
        if n >= size:
            head, rest = divmod(n, size)
            return f"{number_words(head)} {name}" + ("" if rest == 0 else " " + number_words(rest))
    return str(n)


def spoken_number(n: int) -> str:
    """How a narrator says a number: years 1100-1999 in pairs ("1987" -> "nineteen eighty seven"), else in full."""
    if 1100 <= n <= 1999 and n % 100:
        return f"{number_words(n // 100)} {number_words(n % 100)}"
    return number_words(n)


def words(text: str) -> list[str]:
    return text.split()


CHUNK_CHARS = 260     # longer texts are voiced in pieces of whole sentences (Chatterbox drifts on long ones)


def chunks(text: str, limit: int = CHUNK_CHARS) -> list[list[str]]:
    """The text's words in pieces of whole sentences, each at most `limit` characters when it can be (a single
    longer sentence stays whole). Joined back, the pieces are exactly `words(text)`."""
    sentences, cur = [], []
    for w in words(text):
        cur.append(w)
        if re.search(r"[.!?।]['\"”’)]*$", w):
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)
    out: list[list[str]] = []
    for s in sentences:
        if out and len(" ".join(out[-1] + s)) <= limit:
            out[-1] += s
        else:
            out.append(list(s))
    return out


def _romanize(word: str) -> str:
    if all(ord(c) < 128 for c in word):
        return word
    try:
        import uroman  # noqa: PLC0415 - only the worker's environment has it, and only non-Latin text needs it
    except ImportError:
        return unicodedata.normalize("NFKD", word).encode("ascii", "ignore").decode()
    global _UROMAN
    if _UROMAN is None:
        _UROMAN = uroman.Uroman()
    return _UROMAN.romanize_string(word)


_UROMAN = None


def aligner_word(word: str) -> str:
    """The word as aligner letters (a-z and '), or "" when nothing in it is spoken as letters (a dash, "...")."""
    word = re.sub(r"\d+", lambda m: " " + spoken_number(int(m.group())) + " ", word)
    word = _romanize(word.replace("’", "'")).lower()
    return re.sub(r"[^a-z']+", "", word).strip("'")


def judge(n_letters: int, span: float, tail_score: float, mean_score: float = 1.0) -> tuple[bool, str]:
    """(usable, why not) for one take: `span` = seconds from the first aligned word's start to the last one's end,
    `tail_score` = the aligner's mean confidence over the last few words, `mean_score` = over all of them."""
    if span <= 0:
        return False, "no speech found"
    rate = n_letters / span
    if rate > RATE_MAX:
        return False, f"words squeezed ({rate:.0f} letters/s): the take likely skipped some"
    if rate < RATE_MIN:
        return False, f"words stretched ({rate:.1f} letters/s): the take likely rambled"
    if tail_score < SCORE_MIN:
        return False, f"the last words don't match the audio (confidence {tail_score:.2f})"
    if mean_score < MEAN_MIN:
        return False, f"the words don't match the audio well (confidence {mean_score:.2f})"
    return True, ""


def spread(n: int, t0: float, t1: float) -> list[tuple[float, float]]:
    """`n` equal (start, end) slots between t0 and t1: times for words the aligner couldn't place."""
    step = (t1 - t0) / max(1, n)
    return [(t0 + k * step, t0 + (k + 1) * step) for k in range(n)]


def word_times(n_words: int, placed: dict[int, tuple[float, float, float]], audio_end: float) -> list[dict]:
    """One {"start", "end", "score"} per script word: aligned words keep their times; a word with nothing to align
    ("-", "...") shares the gap between its aligned neighbours."""
    out: list[dict | None] = [None] * n_words
    for i, (s, e, sc) in placed.items():
        out[i] = {"start": round(s, 3), "end": round(e, 3), "score": round(sc, 3)}
    k = 0
    while k < n_words:
        if out[k] is not None:
            k += 1
            continue
        j = k
        while j < n_words and out[j] is None:
            j += 1
        t0 = out[k - 1]["end"] if k else 0.0
        t1 = out[j]["start"] if j < n_words else (t0 if placed else audio_end)
        for m, (s, e) in zip(range(k, j), spread(j - k, t0, max(t0, t1))):
            out[m] = {"start": round(s, 3), "end": round(e, 3), "score": 0.0}
        k = j
    return out  # type: ignore[return-value]
