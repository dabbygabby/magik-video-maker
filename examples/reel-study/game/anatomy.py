"""Whole-reel anatomy: how one played reel is built, in a fixed shape that can be counted across many reels.

    python anatomy.py make reel-012 [--force]
    python anatomy.py all [--force]          # every played reel that has no anatomy yet (4 at a time)
    python anatomy.py show reel-012

Part of it is measured in code from the transcript and the screenshots (when speech starts, words per second,
silences, how often the picture changes); the rest is read by Opus from the timed transcript and one screenshot a
second (the hook, beats, turns, payoff, faces and text on screen, ending). Opus never sees the reel's stats, its
caption or the game's results. An anatomy is made only after a reel has been played and judged, never while its run
is sealed, so it cannot help a guess. Saved as runs/<reel>/anatomy.json (the call as runs/<reel>/anatomy_call.json).
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import claude_call  # noqa: E402
import deal  # noqa: E402
import genres  # noqa: E402

RUNS = deal.RUNS
BRIEF = HERE / "briefs" / "anatomist.md"
CALL = claude_call.ask  # tests replace it: CALL(blocks, schema) -> {"data", "seconds", "model", "cost_usd"}
VERSION = 1
MAX_ATTEMPTS = 3
SEND_WIDTH = 480         # screenshots are sent this wide
MAX_SHOTS = 120          # longer reels send every second screenshot
GAP = 0.6                # a pause between words longer than this counts as a silence
CHANGE = 22.0            # mean grey-level difference (0-255) between two screenshots a second apart that counts as a
                         # new picture (a cut, a new card); STILL marks a picture that has not moved
STILL = 4.0

FORMATS = ["list", "story", "explainer", "demo", "skit", "opinion", "news", "other"]
PRODUCTION = ["talking_head", "voiceover_broll", "screen_recording", "animation", "acted_skit", "text_only", "mixed"]
HOOK_TYPES = ["bold_claim", "question", "number_or_result", "pain_or_problem", "curiosity_gap", "contrarian",
              "story_in_motion", "direct_you", "visual_shock", "other"]
TURN_KINDS = ["but", "so", "reveal", "contrast", "escalation", "question", "twist", "other"]
DEVICES = ["open_loop", "list_counter", "promise_reminder", "pattern_interrupt", "new_visual", "reveal", "joke",
           "question_to_viewer", "cliffhanger_line", "sound_hit", "other"]
FRAMING = ["close", "medium", "wide", "screen", "graphic", "text_card", "other"]
TEXT_STYLE = ["word_captions", "sentence_captions", "headline_only", "labels", "mixed", "none"]
MUSIC = ["none", "quiet_bed", "prominent", "trending_audio", "unknown"]
VOICE = ["one_narrator", "dialogue", "voiceover_only", "no_voice"]
ENDINGS = ["payoff", "punchline", "cliffhanger", "loop_to_start", "ask", "summary", "abrupt", "other"]
ASKS = ["none", "follow", "comment", "comment_keyword", "share_send", "save", "link_in_bio", "watch_next", "other"]


class AnatomyError(Exception):
    pass


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _dump(path: Path, data) -> None:
    tmp = Path(path).with_suffix(Path(path).suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _text(s: str) -> dict:
    return {"type": "text", "text": s}


# ------------------------------------------------------------------ inputs

def _shot_t(p: Path) -> int | None:
    m = re.search(r"(?:actual_(\d+)m(\d{2})s|frame_(\d{3})s)\.jpg$", p.name)
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2)) if m.group(1) is not None else int(m.group(3))


def screenshots(run: Path) -> dict[int, Path]:
    """One screenshot per second: the judges' screenshots of what really happened (kept after the clean-up),
    or the breakdown's frames when those are gone."""
    shots: dict[int, Path] = {}
    for p in Path(run).glob("rounds/round_*/judge/actual_*.jpg"):
        t = _shot_t(p)
        if t is not None:
            shots.setdefault(t, p)
    if not shots:
        reel = _load(Path(run) / "vault" / "reel.json")
        for p in (Path(reel.get("breakdown") or "") / "frames").glob("frame_*.jpg"):
            t = _shot_t(p)
            if t is not None:
                shots[t] = p
    return dict(sorted(shots.items()))


def transcript(run: Path) -> dict:
    reel = _load(Path(run) / "vault" / "reel.json")
    path = Path(reel.get("breakdown") or "") / "transcript.json"
    if not path.exists():
        raise AnatomyError(f"{Path(run).name}: no transcript at {path}")
    return _load(path)


# ------------------------------------------------------------------ measured in code

def _grey(path: Path):
    from PIL import Image
    with Image.open(path) as im:
        return list(im.convert("L").resize((36, 64)).tobytes())


def picture_changes(shots: dict[int, Path]) -> dict:
    """How different each screenshot is from the one a second before (0-255 mean grey difference)."""
    ts = sorted(shots)
    diffs = []
    prev = None
    for t in ts:
        g = _grey(shots[t])
        if prev is not None:
            diffs.append((t, sum(abs(a - b) for a, b in zip(g, prev)) / len(g)))
        prev = g
    changes = [t for t, d in diffs if d >= CHANGE]
    longest, run_len = 0, 0
    for _, d in diffs:
        run_len = run_len + 1 if d < STILL else 0
        longest = max(longest, run_len)
    span = max(1, len(ts))
    return {"seconds": len(ts), "big_changes": len(changes), "change_seconds": changes,
            "changes_per_10s": round(10 * len(changes) / span, 2),
            "longest_still_s": longest,
            "mean_difference": round(sum(d for _, d in diffs) / len(diffs), 1) if diffs else 0.0}


def measure(tr: dict, shots: dict[int, Path]) -> dict:
    words = [w for w in tr.get("words") or [] if str(w.get("w", "")).strip()]
    dur = float(tr.get("duration") or 0.0)
    n = len(words)
    starts = [float(w["start"]) for w in words]
    thirds = []
    for i in range(3):
        a, b = dur * i / 3, dur * (i + 1) / 3
        k = sum(1 for s in starts if a <= s < b or (i == 2 and s == b))
        thirds.append(round(k / (b - a), 2) if b > a else 0.0)
    gaps = [(float(words[i]["start"]) - float(words[i - 1]["end"]), float(words[i - 1]["end"]))
            for i in range(1, n)]
    silences = [(g, t) for g, t in gaps if g > GAP]
    speakers = [w.get("speaker") for w in words if w.get("speaker")]
    switches = sum(1 for i in range(1, len(speakers)) if speakers[i] != speakers[i - 1])
    tail = dur - float(words[-1]["end"]) if words else dur
    return {
        "duration_s": round(dur, 2),
        "words": n,
        "words_per_second": round(n / dur, 2) if dur else 0.0,
        "words_per_second_by_third": thirds,
        "first_word_s": round(starts[0], 2) if words else None,
        "hook_words": " ".join(str(w["w"]) for w in words if float(w["start"]) < 3.0),
        "words_in_first_3s": sum(1 for s in starts if s < 3.0),
        "silences": len(silences),
        "longest_silence_s": round(max((g for g, _ in silences), default=0.0), 2),
        "silent_share": round(sum(g for g, _ in silences) / dur, 2) if dur else 0.0,
        "silent_tail_s": round(max(0.0, tail), 2),
        "speakers": len(set(speakers)),
        "speaker_switches": switches,
        "sound_tags": [{"t": round(float(e.get("start") or 0), 1), "tag": e.get("text")}
                       for e in tr.get("events") or []],
        "language": tr.get("language"),
        "picture": picture_changes(shots),
    }


# ------------------------------------------------------------------ read by Opus

def _s(**kw) -> dict:
    return {"type": "string", **kw}


def _e(values: list[str]) -> dict:
    return {"type": "string", "enum": list(values)}


def _obj(props: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "properties": props, "required": list(props)}


NUM = {"type": "number"}
TNUM = {"type": ["number", "null"]}


def schema() -> dict:
    return _obj({
        "format": _e(FORMATS), "format_detail": _s(), "production": _e(PRODUCTION), "genre": _e(genres.all_genres()),
        "topic": _s(), "audience": _s(),
        "hook": _obj({"said": _s(), "on_screen": _s(), "picture": _s(), "type": _e(HOOK_TYPES), "promise": _s(),
                      "promise_clear_at": NUM}),
        "first_proof": _obj({"t": TNUM, "what": _s()}),
        "beats": {"type": "array", "minItems": 1, "items": _obj({"t0": NUM, "t1": NUM, "role": _e(deal.JOBS),
                                                                  "what": _s(), "picture": _s()})},
        "turns": {"type": "array", "items": _obj({"t": NUM, "kind": _e(TURN_KINDS), "what": _s()})},
        "payoff": _obj({"t": TNUM, "what": _s()}),
        "retention_devices": {"type": "array", "items": _obj({"t": NUM, "device": _e(DEVICES), "what": _s()})},
        "frames": {"type": "array", "items": _obj({"t": {"type": "integer"}, "face": {"type": "boolean"},
                                                    "text": _s(), "framing": _e(FRAMING)})},
        "on_screen_text_style": _e(TEXT_STYLE),
        "sound": _obj({"music": _e(MUSIC), "sound_effects": _e(["yes", "no", "unknown"]), "voice": _e(VOICE),
                       "notes": _s()}),
        "ending": _obj({"type": _e(ENDINGS), "last_line": _s(), "ask": _e(ASKS), "ask_text": _s(),
                        "loops": {"type": "boolean"}}),
        "emotions": {"type": "array", "items": _s(), "minItems": 1, "maxItems": 5},
        "structure": _s(),
        "notable": {"type": "array", "items": _s(), "maxItems": 5},
    })


def render_brief() -> str:
    return BRIEF.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip() + "\n"


def _transcript_md(tr: dict) -> str:
    lines = []
    for ph in tr.get("phrases") or []:
        who = f" [{ph['speaker']}]" if ph.get("speaker") else ""
        lines.append(f"- {float(ph['start']):.1f}-{float(ph['end']):.1f}{who}: {ph['text']}")
    for e in tr.get("events") or []:
        lines.append(f"- {float(e.get('start') or 0):.1f}: (sound tag) {e.get('text')}")
    return "\n".join(lines) or "(nothing is said)"


def _measured_md(m: dict) -> str:
    p = m["picture"]
    return "\n".join([
        f"- Length: {m['duration_s']} s; {m['words']} words; {m['words_per_second']} words a second "
        f"(by thirds: {', '.join(map(str, m['words_per_second_by_third']))})",
        f"- First word at {m['first_word_s']} s; {m['words_in_first_3s']} words in the first 3 s",
        f"- Pauses over {GAP} s: {m['silences']} (longest {m['longest_silence_s']} s); "
        f"{m['speakers']} speaker(s), {m['speaker_switches']} switches",
        f"- Big picture changes between screenshots a second apart: {p['big_changes']} "
        f"(at {', '.join(str(t) + ' s' for t in p['change_seconds'][:40]) or 'none'}); "
        f"longest stretch with no visible change: {p['longest_still_s']} s"])


def _send_copies(shots: dict[int, Path], folder: Path) -> list[tuple[int, Path]]:
    from PIL import Image
    ts = sorted(shots)
    if len(ts) > MAX_SHOTS:
        ts = ts[::2]
    out = []
    for t in ts:
        dst = folder / f"shot_{t // 60}m{t % 60:02d}s.jpg"
        with Image.open(shots[t]) as im:
            im = im.convert("RGB")
            if im.width > SEND_WIDTH:
                im = im.resize((SEND_WIDTH, round(im.height * SEND_WIDTH / im.width)))
            im.save(dst, "JPEG", quality=80)
        out.append((t, dst))
    return out


def problems(data: object, duration: float, sent: list[int]) -> list[str]:
    if not isinstance(data, dict):
        return ["the answer must be an object"]
    out = []
    end = duration + 0.6
    beats = data.get("beats") or []
    if not beats:
        out.append("beats is empty")
    prev = None
    for i, b in enumerate(beats, 1):
        t0, t1 = float(b.get("t0", 0)), float(b.get("t1", 0))
        if t1 <= t0:
            out.append(f"beat {i} ends ({t1}) before it starts ({t0})")
        if t1 > end:
            out.append(f"beat {i} ends at {t1} s but the reel is {duration:.1f} s long")
        if prev is not None and abs(t0 - prev) > 1.5:
            out.append(f"beat {i} starts at {t0} s but the beat before ends at {prev} s: cover the reel without gaps")
        prev = t1
    if beats and float(beats[0].get("t0", 0)) > 1.0:
        out.append("the first beat must start at 0")
    if beats and float(beats[-1].get("t1", 0)) < duration - 2.0:
        out.append(f"the last beat ends at {beats[-1].get('t1')} s but the reel runs to {duration:.1f} s")
    got = [f.get("t") for f in data.get("frames") or []]
    if sorted(got) != sorted(sent):
        missing = sorted(set(sent) - set(got))[:10]
        extra = sorted(set(got) - set(sent))[:10]
        out.append("give exactly one frame per screenshot, with its second in t"
                   + (f"; missing {missing}" if missing else "") + (f"; not sent {extra}" if extra else ""))
    for key, label in (("turns", "turn"), ("retention_devices", "device")):
        for x in data.get(key) or []:
            if not 0 <= float(x.get("t", 0)) <= end:
                out.append(f"a {label} at {x.get('t')} s is outside the reel")
    for key in ("first_proof", "payoff"):
        t = (data.get(key) or {}).get("t")
        if t is not None and not 0 <= float(t) <= end:
            out.append(f"{key} at {t} s is outside the reel")
    pc = (data.get("hook") or {}).get("promise_clear_at")
    if pc is not None and not 0 <= float(pc) <= end:
        out.append(f"hook.promise_clear_at {pc} s is outside the reel")
    return out


def derive(read: dict, measured: dict) -> dict:
    """Numbers counted from what Opus read, comparable across reels."""
    dur = measured["duration_s"] or 1.0
    frames = read.get("frames") or []
    nf = max(1, len(frames))
    framings = [f.get("framing") for f in frames]
    beats = read.get("beats") or []
    roles: dict = {}
    for b in beats:
        roles[b["role"]] = roles.get(b["role"], 0) + 1
    payoff_t = (read.get("payoff") or {}).get("t")
    return {
        "face_share": round(sum(1 for f in frames if f.get("face")) / nf, 2),
        "face_in_first_3s": any(f.get("face") for f in frames if int(f.get("t", 99)) < 3),
        "text_share": round(sum(1 for f in frames if str(f.get("text") or "").strip()) / nf, 2),
        "text_in_first_3s": any(str(f.get("text") or "").strip() for f in frames if int(f.get("t", 99)) < 3),
        "framing_changes": sum(1 for i in range(1, len(framings)) if framings[i] != framings[i - 1]),
        "beats": len(beats),
        "beat_length_s": round(statistics.mean(float(b["t1"]) - float(b["t0"]) for b in beats), 2) if beats else None,
        "roles": roles,
        "turns": len(read.get("turns") or []),
        "turns_per_min": round(60 * len(read.get("turns") or []) / dur, 2),
        "devices_per_min": round(60 * len(read.get("retention_devices") or []) / dur, 2),
        "promise_clear_s": (read.get("hook") or {}).get("promise_clear_at"),
        "first_proof_s": (read.get("first_proof") or {}).get("t"),
        "payoff_position": round(float(payoff_t) / dur, 2) if payoff_t is not None else None,
    }


def make(reel: str, runs: Path = RUNS, force: bool = False, log=print) -> dict:
    run = Path(runs) / reel
    out_path = run / "anatomy.json"
    if out_path.exists() and not force:
        return _load(out_path)
    if deal._is_sealed(run):
        raise AnatomyError(f"{reel} is sealed (still being played): its anatomy waits until it is judged")
    if not (run / "rounds").exists() or not any(run.glob("rounds/round_*/judge/verdict_1.json")):
        raise AnatomyError(f"{reel} has not been judged yet")
    tr = transcript(run)
    shots = screenshots(run)
    if not shots:
        raise AnatomyError(f"{reel}: no screenshots left")
    measured = measure(tr, shots)
    duration = measured["duration_s"]
    with tempfile.TemporaryDirectory() as tmp:
        sent = _send_copies(shots, Path(tmp))
        blocks = [_text(render_brief()),
                  _text("## Transcript (seconds, speaker: words)\n" + _transcript_md(tr)),
                  _text("## Measured in code\n" + _measured_md(measured)),
                  _text(f"## Screenshots ({len(sent)}, one a second"
                        + (", every second one sent" if len(shots) > MAX_SHOTS else "") + ")")]
        for t, p in sent:
            blocks += [_text(f"{p.name} (t = {t}):"), {"type": "image", "path": str(p)}]
        ts = [t for t, _ in sent]
        extra: list[dict] = []
        attempts, seconds, cost = 0, 0.0, 0.0
        while True:
            attempts += 1
            res = CALL(blocks + extra, schema())
            seconds += float(res.get("seconds") or 0.0)
            cost += float(res.get("cost_usd") or 0.0)
            bad = problems(res["data"], duration, ts)
            if not bad:
                break
            if attempts >= MAX_ATTEMPTS:
                raise AnatomyError(f"{reel}: the anatomy was still wrong after {attempts} tries: " + "; ".join(bad[:4]))
            extra = [_text("Your last answer had these problems; fix them:\n" + "\n".join(f"- {p}" for p in bad))]
    read = res["data"]
    _dump(run / "anatomy_call.json", {
        "prompt_text": "\n\n".join(b["text"] for b in blocks if b["type"] == "text"),
        "images": len(sent), "answer": read, "seconds": round(seconds, 1), "model": res.get("model"),
        "cost_usd": cost, "attempts": attempts})
    an = {"reel": reel, "version": VERSION, "made": _now(), "model": res.get("model"), "seconds": round(seconds, 1),
          "cost_usd": round(cost, 4), "screenshots_sent": len(sent),
          "format": read.get("format"), "production": read.get("production"),
          "genre": read.get("genre"),
          "measured": measured, "read": read, "derived": derive(read, measured)}
    _dump(out_path, an)
    log(f"{reel}: anatomy made ({read.get('format')}, {read.get('production')}, {len(read.get('beats') or [])} beats, "
        f"{round(seconds)} s)")
    return an


def load_all(runs: Path = RUNS) -> dict[str, dict]:
    out = {}
    for p in sorted(Path(runs).glob("reel-*/anatomy.json")):
        if deal._is_sealed(p.parent):     # a reel being played is never read, whatever its folder holds
            continue
        try:
            an = _load(p)
        except (OSError, ValueError):
            continue
        if isinstance(an, dict) and isinstance(an.get("read"), dict):
            for key in ("media", "captions"):      # measured later, kept in their own files; the anatomy file is unchanged
                try:
                    an[key] = _load(p.parent / f"{key}.json")
                except (OSError, ValueError):
                    pass
            out[p.parent.name] = an
    return out


def played_reels(runs: Path = RUNS) -> list[str]:
    # runs/<reel>/rounds/round_0/judge/verdict_1.json
    return sorted(p.parents[3].name for p in Path(runs).glob("reel-*/rounds/round_0/judge/verdict_1.json")
                  if not deal._is_sealed(p.parents[3]))


def make_all(runs: Path = RUNS, force: bool = False, workers: int = 4, log=print) -> dict:
    todo = [r for r in played_reels(runs) if force or not (Path(runs) / r / "anatomy.json").exists()]
    done, failed = [], {}

    def one(r):
        try:
            make(r, runs, force=force, log=log)
            done.append(r)
        except Exception as exc:  # noqa: BLE001
            failed[r] = f"{type(exc).__name__}: {exc}"
            log(f"{r}: anatomy failed: {failed[r]}")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, todo))
    return {"made": sorted(done), "failed": failed}


# ------------------------------------------------------------------ one background run at a time

TASKS = HERE / "research"     # pid files and logs of the page's background runs


def _alive(pid) -> bool:
    import os
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, ValueError, TypeError):
        return False
    return True


def task_running(kind: str, folder: Path | None = None) -> dict | None:
    """{"pid", "started"} of a live run of `kind` (anatomy | research), or None."""
    f = Path(folder or TASKS) / f"{kind}.pid.json"
    try:
        info = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) and _alive(info.get("pid")) else None


class task_lock:  # noqa: N801
    """with task_lock("research"): ...  Raises AnatomyError when another live run holds it."""

    def __init__(self, kind: str, folder: Path | None = None):
        self.f = Path(folder or TASKS) / f"{kind}.pid.json"
        self.kind = kind

    def __enter__(self):
        import os
        other = task_running(self.kind, self.f.parent)
        if other and int(other["pid"]) != os.getpid():
            raise AnatomyError(f"a {self.kind} run is already going (pid {other['pid']})")
        self.f.parent.mkdir(parents=True, exist_ok=True)
        self.f.write_text(json.dumps({"pid": os.getpid(), "started": _now()}), encoding="utf-8")
        return self

    def __exit__(self, *exc):
        try:
            self.f.unlink()
        except FileNotFoundError:
            pass
        return False


def running() -> dict | None:
    return task_running("anatomy")


def summary_md(an: dict) -> str:
    """A compact Markdown description of one anatomy (for the research pass and the page)."""
    r, m, d = an["read"], an["measured"], an["derived"]
    h = r["hook"]
    lines = [f"### {an['reel']}: {r['format']} ({r['format_detail']}), {r['production']}, {m['duration_s']:.0f} s, "
             f"topic: {r['topic']}",
             f"- Hook ({h['type']}): said \"{h['said']}\"; on screen \"{h['on_screen']}\"; picture: {h['picture']}; "
             f"promise: {h['promise']} (clear at {h['promise_clear_at']} s); first word at {m['first_word_s']} s",
             f"- First proof: {r['first_proof']['what']} at {r['first_proof']['t']} s; payoff at "
             f"{r['payoff']['t']} s ({d['payoff_position']} of the way): {r['payoff']['what']}",
             f"- Structure: {r['structure']}",
             "- Beats: " + "; ".join(f"{b['t0']:g}-{b['t1']:g} {b['role']}: {b['what']}" for b in r["beats"]),
             "- Turns: " + ("; ".join(f"{t['t']:g} {t['kind']}: {t['what']}" for t in r["turns"]) or "none"),
             "- Retention devices: " + ("; ".join(f"{x['t']:g} {x['device']}: {x['what']}"
                                                  for x in r["retention_devices"]) or "none"),
             f"- Pace: {m['words_per_second']} words/s (by thirds {m['words_per_second_by_third']}), "
             f"{d['beats']} beats of {d['beat_length_s']} s, {d['turns_per_min']} turns/min, "
             f"{m['picture']['changes_per_10s']} big picture changes per 10 s, longest still {m['picture']['longest_still_s']} s",
             f"- Picture: face on screen {round(100 * d['face_share'])}% of seconds (in the first 3 s: "
             f"{'yes' if d['face_in_first_3s'] else 'no'}); text on screen {round(100 * d['text_share'])}% "
             f"({r['on_screen_text_style']}); {d['framing_changes']} framing changes",
             f"- Sound: music {r['sound']['music']}, effects {r['sound']['sound_effects']}, voice {r['sound']['voice']}"
             + (f"; {r['sound']['notes']}" if r['sound']['notes'] else ""),
             f"- Ending: {r['ending']['type']}; last line \"{r['ending']['last_line']}\"; ask {r['ending']['ask']}"
             + (f" (\"{r['ending']['ask_text']}\")" if r['ending']['ask_text'] else "")
             + ("; loops back to the start" if r['ending']['loops'] else ""),
             "- Emotions: " + ", ".join(r["emotions"]),
             "- Notable: " + ("; ".join(r["notable"]) or "none")]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make")
    mk.add_argument("reel")
    mk.add_argument("--force", action="store_true")
    al = sub.add_parser("all")
    al.add_argument("--force", action="store_true")
    sh = sub.add_parser("show")
    sh.add_argument("reel")
    a = ap.parse_args()
    if a.cmd == "make":
        make(a.reel, force=a.force)
    elif a.cmd == "all":
        with task_lock("anatomy"):
            print(json.dumps(make_all(force=a.force), indent=2))
    else:
        print(summary_md(_load(RUNS / a.reel / "anatomy.json")))
    if a.cmd in ("make", "all"):
        try:
            import db
            db.sync()
        except Exception as exc:  # noqa: BLE001
            print(f"(game.db not updated: {exc})")


if __name__ == "__main__":
    main()
