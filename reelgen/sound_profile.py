"""The sound of reference reels (phase 6): measure it, pool it into one profile, and hand it to the Sound step.

A reference is either the reels a look was learnt from (`library/looks/<id>/sound_profile.json`, measured once from the
downloaded files) or, when the look has none, the reel study's best reels of the story's kind
(`examples/reel-study/runs/<reel>/sound_design.json`). Both end as the same *profile*:

    {"source": {"kind": "look"|"study", "look", "label", "reel_kind"}, "reels": [...], "pooled": {...},
     "tracks": [...], "notes": [...]}

`sound_match.py` turns a profile into mix numbers, hit places and a music ranking. The per-reel measure itself is the
reel study's (`game/sound_design.py`), imported lazily so this module works without it.
"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen import look_source, styles
from reelgen.config import ROOT
from reelgen.voice_examples import GENRE_MIN, reel_genre, study_genres

PROFILE_FILE = "sound_profile.json"
STUDY_RUNS = ROOT / "examples" / "reel-study" / "runs"
STUDY_JOBS = ROOT / "examples" / "reel-study" / "jobs"
VERSION = 1

Step = Callable[[str], None]


def read_json(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, data: Any) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _game(name: str):
    """A reel-study module (sound_design, fetch). Kept as a thin hook so tests can swap it."""
    return look_source._game(name)


# ------------------------------------------------------------------------------------------------ helpers


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _wmean(values: list, weights: list[float]) -> float | None:
    pairs = [(float(v), w) for v, w in zip(values, weights) if _num(v)]
    tot = sum(w for _, w in pairs)
    if not pairs or tot <= 0:
        return None
    return sum(v * w for v, w in pairs) / tot


def _wmedian(values: list, weights: list[float]) -> float | None:
    pairs = sorted((float(v), w) for v, w in zip(values, weights) if _num(v))
    if not pairs:
        return None
    tot = sum(w for _, w in pairs)
    if tot <= 0:
        return pairs[len(pairs) // 2][0]
    half, run = tot / 2, 0.0
    for i, (v, w) in enumerate(pairs):
        run += w
        if run > half + 1e-9:
            return v
        if abs(run - half) <= 1e-9:
            return (v + pairs[i + 1][0]) / 2 if i + 1 < len(pairs) else v
    return pairs[-1][0]


def _median(values: list[float]) -> float | None:
    vals = sorted(v for v in values if _num(v))
    if not vals:
        return None
    n = len(vals)
    return vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2


def _r(v: float | None, nd: int = 2) -> float | None:
    return None if v is None else round(v, nd)


def _shares(labels: list, weights: list[float]) -> dict[str, float]:
    """Weighted share per label (None labels skipped), summing to 1."""
    acc: dict[str, float] = {}
    for lab, w in zip(labels, weights):
        if lab is not None:
            acc[lab] = acc.get(lab, 0.0) + w
    tot = sum(acc.values())
    return {k: round(v / tot, 4) for k, v in acc.items()} if tot > 0 else {}


def _majority(labels: list, weights: list[float]) -> str | None:
    """The label with the most weight; a tie goes to the label holding the single heaviest reel."""
    acc: dict[str, float] = {}
    top: dict[str, float] = {}
    for lab, w in zip(labels, weights):
        if lab is None:
            continue
        acc[lab] = acc.get(lab, 0.0) + w
        top[lab] = max(top.get(lab, 0.0), w)
    if not acc:
        return None
    return max(acc, key=lambda k: (round(acc[k], 9), top[k]))


def arc_of(contour: list) -> str | None:
    """The bed's shape over the reel from ten per-tenth levels (first = tenths 0-2, mid 3-6, last 7-9)."""
    if len(contour) < 10 or not any(_num(v) for v in contour):
        return None

    def avg(a: int, b: int) -> float | None:
        vs = [v for v in contour[a:b] if _num(v)]
        return sum(vs) / len(vs) if vs else None

    first, mid, last = avg(0, 3), avg(3, 7), avg(7, 10)
    if first is None or mid is None or last is None:
        return None
    if last - first >= 2:
        return "builds"
    if last - first <= -2:
        return "falls"
    if mid - max(first, last) >= 2:
        return "peaks_mid"
    if mid - min(first, last) <= -2:
        return "dips_mid"
    return "flat"


# ------------------------------------------------------------------------------------------------ pooling


def pool(measures: list[dict], weights: list[float] | None = None) -> dict | None:
    """One pooled measure from several reels' measures, weighted by length unless `weights` is given."""
    if not measures:
        return None
    w = list(weights) if weights is not None else [float(m.get("duration_s") or 0) for m in measures]
    if sum(w) <= 0:
        w = [1.0] * len(measures)
    beds = [m.get("bed") or {} for m in measures]
    hits = [m.get("hits") or {} for m in measures]
    ends = [m.get("ending") or {} for m in measures]

    def bed(k: str) -> list:
        return [b.get(k) for b in beds]

    def hit(k: str) -> list:
        return [h.get(k) for h in hits]

    # ducking: the confident values when there are any
    duck = bed("duck_db")
    high = [v if b.get("duck_confidence") == "high" else None for v, b in zip(duck, beds)]
    if any(_num(v) for v in high):
        duck_db, duck_conf = _wmedian(high, w), "high"
    elif any(_num(v) for v in duck):
        duck_db, duck_conf = _wmedian(duck, w), "low"
    else:
        duck_db, duck_conf = None, None

    # tempo: only trusted when most of the music reels keep a steady beat
    # (a reel whose beat couldn't be measured, steady_beat None, doesn't vote; with no votes the beat is unknown)
    music = [i for i, b in enumerate(beds) if b.get("kind") == "music" and b.get("steady_beat") is not None]
    steady = [i for i in music if beds[i].get("steady_beat")]
    is_steady = (len(steady) * 2 >= len(music)) if music else None
    tempo = _wmedian([beds[i].get("tempo_bpm") for i in steady], [w[i] for i in steady]) if is_steady else None

    # moods, merged by weight and renormalised
    mood: dict[str, float] = {}
    for b, wi in zip(beds, w):
        for md in b.get("moods") or []:
            if md.get("label") and _num(md.get("share")):
                mood[md["label"]] = mood.get(md["label"], 0.0) + wi * float(md["share"])
    mt = sum(mood.values())
    moods = [{"label": k, "share": round(v / mt, 4)}
             for k, v in sorted(mood.items(), key=lambda kv: -kv[1])[:3] if v / mt >= 0.01] if mt > 0 else []
    gen: dict[str, float] = {}
    for b, wi in zip(beds, w):
        for g in b.get("genres") or []:
            gen[g] = gen.get(g, 0.0) + wi
    genres = [k for k, _ in sorted(gen.items(), key=lambda kv: -kv[1])[:3]]

    contour = []
    for k in range(10):
        col = [(b.get("contour_db") or [None] * 10)[k] if len(b.get("contour_db") or []) > k else None for b in beds]
        contour.append(_r(_wmean(col, w)))

    n_hits = hits
    kinds_acc: dict[str, float] = {}
    for h, wi in zip(n_hits, w):
        for k, v in (h.get("kinds") or {}).items():
            if _num(v):
                kinds_acc[k] = kinds_acc.get(k, 0.0) + wi * float(v)
    kt = sum(kinds_acc.values())

    wsum = sum(w)
    end_kinds = _shares([e.get("kind") for e in ends], w)

    return {
        "reels": len(measures), "seconds": round(sum(float(m.get("duration_s") or 0) for m in measures), 2),
        "speech_share": _r(_wmean([m.get("speech_share") for m in measures], w), 3),
        "bed": {
            "kind": _majority([b.get("kind") for b in beds], w), "music_reels": len(music),
            "in_pauses_lu": _r(_wmedian(bed("in_pauses_lu"), w), 1),
            "under_voice_lu": _r(_wmedian(bed("under_voice_lu"), w), 1),
            "duck_db": _r(duck_db, 1), "duck_confidence": duck_conf,
            "tempo_bpm": _r(tempo, 1), "steady_beat": is_steady,
            "moods": moods, "genres": genres,
            "brightness_hz": _r(_wmedian(bed("brightness_hz"), w), 0),
            "contour_db": contour, "arc": arc_of(contour),
        },
        "hits": {
            "per_10s": _r(_wmean(hit("per_10s"), w)), "riser_per_10s": _r(_wmean(hit("riser_per_10s"), w)),
            "kinds": {k: round(v / kt, 4) for k, v in kinds_acc.items()} if kt > 0 else {},
            "level_lu": _r(_wmedian(hit("level_lu"), w), 1), "stands_out_db": _r(_wmedian(hit("stands_out_db"), w), 1),
            "dropout_s": _r(_wmedian(hit("dropout_s"), w)), "gap_s": _r(_wmedian(hit("gap_s"), w)),
            **{k: _r(_wmean(hit(k), w), 3) for k in (
                "on_cut_share", "on_line_share", "on_beat_share", "in_pause_share",
                "riser_into_beat_share", "dropout_before_hit_share")},
            "start_hit_share": _r(sum(wi for h, wi in zip(hits, w) if h.get("start_hit")) / wsum, 3),
        },
        "ending": {
            "kind": _majority([e.get("kind") for e in ends], w), "kinds": end_kinds,
            "tail_s": _r(_wmedian([e.get("tail_s") for e in ends], [1.0] * len(ends))),
            "silent_tail_s": _r(_wmedian([e.get("silent_tail_s") for e in ends], [1.0] * len(ends))),
            "fade_s": _r(_wmedian([e.get("fade_s") for e in ends], [1.0] * len(ends))),
            "hard_cut_share": _r(sum(wi for e, wi in zip(ends, w) if e.get("hard_cut")) / wsum, 3),
        },
    }


# ------------------------------------------------------------------------------------------------ tracks and notes


def tracks(rows: list[dict]) -> list[dict]:
    """The library tracks the reels use (music with a title), most viewed first, one per title and artist."""
    seen: set[tuple[str, str]] = set()
    out = []
    for r in sorted(rows, key=lambda r: -(r.get("views") or 0)):
        a = r.get("audio") or {}
        title = (a.get("title") or "").strip()
        if a.get("kind") != "music" or not title:
            continue
        key = (title.lower(), (a.get("artist") or "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append({"title": title, "artist": a.get("artist"), "reel": r.get("reel"), "creator": r.get("creator"),
                    "url": r.get("url"), "views": r.get("views"), "start_ms": a.get("start_ms")})
    return out


def notes(rows: list[dict]) -> list[str]:
    """Why a reel has no track to name: its own original audio, or Instagram did not say."""
    out: list[str] = []
    done: set[tuple[str, str]] = set()
    for r in rows:
        a = r.get("audio") or {}
        who = f"@{r['creator']}" if r.get("creator") else f"Reel {r.get('reel')}"
        if a.get("kind") == "original":
            key, text = ("own", who), f"{who} uses its own original audio: no library track to name"
        elif a.get("kind") != "music":
            key, text = ("unsaid", who), f"{who}: Instagram didn't say which sound it uses"
        else:
            continue
        if key not in done:
            done.add(key)
            out.append(text)
    return out


# ------------------------------------------------------------------------------------------------ looks


def _fetch_audio(link: dict) -> dict | None:
    """The sound Instagram names for a reel (meta.audio), asked without downloading the video."""
    with tempfile.TemporaryDirectory() as tmp:
        got = _game("fetch").fetch_reel(link["url"], link["code"], Path(tmp), download=False)
        return (got.get("meta") or {}).get("audio")


def measure_look(look_dir: Path, links: list[dict], step: Step = lambda s: None, fetch_meta=None) -> dict | None:
    """Measure the sound of each fetched reel of a look and write `sound_profile.json` in its folder."""
    todo = [ln for ln in links if ln.get("status") == "fetched" and ln.get("file")]
    reels: dict[str, dict] = {}
    audio: dict[str, dict | None] = {}
    creators: dict[str, Any] = {}
    for i, ln in enumerate(todo, 1):
        code = ln["code"]
        step(f"Measuring the sound of reel {i} of {len(todo)}")
        video = look_dir / ln["file"]
        try:
            try:
                cuts = look_source.measure(video)[2]
            except Exception:
                cuts = None
            reels[code] = _game("sound_design").measure_file(video, cuts=cuts)
        except Exception as e:
            step(f"Couldn't measure the sound of reel {i}: {str(e)[:120]}")
            continue
        meta = ln.get("audio")
        if meta is None and fetch_meta is not None:
            try:
                meta = fetch_meta(ln)
            except Exception:
                meta = None
        audio[code] = meta
        creators[code] = ln.get("creator")
    if not reels:
        return None
    doc = {"version": VERSION, "made": datetime.now().isoformat(timespec="seconds"), "reels": reels,
           "audio": audio, "creators": creators, "pooled": pool(list(reels.values()))}
    write_json(look_dir / PROFILE_FILE, doc)
    return doc


def read_look(look_id: str | None) -> dict | None:
    if not look_id:
        return None
    doc = read_json(styles.LIB_LOOKS / look_id / PROFILE_FILE)
    if not isinstance(doc, dict) or doc.get("version") != VERSION or not doc.get("reels"):
        return None
    return doc


def _creator(doc: dict, code: str) -> str | None:
    """The reel's creator: kept from the download, else (an original sound is named after its maker) the sound's artist."""
    audio = (doc.get("audio") or {}).get(code) or {}
    return (doc.get("creators") or {}).get(code) or (audio.get("artist") if audio.get("kind") == "original" else None)


def _rows_from_look(doc: dict) -> list[dict]:
    return [{"reel": code, "creator": _creator(doc, code), "views": None,
             "url": f"https://www.instagram.com/reel/{code}/", "audio": (doc.get("audio") or {}).get(code)}
            for code in doc["reels"]]


def look_profile(look_id: str | None) -> dict | None:
    doc = read_look(look_id)
    if not doc:
        return None
    n = len(doc["reels"])
    rows = _rows_from_look(doc)
    return {
        "source": {"kind": "look", "look": look_id, "reel_kind": None,
                   "label": f"the {n} reel{'s' if n != 1 else ''} the look was learnt from"},
        "reels": [{"id": code, "creator": _creator(doc, code), "views": None,
                   "url": f"https://www.instagram.com/reel/{code}/", "seconds": m.get("duration_s")}
                  for code, m in doc["reels"].items()],
        "pooled": doc.get("pooled") or pool(list(doc["reels"].values())),
        "tracks": tracks(rows), "notes": notes(rows),
    }


def ensure_look(look_id: str | None, step: Step = lambda s: None, fetch_meta=_fetch_audio) -> dict | None:
    """The look's sound profile, measured now when its reels are downloaded and it has none yet."""
    if not look_id:
        return None
    look_dir = styles.LIB_LOOKS / look_id
    info = read_json(look_dir / "look.json")
    links = [ln for ln in (info or {}).get("links") or []
             if ln.get("status") == "fetched" and ln.get("file")] if isinstance(info, dict) else []
    if not links:
        return None
    have = read_look(look_id)
    if not have or any(ln["code"] not in have["reels"] for ln in links):
        measure_look(look_dir, links, step, fetch_meta)
    return look_profile(look_id)


# ------------------------------------------------------------------------------------------------ the study


def _lang_ok(measured: str | None, want: str | None) -> bool:
    m = (measured or "").lower()
    if m.startswith("hin"):
        return want in ("hinglish", "hindi")
    if m.startswith("eng"):
        return want == "english"
    return False


def _saved_audio(job_dir: Path) -> dict | None:
    """The sound named by the job's newest saved Instagram media details (`instagram/*.json`, kept in git), read with
    the reel study's own `fetch.stats_from_media`; None when there are none."""
    files = sorted(Path(job_dir).glob("instagram/*.json"))
    raw = read_json(files[-1]) if files else None
    if not isinstance(raw, dict):
        return None
    try:
        return _game("fetch").stats_from_media(raw).get("audio")
    except Exception:
        return None


def study_reels(kind: dict | None, n: int = 3, runs: Path | None = None, jobs: Path | None = None) -> list[dict]:
    """The study's best reels of this format that have a sound measure, best match first."""
    runs, jobs = Path(runs or STUDY_RUNS), Path(jobs or STUDY_JOBS)
    if not kind or not kind.get("format") or not Path(runs).is_dir():
        return []
    by_reel: dict[str, dict] = {}
    if Path(jobs).is_dir():
        for jp in sorted(Path(jobs).glob("*/job.json")):
            j = read_json(jp)
            if isinstance(j, dict) and j.get("reel"):
                meta = dict(j.get("meta") or {})
                audio = _saved_audio(jp.parent)
                if audio:              # the saved media details know more (where the song starts, if it may be used)
                    meta["audio"] = {**(meta.get("audio") or {}), **{k: v for k, v in audio.items() if v is not None}}
                by_reel[j["reel"]] = meta
    rows = []
    audit = study_genres(Path(runs))
    for d in sorted(Path(runs).iterdir()):
        an, sd = read_json(d / "anatomy.json"), read_json(d / "sound_design.json")
        if not isinstance(an, dict) or not isinstance(sd, dict) or sd.get("version") != 1:
            continue
        if an.get("format") != kind["format"]:
            continue
        meta = by_reel.get(d.name)
        if meta is None:
            vault = read_json(d / "vault" / "reel.json")
            vault = vault if isinstance(vault, dict) else {}
            meta = {"views": vault.get("views"), "creator": vault.get("creator"), "url": vault.get("url")}
        rows.append({"id": d.name, "creator": meta.get("creator"), "views": meta.get("views") or 0,
                     "url": meta.get("url"), "format": an.get("format"), "production": an.get("production"),
                     "measure": sd, "audio": meta.get("audio"),
                     "_lang": _lang_ok((an.get("measured") or {}).get("language"), kind.get("language")),
                     "_genre": reel_genre(d, an, audit)})
    genre = kind.get("genre") or ""
    lead = bool(genre) and sum(r["_genre"] == genre for r in rows) >= GENRE_MIN
    rows.sort(key=lambda r: ((r["_genre"] == genre,) if lead else ())
              + (r["production"] == kind.get("production"), r["_lang"], r["views"]), reverse=True)
    for r in rows:
        r.pop("_lang")
        r.pop("_genre")
    return rows[:max(0, n)]


# The bed's *style* is the part of the measured bed that says what the music is like. The rest (levels, ducking, hit
# places) carries across genres; the style does not (a business reel's beat is not a horror story's bed).
BED_STYLE_KEYS = ("tempo_bpm", "steady_beat", "moods", "genres", "brightness_hz", "contour_db", "arc")


def _with_bed_style(pooled: dict | None, same_genre: list[dict], genre: str) -> tuple[dict | None, str]:
    """The pooled measure with its bed's style taken only from reels of the story's genre. With fewer than GENRE_MIN
    of them the style is left out (`style_from_story`: the story's own genre and mood choose the music, as they did
    before references existed). Returns the pooled measure and a plain note for the Sound step."""
    if not pooled:
        return pooled, ""
    bed = dict(pooled.get("bed") or {})
    if len(same_genre) >= GENRE_MIN:
        own = (pool([r["measure"] for r in same_genre]) or {}).get("bed") or {}
        for k in ("kind", "music_reels", *BED_STYLE_KEYS):
            bed[k] = own.get(k)
        return {**pooled, "bed": bed}, f"from {len(same_genre)} {genre} reels"
    bed.update({"kind": None, "music_reels": 0, "tempo_bpm": None, "steady_beat": None, "moods": [], "genres": [],
                "brightness_hz": None, "contour_db": [None] * 10, "arc": None, "style_from_story": True})
    n = len(same_genre)
    return ({**pooled, "bed": bed},
            f"not copied: the study has {n if n else 'no'} {genre} reel{'s' if n != 1 else ''} with a sound measure, "
            "so the music follows the story's genre and mood")


def _genre_of(reel: str, runs: Path | None) -> str:
    """A study reel's genre (anatomy, else the audit list)."""
    d = Path(runs or STUDY_RUNS) / reel
    return reel_genre(d, read_json(d / "anatomy.json") or {}, study_genres(Path(runs or STUDY_RUNS)))


def kind_profile(kind: dict | None, n: int = 3, runs: Path | None = None, jobs: Path | None = None) -> dict | None:
    got = study_reels(kind, n, runs, jobs)
    if not got:
        return None
    for r in got:
        r["genre"] = _genre_of(r["id"], runs)
    genre = kind.get("genre") or ""
    if genre and all(r["genre"] == genre for r in got):
        label = f"the reel study's {len(got)} best {genre} {kind['format']} reel{'s' if len(got) != 1 else ''}"
    else:
        label = f"the reel study's {len(got)} best {kind['format']} reel{'s' if len(got) != 1 else ''}"
    rows = [{"reel": r["id"], "creator": r["creator"], "views": r["views"], "url": r["url"], "audio": r["audio"]}
            for r in got]
    pooled = pool([r["measure"] for r in got])
    note = ""
    if genre:      # a story with a genre copies a reference's music only from reels of that genre
        pooled, note = _with_bed_style(pooled, [r for r in got if r["genre"] == genre], genre)
    return {
        "source": {"kind": "study", "look": None, "reel_kind": kind, "label": label, "bed_note": note},
        "reels": [{"id": r["id"], "creator": r["creator"], "views": r["views"], "url": r["url"],
                   "seconds": r["measure"].get("duration_s"), "genre": r["genre"]} for r in got],
        "pooled": pooled,
        "tracks": tracks(rows), "notes": notes(rows),
    }


def for_story(raw: dict, cfg: dict, step: Step = lambda s: None) -> dict | None:
    """The sound reference for a story: its look's reels, else the study's reels of its kind, else None."""
    if cfg.get("match_reference") is False:
        return None
    prof = ensure_look(raw.get("look"), step)
    if prof:
        return prof
    from reelgen.studio import stories  # lazy: the studio is not needed to import this module
    return kind_profile(stories.reel_kind(raw), int(cfg.get("match_study_reels", 3)))
