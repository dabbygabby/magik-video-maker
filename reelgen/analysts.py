"""Analysts (docs/analysts.md): four readers (hook, script, cta, composition) take a reel apart, grade drafts against
what they found, and feed the writer. Measured numbers come from code; every judgement comes from one model call per
kind, all in parallel. Nothing here is hard-wired to a channel or a genre."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from reelgen import templates
from reelgen.templates import ENUMS, ROOT as TEMPLATES_ROOT  # noqa: F401  (ROOT is read through `templates`)

Step = Callable[[str], None]

KINDS = ("hook", "script", "cta", "composition")
KIND_BRIEF = {
    "hook": "the first 3 seconds: the first picture, the first words, the card and the first sound, and whether they "
            "stop a thumb mid-scroll and plant a question the viewer must stay for",
    "script": "the words from the hook to the end: beats, setups and payoffs, turns, rhythm and register, and where "
              "attention would drop",
    "cta": "the ending and the ask: how the last seconds land and what makes a viewer comment, send it or follow",
    "composition": "the picture: the first frame, shot sizes and lengths, cuts, camera moves, text on screen, faces, "
                   "and how pictures and sounds land on the words",
}
FINDER_ROOT = templates.REPO / "examples" / "reel-study" / "finder"
WHY = ["own_story", "theory_or_question", "where_from", "tag_or_send", "correction", "part_2", "praise", "other"]
SIZES = ["extreme_close", "close", "medium", "wide", "insert", "text_card", "other"]
MAX_IMAGES = 7
ENVELOPE = ("kind", "subject", "whose", "summary", "findings", "recipe", "must_keep", "free_to_change", "risks",
            "lessons", "checklist", "details", "made_at", "read_by")


def analysis_dir(tid: str) -> Path:
    return templates.ROOT / tid / "analysis"


def _game(name: str):
    if str(templates.GAME) not in sys.path:
        sys.path.append(str(templates.GAME))
    import importlib
    return importlib.import_module(name)


# ------------------------------------------------------------------------------------------------ sheets


def _sheet(video: Path, out: Path, start: float, length: float, fps: float) -> None:
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(video),
                        "-vf", f"fps={fps},scale=216:-1,tile=10x3", "-frames:v", "1", "-q:v", "4", str(out)],
                       capture_output=True, text=True)
    if p.returncode != 0 or not out.is_file():
        raise RuntimeError(f"ffmpeg could not make {out.name}: {p.stderr[-300:]}")


def make_sheets(video: Path, dest: Path, duration: float, force: bool = False) -> dict:
    """sheet_hook (0-3 s at 10/s), sheet_open (0-10 s at 3/s), sheet_end (last 12 s at 2.5/s) and `seconds`: the
    one-a-second sheets (a list). Existing files are reused unless `force`."""
    video, dest = Path(video), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    out: dict = {}
    for name, start, length, fps in (("sheet_hook", 0.0, 3.0, 10), ("sheet_open", 0.0, 10.0, 3),
                                     ("sheet_end", max(0.0, duration - 12.0), 12.0, 2.5)):
        p = dest / f"{name}.jpg"
        if force or not p.is_file():
            _sheet(video, p, start, length, fps)
        out[name] = p
    sec = dest / "seconds"
    have = sorted(sec.glob("sheet_*.jpg"), key=lambda x: int(re.findall(r"\d+", x.stem)[0])) if sec.is_dir() else []
    out["seconds"] = have if have and not force else templates.sheets(video, sec)
    return out


# ------------------------------------------------------------------------------------------------ lookup


def finder_lookup(subject: str) -> dict | None:
    """The finder's numbers for a reel: a template id (yt-<id>, ig-<shortcode>) or a URL."""
    s = (subject or "").strip()
    if not s:
        return None
    key = re.sub(r"^(yt|ig)-", "", s)
    m = re.search(r"(?:shorts/|watch\?v=|youtu\.be/|/reels?/|/p/)([A-Za-z0-9_-]+)", s)
    if m:
        key = m.group(1)
    if not FINDER_ROOT.is_dir():
        return None
    for f in sorted(FINDER_ROOT.glob("*/candidates.json")):
        try:
            rows = json.loads(f.read_text(encoding="utf-8")).get("candidates") or []
        except (OSError, ValueError, AttributeError):
            continue
        for c in rows:
            url = str(c.get("url") or "")
            if c.get("video_id") == key or (key and key in url.split("?")[0].split("/")) or url == s:
                return {k: c.get(k) for k in ("views", "usual_views", "views_vs_usual", "creator_name")}
    return None


# ------------------------------------------------------------------------------------------------ measure


def _r(x, n=2):
    try:
        return round(float(x), n)
    except (TypeError, ValueError):
        return None


def _compact_sound(s: dict) -> dict:
    bed = s.get("bed") or {}
    ev = s.get("events") or []
    return {
        "bed": {k: bed.get(k) for k in ("kind", "under_voice_lu", "in_pauses_lu", "duck_db", "tempo_bpm", "steady_beat",
                                        "music_share", "arc")},
        "hits": [{"t": e.get("t"), "kind": e.get("kind"), "on": e.get("on")} for e in ev[:25]],
        "hit_summary": {k: (s.get("hits") or {}).get(k) for k in ("per_10s", "kinds", "start_hit", "on_cut_share",
                                                                    "on_line_share", "in_pause_share")},
        "risers": [{k: r.get(k) for k in ("t0", "t1", "into")} for r in (s.get("risers") or [])[:8]],
        "dropouts": [{k: d.get(k) for k in ("t0", "t1", "before")} for d in (s.get("dropouts") or [])[:8]],
        "ending": s.get("ending"),
        "speech_share": s.get("speech_share"),
    }


def _cuts_block(cuts: list[float], duration: float) -> dict:
    edges = [0.0] + [c for c in cuts if 0 < c < duration] + [duration]
    lens = [round(b - a, 2) for a, b in zip(edges, edges[1:]) if b > a]
    return {"cuts": cuts, "shot_lengths": lens, "mean_shot_s": round(sum(lens) / len(lens), 2) if lens else 0.0,
            "cuts_per_10s": round(10 * len(cuts) / duration, 2) if duration else 0.0,
            "first_cut": cuts[0] if cuts else None, "opening_cuts": sum(1 for c in cuts if c < 5)}


def _voice_block(words: list[dict], duration: float, transcript: list[dict] | None) -> dict:
    ws = [w for w in words if w.get("start") is not None]
    ws.sort(key=lambda w: w["start"])
    out: dict = {"words_per_s": round(len(ws) / duration, 2) if duration else 0.0,
                 "first_word_t": _r(ws[0]["start"]) if ws else None,
                 "last_word_t": _r(ws[-1].get("end", ws[-1]["start"])) if ws else None,
                 "pauses": [{"t": _r(a.get("end", a["start"])), "s": _r(b["start"] - a.get("end", a["start"]))}
                            for a, b in zip(ws, ws[1:]) if b["start"] - a.get("end", a["start"]) > 0.6]}
    if transcript:
        out.update(templates.measure(transcript, duration))
    return out


def _comments_block(url: str, dest: Path) -> dict | None:
    c = _game("comments").for_reel(url, dest)
    if not c:
        return None
    return {"summary": c.get("summary") or "", "asks": c.get("asks") or [], "count": c.get("count"),
            "why_counts": {k: v for k, v in (c.get("why_counts") or {}).items() if v}}


def measure(video: Path, words: list[dict], duration: float, dest_json: Path, url: str | None = None,
            force: bool = False, transcript: list[dict] | None = None) -> dict:
    dest_json = Path(dest_json)
    if dest_json.is_file() and not force:
        try:
            return json.loads(dest_json.read_text(encoding="utf-8"))
        except ValueError:
            pass
    out: dict = {"errors": {}}
    cuts: list[float] | None = None
    sd = None
    try:
        sd = _game("sound_design")
        cuts = [float(c) for c in sd.video_cuts(Path(video))]
        out["cuts"] = _cuts_block(cuts, duration)
    except Exception as exc:  # noqa: BLE001
        out["errors"]["cuts"] = str(exc)[:300]
    try:
        out["camera"] = _game("camera").measure_video(Path(video)).get("summary")
    except Exception as exc:  # noqa: BLE001
        out["errors"]["camera"] = str(exc)[:300]
    try:
        sd = sd or _game("sound_design")
        out["sound"] = _compact_sound(sd.measure_file(Path(video), words=words, cuts=cuts))
    except Exception as exc:  # noqa: BLE001
        out["errors"]["sound"] = str(exc)[:300]
    try:
        out["voice"] = _voice_block(words, duration, transcript)
    except Exception as exc:  # noqa: BLE001
        out["errors"]["voice"] = str(exc)[:300]
    if url and re.search(r"youtube\.com/shorts/|youtu\.be/|youtube\.com/watch", url):
        try:
            out["comments"] = _comments_block(url, dest_json.parent / "comments.json")
        except Exception as exc:  # noqa: BLE001
            out["errors"]["comments"] = str(exc)[:300]
    dest_json.parent.mkdir(parents=True, exist_ok=True)
    dest_json.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


# ------------------------------------------------------------------------------------------------ text


def words_text(words: list[dict], until: float = 12.0) -> str:
    rows = []
    for w in words:
        if w.get("type") not in (None, "word"):
            continue
        t = w.get("w", w.get("text"))
        if t is None or w.get("start") is None or w["start"] >= until:
            continue
        rows.append(f"{w['start']:.2f}-{w.get('end', w['start']):.2f} {t}")
    return "\n".join(rows)


def meta_text(meta: dict, lookup: dict | None) -> str:
    cap = (meta.get("caption") or meta.get("description") or "").strip()
    rows = [f"title: {meta.get('title') or ''}", f"creator: {meta.get('creator') or (lookup or {}).get('creator_name') or ''}",
            f"posted: {meta.get('posted') or ''}", f"duration: {meta.get('duration')} s"]
    views = meta.get("views") or (lookup or {}).get("views")
    rows += [f"views: {views}", f"likes: {meta.get('likes')}", f"comments: {meta.get('comments')}"]
    if lookup:
        if lookup.get("usual_views"):
            rows.append(f"the creator's usual views: {lookup['usual_views']}")
        if lookup.get("views_vs_usual"):
            rows.append(f"x usual: {lookup['views_vs_usual']}")
    if cap:
        rows.append(f"caption: {cap[:1500]}")
    return "\n".join(rows)


def _comments_text(m: dict) -> str:
    c = (m or {}).get("comments")
    if not c:
        return ""
    rows = [f"comments read: {c.get('count')}", f"summary: {c.get('summary')}"]
    if c.get("why_counts"):
        rows.append("why people wrote: " + ", ".join(f"{k} {v}" for k, v in c["why_counts"].items()))
    if c.get("asks"):
        rows.append("what viewers ask for: " + "; ".join(c["asks"]))
    return "\n".join(rows)


def measures_text(measures: dict, kind: str) -> str:
    m = measures or {}
    cuts, voice, sound, cam = m.get("cuts") or {}, m.get("voice") or {}, m.get("sound") or {}, m.get("camera")
    hits = sound.get("hits") or []
    rows: list[str] = []
    if kind == "hook":
        rows += [f"first cut: {cuts.get('first_cut')} s", f"cuts before 5 s: {cuts.get('opening_cuts')}",
                 f"first sound hit: {hits[0]['t'] if hits else None} s",
                 f"first word: {voice.get('first_word_t')} s"]
    elif kind == "script":
        rows += [f"pace: {voice.get('words_per_s')} words/s", f"words per sentence: {voice.get('sentence_words')}",
                 f"fragment share: {voice.get('fragment_share')}",
                 "pauses over 0.6 s: " + (", ".join(f"{p['t']} s ({p['s']} s)" for p in voice.get("pauses") or []) or "none")]
    elif kind == "cta":
        last = voice.get("last_word_t")
        dur = (sound.get("ending") or {}).get("voice_end_s")
        rows += [f"last word: {last} s"]
        if dur is not None:
            rows.append(f"speech ends at {dur} s; the reel runs {_r(cuts.get('shot_lengths') and sum(cuts['shot_lengths']))} s")
        rows.append(f"ending sound: {json.dumps(sound.get('ending'), ensure_ascii=False)}")
        ct = _comments_text(m)
        if ct:
            rows.append(ct)
    elif kind == "composition":
        rows += [f"cuts per 10 s: {cuts.get('cuts_per_10s')}", f"mean shot: {cuts.get('mean_shot_s')} s",
                 f"shot lengths: {cuts.get('shot_lengths')}", f"cuts before 5 s: {cuts.get('opening_cuts')}",
                 f"camera: {json.dumps(cam, ensure_ascii=False)}",
                 f"sound bed: {json.dumps(sound.get('bed'), ensure_ascii=False)}",
                 "sound hits: " + (", ".join(f"{h['t']} s {h['kind']} on {h['on']}" for h in hits) or "none")]
    if m.get("errors"):
        rows.append("not measured: " + ", ".join(m["errors"]))
    return "\n".join(rows)


# ------------------------------------------------------------------------------------------------ schemas

_obj, _list, _S, _N = templates._obj, templates._list, templates._S, templates._N
_BOOL = {"type": "boolean"}


def _enum(vals) -> dict:
    return {"type": "string", "enum": list(vals)}


_COMMON = {
    "summary": _S,
    "findings": _list(_obj({"t0": _N, "t1": _N, "what": _S, "why": _S})),
    "recipe": _list(_S), "must_keep": _list(_S), "free_to_change": _list(_S), "risks": _list(_S),
    "lessons": _list(_obj({"text": _S, "evidence": _S})),
    "checklist": _list(_obj({"id": _S, "question": _S, "weight": _N})),
}
_DETAILS = {
    "hook": _obj({"first_frame": _S, "first_words": _S, "card": _S, "first_sound": _S,
                  "moments": _list(_obj({"t": _N, "viewer_thinks": _S})), "mechanism": _S, "question_planted": _S,
                  "promise": _S, "payoff_at": {"type": ["number", "null"]}, "hook_type": _enum(ENUMS["hook_type"])}),
    "script": _obj({"beats": _list(_obj({"t0": _N, "t1": _N, "role": _enum(ENUMS["beat_role"]), "move": _S})),
                    "setups": _list(_obj({"setup_t": _N, "payoff_t": _N, "what": _S})),
                    "turns": _list(_obj({"t": _N, "how": _S})), "rhythm": _S, "register": _S,
                    "carrying_lines": _list(_obj({"t": _N, "line": _S, "why": _S})),
                    "dips": _list(_obj({"t": _N, "risk": _S, "save": _S}))}),
    "cta": _obj({"ending_type": _enum(ENUMS["ending_type"]), "ending": _S, "ask_kind": _enum(ENUMS["ask_kind"]),
                 "ask": _S, "comment_drivers": _list(_obj({"why": _enum(WHY), "share": _N, "trigger": _S})),
                 "share_trigger": _S, "loop": _S, "follow_reason": _S}),
    "composition": _obj({"shots": _list(_obj({"t0": _N, "t1": _N, "size": _enum(SIZES), "subject": _S, "move": _S})),
                         "cut_rhythm": _S, "opening": _S,
                         "text_on_screen": _list(_obj({"t0": _N, "t1": _N, "text": _S, "place": _S, "style": _S})),
                         "faces": _S, "palette": _S, "characters": _S, "sound": _S, "sync": _S}),
}
SCHEMAS = {k: _obj({**_COMMON, "details": _DETAILS[k]}) for k in KINDS}


def _times(data, duration: float, path: str = "") -> None:
    hi = duration + 1
    if isinstance(data, dict):
        for k, v in data.items():
            if k in ("t", "t0", "t1", "setup_t", "payoff_t", "payoff_at") and isinstance(v, (int, float)) \
                    and not isinstance(v, bool):
                if v < 0 or v > hi:
                    raise ValueError(f"{path}{k}={v} is outside the reel (0-{duration:.1f} s)")
            else:
                _times(v, duration, f"{path}{k}.")
    elif isinstance(data, list):
        for i, v in enumerate(data):
            _times(v, duration, f"{path}{i}.")


def _count(data: dict, key: str, lo: int, hi: int) -> None:
    """Too few items is an error; too many are trimmed to the first `hi` (in place: the asker returns this dict)
    rather than throwing away a whole careful reading over one extra bullet."""
    items = data.get(key) or []
    if len(items) < lo:
        raise ValueError(f"{key} has {len(items)} items; it needs {lo}-{hi}")
    if len(items) > hi:
        data[key] = items[:hi]


def validate(kind: str, data: dict, duration: float) -> None:
    if kind not in KINDS:
        raise ValueError(f"unknown analyst kind {kind!r}")
    for key, lo, hi in (("findings", 1, 12), ("recipe", 3, 8), ("must_keep", 2, 6), ("free_to_change", 2, 6),
                        ("risks", 1, 5), ("lessons", 2, 6), ("checklist", 4, 8)):
        _count(data, key, lo, hi)
    ids = [c.get("id") for c in data["checklist"]]
    if len(set(ids)) != len(ids) or not all(ids):
        raise ValueError("checklist ids must be unique and not empty")
    for c in data["checklist"]:
        if not isinstance(c.get("weight"), (int, float)) or not 1 <= c["weight"] <= 3:
            raise ValueError(f"checklist {c.get('id')} weight must be 1-3")
    if kind == "hook":
        _count(data.get("details") or {}, "moments", 2, 4)
    _times(data, duration)


# ------------------------------------------------------------------------------------------------ analysing


def IMAGES_FOR(kind: str, sheets: dict) -> list[Path]:
    sec = list(sheets.get("seconds") or [])
    if kind == "hook":
        imgs = [sheets["sheet_hook"], sheets["sheet_open"]]
    elif kind == "script":
        imgs = sec
    elif kind == "cta":
        imgs = [sheets["sheet_end"]] + sec[:1]
    else:
        imgs = sec + [sheets["sheet_open"]]
    return imgs[:MAX_IMAGES]


def whose_text(whose: str, meta: dict, lookup: dict | None, template_name: str = "") -> str:
    if whose == "ours":
        return ("This is OUR reel, made on the template " + (template_name or "(unnamed)") + ". Read it exactly as you "
                "would read a winner: what it really does on screen and in the ear, not what it meant to do.")
    views = meta.get("views") or (lookup or {}).get("views")
    x = (lookup or {}).get("views_vs_usual")
    worked = "This reel worked"
    if views:
        worked += f": {views:,} views" if isinstance(views, (int, float)) else f": {views} views"
        if x:
            worked += f", {x}× its creator's usual"
    return worked + ". You are taking out how it works so we can make our own on the same shape."


def _model(cfg: dict) -> str:
    return cfg.get("analyst_model") or cfg.get("model_compose") or cfg["model_default"]


def _llm(cfg: dict, log_dir: Path):
    from reelgen.llm import LLM
    return LLM(cfg, Path(log_dir))


def analyse_video(video: Path, transcript: list[dict], words: list[dict], meta: dict, dest: Path, cfg: dict,
                  kinds=KINDS, whose: str = "winner", subject: str = "", url: str | None = None,
                  template_name: str = "", step: Step = print, force: bool = False) -> dict[str, dict]:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    todo = [k for k in kinds if force or not (dest / f"{k}.json").is_file()]
    done = {k: json.loads((dest / f"{k}.json").read_text(encoding="utf-8")) for k in kinds if k not in todo}
    if not todo:
        return done
    duration = float(meta.get("duration") or templates.probe_duration(Path(video)) or 0)
    lookup = finder_lookup(subject) or (finder_lookup(url) if url else None)
    step("Making the analysts' contact sheets")
    sheets = make_sheets(video, dest, duration)
    step("Measuring the reel")
    m = measure(video, words, duration, dest / "measures.json", url=url, force=force, transcript=transcript)
    common = {"meta": meta_text({**meta, "duration": duration}, lookup), "whose": whose_text(whose, meta, lookup, template_name),
              "transcript": templates._transcript_text(transcript), "words": words_text(words)}
    llm = _llm(cfg, dest / "llm")
    failed: dict[str, str] = {}

    def run(kind: str) -> tuple[str, dict]:
        label = f"{kind.capitalize()} analyst"
        step(f"{label} reading")
        t0 = time.time()
        variables = {**common, "measures": measures_text(m, kind), "comments": _comments_text(m) if kind == "cta" else "",
                     "kind_brief": KIND_BRIEF[kind]}
        ans = llm.ask(f"analyst_{kind}", variables, schema=SCHEMAS[kind], model=_model(cfg),
                      effort=cfg.get("analyst_effort", "high"), max_tokens=16000, images=IMAGES_FOR(kind, sheets),
                      validate=lambda d: validate(kind, d, duration), retries=2)
        step(f"{label} done ({time.time() - t0:.0f} s)")
        return kind, ans

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {k: pool.submit(run, k) for k in todo}
        for k, f in futs.items():
            try:
                _, ans = f.result()
            except Exception as exc:  # noqa: BLE001
                failed[k] = str(exc)[:300]
                step(f"{k.capitalize()} analyst failed: {failed[k]}")
                continue
            env = {"kind": k, "subject": subject, "whose": whose, **{x: ans.get(x) for x in ENVELOPE[3:-2]},
                   "made_at": templates._stamp(), "read_by": _model(cfg)}
            (dest / f"{k}.json").write_text(json.dumps(env, ensure_ascii=False, indent=1), encoding="utf-8")
            done[k] = env
    if failed:
        raise RuntimeError("analysts failed: " + "; ".join(f"{k} ({v})" for k, v in failed.items()))
    return done


def analyse_template(tid: str, cfg: dict, kinds=KINDS, step: Step = print, force: bool = False) -> dict[str, dict]:
    t = templates.load(tid)
    media = templates.ROOT / tid / "media"
    meta = json.loads((media / "meta.json").read_text(encoding="utf-8")) if (media / "meta.json").is_file() else {}
    scribe = json.loads((media / "scribe.json").read_text(encoding="utf-8"))
    words = [{"w": w.get("text"), "start": w.get("start"), "end": w.get("end")}
             for w in scribe.get("words") or [] if w.get("type") == "word"]
    meta = {**meta, "duration": meta.get("duration") or t.get("duration_s")}
    return analyse_video(media / "reel.mp4", templates.transcript_from_scribe(scribe), words, meta, analysis_dir(tid),
                         cfg, kinds=kinds, whose="winner", subject=tid, url=t.get("url") or meta.get("url"),
                         template_name=t.get("name") or "", step=step, force=force)


def load(where) -> dict[str, dict]:
    d = Path(where) if isinstance(where, Path) or "/" in str(where) else analysis_dir(str(where))
    out = {}
    for k in KINDS:
        try:
            out[k] = json.loads((d / f"{k}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return out


# ------------------------------------------------------------------------------------------------ text for prompts


def _num(items) -> str:
    return "\n".join(f"{i}. {x}" for i, x in enumerate(items or [], 1))


def _bul(items) -> str:
    return "\n".join(f"- {x}" for x in items or [])


def _common_text(a: dict) -> list[str]:
    return [a.get("summary", ""), "Recipe:", _num(a.get("recipe")), "Must keep:", _bul(a.get("must_keep")),
            "Free to change:", _bul(a.get("free_to_change")), "Risks:", _bul(a.get("risks"))]


def _writer_extra(kind: str, d: dict) -> list[str]:
    if kind == "hook":
        mo = "; ".join(f"{x.get('t')} s: {x.get('viewer_thinks')}" for x in d.get("moments") or [])
        return [f"Mechanism: {d.get('mechanism')}", f"Question planted: {d.get('question_planted')}",
                f"Promise: {d.get('promise')}", f"Payoff at: {d.get('payoff_at')}", f"Moments: {mo}"]
    if kind == "script":
        return ["Beats:", _bul(f"{b.get('t0')}-{b.get('t1')} {b.get('role')}: {b.get('move')}" for b in d.get("beats") or []),
                "Setups:", _bul(f"{s.get('what')} (gap {_r(float(s.get('payoff_t', 0)) - float(s.get('setup_t', 0)), 1)} s)"
                                 for s in d.get("setups") or []),
                "Turns:", _bul(f"{t.get('t')} s: {t.get('how')}" for t in d.get("turns") or []),
                f"Rhythm: {d.get('rhythm')}", f"Register: {d.get('register')}",
                "Dips:", _bul(f"{x.get('t')} s: {x.get('risk')} -> {x.get('save')}" for x in d.get("dips") or [])]
    if kind == "cta":
        return [f"Ending: {d.get('ending_type')}: {d.get('ending')}", f"Ask: {d.get('ask_kind')}: {d.get('ask')}",
                "Comment drivers:", _bul(f"{c.get('why')} ({c.get('share')}): {c.get('trigger')}" for c in d.get("comment_drivers") or []),
                f"Share trigger: {d.get('share_trigger')}", f"Loop: {d.get('loop')}", f"Follow reason: {d.get('follow_reason')}"]
    shots = d.get("shots") or []
    by: dict[str, int] = {}
    for s in shots:
        by[s.get("size")] = by.get(s.get("size"), 0) + 1
    txt = _bul(f"{x.get('t0')}-{x.get('t1')} s, {x.get('place')}, {x.get('style')}" for x in d.get("text_on_screen") or [])
    return [f"Opening: {d.get('opening')}", f"Cut rhythm: {d.get('cut_rhythm')}",
            f"Shots: {len(shots)} ({', '.join(f'{n} {k}' for k, n in by.items())})",
            "First shots:", _bul(f"{s.get('t0')}-{s.get('t1')} {s.get('size')} {s.get('subject')}: {s.get('move')}" for s in shots[:6]),
            "Text on screen (place and style only):", txt, f"Faces: {d.get('faces')}", f"Palette: {d.get('palette')}",
            f"Characters: {d.get('characters')}", f"Sound: {d.get('sound')}", f"Sync: {d.get('sync')}"]


def writer_text(analyses: dict[str, dict]) -> str:
    out = []
    for k in KINDS:
        a = analyses.get(k)
        if not a:
            continue
        out.append("\n".join([f"### {k.capitalize()}"] + _common_text(a) + _writer_extra(k, a.get("details") or {})))
    return "\n\n".join(out)


def grader_text(a: dict) -> str:
    d = a.get("details") or {}
    rows = [f"### {a.get('kind', '').capitalize()} (reel {a.get('subject')}, {a.get('whose')})"] + _common_text(a)
    rows += _writer_extra(a.get("kind", ""), d)
    if a.get("kind") == "hook":
        rows += [f"First frame: {d.get('first_frame')}",
                 f"First words (quoted for comparison only: a draft must not reuse them): {d.get('first_words')}",
                 f"Card (quoted for comparison only: a draft must not reuse it): {d.get('card')}"]
    if a.get("kind") == "script":
        rows += ["Carrying lines (quoted for comparison only: a draft must not reuse them):",
                 _bul(f"{c.get('t')} s: {c.get('line')} ({c.get('why')})" for c in d.get("carrying_lines") or [])]
    if a.get("kind") == "composition":
        rows += ["Text on screen (quoted for comparison only: a draft must not reuse it):",
                 _bul(f"{x.get('t0')}-{x.get('t1')} s: {x.get('text')}" for x in d.get("text_on_screen") or [])]
    rows += ["Checklist:"] + [f"- [{c['id']}] (weight {c.get('weight')}) {c.get('question')}" for c in a.get("checklist") or []]
    return "\n".join(rows)


def reader_text(analyses: dict[str, dict]) -> str:
    out = []
    for k in KINDS:
        a = analyses.get(k)
        if a:
            out.append("\n".join([f"{k.capitalize()}: {a.get('summary')}", "Recipe:", _num(a.get("recipe")),
                                  "Must keep:", _bul(a.get("must_keep"))]))
    return "\n\n".join(out)


# ------------------------------------------------------------------------------------------------ grading

GRADE_SCHEMA = _obj({
    "score": _N,
    "checks": _list(_obj({"id": _S, "pass": _BOOL, "note": _S})),
    "fixes": _list(_obj({"where": _S, "problem": _S, "fix": _S})),
    "verdict": _S,
    "copied": _list(_S),     # lines, names or phrases taken from the winning reel
})


def grade(kind: str, draft: str, analyses: dict[str, dict], learnings_text: str, story_text: str, length_text: str,
          cfg: dict, log_dir: Path) -> dict | None:
    """One analyst grades a draft against the reel it copies, the pooled lessons and, ranked last, a teacher's methods
    in force for the story (`K:` checks, reelgen/craft.py), which never count in the score."""
    from reelgen import craft
    a = analyses.get(kind)
    if not a:
        return None
    ids = {c["id"] for c in a.get("checklist") or []} | craft.ids(kind, cfg)

    def check(d: dict) -> None:
        if not 0 <= d.get("score", -1) <= 10:
            raise ValueError("score must be 0-10")
        if not d.get("checks"):
            raise ValueError("checks must not be empty")
        for c in d["checks"]:
            cid = str(c.get("id"))
            if cid not in ids and not cid.startswith("L:"):
                raise ValueError(f"check id {cid!r} is not on the checklist ({', '.join(sorted(ids))}), an L: lesson or "
                                 "a K: method listed above")

    res = _llm(cfg, log_dir).ask("analyst_grade", {
        "kind": kind, "kind_brief": KIND_BRIEF[kind], "analysis": grader_text(a),
        "learnings": learnings_text or "(no pooled lessons yet)", "craft": craft.grader_text(kind, cfg),
        "story": story_text, "draft": draft, "length": length_text}, schema=GRADE_SCHEMA, model=_model(cfg), effort=cfg.get("analyst_grade_effort", "medium"),
        max_tokens=12000, validate=check, retries=2)
    return {**res, "kind": kind}


def grade_all(drafts: dict[str, str], analyses: dict[str, dict], learnings_by_kind: dict[str, str], story_text: str,
              length_text: str, cfg: dict, log_dir: Path) -> dict[str, dict]:
    kinds = [k for k in drafts if k in analyses]
    if not kinds:
        return {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {k: pool.submit(grade, k, drafts[k], analyses, (learnings_by_kind or {}).get(k, ""), story_text,
                               length_text, cfg, log_dir) for k in kinds}
        return {k: f.result() for k, f in futs.items()}


def passed(grades: dict[str, dict], cfg: dict) -> bool:
    bar = cfg.get("analyst_pass", 7)
    return all((g or {}).get("score", 0) >= bar for g in (grades or {}).values())


def mean_score(grades: dict[str, dict]) -> float | None:
    s = [g["score"] for g in (grades or {}).values() if g]
    return round(sum(s) / len(s), 2) if s else None


def notes_text(grades: dict[str, dict]) -> str:
    out = []
    for k, g in sorted((grades or {}).items(), key=lambda kv: kv[1].get("score", 0)):
        rows = [f"### {k.capitalize()} analyst: {g.get('score'):g}/10 — {g.get('verdict', '')}"]
        rows += [f"- {f.get('where')}: {f.get('problem')} → {f.get('fix')}" for f in g.get("fixes") or []]
        rows += [f"- failed check [{c.get('id')}]: {c.get('note')}" for c in g.get("checks") or [] if not c.get("pass")]
        out.append("\n".join(rows))
    return "\n\n".join(out)


# ------------------------------------------------------------------------------------------------ our own reel


def read_back(story: str, cfg: dict, step: Step = print, force: bool = False) -> dict[str, dict]:
    """The analysts read our own rendered reel (`work/<story>-p1/<story>-p1.mp4`) the way they read a winner, into
    `<job>/analysis/` (whose = "ours"), so what we made can be compared with what we copied the skeleton of."""
    from reelgen.job import WORK
    job = f"{story}-p1"
    jd = WORK / job
    video = jd / f"{job}.mp4"
    if not video.is_file():
        raise FileNotFoundError(f"no rendered reel for {story}: {video}")
    wj = json.loads((jd / "words.json").read_text(encoding="utf-8"))
    words = [{"w": w.get("w"), "start": w.get("start"), "end": w.get("end")} for w in wj.get("words") or []]
    sents = wj.get("sentences") or []
    transcript = [{"t": float(x.get("start", 0)), "speaker": x.get("speaker") or "narrator", "text": x.get("text", "")}
                  for x in sents] or [{"t": words[0]["start"] if words else 0.0, "speaker": "narrator",
                                       "text": " ".join(str(w["w"]) for w in words)}]
    sj = WORK / story / "story.json"
    raw = json.loads(sj.read_text(encoding="utf-8")) if sj.is_file() else {}
    script = {}
    if (WORK / story / "script.json").is_file():
        script = json.loads((WORK / story / "script.json").read_text(encoding="utf-8"))
    tid = (script.get("room") or {}).get("template") or ""
    name = ""
    if tid:
        try:
            name = templates.load(tid).get("name") or ""
        except KeyError:
            name = ""
    meta = {"title": raw.get("title") or script.get("title") or story,
            "duration": wj.get("duration") or (words[-1]["end"] if words else None),
            "length_s": raw.get("length_s")}
    return analyse_video(video, transcript, words, meta, jd / "analysis", cfg, whose="ours", subject=job,
                         template_name=name, step=step, force=force)
