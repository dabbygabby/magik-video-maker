"""Templates (decision 0048, docs/templates.md): a winning reel read once into a skeleton a story is written on.

`library/templates/<id>/template.json` plus the downloaded reel and its reading in `media/`. Measured fields
(pace, sentence length, fragments) come from code; the skeleton comes from one vision call."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable

from reelgen.config import ROOT as REPO

ROOT = REPO / "library" / "templates"
GAME = REPO / "examples" / "reel-study" / "game"
SCRIBE_URL = "https://api.elevenlabs.io/v1/speech-to-text"
Step = Callable[[str], None]

ENUMS = {
    "told_by": ["narrator", "first_person", "dialogue", "text_only"],
    "hook_type": ["rule", "belief", "impossible_fact", "premise", "threat", "question", "summary", "scene"],
    "beat_role": ["hook", "setup", "want", "rules", "backstory", "escalation", "loop", "climax", "twist", "ask", "end"],
    "ending_type": ["hook_turned", "cliffhanger", "reveal", "vote", "open_question", "loop"],
    "ask_kind": ["none", "send_text_after", "spoken_vote", "text_vote", "spoken_follow", "spoken_send"],
    "device": ["hud_counter", "labels", "keyword_colour", "sfx_words", "part_label", "split_vote",
               "handwritten_text", "title_card", "subtitles", "other"],
}
TOLD_BY_WORDS = {
    "narrator": "a narrator tells it about someone else",
    "first_person": "the hero tells it in the first person",
    "dialogue": "characters talk to each other",
    "text_only": "no voice, only text on screen",
}
PATCHABLE = ("name", "channels", "notes")
CARRY = ("own", "from_post")        # an own template (one of our winners, docs/kallaway-methods.md phase 5) stays one


# ------------------------------------------------------------------------------------------------ store


def _dir(tid: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", tid or ""):
        raise KeyError(tid)
    return ROOT / tid


def load(tid: str) -> dict:
    try:
        return json.loads((_dir(tid) / "template.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise KeyError(tid) from exc


def save(tid: str, data: dict) -> None:
    d = _dir(tid)
    d.mkdir(parents=True, exist_ok=True)
    (d / "template.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def delete(tid: str) -> None:
    d = _dir(tid)
    if d.is_dir():
        shutil.rmtree(d)


def update(tid: str, patch: dict) -> dict:
    t = load(tid)
    for k, v in patch.items():
        if k not in PATCHABLE:
            continue
        if k == "channels":
            if not isinstance(v, list) or not all(isinstance(c, str) for c in v):
                raise ValueError("channels must be a list of channel ids")
        elif not isinstance(v, str):
            raise ValueError(f"{k} must be text")
        t[k] = v
    save(tid, t)
    return t


def list_templates(channel: str | None = None, genre: str | None = None) -> list[dict]:
    out = []
    if ROOT.is_dir():
        for p in ROOT.glob("*/template.json"):
            try:
                t = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if channel and channel not in (t.get("channels") or []):
                continue
            if genre and t.get("genre") != genre:
                continue
            out.append({k: v for k, v in t.items() if k != "transcript"})
    out.sort(key=lambda t: t.get("made_at") or "", reverse=True)
    return out


def is_read(t: dict) -> bool:
    """Whether a template has been read into a skeleton (a reel still downloading or being read is only a stub)."""
    return bool(t.get("told_by") and t.get("beats") and (t.get("hook") or {}).get("type"))


def for_story(channel: str | None, genre: str | None, loop_filter: bool = True, cfg: dict | None = None) -> list[dict]:
    """The templates a story can be written on: the channel's, else the genre's; only read ones, never text-only
    (our reels are voiced); without the ones the loop rests (`loop_filter`)."""
    rows = [t for t in list_templates(channel=channel) if is_read(t)] if channel else []
    if not rows and genre:
        rows = [t for t in list_templates(genre=genre) if is_read(t)]
    rows = [t for t in rows if t.get("told_by") != "text_only"]
    if not loop_filter:
        return rows
    # the loop (reelgen/loop.py): a resting template and an own winner whose remake isn't due are left out; when
    # every template rests, the resting ones stay (an own winner never comes early)
    from reelgen import loop
    free = loop.available(rows, cfg)
    return free or [t for t in rows if not t.get("own")]


# ------------------------------------------------------------------------------------------------ measure


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[.?!।…]+", text or "") if s.strip()]


def _nwords(text: str) -> int:
    return len(text.split())


def measure(transcript: list[dict], duration_s: float) -> dict:
    lines = [ln for ln in transcript if ln.get("speaker") != "sound"]
    total = sum(_nwords(ln.get("text", "")) for ln in lines)
    sents = [_nwords(s) for ln in lines for s in _sentences(ln.get("text", ""))]
    sents = [n for n in sents if n]
    return {
        "pace_wps": round(total / duration_s, 2) if duration_s else 0.0,
        "sentence_words": round(sum(sents) / len(sents), 1) if sents else 0.0,
        "fragment_share": round(sum(1 for n in sents if n <= 3) / len(sents), 2) if sents else 0.0,
    }


def transcript_from_scribe(scribe: dict) -> list[dict]:
    lines: list[dict] = []
    cur: list[dict] = []

    def flush() -> None:
        if cur:
            text = " ".join(w["text"].strip() for w in cur).strip()
            if text:
                lines.append({"t": round(float(cur[0]["start"]), 2), "speaker": "narrator", "text": text})
            cur.clear()

    for w in scribe.get("words", []):
        txt = (w.get("text") or "").strip()
        if w.get("type") == "audio_event":
            flush()
            if txt:
                lines.append({"t": round(float(w.get("start") or 0), 2), "speaker": "sound", "text": txt})
            continue
        if w.get("type") not in (None, "word") or not txt or w.get("start") is None:
            continue
        if cur and float(w["start"]) - float(cur[-1].get("end", cur[-1]["start"])) > 0.8:
            flush()
        cur.append({**w, "text": txt})
        if re.search(r"[.?!।…][\"')\]]*$", txt) or len(cur) >= 20:
            flush()
    flush()
    return lines


# ------------------------------------------------------------------------------------------------ media


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True)


def probe_duration(video: Path) -> float | None:
    p = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)])
    try:
        return round(float(p.stdout.strip()), 2)
    except ValueError:
        return None


def sheets(video: Path, dest: Path) -> list[Path]:
    """Contact sheets (10 x 3 frames of 200 px, one a second; one every 2 s for reels over 180 s)."""
    dest.mkdir(parents=True, exist_ok=True)
    for old in dest.glob("sheet_*.jpg"):
        old.unlink()
    dur = probe_duration(video) or 0
    fps = "1/2" if dur > 180 else "1"
    p = _run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale=200:-1,tile=10x3",
              "-q:v", "4", str(dest / "sheet_%d.jpg")])
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg could not make contact sheets: {p.stderr[-300:]}")
    return sorted(dest.glob("sheet_*.jpg"), key=lambda x: int(re.findall(r"\d+", x.stem)[0]))[:6]


def transcribe(video: Path, dest: Path) -> dict:
    """ElevenLabs Scribe with audio events, language detected; raw answer kept as `dest`."""
    import os
    import urllib.error
    import urllib.request
    from reelgen.config import load_env
    from reelgen.stages.s3_words import _multipart
    load_env()
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set (add it to .env)")
    audio = dest.parent / "audio.m4a"
    p = _run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
              "-c:a", "aac", "-b:a", "64k", str(audio)])
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg could not extract the audio: {p.stderr[-300:]}")
    body, ctype = _multipart({"model_id": "scribe_v2", "timestamps_granularity": "word",
                              "tag_audio_events": "true", "diarize": "false"}, "file", audio, "audio/mp4")
    req = urllib.request.Request(SCRIBE_URL, data=body, method="POST",
                                 headers={"xi-api-key": key, "Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            res = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"ElevenLabs speech-to-text failed: HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"can't reach ElevenLabs: {e.reason}") from e
    dest.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    audio.unlink(missing_ok=True)
    return res


# ------------------------------------------------------------------------------------------------ reading


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_S = {"type": "string"}
_N = {"type": "number"}


def _list(item: dict) -> dict:
    return {"type": "array", "items": item}


READ_SCHEMA = _obj({
    "name": _S,
    "told_by": {"type": "string", "enum": ENUMS["told_by"]},
    "premise": _S,
    "hook": _obj({"type": {"type": "string", "enum": ENUMS["hook_type"]}, "shape": _S, "first_picture": _S, "card": _S}),
    "want": _S,
    "beats": _list(_obj({"t0": _N, "t1": _N, "role": {"type": "string", "enum": ENUMS["beat_role"]},
                         "shape": _S, "on_screen": _S})),
    "open_loops": _list(_S),
    "climax": _S,
    "ending": _obj({"type": {"type": "string", "enum": ENUMS["ending_type"]}, "shape": _S}),
    "ask": _obj({"kind": {"type": "string", "enum": ENUMS["ask_kind"]}, "shape": _S, "text": _S}),
    "on_screen": _list(_obj({"device": {"type": "string", "enum": ENUMS["device"]}, "use": _S})),
    "humour": _S,
    "look": _S,
    "why_it_works": _list(_S),
    "lessons": _list(_S),
    "speakers": _list(_obj({"label": _S, "who": _S})),
})


def validate_read(data: dict, duration: float) -> None:
    problems: list[str] = []
    beats = data.get("beats") or []
    if len(beats) < 4:
        problems.append("need at least 4 beats")
    prev_end = None
    for i, b in enumerate(beats, 1):
        t0, t1 = b.get("t0"), b.get("t1")
        if not isinstance(t0, (int, float)) or not isinstance(t1, (int, float)):
            problems.append(f"beat {i}: t0 and t1 must be numbers")
            continue
        if t0 >= t1:
            problems.append(f"beat {i}: t0 must be before t1")
        if t0 < 0 or t1 > duration + 1:
            problems.append(f"beat {i}: times must be inside 0-{duration:.0f} s")
        if prev_end is not None and t0 < prev_end - 1e-6:
            problems.append(f"beat {i}: beats must be sorted and not overlap")
        prev_end = t1
    if beats and beats[0].get("role") != "hook":
        problems.append("the first beat's role must be hook")
    if len(data.get("lessons") or []) < 3:
        problems.append("need at least 3 lessons")
    if problems:
        raise ValueError("\n".join(problems))


def _language(transcript: list[dict]) -> str:
    text = " ".join(ln["text"] for ln in transcript if ln.get("speaker") != "sound")
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "hinglish"
    dev = sum(1 for c in letters if "ऀ" <= c <= "ॿ") / len(letters)
    if dev > 0.5:
        return "hindi"
    words = re.findall(r"[a-z']+", text.lower())
    if not words:
        return "hinglish"
    hi = {"hai", "hain", "nahi", "nahin", "kya", "ki", "ko", "ke", "ka", "se", "aur", "toh", "to", "tha", "thi", "the",
          "mein", "main", "mai", "ek", "bhi", "kuch", "koi", "yeh", "ye", "woh", "wo", "par", "lekin", "kar", "raha",
          "rahi", "gaya", "gayi", "mat", "tum", "hum", "ab", "jab", "tab", "phir", "bhai", "ghar", "raat"}
    share = sum(1 for w in words if w in hi) / len(words)
    return "hinglish" if dev > 0.1 or share > 0.08 else "english"


def _genre(channels: list[str]) -> str:
    for cid in channels or []:
        try:
            from reelgen import channels as ch
            g = ch.get_channel(cid).get("genre")
            if g:
                return g
        except Exception:
            continue
    return "other"


def _meta_block(meta: dict, duration: float | None) -> str:
    cap = (meta.get("caption") or meta.get("description") or "").strip()
    return "\n".join([f"account: {meta.get('creator') or ''}", f"posted: {meta.get('posted') or ''}",
                      f"duration: {duration} s", f"likes: {meta.get('likes')}", f"comments: {meta.get('comments')}",
                      f"caption: {cap[:1500]}"])


def _enums_text() -> str:
    return "\n".join(f"{k}: {' | '.join(v)}" for k, v in ENUMS.items())


def _transcript_text(transcript: list[dict]) -> str:
    return "\n".join(f"[{ln['t']:.1f}] {ln['speaker']}: {ln['text']}" for ln in transcript)


def _stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _analyses_text(tid: str, cfg: dict) -> str:
    """What the four analysts found, for the skeleton reader ("(not analysed)" when off or never analysed)."""
    if cfg.get("analysts_on", True):
        from reelgen import analysts
        found = analysts.load(tid)
        if found:
            return analysts.reader_text(found)
    return "(not analysed)"


def _merge_learnings(tid: str, t: dict, cfg: dict, channels: list[str], step: Step) -> None:
    from reelgen import analysts, learnings
    found = analysts.load(tid)
    if not found:
        return
    lookup = analysts.finder_lookup(tid) or {}
    st = t.get("stats") or {}
    info = {"views": lookup.get("views") if lookup.get("views") is not None else st.get("views"),
            "x_usual": lookup.get("views_vs_usual")}
    step("Pooling the lessons")
    res = learnings.merge(t.get("genre") or "", tid, found, cfg, channel=channels[0] if channels else None,
                          info=info, step=step)
    step(f"Learnings: {res}")


def analyse(tid: str, cfg: dict, step: Step = print, force: bool = False, kinds=None) -> dict:
    """Analyse an existing template: the analysts read it, the skeleton is read again with their findings, and the
    lessons join the genre's pool."""
    from reelgen import analysts
    t = load(tid)
    try:
        analysts.analyse_template(tid, cfg, kinds=tuple(kinds) if kinds else analysts.KINDS, step=step, force=force)
    except Exception as e:  # noqa: BLE001
        step(f"Analysts failed: {e}")
    t = read(tid, cfg, step)
    try:
        _merge_learnings(tid, t, cfg, t.get("channels") or [], step)
    except Exception as e:  # noqa: BLE001
        step(f"Pooling the lessons failed: {e}")
    return t


def read(tid: str, cfg: dict, step: Step = print) -> dict:
    from reelgen.llm import LLM
    d = _dir(tid)
    media = d / "media"
    try:
        old = load(tid)
    except KeyError:
        old = {}
    meta = {}
    if (media / "meta.json").is_file():
        meta = json.loads((media / "meta.json").read_text(encoding="utf-8"))
    scribe = json.loads((media / "scribe.json").read_text(encoding="utf-8"))
    transcript = transcript_from_scribe(scribe)
    duration = meta.get("duration") or old.get("duration_s")
    if not duration and (media / "reel.mp4").is_file():
        duration = probe_duration(media / "reel.mp4")
    duration = float(duration or scribe.get("audio_duration_secs") or 0)
    step("Making contact sheets")
    imgs = sheets(media / "reel.mp4", media) if (media / "reel.mp4").is_file() else sheets(media / "reel.mp4", media)
    model = cfg.get("template_read_model") or cfg.get("model_compose") or cfg["model_default"]
    step("Reading the reel's skeleton")
    variables = {"meta": _meta_block(meta, duration), "transcript": _transcript_text(transcript),
                 "enums": _enums_text(), "analyses": _analyses_text(tid, cfg)}
    ans = LLM(cfg, d / "llm").ask("template_read", variables, schema=READ_SCHEMA, model=model, effort="high",
                                  max_tokens=16000, images=imgs,
                                  validate=lambda x: validate_read(x, duration), retries=2)
    mapping = {s.get("label"): s.get("who") for s in ans.get("speakers") or [] if s.get("label") and s.get("who")}
    if mapping:
        for ln in transcript:
            ln["speaker"] = mapping.get(ln["speaker"], ln["speaker"])
    channels = old.get("channels") or []
    t = {
        "id": tid,
        "url": old.get("url") or meta.get("url") or "",
        "name": old.get("name") or ans["name"],
        "account": meta.get("creator") or old.get("account") or "",
        "posted": meta.get("posted") or old.get("posted"),
        "duration_s": round(duration, 2),
        "stats": old.get("stats") or {"likes": meta.get("likes"), "comments": meta.get("comments"),
                                      "views": meta.get("views")},
        "channels": channels,
        "genre": _genre(channels),
        "language": _language(transcript),
        "told_by": ans["told_by"],
        **measure(transcript, duration),
        **{k: ans[k] for k in ("premise", "hook", "want", "beats", "open_loops", "climax", "ending", "ask",
                               "on_screen", "humour", "look", "why_it_works", "lessons")},
        "transcript": transcript,
        "made_at": _stamp(),
        "read_by": model,
        "notes": old.get("notes", ""),
        **{k: old[k] for k in CARRY if k in old},
    }
    save(tid, t)
    return t


reread = read


def add(url: str, channels: list[str], cfg: dict, step: Step = print, own: dict | None = None) -> dict:
    """Read a reel into a template. `own`: one of our own posts that broke out (where it came from and its numbers,
    reelgen/loop.py), saved as `own: true` + `from_post`."""
    import sys
    if str(GAME) not in sys.path:
        sys.path.append(str(GAME))
    import importlib
    fetch = importlib.import_module("fetch")
    found = fetch.find_links(url or "")
    if not found:
        raise ValueError(f"Not an Instagram reel or YouTube Short link: {(url or '')[:80]}")
    canon, code = found[0]
    tid = code if code.startswith(("ig-", "yt-")) else f"ig-{code}"
    d = _dir(tid)
    media = d / "media"
    media.mkdir(parents=True, exist_ok=True)
    reel = media / "reel.mp4"
    meta: dict
    if reel.is_file() and (media / "meta.json").is_file():
        meta = json.loads((media / "meta.json").read_text(encoding="utf-8"))
    else:
        step("Downloading the reel")
        try:
            res = fetch.fetch_reel(canon, code if code.startswith("yt-") else code, media)
        except fetch.FetchError as exc:
            raise RuntimeError(str(exc)) from exc
        meta = res["meta"]
        got = res.get("file")
        if got and Path(got).is_file() and Path(got) != reel:
            shutil.move(str(got), str(reel))
        (media / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    if not meta.get("duration"):
        meta["duration"] = probe_duration(reel)
        (media / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    if not (media / "scribe.json").is_file():
        step("Transcribing")
        transcribe(reel, media / "scribe.json")
    posted = (meta.get("posted") or "")[:10] or None
    prior = {"id": tid, "url": canon, "name": "", "account": meta.get("creator") or "", "posted": posted,
             "stats": {"likes": meta.get("likes"), "comments": meta.get("comments"), "views": meta.get("views")},
             "channels": list(channels), "notes": ""}
    try:
        keep = load(tid)
        prior["name"] = keep.get("name", "")
        prior["notes"] = keep.get("notes", "")
        prior["channels"] = sorted(set(keep.get("channels") or []) | set(channels))
        prior.update({k: keep[k] for k in CARRY if k in keep})
    except KeyError:
        pass
    if own:
        prior.update(own=True, from_post=dict(own))
    save(tid, prior)
    if not cfg.get("analysts_on", True):
        return read(tid, cfg, step)
    from reelgen import analysts
    try:
        analysts.analyse_template(tid, cfg, step=step)
    except Exception as e:  # noqa: BLE001
        step(f"Analysts failed: {e}")
    t = read(tid, cfg, step)
    try:
        _merge_learnings(tid, t, cfg, list(channels), step)
    except Exception as e:  # noqa: BLE001
        step(f"Pooling the lessons failed: {e}")
    return t


# ------------------------------------------------------------------------------------------------ text


def skeleton_text(t: dict, words: bool = False) -> str:
    """The template as Claude reads it. Without `words` (the takes and the writer) only its shape: no pictures, no
    on-screen text, no ask wording, no open-loop questions, jokes or reasons that quote the reel, because a writer
    shown those reused them (26 Nov 2026: the dogs falling silent, the hand over the mouth, "nani kehti thi"). With
    `words` (the judge, who checks for copying) everything, with every line it says."""
    st = t.get("stats") or {}
    hook, end, ask = t.get("hook") or {}, t.get("ending") or {}, t.get("ask") or {}
    L = [f"Template: {t.get('name') or t.get('id')}",
         f"Account: {t.get('account')}  (likes {st.get('likes')}, comments {st.get('comments')}, views {st.get('views')})",
         f"Length: {t.get('duration_s')} s, language: {t.get('language')}",
         f"Told by: {t.get('told_by')} ({TOLD_BY_WORDS.get(t.get('told_by'), '')})",
         f"Pace: {t.get('pace_wps')} words a second; {t.get('sentence_words')} words a sentence on average; "
         f"{round((t.get('fragment_share') or 0) * 100)}% of sentences are 1-3 words",
         f"Premise: {t.get('premise')}"]
    if words:
        L.append(f"Hook ({hook.get('type')}): {hook.get('shape')}. First picture: {hook.get('first_picture')}. "
                 f"Card: {hook.get('card') or 'none'}")
    else:
        L.append(f"Hook ({hook.get('type')}): {hook.get('shape')}" + (" It shows a card of words over the opening."
                                                                       if hook.get("card") else ""))
    L += [f"The hero wants: {t.get('want')}", "Beats:"]
    for b in t.get("beats") or []:
        seen = f" (on screen: {b.get('on_screen') or '-'})" if words else ""
        L.append(f"- {b['t0']:g}-{b['t1']:g} s [{b['role']}] {b['shape']}{seen}")
    if t.get("open_loops"):
        L.append("Open loops: " + ("; ".join(t["open_loops"]) if words else
                                   f"it raises {len(t['open_loops'])} questions and leaves them open for a while; "
                                   "some are never answered"))
    L.append(f"Climax: {t.get('climax')}")
    L.append(f"Ending ({end.get('type')}): {end.get('shape')}")
    L.append(f"Ask ({ask.get('kind')}): {ask.get('shape')}" + (f" Text: {ask['text']}" if words and ask.get("text") else ""))
    if words and t.get("on_screen"):
        L.append("On-screen devices:")
        L += [f"- {o['device']}: {o['use']}" for o in t["on_screen"]]
    if t.get("humour"):
        L.append(f"Humour: {t['humour']}" if words else "Humour: it is light and funny in places (its own jokes are not yours)")
    if words and t.get("why_it_works"):
        L.append("Why it works:")
        L += [f"- {x}" for x in t["why_it_works"]]
    if t.get("lessons"):
        L.append("Lessons:")
        L += [f"- {x}" for x in t["lessons"]]
    if words:
        L += ["", "Every line it says:"]
        L += [f"[{ln['t']:g}] {ln['speaker']}: {ln['text']}" for ln in t.get("transcript") or []]
    return "\n".join(L)
