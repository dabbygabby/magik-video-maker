"""The arithmetic and the draws, with no files and no model calls.

`clean`, `split`, `auc`, `pct`, `jury` and `rounds` are the 1 Dec 2026 judge's own, unchanged: the same seed must give
the same ten clips in the same order (tests/test_judge_golden.py rebuilds all 420 of its juries when they are here)."""
from __future__ import annotations

import hashlib
import random
import re
import statistics as st
import unicodedata
from typing import Any, Callable

SIDE = ["stop", "real_why", "stakes", "human"]
WHAT = "short vertical talking clips"
SPREAD = "Some reached millions, some a few thousand, some may be unposted drafts."
QUESTION = ("how likely a clip with these words reached over a million views rather than staying under ten or so "
            "thousand for its channel")
HITS, FLOPS = 4, 5                # the real clips a jury sees next to ours


def schema() -> dict[str, Any]:
    num = {"type": "integer"}
    row = {"type": "object", "additionalProperties": False,
           "required": ["id", "stop", "real_why", "drops_at", "stakes", "human", "send", "repeat", "ending", "hit",
                        "recognised", "fix"],
           "properties": {"id": {"type": "string"}, **{k: num for k in SIDE + ["ending", "hit"]},
                          **{k: {"type": "string"} for k in ("drops_at", "send", "repeat", "fix")},
                          "recognised": {"type": "boolean"}}}
    return {"type": "object", "additionalProperties": False, "required": ["clips"],
            "properties": {"clips": {"type": "array", "items": row}}}


MAX_CHARS = 1900


def clean(text: str) -> str:
    return " ".join(text.replace(">>", "\n-").split(" "))[:MAX_CHARS]


def body(batch: list[tuple[str, str]]) -> str:
    return "\n\n".join(f"### {k}\n{clean(t)}" for k, t in batch)


def variables(spec: dict[str, Any], batch: list[tuple[str, str]]) -> dict[str, str]:
    return {"what": spec.get("what") or WHAT, "spread": spec.get("spread") or SPREAD,
            "question": spec.get("question") or QUESTION, "clips": body(batch)}


def check_answer(data: dict[str, Any], batch: list[tuple[str, str]]) -> None:
    rows = data.get("clips") or []
    if sorted(x["id"] for x in rows) != sorted(k for k, _ in batch):
        raise ValueError("one entry per clip id, exactly the ids given")
    bad = [x["id"] for x in rows if not 0 <= x["hit"] <= 100]
    if bad:
        raise ValueError(f"hit must be 0-100 ({', '.join(bad)})")


def split(items: list[dict]) -> dict[str, str]:
    """check / holdout, dealt alternately inside each creator and label."""
    r = random.Random(5)
    out: dict[str, str] = {}
    for ch in sorted({p["ch"] for p in items}):
        for lb in (0, 1):
            g = [p["id"] for p in items if p["ch"] == ch and p["label"] == lb]
            r.shuffle(g)
            for i, x in enumerate(g):
                out[x] = "check" if i % 2 == 0 else "holdout"
    return out


def auc(hits: list[float], flops: list[float]) -> float | None:
    """How often a hit scores above a flop (0.5 is a coin); None without both."""
    if not hits or not flops:
        return None
    return sum((a > b) + .5 * (a == b) for a in hits for b in flops) / (len(hits) * len(flops))


def pct(v: list[float], q: float) -> float:
    v = sorted(v)
    i = (len(v) - 1) * q
    a = int(i)
    return v[a] + (v[min(a + 1, len(v) - 1)] - v[a]) * (i - a)


def as_heard(text: str, told: str) -> str:
    """A script the way the real clips look: no [directions], no one-line-per-line. Dialogue keeps its speaker changes
    (">>", as in captions); narration runs on. Otherwise ours would be the one clip of ten that looks written."""
    lines = [re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", " ", re.sub(r"^\s*-\s+", "", ln))).strip()
             for ln in text.splitlines()]
    return (" " if told == "narration" else " >> ").join(ln for ln in lines if ln)


def words_hash(text: str) -> str:
    return hashlib.sha256(" ".join(word_list(text)).encode()).hexdigest()[:16]


def jury(items: list[dict], text: str, seed: int | str, name: str, j: int,
         legacy: bool = False) -> tuple[list[tuple[str, str]], int]:
    """One jury's ten clips (4 hits, 5 flops and ours, shuffled) and where ours sits. `legacy`: the draw of the 1 Dec 2026
    runs, whose seed, name and number ran together (seed 5 script S jury 10 was seed 5 script S1 jury 0)."""
    r = random.Random(f"{seed}{name}{j}" if legacy else f"{seed}|{name}|{j}")
    g = r.sample([p for p in items if p["label"]], HITS) + r.sample([p for p in items if not p["label"]], FLOPS)
    pos = r.randrange(10)
    lst = [p["text"] for p in g]
    r.shuffle(lst)
    lst.insert(pos, text)
    return [(f"K{i + 1}", t) for i, t in enumerate(lst)], pos


def rounds(items: list[dict], n: int) -> list[tuple[int, int, list[dict]]]:
    """The calibration batches: every clip once a round, ten to a batch."""
    jobs = []
    for rd in range(n):
        o = items[:]
        random.Random(100 + rd).shuffle(o)
        jobs += [(rd, b, o[b:b + 10]) for b in range(0, len(o), 10)]
    return jobs


def label_auc(rows: list[dict], f: Callable[[dict], float] = lambda o: o["hit"]) -> float | None:
    return auc([f(o) for o in rows if o["label"]], [f(o) for o in rows if not o["label"]])


def auc_range(rows: list[dict], n: int = 2000) -> tuple[float, float] | None:
    """The 90 % bootstrap range of a group's AUC."""
    h = [o["hit"] for o in rows if o["label"]]
    f = [o["hit"] for o in rows if not o["label"]]
    if not h or not f:
        return None
    r = random.Random(1)
    bs = sorted(auc(r.choices(h, k=len(h)), r.choices(f, k=len(f))) for _ in range(n))
    return round(bs[int(n * .05)], 3), round(bs[int(n * .95)], 3)


def word_list(text: str) -> list[str]:
    """Every spoken word of a script or transcript, in any writing system: line dashes, [directions], speaker marks,
    punctuation and case are left out."""
    out: list[str] = []
    for line in text.splitlines():
        line = re.sub(r"\[[^\]]*\]", " ", re.sub(r"^\s*-\s+", "", line)).replace(">>", " ")
        line = re.sub("[\u200b-\u200f\u2060\ufeff]", "", line)          # joiners inside Hindi words are not spaces
        line = unicodedata.normalize("NFC", line.lower().replace("’", "'"))
        out += "".join(c if c == "'" or unicodedata.category(c)[0] in "LMN" else " " for c in line).split()
    return out


def same_words(judged: str, voiced: str) -> str | None:
    """None when both say the same words, else where they part."""
    a, b = word_list(judged), word_list(voiced)
    if not a or not b:
        return "one of them has no words"
    if a == b:
        return None
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return (f"word {i + 1}: judged \"{' '.join(a[max(0, i - 4):i + 4])}\", "
            f"voiced \"{' '.join(b[max(0, i - 4):i + 4])}\"")


# ------------------------------------------------------------------------------------------- what calibration says

BASELINES: dict[str, Callable[[dict], float]] = {
    "word count": lambda p: len(p["text"].split()),
    "speaker changes": lambda p: p["text"].count(">>"),
    "words the judge sees": lambda p: len(clean(p["text"]).split()),
}


def calibration_rows(items: list[dict], saved: list[dict]) -> list[dict]:
    """Per clip, the mean of its answers over the rounds. `saved`: [{round, batch, clips}]."""
    n = 1 + max(s["round"] for s in saved)
    who = {(rd, b): g for rd, b, g in rounds(items, n)}
    got: dict[str, list[dict]] = {}
    for s in saved:
        m = {f"K{i + 1}": p for i, p in enumerate(who[(s["round"], s["batch"])])}
        for x in s["clips"]:
            got.setdefault(m[x["id"]]["id"], []).append(x)
    part = split(items)
    return [{"id": p["id"], "ch": p["ch"], "label": p["label"], "views": p["views"], "part": part[p["id"]],
             "hit": st.mean(x["hit"] for x in got[p["id"]]), "rec": sum(bool(x["recognised"]) for x in got[p["id"]]),
             "drops": sum(bool(x["drops_at"].strip()) for x in got[p["id"]]),
             "n": len(got[p["id"]])} for p in items]


def report(items: list[dict], rows: list[dict], top_views: int | None = None) -> dict[str, Any]:
    """Everything the trust test reads, all computed here: the held-back clips' AUC with its range, per creator, the
    dumb guesses on the same held-back clips, and whether the judge sees the top tier."""
    by_id = {p["id"]: p for p in items}
    r3 = lambda x: None if x is None else round(x, 3)
    hold = [o for o in rows if o["part"] == "holdout"]
    fresh = [o for o in hold if o["rec"] == 0]
    base = {k: r3(label_auc(fresh, lambda o, f=f: f(by_id[o["id"]]))) for k, f in BASELINES.items()}
    out = {"clips": len(rows), "hits": sum(o["label"] for o in rows), "flops": sum(not o["label"] for o in rows),
           "holdout": r3(label_auc(hold)), "holdout_n": len(hold), "unrecognised": r3(label_auc(fresh)),
           "unrecognised_n": len(fresh), "range": auc_range(fresh), "all": r3(label_auc(rows)),
           "check": r3(label_auc([o for o in rows if o["part"] == "check"])),
           "by_creator": {c: r3(label_auc([o for o in hold if o["ch"] == c])) for c in sorted({o["ch"] for o in rows})},
           "baselines": base,
           # a dumb guess may point either way (hits shorter, or longer): its strength is the distance from a coin
           "best_baseline": r3(max((max(v, 1 - v) for v in base.values() if v is not None), default=None)),
           "recognised": sum(o["rec"] > 0 for o in rows),
           "label_n": [sum(o["label"] for o in fresh), sum(not o["label"] for o in fresh)],
           "no_better_than_baseline": no_better(fresh, by_id)}
    if top_views:
        t = [o["hit"] for o in rows if o["label"] and o["views"] >= top_views]
        m = [o["hit"] for o in rows if o["label"] and o["views"] < top_views]
        out["top"] = {"n": len(t), "auc": r3(auc(t, m))} if t and m else None
    return out


def no_better(rows: list[dict], by_id: dict[str, dict], n: int = 2000) -> float | None:
    """How likely it is (paired bootstrap on the same clips) that the best dumb guess does as well as the judge."""
    h = [(o["hit"], by_id[o["id"]]) for o in rows if o["label"]]
    f = [(o["hit"], by_id[o["id"]]) for o in rows if not o["label"]]
    if not h or not f:
        return None
    flat = {k: label_auc(rows, lambda o, b=b: b(by_id[o["id"]])) for k, b in BASELINES.items()}
    k = max(flat, key=lambda x: max(flat[x], 1 - flat[x]))
    sign = 1 if flat[k] >= .5 else -1
    r, worse = random.Random(2), 0
    for _ in range(n):
        a, b = r.choices(h, k=len(h)), r.choices(f, k=len(f))
        worse += auc([x for x, _ in a], [x for x, _ in b]) <= auc([sign * BASELINES[k](p) for _, p in a],
                                                                 [sign * BASELINES[k](p) for _, p in b])
    return round(worse / n, 2)


MIN_HOLDOUT = 20
MIN_LABEL = 10


def trust(rep: dict[str, Any], line: float = 0.70) -> tuple[bool, list[str]]:
    """Whether the judge may vote, and why not. The lower end of the range must beat a coin too: 0.72 on a dozen clips
    is luck as often as skill."""
    why = []
    a = rep.get("unrecognised")
    if a is None:
        return False, ["no held-back hits and flops to test on"]
    if rep["unrecognised_n"] < MIN_HOLDOUT:
        why.append(f"only {rep['unrecognised_n']} held-back clips it doesn't recognise (needs {MIN_HOLDOUT})")
    if min(rep.get("label_n") or [0]) < MIN_LABEL:
        why.append(f"too few held-back hits or flops {rep.get('label_n')} (needs {MIN_LABEL} of each)")
    if a < line:
        why.append(f"on held-back clips it picks the hit {a:.0%} of the time (needs {line:.0%}; a coin is 50%)")
    lo = (rep.get("range") or (0,))[0]
    if lo <= 0.5:
        why.append(f"its range reaches down to {lo:.2f}, so it may be no better than a coin")
    b = rep.get("best_baseline")
    if b is not None and a <= b:
        why.append(f"a dumb guess (length or speaker changes) does as well: {b:.2f} against {a:.2f}")
    return not why, why


# ------------------------------------------------------------------------------------------------------- verdicts

def verdict_check(scores: list[tuple[str, float]], line: float) -> dict[str, Any]:
    """The creator's keep / meh / bad next to the judge's scores: [(rating, score)]."""
    keep = [s for r, s in scores if r == "keep"]
    bad = [s for r, s in scores if r == "bad"]
    return {"keep": len(keep), "bad": len(bad), "auc": auc(keep, bad),
            "right": sum(s >= line for s in keep) + sum(s < line for s in bad),
            "of": len(keep) + len(bad)}
