"""A judge's clips: from each creator, what reached far more than they usually do (hits) and far less (flops).

The flops are the point: a judge that has only seen winners can't tell one from anything. Only public listings and
captions are read (yt-dlp, no login); a clip's words stay on this machine."""
from __future__ import annotations

import json
import os
import re
import shutil
import statistics as st
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen.config import ROOT
from reelgen.judge import core, store
from reelgen.judge.store import JudgeError

Run = Callable[..., subprocess.CompletedProcess]
YT = [os.environ.get("REEL_STUDY_YTDLP") or "yt-dlp", "--no-update", "--force-ipv4", "--js-runtimes", "node"]
NUMBERS = {"look_at": 160, "skip_newest": 10, "skip_oldest": 5, "hit_x": 5.0, "flop_x": 3.0, "most": 10, "min_list": 30,
           "min_words": 25, "max_words": 420}
CAPTIONS = {"english": ["en-orig", "en"], "hindi": ["hi-orig", "hi"], "hinglish": ["hi-orig", "hi"]}
SONG = re.compile(r"[♪♫]|\[(?:music|संगीत)\]", re.I)
WORKERS = 4


def _run(args: list[str], timeout: int = 120, **kw) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 1, "", f"no answer in {timeout} s")
    except FileNotFoundError as exc:
        raise JudgeError("yt-dlp is not installed") from exc


def shorts_url(who: str) -> str:
    who = str(who).strip()
    if who.startswith("-"):
        raise JudgeError(f"{who!r} is not a creator")
    if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", who):
        return f"https://www.youtube.com/channel/{who}/shorts"
    if who.startswith("http"):
        m = re.fullmatch(r"https?://(?:www\.)?youtube\.com/((?:@|channel/|c/)[^/?#\s]+)(?:/.*)?", who)
        if not m:
            raise JudgeError(f"not a YouTube channel link: {who[:80]}")
        return f"https://www.youtube.com/{m.group(1)}/shorts"
    return f"https://www.youtube.com/@{who.lstrip('@')}/shorts"


def listing(who: str, n: int, run: Run = _run) -> list[dict[str, Any]]:
    """A creator's newest Shorts, newest first: [{id, title, views}]."""
    p = run([*YT, "-J", "--flat-playlist", "-I", f"1:{n}", shorts_url(who)], timeout=180)
    try:
        data = json.loads(p.stdout or "")
    except ValueError:
        raise JudgeError(f"{who}: the Shorts list could not be read: {(p.stderr or '')[-160:].strip()}") from None
    return [{"id": e["id"], "title": e.get("title") or "", "views": int(e["view_count"])}
            for e in (data or {}).get("entries") or []
            if e and e.get("id") and isinstance(e.get("view_count"), (int, float))]


def pick(who: str, rows: list[dict], rules: dict[str, Any]) -> tuple[list[dict], dict[str, Any]]:
    """The hits and flops of one creator, as many of each. The newest are left out (their views are still coming) and
    so are the very first (nobody was following yet): those flop for reasons that aren't in the words."""
    r = {**NUMBERS, **rules}
    lo_cut, hi_cut = int(r["skip_newest"]), int(r["skip_oldest"])
    whole = len(rows) < int(r["look_at"])          # the list ends here, so its last ones are the creator's first
    kept = rows[lo_cut: len(rows) - hi_cut if whole else len(rows)]
    info = {"creator": who, "listed": len(rows), "used": len(kept)}
    if len(kept) < int(r["min_list"]):
        return [], {**info, "why": f"only {len(kept)} settled Shorts (needs {r['min_list']})"}
    usual = st.median(x["views"] for x in kept)
    hit = float(r.get("hit_views") or usual * float(r["hit_x"]))
    flop = float(r.get("flop_views") or usual / float(r["flop_x"]))
    skip = [w.lower() for w in r.get("skip_titles") or []]
    ok = [x for x in kept if not any(w in x["title"].lower() for w in skip)]
    hits = sorted((x for x in ok if x["views"] >= hit), key=lambda x: -x["views"])
    flops = sorted((x for x in ok if x["views"] <= flop), key=lambda x: x["views"])
    n = min(len(hits), len(flops), int(r["most"]))
    info.update(usual=int(usual), hit_from=int(hit), flop_to=int(flop), hits=len(hits), flops=len(flops), taken=n)
    if not n:
        info["why"] = "no hits or no flops far enough from the usual"
    return ([{"id": x["id"], "ch": who, "label": 1, "views": x["views"], "usual": int(usual), "title": x["title"]}
             for x in hits[:n]] +
            [{"id": x["id"], "ch": who, "label": 0, "views": x["views"], "usual": int(usual), "title": x["title"]}
             for x in flops[:n]]), info


def caption_text(data: dict) -> str:
    t = " ".join("".join(s.get("utf8") or "" for s in e.get("segs") or []) for e in data.get("events") or [])
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", "", t)).strip()


def captions(vid: str, langs: list[str], run: Run = _run) -> str:
    """What YouTube heard in a Short ('' when it has no captions in these languages)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", vid):
        raise JudgeError(f"not a YouTube id: {vid!r}")
    tmp = Path(tempfile.mkdtemp(prefix="judge-caps-"))
    try:
        for lang in langs:
            # YouTube's own captions only in the language spoken ("-orig"); plain "hi" or "en" would be its translation,
            # so those are taken only when a person wrote them
            kind = "--write-auto-subs" if lang.endswith("-orig") else "--write-subs"
            p = run([*YT, "--skip-download", kind, "--sub-langs", lang, "--sub-format", "json3",
                 "-o", str(tmp / "%(id)s.%(ext)s"), "https://www.youtube.com/shorts/" + vid], timeout=120)
            files = sorted(tmp.glob("*.json3"))
            if files:
                try:
                    return caption_text(json.loads(files[0].read_text(encoding="utf-8")))
                except ValueError:
                    return ""
            if p.returncode:          # the read failed: another language's captions would be a wrong answer, not a spare
                return ""
        return ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _share(text: str, test: Callable[[str], bool]) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum(test(c) for c in letters) / len(letters) if letters else 0.0


def problem(text: str, language: str, rules: dict[str, Any]) -> str | None:
    """Why a clip's words can't be judged, or None."""
    r = {**NUMBERS, **rules}
    n = len(text.split())
    if not n:
        return "no captions"
    if n < int(r["min_words"]):
        return "too few words"
    if n > int(r["max_words"]):
        return "too many words"
    if SONG.search(text) or (n >= 40 and len(set(text.lower().split())) / n < 0.25):
        return "a song or a loop"
    if language == "english" and _share(text, lambda c: ord(c) < 128) < float(r.get("min_ascii", 0.95)):
        return "not English"
    if language in ("hindi", "hinglish") and _share(text, lambda c: "ऀ" <= c <= "ॿ") < 0.5:
        return "not Hindi"
    return None


def _same_title(a: str, b: str) -> bool:
    def words(t):
        return " ".join(core.word_list(re.sub(r"#\S+", " ", t))[:6])
    return len(words(a).split()) >= 4 and words(a) == words(b)


def drop_reposts(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """A clip whose title, or whose words, another clip already has: the same reel twice would be in both halves."""
    kept: list[dict] = []
    out: list[dict] = []
    for p in rows:
        w = core.word_list(p.get("text") or "")[:25]
        twin = any(_same_title(p["title"], q["title"]) or (len(w) >= 15 and w == core.word_list(q.get("text") or "")[:25])
                   for q in kept)
        (out if twin else kept).append(p)
    return kept, out


def balance(rows: list[dict]) -> list[dict]:
    """As many hits as flops from each creator: otherwise knowing the creator would be knowing the answer."""
    out = []
    for ch in dict.fromkeys(p["ch"] for p in rows):
        h = [p for p in rows if p["ch"] == ch and p["label"]]
        f = [p for p in rows if p["ch"] == ch and not p["label"]]
        n = min(len(h), len(f))
        out += h[:n] + f[:n]
    return out


def build(jid: str, run: Run = _run, step: Callable[[str], None] = print) -> dict[str, Any]:
    """judges/<id>/clips.json and this machine's words, from the judge's creators."""
    spec = store.load(jid)
    if store.clips(jid):
        raise JudgeError("this judge already has its clips: they are what its test and its bar belong to")
    if not spec["creators"]:
        raise JudgeError("the judge has no creators to read (reelgen judge new --creator ..., or --channel)")
    common = {**spec["filters"]}
    lists: list[dict] = []
    picked: list[dict] = []
    for c in spec["creators"]:
        c = {"handle": c} if isinstance(c, str) else dict(c)
        rules = {**common, **c}
        try:
            rows = listing(c["handle"], int(rules.get("look_at") or NUMBERS["look_at"]), run)
        except JudgeError as exc:
            lists.append({"creator": c["handle"], "why": str(exc)})
            step(str(exc))
            continue
        got, info = pick(c["handle"], rows, rules)
        lists.append(info)
        picked += got
        step(f"{c['handle']}: usual {info.get('usual', 0):,}, " + (info.get("why") or
             f"{info['hits']} hits from {info['hit_from']:,}, {info['flops']} flops up to {info['flop_to']:,}, taking {info['taken']} of each"))
    langs = spec["filters"].get("caption_langs") or CAPTIONS[spec["language"]]
    old = store.texts(jid)

    def words(p):
        return {**p, "text": old.get(p["id"]) or captions(p["id"], langs, run)}

    with ThreadPoolExecutor(WORKERS) as ex:
        got = list(ex.map(words, picked))
    out: Counter = Counter()
    ok = []
    for p in got:
        why = problem(p["text"], spec["language"], common)
        out[why] += bool(why)
        if not why:
            ok.append(p)
    ok, twins = drop_reposts(ok)
    out["a repost"] += len(twins)
    kept = balance(ok)
    out["left out to balance a creator"] += len(ok) - len(kept)
    if len(kept) < 2 * core.FLOPS:
        raise JudgeError(f"only {len(kept)} usable clips: add creators or loosen the filters")
    at = datetime.now().isoformat(timespec="seconds")
    store.write(store.local(jid) / "texts.json", {p["id"]: p["text"] for p in kept})
    store.write(store.shared(jid) / "clips.json", {
        "built_at": at, "creators": lists, "left_out": {k: v for k, v in out.items() if k and v},
        "clips": [{k: p[k] for k in ("id", "ch", "label", "views", "usual", "title")} for p in kept]})
    return {"picked": len(picked), "kept": len(kept), "hits": sum(p["label"] for p in kept),
            "flops": sum(not p["label"] for p in kept), "left_out": {k: v for k, v in out.items() if k and v}}


def fetch(jid: str, run: Run = _run, step: Callable[[str], None] = print) -> int:
    """On another machine: read the words of a judge's clips again. A clip that is gone leaves the judge incomplete."""
    spec = store.load(jid)
    tx = store.texts(jid)
    todo = [c["id"] for c in store.clips(jid) if not tx.get(c["id"])]
    langs = spec["filters"].get("caption_langs") or CAPTIONS[spec["language"]]
    with ThreadPoolExecutor(WORKERS) as ex:
        for vid, t in zip(todo, ex.map(lambda v: captions(v, langs, run), todo)):
            if t:
                tx[vid] = t
    store.write(store.local(jid) / "texts.json", tx)
    left = [v for v in todo if not tx.get(v)]
    step(f"{len(todo) - len(left)} read, {len(left)} missing")
    return len(left)


def remove(jid: str, ids: list[str]) -> int:
    """Take clips out by hand (a song, another language, cut-off captions), before the judge is tested."""
    if any(store.read(store.shared(jid) / f) for f in ("test.json", "calibration.json", "practice.json")):
        raise JudgeError("this judge was already asked about its clips: taking some out now would be choosing the result")
    path = store.shared(jid) / "clips.json"
    d = store.read(path) or {}
    gone = set(ids)
    unknown = gone - {c["id"] for c in d.get("clips") or []}
    if unknown:
        raise JudgeError(f"not in this judge: {', '.join(sorted(unknown))}")
    d["clips"] = balance([c for c in d["clips"] if c["id"] not in gone])
    d["removed_by_hand"] = sorted(set(d.get("removed_by_hand") or []) | gone)
    store.write(path, d)
    return len(d["clips"])


# ------------------------------------------------------------------------------------------- creators from research

def finder_creators(cid: str, finder_dir: Path | None = None, limit: int = 14) -> list[str]:
    """The YouTube creators the reel finder met for a channel, the ones whose reels it kept most often first."""
    root = finder_dir or ROOT / "examples" / "reel-study" / "finder"
    d = store.read(root / cid / "candidates.json") or {}
    seen: Counter = Counter()
    for c in d.get("candidates") or []:
        if c.get("platform") == "youtube" and c.get("creator") and (c.get("usual_n") or 0) >= 20:
            seen[str(c["creator"]).lstrip("@")] += 1
    for who, rows in ((store.read(root / cid / "creators.json") or {}).get("creators") or {}).items():
        if len(rows.get("reels") or []) >= 20 and not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", who):
            seen[who.lstrip("@").removeprefix("https://www.youtube.com/@")] += 0      # known, if not from the shortlist
    return [w for w, _ in seen.most_common(limit)]


def new_from_channel(cid: str, jid: str, told: str, name: str | None = None, creators: list[str] | None = None,
                     finder_dir: Path | None = None, **more: Any) -> dict[str, Any]:
    """A judge for a channel's kind of reel, with the creators its research met and its seed creators."""
    from reelgen import channels
    ch = channels.get_channel(cid)
    if store.read(store.SHARED / store.check_id(jid) / "judge.json"):
        raise JudgeError(f"there is already a judge {jid!r}")
    who = list(dict.fromkeys((creators or []) + list((ch.get("finder") or {}).get("seed_youtube") or []) +
                             ([] if creators else finder_creators(cid, finder_dir))))
    return store.save({"id": jid, "name": name or f"{ch['name']} ({told})", "language": ch["language"],
                       "genre": ch["genre"], "told": told, "creators": [{"handle": w} for w in who], **relative(), **more})


def relative() -> dict[str, str]:
    """How the judge is asked when hits and flops are measured against each creator's own usual views."""
    return {"spread": "Some reached many times more people than their channel usually does, some far fewer, some may be "
                      "unposted drafts.",
            "question": "how likely a clip with these words reached many times its channel's usual views rather than "
                        "staying far under them"}


# ------------------------------------------------------------------------------------------------- the 1 Dec 2026 kit

def import_kit(folder: Path, jid: str, language: str, genre: str, told: str) -> dict[str, Any]:
    """Bring a judge made with the standalone kit (blind-judge-kit/<project>) in with its clips, answers and runs."""
    from reelgen.judge import engine
    folder = Path(folder)
    cfg, items = store.read(folder / "channel.json"), store.read(folder / "set.json")
    if not cfg or not items:
        raise JudgeError(f"{folder} has no channel.json and set.json")
    if store.read(store.SHARED / store.check_id(jid) / "judge.json"):
        raise JudgeError(f"there is already a judge {jid!r}")
    b = store.read(folder / "bar.json") or {}
    models = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5"}
    judge, second = (models.get(cfg[k], cfg[k]) for k in ("judge", "second_judge"))
    spec = store.save({"rounds": [3, 2], "id": jid, "name": cfg["name"], "language": language, "genre": genre, "told": told,
                       "judge": judge, "second": second, "trust_auc": cfg.get("trust_auc", .7),
                       "top_views": cfg.get("top_views"), "bar": {**store.DEFAULT_BAR, **cfg["bar"]}, "creators": cfg["channels"],
                       "filters": cfg.get("filters") or {}, })
    keep = ("id", "ch", "label", "views", "title")
    store.write(store.shared(jid) / "clips.json", {"built_at": None, "from": "the blind-judge kit",
                                                   "clips": [{k: p[k] for k in keep} for p in items]})
    store.write(store.local(jid) / "texts.json", {p["id"]: p["text"] for p in items})
    fp = store.fingerprint(jid)
    cal: dict[str, Any] = {"at": datetime.now().isoformat(timespec="seconds"), "fingerprint": fp, "imported": True, "models": {},
                           "rules": {"rounds": spec["rounds"], "trust_auc": spec["trust_auc"], "bar": spec["bar"],
                                     "top_views": spec.get("top_views")}}
    its = store.items(jid)
    for m in (judge, second):
        saved = store.read(folder / "answers" / f"cal_{m}.json")
        if not saved:
            raise JudgeError(f"the kit has no calibration answers for {m}")
        store.write(store.local(jid) / "answers" / f"{m}.json", {"fingerprint": fp, "answers": saved})
        rows = core.calibration_rows(its, saved)
        cal["models"][m] = {"rounds": 1 + max(s["round"] for s in saved), "rows": rows,
                            "report": core.report(its, rows, spec.get("top_views"))}
    for m, line in engine.lines_for(spec, cal).items():
        if b.get(m) and abs(b[m]["line"] - line) > 1e-6:
            raise JudgeError(f"the kit's bar for {m} was {b[m]['line']}, this one would be {line}")
    store.write(store.shared(jid) / "test.json", {"at": cal["at"], "fingerprint": fp, "rules": cal["rules"],
                                                  "clips": [p["id"] for p in items]})
    store.write(store.shared(jid) / "calibration.json", cal)
    made = engine.make_bar(jid)
    for f in sorted((folder / "scripts").glob("*.txt")):
        p = store.script_path(jid, f.stem)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    runs = 0
    for f in sorted((folder / "runs").glob("*.json")):
        r = store.read(f)
        ctl = {"control": cfg["control"]} if cfg.get("control") in r["words"] else {}
        r = {**r, **ctl, "at": r.get("when") or "", "fingerprint": fp, "done": True, "legacy": True}
        store.write(store.local(jid) / "runs" / f.name, r)
        store.record(jid, engine._entry(r))
        runs += 1
    if cfg.get("control"):
        engine.set_control(jid, cfg["control"])
    return {"judge": spec["id"], "clips": len(items), "runs": runs, "bar": made["lines"], "vote": made["vote"],
            "why_not": made["why_not"]}
