"""Reads Instagram "Reel insights" screen recordings into read.json files (frames -> vision -> reels -> checks)."""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen.scoreboard import store

log = logging.getLogger(__name__)

RATES = ("skip", "share", "like", "save", "repost", "comment")
COUNTS = ("likes", "comments", "reposts", "shares", "saves")
ICONS = tuple(f"icon_{c}" for c in COUNTS)
TIME_FIELDS = {"avg_watch_time", "curve_end", "at"}
FIELDS = ("views", "viewers", "avg_watch_time", "follows", "profile_visits", *COUNTS, *ICONS,
          *(f"{r}_rate" for r in RATES), "curve_point", "curve_end", "followers", "non_followers", "posted")
LABELS = {"lower", "higher", "typical"}

FRAMES_SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["frames"],
    "properties": {"frames": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["i", "screen", "tab", "account", "cover_text", "values"],
        "properties": {
            "i": {"type": "integer"},
            "screen": {"type": "string", "enum": ["grid", "post", "insights", "other"]},
            "tab": {"type": "string", "enum": ["overview", "engagement", "audience", "none"]},
            "account": {"type": "string"},
            "cover_text": {"type": "string"},
            "values": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["field", "value", "label", "at"],
                "properties": {"field": {"type": "string"}, "value": {"type": "string"},
                               "label": {"type": "string"}, "at": {"type": "string"}}}},
        }}}},
}


# ------------------------------------------------------------------------------------------------ small helpers


def recorded_at_from_name(name: str, mtime: float | None = None) -> datetime:
    """When a recording was made: from its iPhone file name, else the file's mtime, else now."""
    pats = [(r"(\d{2})-(\d{2})-(\d{4})[ _](\d{2})-(\d{2})-(\d{2})", "mdy"),
            (r"(\d{4})-(\d{2})-(\d{2})(?: at |[ _])(\d{2})[.\-:](\d{2})[.\-:](\d{2})", "ymd")]
    for pat, order in pats:
        m = re.search(pat, name or "")
        if not m:
            continue
        a, b, c, h, mi, s = (int(x) for x in m.groups())
        try:
            return datetime(c, a, b, h, mi, s) if order == "mdy" else datetime(a, b, c, h, mi, s)
        except ValueError:
            pass
    return datetime.fromtimestamp(mtime) if mtime else datetime.now()


def extract_frames(video: Path, out_dir: Path, fps: float = 2.0, width: int = 720) -> list[Path]:
    """Frames of the recording as f_0001.jpg ... in out_dir."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(video),
           "-vf", f"fps={fps},scale={width}:-2", "-q:v", "4", str(out_dir / "f_%04d.jpg")]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as err:
        raise store.ScoreError(f"ffmpeg could not read {Path(video).name}: {err}") from err
    frames = sorted(out_dir.glob("f_*.jpg"))
    if r.returncode != 0 or not frames:
        tail = (r.stderr or "no frames").strip()[-300:]
        raise store.ScoreError(f"ffmpeg could not read {Path(video).name}: {tail}")
    return frames


def distinct_frames(paths: list[Path], threshold: float = 2.5, block_threshold: float = 12.0) -> list[int]:
    """Indices of frames that differ from the last kept frame: the whole picture moved (mean absolute difference on a
    small grey copy above `threshold`), or one small patch changed (a 10x10 block's mean difference above
    `block_threshold`): scrubbing the retention chart only moves its little "53% · 0:05" label, and a whole-picture
    measure dropped every one of those frames (26 Nov recording). The status bar (clock) is left out."""
    from PIL import Image, ImageChops, ImageStat

    w, h, cell = 90, 196, 10
    top = 10                                  # ~5 % of the height: the clock and battery
    kept: list[int] = []
    last = None
    for i, p in enumerate(paths):
        with Image.open(p) as im:
            thumb = im.convert("L").resize((w, h)).crop((0, top, w, h))
        if last is None:
            changed = True
        else:
            diff = ImageChops.difference(thumb, last)
            changed = ImageStat.Stat(diff).mean[0] > threshold
            if not changed:
                small = diff.resize((w // cell, (h - top) // cell), Image.Resampling.BOX)
                changed = small.getextrema()[1] > block_threshold
        if changed:
            kept.append(i)
            last = thumb
    return kept


def parse_value(field: str, text: str) -> float | int | None:
    """A number as the screen shows it: "1,582" -> 1582, "37.8%" -> 37.8, "1:03" or "1m 5s" -> 63.0 (time fields)."""
    t = (text or "").strip().replace(" ", " ").replace(" ", " ")
    if not t or t in {"—", "-", "–", "?"}:
        return None
    low = t.lower()
    if field in TIME_FIELDS:
        m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{2})", low)
        if m:
            h, mi, s = int(m.group(1) or 0), int(m.group(2)), int(m.group(3))
            return float(h * 3600 + mi * 60 + s)
        m = re.fullmatch(r"(?:(\d+)\s*h)?\s*(?:(\d+)\s*m(?:in)?)?\s*(?:(\d+(?:\.\d+)?)\s*s(?:ec)?)?", low)
        if m and any(m.groups()):
            return float(int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0))
        m = re.fullmatch(r"\d+(?:\.\d+)?", low)
        return float(low) if m else None
    low = low.replace(",", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%", low)
    if m:
        return float(m.group(1))
    pct = field.endswith("_rate") or field in {"curve_point", "followers", "non_followers"} \
        or field.startswith(("source:", "age:"))
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([km]?)", low)
    if not m:
        return None
    num = float(m.group(1)) * {"": 1, "k": 1_000, "m": 1_000_000}[m.group(2)]
    return float(num) if pct else int(round(num))


def _snake(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _normalise(raw: dict, model: str) -> dict:
    """One frame's answer as parsed numbers: v, labels, curve, sources, age."""
    v: dict[str, Any] = {}
    labels: dict[str, str] = {}
    curve: list[tuple[float, float]] = []
    sources: dict[str, float] = {}
    age: dict[str, float] = {}
    for item in raw.get("values") or []:
        field = str(item.get("field") or "").strip()
        value = str(item.get("value") or "")
        if field == "curve_point":
            t, pct = parse_value("at", str(item.get("at") or "")), parse_value("curve_point", value)
            if t is not None and pct is not None:
                curve.append((float(t), float(pct)))
        elif field.startswith("source:"):
            n, pct = _snake(field[7:]), parse_value(field, value)
            if n and pct is not None:
                sources[n] = float(pct)
        elif field.startswith("age:"):
            b, pct = field[4:].strip(), parse_value(field, value)
            if b and pct is not None:
                age[b] = float(pct)
        elif field and field != "posted":
            val = parse_value(field, value)
            if val is None:
                continue
            v[field] = val
            lab = str(item.get("label") or "").strip().lower()
            if field.endswith("_rate") and lab in LABELS:
                labels[field] = lab
    account = str(raw.get("account") or "").strip().lstrip("@").lower() or None
    cover = str(raw.get("cover_text") or "").strip() or None
    return {"i": int(raw["i"]), "screen": raw.get("screen") or "other", "tab": raw.get("tab") or "none",
            "account": account, "cover": cover, "v": v, "labels": labels, "curve": curve,
            "sources": sources, "age": age, "model": model}


# ------------------------------------------------------------------------------------------------ vision pass


def read_frames(images: list[Path], indices: list[int], cfg: dict, llm, model: str,
                batch: int = 4, workers: int = 4) -> dict[int, dict]:
    """Ask the vision model about frames (in batches, in parallel); {frame index: normalised reading}."""
    batches = [indices[k:k + batch] for k in range(0, len(indices), batch)]
    if not batches:
        return {}

    def one(idx: list[int]) -> list[dict]:
        out = llm.ask("scoreboard_ig_frames",
                      {"count": str(len(idx)), "numbers": ", ".join(str(i) for i in idx)},
                      schema=FRAMES_SCHEMA, model=model, effort="low", max_tokens=6000,
                      images=[images[i] for i in idx])
        return [_normalise(f, model) for f in (out or {}).get("frames") or [] if f.get("i") in idx]

    results: dict[int, dict] = {}
    errors: list[Exception] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(one, b) for b in batches]
        for b, fut in zip(batches, futures):
            try:
                for r in fut.result():
                    results[r["i"]] = r
            except Exception as err:  # noqa: BLE001 - a bad batch only loses its own frames
                errors.append(err)
                log.warning("frames %s could not be read: %s", b, err)
    if errors and len(errors) == len(batches):
        raise errors[-1]
    return results


# ------------------------------------------------------------------------------------------------ segmenting


def _has_data(r: dict) -> bool:
    return bool(r["v"] or r["curve"] or r["sources"] or r["age"])


def _icons(r: dict) -> tuple | None:
    vals = tuple(r["v"].get(k) for k in ICONS)
    return vals if sum(x is not None for x in vals) >= 3 else None


def _ident(r: dict) -> dict:
    """What tells this reel apart. The big cover text only counts on the post screen: the small thumbnail on Reel
    insights shows another frame of the reel (its caption "Raghav isliye" while the cover says "Usne bas ghar chalne
    ko bola", 26 Nov recording), so that text is kept as "thumb" and compared only with other thumbnails."""
    post = r["screen"] == "post"
    d = {"cover": r["cover"] if post else None, "thumb": None if post else r["cover"],
         "views": r["v"].get("views"), "viewers": r["v"].get("viewers"),
         "icons": _icons(r), "length": r["v"].get("curve_end")}
    return {k: x for k, x in d.items() if x is not None}


def _fuzzy(k: str) -> bool:
    return k in ("cover", "thumb")


def _compare(a: dict, b: dict) -> tuple[int, int]:
    """(agrees, conflicts) between two identities."""
    agrees = conflicts = 0
    for k in a.keys() & b.keys():
        if k == "icons":   # position by position: a blank on one frame is not a difference
            both = [(x, y) for x, y in zip(a[k], b[k]) if x is not None and y is not None]
            if len(both) >= 3:
                agrees += all(x == y for x, y in both)
                conflicts += any(x != y for x, y in both)
            continue
        if _fuzzy(k):
            s = store.similar(a[k], b[k])
            agrees += s >= 0.6
            conflicts += s < 0.4
        elif a[k] == b[k]:
            agrees += 1
        else:
            conflicts += 1
    return agrees, conflicts


def segment(readings: list[dict]) -> list[list[int]]:
    """Group readings into reels: lists of frame indices, in recording order."""
    segs: list[dict] = []
    cur: dict | None = None
    gap = False
    for r in sorted(readings, key=lambda x: x["i"]):
        if r["screen"] in ("grid", "other") and not _has_data(r) and not r["cover"]:
            gap = True
            continue
        fid = _ident(r)
        new = cur is None
        if cur is not None:
            agrees, conflicts = _compare(cur["id"], fid)
            cover_conflict = ("cover" in cur["id"] and "cover" in fid
                              and store.similar(cur["id"]["cover"], fid["cover"]) < 0.4)
            new = (conflicts >= 1 and agrees == 0) or (gap and r["screen"] == "post" and cover_conflict)
        if new:
            cur = {"id": dict(fid), "frames": [], "data": False}
            segs.append(cur)
        else:
            for k, x in fid.items():
                cur["id"].setdefault(k, x)
        cur["frames"].append(r["i"])
        cur["data"] = cur["data"] or _has_data(r)
        gap = False
    segs = [s for s in segs if s["data"]]
    # the same reel seen twice (the creator came back to it): union
    parent = list(range(len(segs)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a in range(len(segs)):
        for b in range(a + 1, len(segs)):
            ia, ib = segs[a]["id"], segs[b]["id"]
            agrees, conflicts = _compare(ia, ib)
            if conflicts:
                continue
            # no disagreement and something in common (a lone all-zero icon row is too weak to join on)
            weak = agrees == 1 and "icons" in ia.keys() & ib.keys() and not any(ia["icons"])
            same = (agrees >= 1 and not weak) \
                or ("cover" in ia and "cover" in ib and store.similar(ia["cover"], ib["cover"]) >= 0.8) \
                or ("views" in ia and "views" in ib and "viewers" in ia and "viewers" in ib
                    and ia["views"] == ib["views"] and ia["viewers"] == ib["viewers"]) \
                or ("icons" in ia and "icons" in ib and ia["icons"] == ib["icons"]
                    and "length" in ia and "length" in ib and ia["length"] == ib["length"])
            if same:
                parent[find(b)] = find(a)
    groups: dict[int, list[int]] = {}
    for k, s in enumerate(segs):
        groups.setdefault(find(k), []).extend(s["frames"])
    return sorted((sorted(g) for g in groups.values()), key=lambda g: g[0])


# ------------------------------------------------------------------------------------------------ merging


def _mode(pairs: list[tuple[Any, int]]) -> tuple[Any, list[list]]:
    """Most common value (a tie goes to the later frame) and the [value, count] list."""
    counts = Counter(v for v, _ in pairs)
    last = {v: max(i for x, i in pairs if x == v) for v in counts}
    kept = max(counts, key=lambda v: (counts[v], last[v]))
    return kept, [[v, c] for v, c in counts.most_common()]


def _most_common_text(texts: list[str]) -> str | None:
    """The longest spelling of the most common text (compared loosely)."""
    if not texts:
        return None
    top = Counter(store.norm_text(c) for c in texts).most_common(1)[0][0]
    return max((c for c in texts if store.norm_text(c) == top), key=len)


def merge_reel(readings: list[dict]) -> dict:
    """One reel's frames -> the reel fields of read.json (no key / post / cover_frame)."""
    rs = sorted(readings, key=lambda r: r["i"])
    conflicts: list[dict] = []
    vals: dict[str, Any] = {}
    fields = sorted({f for r in rs for f in r["v"]})
    for f in fields:
        pairs = [(r["v"][f], r["i"]) for r in rs if f in r["v"]]
        kept, table = _mode(pairs)
        vals[f] = kept
        if len(table) > 1:
            conflicts.append({"field": f, "values": table, "kept": kept})
    rates: dict[str, dict] = {}
    for name in RATES:
        f = f"{name}_rate"
        if f in vals:
            labs = [r["labels"][f] for r in rs if f in r["labels"]]
            rates[name] = {"pct": vals[f], "label": Counter(labs).most_common(1)[0][0] if labs else None}
    by_t: dict[float, list[tuple[float, int]]] = {}
    for r in rs:
        for t, pct in r["curve"]:
            by_t.setdefault(round(t, 1), []).append((pct, r["i"]))
    curve = [[t, _mode(p)[0]] for t, p in sorted(by_t.items())]

    def merged(key: str) -> dict[str, float]:
        out: dict[str, list[tuple[float, int]]] = {}
        for r in rs:
            for n, pct in r[key].items():
                out.setdefault(n, []).append((pct, r["i"]))
        return {n: _mode(p)[0] for n, p in out.items()}

    def count(name: str) -> int | None:
        return vals.get(name, vals.get(f"icon_{name}"))

    followers = vals.get("followers")
    if followers is None and vals.get("non_followers") is not None:
        followers = round(100 - vals["non_followers"], 1)
    # the post screen's cover text names the reel; a thumbnail's caption only when no post screen was read
    covers = [r["cover"] for r in rs if r["cover"] and r["screen"] == "post"] or [r["cover"] for r in rs if r["cover"]]
    cover = _most_common_text(covers)
    # the insights thumbnail's caption, kept apart: posts remember it so a recording without the post screen matches
    thumb = _most_common_text([r["cover"] for r in rs if r["cover"] and r["screen"] != "post"])
    return {
        "cover": cover, "thumb": thumb, "caption": "", "length_s": vals.get("curve_end"),
        "views": vals.get("views"), "viewers": vals.get("viewers"), "avg_watch_s": vals.get("avg_watch_time"),
        "follows": vals.get("follows"), "profile_visits": vals.get("profile_visits"),
        **{c: count(c) for c in COUNTS},
        "rates": rates, "curve": curve, "sources": merged("sources"), "followers_pct": followers,
        "age": merged("age"), "frames": [r["i"] for r in rs], "checks": [], "conflicts": conflicts,
        "_icons": {c: vals.get(f"icon_{c}") for c in COUNTS},
    }


# ------------------------------------------------------------------------------------------------ checks


def _curve_at(curve: list, t: float) -> float | None:
    pts = sorted((float(a), float(b)) for a, b in curve)
    for a, b in pts:
        if a == t:
            return b
    left = [p for p in pts if 1 <= p[0] < t]
    right = [p for p in pts if t < p[0] <= 6]
    if not left or not right:
        return None
    (t0, p0), (t1, p1) = left[-1], right[0]
    return p0 + (p1 - p0) * (t - t0) / (t1 - t0)


def check_reel(reel: dict) -> list[dict]:
    """Do the numbers agree with each other? [{what, ok, detail}]"""
    out: list[dict] = []
    viewers = reel.get("viewers")
    for rate, field in (("share", "shares"), ("like", "likes"), ("save", "saves"),
                        ("repost", "reposts"), ("comment", "comments")):
        n, stated = reel.get(field), ((reel.get("rates") or {}).get(rate) or {}).get("pct")
        if n is None or not viewers or stated is None:
            continue
        calc = n / viewers * 100
        ok = abs(calc - stated) < 0.06 or round(calc, 1) == stated
        out.append({"what": f"{rate} rate", "ok": bool(ok),
                    "detail": f"{n} {field} / {viewers:,} viewers = {calc:.2f} %; Instagram says {stated} %"})
    for c, icon in (reel.get("_icons") or {}).items():
        n = reel.get(c)
        if icon is not None and n is not None:
            out.append({"what": f"{c} count", "ok": icon == n,
                        "detail": f"The icon row says {icon}; the {c} list says {n}"})
    if reel.get("views") is not None and viewers is not None:
        out.append({"what": "views vs viewers", "ok": reel["views"] >= viewers,
                    "detail": f"{reel['views']:,} views, {viewers:,} viewers"})
    skip = ((reel.get("rates") or {}).get("skip") or {}).get("pct")
    if skip is not None and reel.get("curve"):
        at3 = _curve_at(reel["curve"], 3.0)
        if at3 is not None:
            out.append({"what": "skip rate vs watch curve", "ok": abs((100 - skip) - at3) <= 8,
                        "detail": f"{100 - skip:.1f} % stay past 3 s by the skip rate; the curve says {at3:.1f} %"})
    src = list((reel.get("sources") or {}).values())
    if len(src) >= 2:
        out.append({"what": "sources add up", "ok": 97 <= sum(src) <= 103, "detail": f"Sources add up to {sum(src):.1f} %"})
    age = list((reel.get("age") or {}).values())
    if len(age) >= 3:
        out.append({"what": "ages add up", "ok": 97 <= sum(age) <= 103, "detail": f"Ages add up to {sum(age):.1f} %"})
    fol, non = reel.get("followers_pct"), (reel.get("_non_followers"))
    if fol is not None and non is not None:
        out.append({"what": "followers add up", "ok": 99 <= fol + non <= 101,
                    "detail": f"Followers {fol} % + non-followers {non} %"})
    if reel.get("avg_watch_s") is not None and reel.get("length_s"):
        out.append({"what": "watch time vs length", "ok": reel["avg_watch_s"] <= reel["length_s"],
                    "detail": f"Average watch {reel['avg_watch_s']:g} s, reel {reel['length_s']:g} s"})
    return out


# ------------------------------------------------------------------------------------------------ the whole read


def _reels_from(readings: dict[int, dict]) -> list[dict]:
    reels = []
    for idxs in segment(list(readings.values())):
        rs = [readings[i] for i in idxs]
        reel = merge_reel(rs)
        non = [r["v"]["non_followers"] for r in rs if "non_followers" in r["v"]]
        if non and "followers" in {f for r in rs for f in r["v"]}:
            reel["_non_followers"] = _mode([(x, 0) for x in non])[0]
        reel["checks"] = check_reel(reel)
        reels.append(reel)
    return reels


CURVE_SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["frames"],
    "properties": {"frames": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["i", "pct", "at"],
        "properties": {"i": {"type": "integer"}, "pct": {"type": "string"}, "at": {"type": "string"}}}}}}


def read_curve_labels(images: list[Path], indices: list[int], cfg: dict, llm, model: str,
                      batch: int = 4, workers: int = 4) -> dict[int, tuple[float, float]]:
    """The retention chart's touch label ("53%" over "0:05") on frames that show the chart: {frame: (t, pct)}.
    A focused second look: the general pass reads the chart's axis but missed every touch label (26 Nov recording)."""
    batches = [indices[k:k + batch] for k in range(0, len(indices), batch)]

    def one(idx: list[int]) -> dict[int, tuple[float, float]]:
        out = llm.ask("scoreboard_ig_curve", {"count": str(len(idx)), "numbers": ", ".join(str(i) for i in idx)},
                      schema=CURVE_SCHEMA, model=model, effort="low", max_tokens=2000,
                      images=[images[i] for i in idx])
        got = {}
        for f in (out or {}).get("frames") or []:
            t, pct = parse_value("at", str(f.get("at") or "")), parse_value("curve_point", str(f.get("pct") or ""))
            if f.get("i") in idx and t is not None and pct is not None and 0 <= pct <= 100:
                got[f["i"]] = (float(t), float(pct))
        return got

    found: dict[int, tuple[float, float]] = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for fut in [pool.submit(one, b) for b in batches]:
            try:
                found.update(fut.result())
            except Exception as err:  # noqa: BLE001 - the chart labels are a bonus; the numbers stand without them
                log.warning("chart labels could not be read: %s", err)
    return found


def _recheck_frames(reels: list[dict], readings: dict[int, dict], limit: int = 24) -> list[int]:
    """Frames carrying a field whose frames disagree, or any frame of a reel with a failing check."""
    first: list[int] = []
    second: list[int] = []
    for reel in reels:
        bad = {c["field"] for c in reel["conflicts"]}
        for i in reel["frames"]:
            r = readings[i]
            if bad & set(r["v"]):
                first.append(i)
            elif any(not c["ok"] for c in reel["checks"]) and (r["v"] or r["curve"] or r["sources"] or r["age"]):
                second.append(i)
    return sorted(dict.fromkeys([*first, *second]))[:limit]


def _ffprobe_duration(path: Path) -> float | None:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                            "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
        return round(float(r.stdout.strip()), 2)
    except (OSError, ValueError):
        return None


def _shrink(src: Path, dst: Path, width: int = 360) -> None:
    from PIL import Image

    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        h = max(1, round(im.height * width / im.width))
        im.convert("RGB").resize((width, h)).save(dst, quality=80)


def read_recording(path: Path, channel: str | None, cfg: dict, step: Callable[[str], None] = print,
                   llm=None) -> dict:
    """Read one screen recording and save it as an Instagram read; returns the read."""
    path = Path(path)
    st = path.stat()
    gs = store.global_settings()
    vision, check_model = gs["vision_model"], gs.get("check_model")
    with tempfile.TemporaryDirectory(prefix="igread_") as tmp_s:
        tmp = Path(tmp_s)
        step("Reading frames")
        frames = extract_frames(path, tmp / "frames")
        distinct = distinct_frames(frames)
        if llm is None:
            from reelgen.llm import LLM
            llm = LLM(cfg, log_dir=tmp / "llm")
        step(f"Reading {len(distinct)} frames")
        readings = read_frames(frames, distinct, cfg, llm, vision)
        chart = [i for i in sorted(readings) if "curve_end" in readings[i]["v"] or readings[i]["curve"]]
        labels: dict[int, tuple[float, float]] = {}
        if chart and check_model:
            step(f"Reading the retention chart on {len(chart)} frames")
            labels = read_curve_labels(frames, chart, cfg, llm, check_model)

        def with_labels() -> None:
            for i, pt in labels.items():
                if i in readings:
                    readings[i]["curve"] = [pt]

        with_labels()
        reels = _reels_from(readings)
        rechecked = 0
        again = _recheck_frames(reels, readings) if check_model else []
        if again:
            step(f"Checking {len(again)} frames again")
            try:
                readings.update(read_frames(frames, again, cfg, llm, check_model, batch=2))
                with_labels()
                rechecked = len(again)
                reels = _reels_from(readings)
                # read twice, the second time by the stronger model, and still the same: the disagreement is
                # Instagram's own (a reel an hour or two old shows rates that lag behind its counts)
                for reel in reels:
                    if not reel["conflicts"]:
                        for c in reel["checks"]:
                            if not c["ok"]:
                                c["instagram"] = True
                                c["detail"] += " (read twice: Instagram's own numbers disagree)"
            except Exception as err:  # noqa: BLE001 - keep the first pass
                log.warning("check pass failed: %s", err)

        # which channel
        accounts = Counter(r["account"] for r in readings.values() if r["account"])
        account = accounts.most_common(1)[0][0] if accounts else None
        chans = store.channels()
        owner = next((c for c in chans if account and
                      str((c["accounts"] or {}).get("instagram") or "").lstrip("@").lower() == account), None)
        if channel:
            if owner and owner["id"] != channel:
                given = next((c["name"] for c in chans if c["id"] == channel), channel)
                raise store.ScoreError(f"This recording shows @{account}, which is the {owner['name']} channel, "
                                 f"not {given}")
            cid = channel
        elif owner:
            cid = owner["id"]
        else:
            # a recording that opens straight on Reel insights never shows the username: the channel whose posts
            # these reels' covers match, when exactly one does
            hits = {c["id"] for c in chans for reel in reels
                    if store.match_post_any(c["id"], [reel.get("cover"), reel.get("thumb")], reel.get("length_s"))}
            if len(hits) != 1:
                raise store.ScoreError("Couldn't tell which account this recording is from. "
                                 "Pick the channel and read it again.")
            cid = hits.pop()

        # ids and folders
        recorded = recorded_at_from_name(path.name, st.st_mtime)
        existing = store.ig_reads(cid)
        # a re-read replaces the earlier read of the same file (a hand-made backfill read has no size)
        same = next((r for r in existing if (r.get("source") or {}).get("name") == path.name
                     and (r.get("source") or {}).get("size") in (st.st_size, None)), None)
        rid = same["id"] if same else store.new_read_id(recorded, {r["id"] for r in existing})
        folder = store.ig_read_dir(cid, rid)
        for sub in ("frames", "covers", "llm"):
            shutil.rmtree(folder / sub, ignore_errors=True)
        try:
            for i in distinct:
                _shrink(frames[i], folder / "frames" / frames[i].name)
            if (tmp / "llm").is_dir():
                shutil.copytree(tmp / "llm", folder / "llm", dirs_exist_ok=True)
            out_reels = []
            for n, reel in enumerate(reels, 1):
                posts_first = next((i for i in reel["frames"] if readings[i]["screen"] == "post"), reel["frames"][0])
                _shrink(frames[posts_first], folder / "covers" / f"r{n}.jpg")
                clean = {k: v for k, v in reel.items() if not k.startswith("_")}
                post = store.match_or_create_post(cid, clean["cover"], clean["length_s"], title=clean["cover"],
                                                  thumb=clean.get("thumb"))
                out_reels.append({"key": f"r{n}", "post": post, "cover_frame": f"covers/r{n}.jpg", **clean})
            cost = 0.0
            found = False
            for f in sorted((folder / "llm").glob("*.json")) if (folder / "llm").is_dir() else []:
                c = store.read_json(f, {}).get("list_cost_usd")
                if isinstance(c, (int, float)):
                    cost, found = cost + c, True
            read = {
                "id": rid, "channel": cid, "via": "recording",
                "source": {"name": path.name, "path": str(path), "size": st.st_size,
                           "duration_s": _ffprobe_duration(path)},
                "recorded_at": recorded.isoformat(timespec="seconds"), "read_at": store.now_iso(),
                "account": account, "models": {"read": vision, "check": check_model if rechecked else None},
                "frames": {"extracted": len(frames), "distinct": len(distinct), "read": len(readings),
                           "rechecked": rechecked},
                "cost_usd": round(cost, 4) if found else None,
                "notes": (same or {}).get("notes") or "", "reels": out_reels,
            }
            return store.save_ig_read(cid, read)
        except BaseException:
            if not (folder / "read.json").exists():
                shutil.rmtree(folder, ignore_errors=True)
            raise
