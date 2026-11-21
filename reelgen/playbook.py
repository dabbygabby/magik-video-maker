"""The playbook: what winning reels do, learnt in the reel-study experiment (examples/reel-study), reviewed on the
studio's Script improvements page and published as versioned data in rules/playbook/v<N>.json (decision 0019).

- `fetch` runs the experiment's own export (`examples/reel-study/game/playbook.py export`): proven rules, patterns,
  confirmed beliefs, numbers (per format and per language), techniques and hypotheses, each with its evidence.
- A published version holds the items the creator switched on, with Claude's suggested mark and reason.
- `prompt_text` turns the published version into the `{{playbook}}` section of the script and hooks prompts, in the
  story's language (pace numbers only from reels in that language); ReelGen's own rules win where they clash.
- `checks` measures a part against the published numbers (first proof, pace, turns a minute, where the payoff lands);
  the Retention step shows them as advice next to its own rules, never as automatic fixes.
- The picture lessons go to the storyboard planner too (`prompt_text(step="storyboard")`). `picture_checks` measures a
  part against the picture numbers: faces from the plan (Storyboard step), picture changes and still stretches on the
  animation's frames, the way the reel study measures a reel (`frame_changes`, Animation step). Advice only.
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from reelgen.config import ROOT

SOURCE = ROOT / "examples" / "reel-study" / "game"
PUBLISHED = ROOT / "rules" / "playbook"
KINDS = ("proven", "pattern", "confirmed", "number", "technique", "hypothesis")
MARKS = ("fits", "covered", "not_applicable", "clashes")
LANGUAGES = ("english", "hinglish", "hindi")
CHECKED = ("N03", "N04", "N06", "N11")   # the numbers a script part can be measured on before it is voiced
HOOK_ASPECTS = ("hook", "promise_proof", "ending_ask")
HOOK_NUMBERS = ("N01", "N02", "N03")
PICTURE_ASPECTS = ("visuals", "on_screen_text")
PICTURE_NUMBERS = ("N07", "N08", "N09")   # measured on the picture (`picture_checks`)
CHANGE, STILL = 22.0, 4.0   # the reel study's thresholds (anatomy.py): a big change, and a still second


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------ the experiment's export

def fetch(source: Path | None = None, timeout: int = 120) -> dict:
    """The experiment's current playbook, exported as one JSON (it reads its own files; nothing is copied by hand)."""
    folder = Path(source or SOURCE)
    script = folder / "playbook.py"
    if not script.exists():
        raise ValueError(f"no reel-study playbook at {folder}")
    p = subprocess.run([sys.executable, str(script), "export"], cwd=folder, capture_output=True, text=True,
                       timeout=timeout)
    if p.returncode != 0:
        raise ValueError("the reel-study export failed: " + (p.stderr or p.stdout)[-400:])
    data = json.loads(p.stdout)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("the reel-study export has no items")
    return data


# ------------------------------------------------------------------------------------------ published versions

def _pub_dir(pub_dir: Path | None) -> Path:
    return Path(pub_dir or PUBLISHED)


def versions(pub_dir: Path | None = None) -> list[dict]:
    """Every published version, newest first: {version, published_at, note, items_on, source}."""
    out = []
    for f in _pub_dir(pub_dir).glob("v*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"version": d["version"], "published_at": d["published_at"], "note": d.get("note", ""),
                    "items_on": len(d.get("items") or []), "source": d.get("source") or {}})
    return sorted(out, key=lambda v: -v["version"])


def published(version: int | None = None, pub_dir: Path | None = None) -> dict | None:
    """One published version (the newest when `version` is None), or None when nothing is published."""
    if version is None:
        vs = versions(pub_dir)
        if not vs:
            return None
        version = vs[0]["version"]
    f = _pub_dir(pub_dir) / f"v{version}.json"
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


def publish(draft: dict, note: str = "", pub_dir: Path | None = None) -> dict:
    """Freeze the switched-on items of a reviewed draft as the next version."""
    items = [i for i in draft.get("items") or [] if i.get("on")]
    if not items:
        raise ValueError("Switch on at least one item before publishing")
    folder = _pub_dir(pub_dir)
    folder.mkdir(parents=True, exist_ok=True)
    n = max((v["version"] for v in versions(folder)), default=0) + 1
    keep = ("id", "kind", "aspect", "applies_to", "text", "target", "evidence", "unit", "all", "by_format",
            "by_language", "mark", "reason", "marked_by")
    record = {"version": n, "published_at": _now(), "note": note.strip(), "source": draft.get("source") or {},
              "items": [{k: i.get(k) for k in keep if k in i} for i in items],
              "decisions": {i["id"]: {"on": bool(i.get("on")), "mark": i.get("mark"), "by": i.get("marked_by")}
                            for i in draft.get("items") or []}}
    (folder / f"v{n}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return record


# ------------------------------------------------------------------------------------------ for the prompts

def _fmt(v: float | None, unit: str) -> str:
    if v is None:
        return "-"
    if unit == "%":
        return f"{round(100 * v)}%"
    return f"{v:g} s" if unit == "s" else f"{v:g}"


def number_for(item: dict, language: str | None) -> tuple[dict | None, str]:
    """The middle half to aim for and where it was measured: the story's language when enough reels were taken apart
    in it, else all reels; words a second (N04) only ever from reels in the same language."""
    by_lang = (item.get("by_language") or {}).get(language or "")
    if by_lang:
        return by_lang, f"{by_lang['n']} {language} reels"
    if item.get("id") == "N04":
        return None, ""
    row = item.get("all")
    return (row, f"{row['n']} reels") if row else (None, "")


def for_storyboard(item: dict) -> bool:
    """Whether an item goes to the storyboard planner: picture patterns and numbers, and the items that carry no
    aspect (proven rules, beliefs, techniques, hypotheses), from which the planner takes what concerns the picture."""
    if item["kind"] == "number":
        return item["id"] in PICTURE_NUMBERS
    if item["kind"] == "pattern":
        return item.get("aspect") in PICTURE_ASPECTS
    return True


def prompt_text(language: str = "hinglish", step: str = "script", pub: dict | None = None,
                pub_dir: Path | None = None) -> tuple[str, int | None]:
    """The `{{playbook}}` section of the script (step "script"), hooks (step "hooks") or storyboard (step
    "storyboard") prompt, and its version."""
    pub = pub if pub is not None else published(pub_dir=pub_dir)
    if not pub or not pub.get("items"):
        return "(No playbook is published yet: write from the rules above.)", None
    items = pub["items"]
    if step == "hooks":
        items = [i for i in items if i["kind"] == "proven" or i.get("aspect") in HOOK_ASPECTS
                 or i["id"] in HOOK_NUMBERS]
    src = pub.get("source") or {}
    if step == "storyboard":
        items = [i for i in items if for_storyboard(i)]
        language = None   # how often the picture changes does not depend on the spoken language: all reels
        head = [f"## What winning reels show (playbook v{pub['version']}, learnt from {src.get('reels', '?')} reels "
                "that did well)", "",
                "Measured on real winning short videos. The script and the voice are final: take from these only what "
                "concerns the picture (shots, framing, faces, what appears on screen and when). Where an item clashes "
                "with the directing rules above, the rules above win.", ""]
    else:
        head = [f"## What winning reels do (playbook v{pub['version']}, learnt from {src.get('reels', '?')} reels "
                "that did well)", "",
                "Measured on real winning short videos. Apply what fits this story. Where an item clashes with the "
                "rules above, the rules above win.", ""]
    groups = [("proven", "### Proven rules (follow them)"), ("pattern", "### Patterns most winning reels follow"),
              ("confirmed", "### Also true of winning reels"), ("number", "### Numbers to aim for"),
              ("technique", "### Techniques seen in winning reels (ideas; use one only where it fits)"),
              ("hypothesis", "### Being tested (unproven; use only where it plainly fits)")]
    body: list[str] = []
    for kind, title in groups:
        rows = []
        for i in items:
            if i["kind"] != kind:
                continue
            if kind == "number":
                row, where = number_for(i, language)
                if not row:
                    continue
                u = i.get("unit", "")
                rows.append(f"- {i['text']}: middle half {_fmt(row['low'], u)} to {_fmt(row['high'], u)} "
                            f"(median {_fmt(row['median'], u)}, {where})")
            else:
                scope = "" if i.get("applies_to") in ("all", "", None) else f" [{i['applies_to']}]"
                target = f" Target: {i['target']}." if i.get("target") else ""
                rows.append(f"- {i['text']}{scope}{target}")
        if rows:
            body += [title, *rows, ""]
    if not body:
        return "(The published playbook has nothing for this step.)", pub["version"]
    return "\n".join(head + body).rstrip() + "\n", pub["version"]


# ------------------------------------------------------------------------------------------ checks on a part

def checks(lines: list[dict], duration: float, language: str = "hinglish", pub: dict | None = None,
           pub_dir: Path | None = None) -> list[dict]:
    """A part (lines with start, end, beat and text, as `retention.estimate_timing` makes them) against the published
    numbers that are switched on. Advice only: status pass or warn."""
    pub = pub if pub is not None else published(pub_dir=pub_dir)
    if not pub or not lines or duration <= 0:
        return []
    on = {i["id"]: i for i in pub.get("items") or [] if i["kind"] == "number" and i["id"] in CHECKED}
    out = []

    def add(iid: str, value: float | None, ok_fn, shown: str) -> None:
        item = on[iid]
        row, where = number_for(item, language)
        if not row:
            return
        u = item.get("unit", "")
        ok = value is not None and ok_fn(value, row)
        out.append({"id": f"playbook-{iid}", "title": f"Playbook: {item['text']}",
                    "status": "pass" if ok else "warn",
                    "detail": f"this part: {shown}; winning reels: {_fmt(row['low'], u)} to {_fmt(row['high'], u)} "
                              f"(median {_fmt(row['median'], u)})",
                    "why": f"Measured on {where} that did well (playbook v{pub['version']}). Advice, not a rule.",
                    "line": None})
    beats = [ln.get("beat") or "" for ln in lines]
    if "N03" in on:
        proof = next((ln["start"] for ln in lines if ln.get("beat") == "proof"), None)
        add("N03", proof, lambda v, r: v <= r["high"], f"{proof:.1f} s" if proof is not None else "no proof line")
    if "N04" in on:
        words = sum(len(str(ln.get("hinglish") or ln.get("text") or "").split()) for ln in lines)
        wps = words / duration
        add("N04", wps, lambda v, r: r["low"] <= v <= r["high"], f"{wps:.2f} words a second")
    if "N06" in on:
        tpm = 60 * beats.count("turn") / duration
        add("N06", tpm, lambda v, r: v >= r["low"], f"{tpm:.1f} turns a minute")
    if "N11" in on:
        reveal = next((ln["start"] for ln in lines if ln.get("beat") == "reveal"), None)
        pos = reveal / duration if reveal is not None else None
        add("N11", pos, lambda v, r: r["low"] <= v <= r["high"],
            f"{round(100 * pos)}% of the way" if pos is not None else "no reveal line")
    return out


# ------------------------------------------------------------------------------------------ checks on the picture

def faces(plan: dict) -> dict:
    """Faces in a planned part (plan.json): the share of its time in shots with a character (every cast drawing has
    a face) and whether one shows in the first 3 s. Reliable from the plan alone."""
    duration = float(plan.get("duration") or 0)
    shots = plan.get("shots") or []
    faced = sum(max(0.0, min(float(s["end"]), duration) - max(float(s["start"]), 0.0))
                for s in shots if s.get("characters"))
    return {"face_share": round(faced / duration, 2) if duration > 0 else 0.0,
            "face_in_first_3s": any(s.get("characters") for s in shots if float(s["start"]) < 3.0)}


def _grey(path: Path) -> list[int]:
    from PIL import Image
    with Image.open(path) as im:
        return list(im.convert("L").resize((36, 64)).tobytes())


def frame_changes(frames: list[Path]) -> dict:
    """How much the picture changes, from frames one second apart, measured exactly as the reel study measures a
    winning reel (examples/reel-study/game/anatomy.py `picture_changes`): the mean grey difference between two frames
    a second apart, at 36x64; a big change is at least CHANGE, a still second is under STILL."""
    diffs, prev = [], None
    for f in frames:
        g = _grey(Path(f))
        if prev is not None:
            diffs.append(sum(abs(a - b) for a, b in zip(g, prev)) / len(g))
        prev = g
    big = sum(1 for d in diffs if d >= CHANGE)
    longest = run = 0
    for d in diffs:
        run = run + 1 if d < STILL else 0
        longest = max(longest, run)
    span = max(1, len(frames))
    return {"seconds": len(frames), "big_changes": big, "changes_per_10s": round(10 * big / span, 2),
            "longest_still_s": longest}


def picture_checks(plan: dict, pub: dict | None = None, measured: dict | None = None,
                   pub_dir: Path | None = None) -> list[dict]:
    """A part against the published picture numbers. Faces (N09, and P14's face in the first 3 s) come from the plan;
    picture changes (N07, N08) only from `measured` (`frame_changes` of the animation), because the plan cannot see
    the motion the animation adds (camera moves, captions, breathing). Advice only: status pass or warn."""
    pub = pub if pub is not None else published(pub_dir=pub_dir)
    if not pub or not plan.get("shots") or float(plan.get("duration") or 0) <= 0:
        return []
    on = {i["id"]: i for i in pub.get("items") or []}
    f = faces(plan)
    out = []

    def add(iid: str, ok: bool, shown: str, aim: str, where: str) -> None:
        out.append({"id": f"playbook-{iid}", "title": f"Playbook: {on[iid]['text']}", "status": "pass" if ok else "warn",
                    "detail": f"this part: {shown}; winning reels: {aim}",
                    "why": f"Measured on {where} that did well (playbook v{pub['version']}). Advice, not a rule.",
                    "line": None})

    def number(iid: str, value: float, ok_fn, shown: str) -> None:
        if iid not in on:
            return
        row, where = number_for(on[iid], None)
        if not row:
            return
        u = on[iid].get("unit", "")
        add(iid, ok_fn(value, row), shown,
            f"{_fmt(row['low'], u)} to {_fmt(row['high'], u)} (median {_fmt(row['median'], u)})", where)

    if measured:
        number("N07", measured["changes_per_10s"], lambda v, r: v >= r["low"],
               f"{measured['changes_per_10s']:g} big picture changes per 10 s (measured on the animation)")
        number("N08", measured["longest_still_s"], lambda v, r: v <= r["high"],
               f"longest still stretch {measured['longest_still_s']:g} s (measured on the animation)")
    number("N09", f["face_share"], lambda v, r: v >= r["low"],
           f"a face on screen {round(100 * f['face_share'])}% of the time (from the storyboard)")
    if "P14" in on:
        src = pub.get("source") or {}
        add("P14", f["face_in_first_3s"],
            "a face in the first 3 s" if f["face_in_first_3s"] else "no face in the first 3 s",
            "a face in the first 3 s", f"{src.get('reels', '?')} reels")
    return out
