"""Judge one round (or a whole reel) of the reel prediction game with TypeSafe's Jev model.

Raw HTTP (standard library) plus Pillow for the screenshots. Writes verdict_1.json and verdict_2.json in the same
shapes the game's own judge writes, into judge/<out>/ (default judge/jev/), so the two judges can be compared.

    python jev_judge.py <reel-id> [--runs DIR] [--workers N]
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

import deal

HERE = Path(__file__).resolve().parent
DEFAULT_RUNS = HERE.parent / "runs"
API_URL = "https://api.typesafe.ai/v1/systemone"
MODEL = "jev-latest"
MAX_SIDE = 960
MIN_SIDE = 280
MAX_TEXT_TOKENS = 40_000
PRICE_PER_MILLION = 0.042
RETRY_WAITS = (2, 4, 8, 16)
RETRY_STATUS = {429, 529}


class JevError(Exception):
    def __init__(self, message: str, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


# ---------------------------------------------------------------- key and HTTP

def _find_key() -> str:
    key = os.environ.get("TYPESAFE_API_KEY", "").strip()
    if key:
        return key
    folder = HERE
    for d in [folder, *folder.parents]:
        env = d / ".env"
        if not env.is_file():
            continue
        for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            name, sep, value = line.partition("=")
            if sep and name.strip() == "TYPESAFE_API_KEY":
                return value.strip().strip("'\"")
        break  # the first .env found is the one that counts
    raise JevError("TYPESAFE_API_KEY is not set in the environment or in a .env file")


def post(body: dict, timeout: int = 120) -> dict:
    """One attempt at the Jev API. Raises JevError (retryable=True for 429, 529, 5xx and network errors)."""
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(API_URL, data=data, method="POST", headers={
        "Authorization": f"Bearer {_find_key()}",
        "Content-Type": "application/json",
        "TypeSafe-Danger-Zone-Images": "true"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", errors="replace")[:300]
        raise JevError(f"Jev returned {exc.code}: {text}", status=exc.code,
                       retryable=exc.code in RETRY_STATUS or exc.code >= 500) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise JevError(f"Jev request failed: {exc}", retryable=True) from None
    except json.JSONDecodeError as exc:
        raise JevError(f"Jev sent back something that is not JSON: {exc}", retryable=True) from None


POST = post  # tests replace this


def _call(body: dict) -> dict:
    """POST with up to 4 retries (2, 4, 8, 16 s) on retryable errors."""
    for wait in (*RETRY_WAITS, None):
        try:
            return POST(body)
        except JevError as exc:
            if not exc.retryable or wait is None:
                raise
            time.sleep(wait)
    raise JevError("unreachable")  # pragma: no cover


# ---------------------------------------------------------------- images

def image_asset(path: Path) -> tuple[str, dict]:
    path = Path(path)
    with Image.open(path) as im:
        im = im.convert("RGB")
        w, h = im.size
        scale = min(1.0, MAX_SIDE / max(w, h))
        if min(w, h) * scale < MIN_SIDE:
            scale = MIN_SIDE / min(w, h)  # never below 280 on the short side
        if scale != 1.0:
            im = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=85, progressive=False)
    short = re.sub(r"[^A-Za-z0-9_-]", "", path.stem)[:24] or "img"
    ref = uuid.uuid4().hex[:8] + "-" + short
    return ref, {"type": "image", "format": "jpg", "data_base64": base64.b64encode(buf.getvalue()).decode("ascii")}


def _time_key(p: Path) -> tuple[int, int]:
    m = re.search(r"(\d+)m(\d+)s", p.name)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _time_label(p: Path) -> str:
    m, s = _time_key(p)
    return f"{m}:{s:02d}"


def _frames(files: list[Path], assets: dict) -> list[dict]:
    out = []
    for f in files:
        ref, asset = image_asset(f)
        assets[ref] = asset
        out.append({"time": _time_label(f), "frame": ref})
    return out


# ---------------------------------------------------------------- questions

LAYER_DEFS = {
    "job": "The layer is the job: what these 3 seconds do in the reel (hook, promise, proof, list item, turn, "
           "explain, story, payoff, ask), given what came before (`before`)",
    "job_hook": "The layer is the opening device: how the reel opens its first 3 seconds (a statement of the "
                "promise, a question, a list title with its count, a bold claim...). The players only had the "
                "notes in `before.text`",
    "shape": "The layer is the shape: how it is said (statement, command, question or fragment), the number of "
             "sentences and the word count. Use the `word_count` and `sentences` given for the prediction and for "
             "`actual`; do not count words yourself",
    "picture": "The layer is the picture: what is on screen, meaning the framing, the kind of on-screen element, "
               "its text and what changes",
    "topic": "The layer is the topic: what it is about",
}

LEVELS = {
    "job": [
        "The prediction describes a different job from what these seconds really do in the reel.",
        "The prediction describes a neighbouring job (for example it said explain where the reel did proof).",
        "The prediction has the same job but is wrong in one detail (for example the item number is off, or it "
        "has two items where there was one).",
        "The prediction has the same job at the same place in the structure (for a list: the right item number).",
    ],
    "job_hook": [
        "The prediction uses a different opening device from the real opening.",
        "The prediction uses a neighbouring device (for example a question about the same thing where the reel "
        "made a statement).",
        "The prediction uses the same device, but the promise differs in one detail (the count, the time frame "
        "or who it is for).",
        "The prediction uses the same device and makes the same promise.",
    ],
    "shape": [
        "The prediction has a different form from what was said.",
        "The prediction is only partly alike in form (for example the first sentence matches but the rest does "
        "not).",
        "The prediction has the same form (statement, command, question or fragment), but its length or number "
        "of sentences is off.",
        "The prediction has the same form, the same number of sentences, and a word count within 2 of what was "
        "said.",
    ],
    "picture": [
        "The predicted picture is wrong.",
        "The prediction got the framing or the new on-screen element, but not both.",
        "The prediction has the right on-screen element and the right change, but the text on screen differs.",
        "The prediction has the same framing, the same kind of on-screen element with nearly the same text, and "
        "the same change.",
    ],
    "topic": [
        "The prediction is about something unrelated.",
        "The prediction is about the same broad subject only.",
        "The prediction is about the same sub-topic but names a different specific thing.",
        "The prediction names the same specific thing.",
    ],
}

JOB_DESCRIPTIONS = {
    "hook": "an opening that grabs attention",
    "promise": "says what the viewer will get",
    "proof": "shows evidence or results that back the promise",
    "list_item": "one numbered or named item of a list",
    "turn": "a pivot, such as 'but' or 'so', that changes direction",
    "explain": "explains how or why something works",
    "story": "tells an anecdote or a sequence of events",
    "payoff": "delivers the thing that was promised or the punchline",
    "ask": "asks the viewer to do something (follow, comment, send)",
    "other": "none of the above",
}

STRICT = ("Be strict and literal: score what is written, not what the player probably meant; a prediction so vague "
          "that it would fit almost any reel gets at most level 1.")


def score_question(key: str, layer: str, hook: bool) -> dict:
    level_key = "job_hook" if (layer == "job" and hook) else layer
    definition = LAYER_DEFS[level_key]
    if layer == "topic" and hook:
        definition += ". Being on the reel's subject earns little: level 3 needs the same specific promise"
    instr = (f"Compare the prediction `guesses.{key}` with what really happened in `actual` (its words, its "
             f"screenshots `actual.frames` and whether the video ended). {definition}. {STRICT}")
    return {"type": "score", "instructions": instr, "criteria": list(LEVELS[level_key])}


def actual_job_question(hook: bool) -> dict:
    if hook:
        instr = ("What job does this opening (`actual`) do in the reel, that is, which opening device does it "
                 "use? The players only had the notes in `before.text`.")
    else:
        instr = "What do these 3 seconds (`actual`) do in the reel, given what came before (`before`)?"
    return {"type": "choice", "instructions": instr, "criteria": dict(JOB_DESCRIPTIONS)}


def claim_questions(i: int) -> dict:
    return {
        f"c{i}_true": {
            "type": "choice",
            "instructions": (f"Judge the claim `claims[{i}].claim` exactly as written, against the words and the "
                             "screenshots in `actual`. Do not judge the belief behind it. For how many words were "
                             "spoken, use `actual.word_count`; do not count yourself. Captions means the spoken words "
                             "shown on screen as they are said; a title card, a label or a numbered card is not a "
                             "caption."),
            "criteria": {"yes": "What really happened plainly makes the claim true.",
                         "no": "What really happened plainly makes the claim false.",
                         "cannot_tell": "These 3 seconds really do not show it either way."}},
        f"c{i}_other": {
            "type": "noul",
            "instructions": (f"Would `other_players_top_guess`, if it came true exactly as written, also make "
                             f"`claims[{i}].claim` true? Judge from everything in it: its words (and their "
                             "`word_count`), what it says is shown, what it says changes, and its `ends` flag."),
            "criteria": {"true": ("Yes: the other guess implies the same thing, explicitly or plainly (for example "
                                  "its line has 9 words, so it implies 8 to 10 words are spoken; its ends flag is "
                                  "false, so it implies the video does not end; it describes a new numbered card, so "
                                  "it implies something new appears)."),
                         "false": ("No: the other guess implies something incompatible with the claim, or says "
                                   "nothing from which the claim would follow.")}},
        f"c{i}_inverted": {
            "type": "noul",
            "instructions": (f"Does `claims[{i}].claim` say the opposite of its belief `claims[{i}].rule`, that "
                             "is, describe the belief being broken?")},
    }


# ---------------------------------------------------------------- requests

def _read_json(p: Path):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _check_size(state: dict, questions: dict) -> None:
    tokens = len(json.dumps(state, ensure_ascii=False)) // 4 + len(json.dumps(questions, ensure_ascii=False)) // 4
    if tokens > MAX_TEXT_TOKENS:
        raise JevError(f"the text of the request is about {tokens} tokens, over the {MAX_TEXT_TOKENS} limit")


def _ask(state: dict, questions: dict, assets: dict) -> dict:
    _check_size(state, questions)
    body = {"model": MODEL, "state": state, "questions": questions}
    if assets:                       # Jev refuses an empty assets object (400 "Invalid request")
        body["assets"] = assets
    resp = _call(body)
    answers = resp.get("answers") if isinstance(resp, dict) else None
    if not isinstance(answers, dict):
        raise JevError("Jev's response has no answers")
    missing = [q for q in questions if q not in answers]
    if missing:
        raise JevError(f"Jev's response is missing answers for: {', '.join(missing)}")
    return resp


def counts(text: str) -> dict:
    """Word and sentence counts of a spoken line, computed in code (Jev is not asked to count)."""
    words = re.findall(r"[\w'’₹$%]+(?:[.,][\w]+)*", text or "")
    pieces = [x for x in re.split(r"[.!?…]+(?:\s|$)", (text or "").strip()) if re.search(r"\w", x)]
    return {"word_count": len(words), "sentences": len(pieces)}


def _said_line(text: str) -> str:
    m = re.search(r'^Said:\s*(.*)$', text, re.M)
    if not m:
        return ""
    return m.group(1).strip().strip('"')


def _actual_state(judge: Path, ended: bool, assets: dict) -> dict:
    files = sorted(judge.glob("actual_*.jpg"), key=_time_key)
    text = (judge / "actual.md").read_text(encoding="utf-8")
    return {"text": text, "said": _said_line(text), **counts(_said_line(text)),
            "frames": _frames(files, assets),
            "video_ended_inside_these_seconds": bool(ended)}


def _score_of(answer: dict, qid: str) -> float:
    s = answer.get("score") if isinstance(answer, dict) else None
    if isinstance(s, bool) or not isinstance(s, (int, float)):
        raise JevError(f"Jev's answer for {qid} has no score")
    return float(s)


def _first_request(judge: Path, hook: bool, ended: bool, guesses: dict) -> tuple[dict, dict, dict]:
    assets: dict = {}
    seen = (judge / "seen.md").read_text(encoding="utf-8")
    if hook:
        before = {"text": "The players had not seen the reel. They predicted its opening from these notes:\n" + seen,
                  "last_frames": []}
    else:
        shots = sorted(judge.glob("shot_*.jpg"), key=_time_key)[-3:]
        before = {"text": seen, "last_frames": _frames(shots, assets)}
    state = {
        "game": ("Two players each predicted 3 seconds of a short vertical video (a reel) without seeing them. A "
                 "and B are the two players; A1, A2 ... are A's candidates. Judge how close each candidate came "
                 "to what really happened."),
        "before": before,
        "actual": _actual_state(judge, ended, assets),
        "guesses": guesses}
    questions: dict = {}
    for key in guesses:
        for layer in ("job", "shape", "picture", "topic"):
            questions[f"{key}_{layer}"] = score_question(key, layer, hook)
    questions["actual_job"] = actual_job_question(hook)
    return state, questions, assets


def _claims_request(judge: Path, ended: bool, claims_doc: dict) -> tuple[dict, dict, dict]:
    assets: dict = {}
    claims = claims_doc["claims"]
    state = {
        "game": ("One player made claims about 3 seconds of a reel before seeing them; each claim is drawn from a "
                 "numbered belief (`rule`). Judge each claim against what really happened."),
        "actual": _actual_state(judge, ended, assets),
        "claims": [{"id": c["id"], "rule": c.get("rule", ""), "claim": c.get("claim", "")} for c in claims],
        "other_players_top_guess": {**(claims_doc.get("other_guessers_top_guess") or {}), **counts((claims_doc.get("other_guessers_top_guess") or {}).get("said", ""))}}
    questions: dict = {}
    for i in range(len(claims)):
        questions.update(claim_questions(i))
    return state, questions, assets


def _pct(p: dict, name: str) -> str:
    return f"{float(p.get(name, 0.0)):.2f}"


def judge_round(round_dir: Path, hook: bool, ended: bool, out_dir: Path | None = None) -> dict:
    round_dir = Path(round_dir)
    judge = round_dir / "judge"
    out_dir = Path(out_dir) if out_dir else judge / "jev"
    out_dir.mkdir(parents=True, exist_ok=True)
    cands = {"A": _read_json(judge / "guess_A.json")["candidates"],
             "B": _read_json(judge / "guess_B.json")["candidates"]}
    claims_doc = _read_json(judge / "claims.json")

    guesses = {f"{L}{i + 1}": {**{k: v for k, v in c.items() if k != "confidence"}, **counts(c.get("said", ""))}
               for L in ("A", "B") for i, c in enumerate(cands[L])}
    state, questions, assets = _first_request(judge, hook, ended, guesses)
    resp1 = _ask(state, questions, assets)
    ans = resp1["answers"]
    model = resp1.get("model", MODEL)
    tokens = int((resp1.get("usage") or {}).get("input_tokens", 0))
    requests = 1

    probabilities = {q: a.get("probabilities") for q, a in ans.items() if isinstance(a, dict) and "probabilities" in a}
    verdict1: dict = {"actual": {"job": ans["actual_job"].get("choice"),
                                 "summary": f'Said: "{_said_line((judge / "actual.md").read_text(encoding="utf-8"))}"'}}
    for L in ("A", "B"):
        rows = []
        for i, c in enumerate(cands[L]):
            key = f"{L}{i + 1}"
            row = {layer: round(_score_of(ans[f"{key}_{layer}"], f"{key}_{layer}"), 2)
                   for layer in ("job", "shape", "picture", "topic")}
            row["ends_right"] = bool(c.get("ends")) == bool(ended)
            row["note"] = "Jev"
            rows.append(row)
        verdict1[L] = rows
    verdict1.update({"both_missed": [], "only_A_got": [], "only_B_got": [],
                     "judge": model, "probabilities": probabilities})

    claims = claims_doc.get("claims") or []
    verdict2: dict = {"claims": [], "judge": model}
    if claims:
        state2, questions2, assets2 = _claims_request(judge, ended, claims_doc)
        resp2 = _ask(state2, questions2, assets2)
        a2 = resp2["answers"]
        verdict2["judge"] = resp2.get("model", model)
        tokens += int((resp2.get("usage") or {}).get("input_tokens", 0))
        requests += 1
        for i, c in enumerate(claims):
            t, o, inv = a2[f"c{i}_true"], a2[f"c{i}_other"], a2[f"c{i}_inverted"]
            p_true = t.get("probabilities") or {}
            p_other = float(o.get("noul", 0.0))
            p_inv = float(inv.get("noul", 0.0))
            why = (f"Jev: yes {_pct(p_true, 'yes')} · no {_pct(p_true, 'no')} · "
                   f"can't tell {_pct(p_true, 'cannot_tell')}; other guess had it {p_other:.2f}")
            verdict2["claims"].append({
                "id": c["id"], "inverted": p_inv >= 0.5, "came_true": t.get("choice"),
                "twin_had_it": p_other >= 0.5, "why": why,
                "p_true": p_true, "p_other": p_other, "p_inverted": p_inv})

    (out_dir / "verdict_1.json").write_text(json.dumps(verdict1, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "verdict_2.json").write_text(json.dumps(verdict2, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"round_dir": str(round_dir), "usage_tokens": tokens, "model": model, "requests": requests}


# ---------------------------------------------------------------- whole reel

def judge_reel(run: Path, out: str = "jev", workers: int = 6) -> list[dict]:
    run = Path(run)
    reel = _read_json(run / "vault" / "reel.json")
    pieces = {p["i"]: p for p in _read_json(run / "vault" / "pieces.json").get("pieces", [])}
    todo = []
    results: list[dict] = []
    for rd in reel.get("rounds", []):
        k = rd["round"]
        rdir = run / "rounds" / f"round_{k}"
        judge = rdir / "judge"
        if not (judge / "actual.md").exists():
            continue
        if (judge / out / "verdict_1.json").exists() and (judge / out / "verdict_2.json").exists():
            results.append({"round": k, "skipped": True, "usage_tokens": 0, "requests": 0})
            continue
        hook = bool(rd.get("hook")) or k == 0
        ended = bool((pieces.get(rd.get("predict")) or {}).get("ends_reel"))
        todo.append((k, rdir, hook, ended))

    def one(item):
        k, rdir, hook, ended = item
        try:
            r = judge_round(rdir, hook, ended, rdir / "judge" / out)
            r["round"] = k
            return r
        except Exception as exc:  # one failed round should not stop the others
            return {"round": k, "error": str(exc), "usage_tokens": 0, "requests": 0}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results.extend(pool.map(one, todo))
    results.sort(key=lambda r: r["round"])

    done = [r for r in results if not r.get("skipped") and not r.get("error")]
    if done:
        usage_path = run / f"judge_{out}_usage.json"
        total = {"input_tokens": 0, "requests": 0, "model": done[0].get("model", MODEL)}
        if usage_path.exists():
            try:
                total.update(_read_json(usage_path))
            except (OSError, ValueError):
                pass
        total["input_tokens"] += sum(r["usage_tokens"] for r in done)
        total["requests"] += sum(r["requests"] for r in done)
        total["model"] = done[-1].get("model", total["model"])
        usage_path.write_text(json.dumps(total, indent=2), encoding="utf-8")
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Judge a reel's rounds with Jev.")
    ap.add_argument("reel", help="reel id, e.g. reel-002")
    ap.add_argument("--runs", type=Path, default=DEFAULT_RUNS)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="jev")
    a = ap.parse_args(argv)
    run = a.runs / a.reel
    if not (run / "vault" / "reel.json").exists():
        print(f"no reel at {run}", file=sys.stderr)
        return 2
    results = judge_reel(run, a.out, a.workers)
    tokens = 0
    failed = 0
    for r in results:
        if r.get("error"):
            failed += 1
            print(f"round {r['round']}: FAILED {r['error']}")
        elif r.get("skipped"):
            print(f"round {r['round']}: already judged, skipped")
        else:
            tokens += r["usage_tokens"]
            print(f"round {r['round']}: judged ({r['requests']} requests, {r['usage_tokens']} input tokens)")
    print(f"total input tokens {tokens} = ${tokens / 1e6 * PRICE_PER_MILLION:.4f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
