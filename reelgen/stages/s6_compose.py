"""S6: the creative layer (settings art, props, per-shot choreography) written by the model,
assembled with the deterministic kit shell (reelgen.composer) and checked with HyperFrames.

Two halves: write_shots (the model calls; needs the plan and the bible's text only) and assemble_and_check (the
drawings, audio, page, check and fix rounds). run() is both."""
from __future__ import annotations

import hashlib
import importlib
import inspect
import json
import re
import shutil
import time
import concurrent.futures
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

from rich.console import Console

from reelgen import composer as shell
from reelgen import render, rulebook, scriptgen, touches
from reelgen.config import ROOT
from reelgen.job import Job, StageError, rel
from reelgen.llm import LLM, LLMError

NAME = "compose"
OUTPUTS = ["composition/index.html", "compose.json"]


def _obj(props: dict) -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": list(props), "properties": props}


_S = {"type": "string"}

SETTING_SCHEMA = _obj({"css": _S, "html": _S, "notes": _S})
SHOT_SCHEMA = _obj({"props": _S, "fg": _S, "fx": _S, "js": _S, "css": _S, "notes": _S})
# kept for reference: the combined creative layer that composer.assemble consumes
CREATIVE_SCHEMA = _obj({
    "settings": {"type": "array", "items": _obj({"id": _S, "css": _S, "html": _S})},
    "shots": {"type": "array", "items": _obj({"id": _S, "props": _S, "fg": _S, "fx": _S, "js": _S})},
    "css": _S,
    "notes": _S,
})

_CHAR_KEYS = ("id", "name", "role", "look", "outfit", "accessories", "palette",
              "acting_notes", "gestures", "scale")
_SHOT_KEYS = ("props", "fg", "fx", "js", "css", "notes")
_PROP_KEYS = ("name", "description", "parts", "grip", "beam_origin", "flame")


# console errors raised by kit.js itself while building the plan's actions (not by a creative part's code)
KIT_ERROR = re.compile(r"unknown acting action|\swalk_to: |\sacting [a-z_]+: ")


def part_cache_key(cfg: dict, prompt: str) -> str:
    return hashlib.sha1("\n".join([cfg["model_compose"], str(cfg.get("compose_effort", "medium")),
                                    prompt]).encode()).hexdigest()


MARKUP_FIELDS = ("props", "fg", "fx", "html")


def _keep_markup(new: dict, previous: dict | None) -> None:
    """A fix call that answers a markup field with a placeholder ("See the fx markup above.", "\\") instead of the
    markup loses every element in it (seen twice in a row on one shot, although the prompt forbids it). A non-empty
    markup field with no tag in it is a placeholder: keep the previous markup there. An empty field stays empty."""
    if not previous:
        return
    for k in MARKUP_FIELDS:
        old, cur = previous.get(k), new.get(k)
        if isinstance(old, str) and "<" in old and isinstance(cur, str) and cur.strip() and "<" not in cur:
            new[k] = old


# The prompt variables that are the same for every part of a run: the kit document, the story and style text, the
# motion rules. They lead each prompt, so a shared prompt-cache entry can hold them (see prompt_split).
SHARED_VARS = ("kit", "story", "style", "motion_rules")
_PLACEHOLDER = re.compile(r"\{\{(rules:)?([\w.:-]+)\}\}")


def prompt_split(llm, name: str, variables: dict) -> tuple[str, str]:
    """(shared, own) of one part call's prompt, with shared + own exactly the prompt the model is sent. `shared` is
    the template up to the paragraph holding its first per-part variable (or rules slot), filled with SHARED_VARS
    only, so it is identical for every part of a run; `own` is the rest. ("", whole prompt) when the template can't
    be split that way."""
    full = llm.render_prompt(name, variables)
    p = ROOT / "prompts" / f"{name}.md"
    try:
        raw = p.read_text()
    except OSError:
        return "", full
    cut = min((m.start() for m in _PLACEHOLDER.finditer(raw) if m.group(1) or m.group(2) not in SHARED_VARS),
              default=len(raw))
    para = raw.rfind("\n\n", 0, cut)
    cut = para + 2 if para >= 0 else 0
    shared = raw[:cut]
    for k in SHARED_VARS:
        if k in variables:
            v = variables[k]
            shared = shared.replace("{{" + k + "}}", v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=2))
    if not shared or _PLACEHOLDER.search(shared) or not full.startswith(shared):
        return "", full
    return shared, full[len(shared):]


class PartRejected(LLMError):
    """A part call whose every answer failed the part check (or that failed outright). `data` is the last rejected
    answer (None when the call itself failed), `problems` what the check said about it."""

    def __init__(self, message: str, data: dict | None = None, problems: list[str] | None = None):
        super().__init__(message)
        self.data, self.problems = data, list(problems or [])


def _cache_gate(llm, name: str):
    """The cache gate shared by every `name` call this run's LLM makes; None when it is switched off (config
    `compose_cache_gate`, off by default: the rest of a fan-out would wait for the first call to start answering,
    which saves cache writes but costs that wait on the clock) or when the LLM (a test's fake) takes none."""
    try:
        from reelgen.llm import CacheGate
        if not (getattr(llm, "cfg", None) or {}).get("compose_cache_gate"):
            return None
        if "cache_gate" not in inspect.signature(llm.ask).parameters:
            return None
        gates = llm.__dict__.setdefault("_cache_gates", {})
        return gates.setdefault(name, CacheGate())
    except (TypeError, ValueError, AttributeError, ImportError):
        return None


def _ask_part(llm: LLM, name: str, variables: dict, schema: dict, cfg: dict, kind: str,
              part_id: str, part_problems, cache_dir: Path | None = None, note: str | None = None) -> tuple[dict, dict]:
    """One part call. Returns (data, {"seconds", "attempts", "shared_chars"}); raises PartRejected when every answer
    failed the part check (carrying the last one). With `cache_dir`, a part already answered for the exact same
    prompt in an unfinished compose run is reused (see run: crash-resume only)."""
    cfile = key = None
    if cache_dir is not None:
        key = part_cache_key(cfg, llm.render_prompt(name, variables) + (f"\n\nNOTE: {note}" if note else ""))
        cfile = cache_dir / f"{kind}_{re.sub(r'[^A-Za-z0-9_.-]', '_', part_id)}.json"
        try:
            hit = json.loads(cfile.read_text())
        except (OSError, ValueError):
            hit = None
        if hit and hit.get("key") == key and not part_problems(kind, part_id, shell.tidy_part(kind, part_id, hit["data"])):
            return hit["data"], {"seconds": 0, "attempts": 0, "cached": True}
    attempts = [0]
    mends: list[dict] = []
    rejected: dict = {}
    previous = variables.get("previous") if isinstance(variables.get("previous"), dict) else None

    def validate(d):
        attempts[0] += 1
        _keep_markup(d, previous)
        shell.tidy_part(kind, part_id, d)      # fonts and CSS scope are mended in code, never sent back to the model
        probs = part_problems(kind, part_id, d)
        if probs:
            mended = mend_lookups(kind, part_id, d, probs, part_problems, styled_only=True)
            if mended:                         # styled but never drawn: add the elements now, no second call
                d.clear()
                d.update(mended[0])
                mends.extend(mended[1])
                return
            rejected.update(data=json.loads(json.dumps(d)), problems=probs)
            raise ValueError("\n".join(probs))

    shared, _own = prompt_split(llm, name, variables)
    ask_kw = {}
    # the shared prefix goes to the model as its own cacheable block once llm.ask takes it (`shared=`); the text the
    # model reads is the same either way (shared + own)
    try:
        takes_shared = "shared" in inspect.signature(llm.ask).parameters
    except (TypeError, ValueError):
        takes_shared = False
    if shared and takes_shared:
        ask_kw["shared"] = shared
        # calls that start together would each write the shared text to the cache: the first of a fan-out goes
        # ahead and the rest wait until it starts answering, then read it (one gate per run and prompt)
        gate = _cache_gate(llm, name)
        if gate is not None:
            ask_kw["cache_gate"] = gate
    t0 = time.time()
    try:
        data = llm.ask(name, variables, schema=schema, model=cfg["model_compose"],
                       effort=cfg.get("compose_effort", "medium"), max_tokens=64000,
                       validate=validate, retries=1, note=note, **ask_kw)
    except LLMError as e:
        raise PartRejected(str(e), rejected.get("data"), rejected.get("problems")) from e
    if isinstance(data, dict):
        _keep_markup(data, previous)
        shell.tidy_part(kind, part_id, data)   # the same mending, in case a backend hands back a copy
    if cfile is not None:
        cfile.write_text(json.dumps({"key": key, "data": data}, ensure_ascii=False))
    meta = {"seconds": round(time.time() - t0, 1), "attempts": max(attempts[0], 1), "shared_chars": len(shared)}
    if mends and isinstance(data, dict):
        meta["mended"] = mend_note(part_id, mends)
    return data, meta


# ---------------------------------------------------------------- one bad part never stops the step
_MISSING = re.compile(r"k lookup '([^']*)' finds nothing: (.+?) is not in this shot")


# Findings about the kit's own furniture that no part of the creative layer draws, so no fix round can change them:
# shown as warnings, never errors. The small title at the top (#label) is low-opacity by design, and on a bright set
# its contrast dips under the page check's bar (story namak, 27 Nov 2026: a morning kitchen behind the title failed
# the whole reel after four rounds that could not touch it).
KIT_ADVISORY = {("contrast_aa_failure", "#label")}


def kit_advisories(errors: list[dict], warnings: list[dict]) -> tuple[list[dict], list[dict]]:
    """(errors, warnings) with the kit's advisory findings moved from the errors to the warnings."""
    keep = [e for e in errors if (e.get("code"), e.get("selector")) not in KIT_ADVISORY]
    moved = [e for e in errors if (e.get("code"), e.get("selector")) in KIT_ADVISORY]
    return keep, [*warnings, *moved]


def plain_part(kind: str, reason: str = "") -> dict:
    """A part with no creative code: the shell still plays the set, characters, captions, camera and transitions."""
    note = f"plain ({reason})" if reason else "plain"
    return {"css": "", "html": "", "notes": note} if kind == "setting" else \
        {"props": "", "fg": "", "fx": "", "js": "", "css": "", "notes": note}


MENDED = "mended"      # a part_warnings entry whose shot plays as written, with elements added (not a fallback)


def missing_lookups(problems: list[str]) -> list[list[str]] | None:
    """The class lists the part check reports as missing (['.a', '.b'] for a lookup '.a .b'), when EVERY problem is a
    missing-element lookup of plain classes; None when anything else is wrong or a lookup names an id or other
    selector (no empty element can stand in for it safely)."""
    if not problems or not all(_MISSING.search(p) for p in problems):
        return None
    out: list[list[str]] = []
    for p in problems:
        names = [t.strip() for t in _MISSING.search(p).group(2).split(",")]
        if not all(re.fullmatch(r"\.[\w-]+", n) for n in names):
            return None
        if names not in out:               # the same lookup reported twice gets one element
            out.append(names)
    return out


def mend_lookups(kind: str, part_id: str, answer: dict | None, problems: list[str],
                 part_problems, styled_only: bool = False) -> tuple[dict, list[dict]] | None:
    """The answer with an empty element added to its fx layer for every class its code looks up that its markup
    lacks, when those lookups are its ONLY problems and it then passes the part check: (mended copy, what was added,
    [{"class": ".x", "styled": bool}]). A class the answer's own CSS styles gets a plain div (that CSS now applies to
    it); a class found nowhere gets an empty `<i>` stand-in (the code animates nothing there, as if the lookup had
    been dropped). None when this cannot be done: another problem, an id lookup, or the check still refuses.
    `styled_only` (the first refusal): None too when a class is found nowhere, because the stand-in would hide
    something the model meant to draw; that answer is asked again, and only salvaged with stand-ins after that."""
    if kind != "shot" or not isinstance(answer, dict):
        return None
    groups = missing_lookups(problems)
    if not groups:
        return None
    css = str(answer.get("css") or "")
    added: list[dict] = []
    html = ""
    for names in groups:
        inner = ""
        for n in reversed(names):          # '.a .b' with both missing: b inside a
            styled = bool(re.search(r"\." + re.escape(n[1:]) + r"(?![\w-])", css))
            if styled_only and not styled:
                return None
            inner = (f'<div class="{n[1:]}">{inner}</div>' if styled
                     else f'<i class="{n[1:]}" aria-hidden="true">{inner}</i>')
            added.append({"class": n, "styled": styled})
        html += inner
    data = json.loads(json.dumps(answer))
    data["fx"] = (data.get("fx") or "") + html
    if part_problems(kind, part_id, data):
        return None
    return data, added


def mend_note(part_id: str, added: list[dict]) -> str:
    """What a creator reads about a mended shot."""
    bits = [f"{a['class']} (it was styled but never drawn)" if a["styled"]
            else f"{a['class']} (it was looked up but never drawn or styled, so an empty stand-in)" for a in added]
    return f"Shot {part_id}: added the missing element{'s' if len(bits) > 1 else ''} " + "; ".join(bits)


def salvage_part(kind: str, part_id: str, rejected: dict | None, problems: list[str], part_problems) -> tuple[dict, str]:
    """The best part we can play for an answer the part check rejected: ("stubbed") the answer itself when its only
    problems are lookups of classes its markup lacks, with an empty element of each class added to its fx layer
    (see mend_lookups); else ("plain") no creative code at all."""
    mended = mend_lookups(kind, part_id, rejected, problems, part_problems)
    if mended:
        return mended[0], "stubbed"
    return plain_part(kind, "; ".join(problems)[:300] if problems else ""), "plain"


def _parallel(jobs: list, fn, say, label, workers: int = 8) -> list:
    """Run fn(job) in threads; print a line per finished call; re-raise the first failure."""
    if not jobs:
        return []
    def one(j):
        res = fn(j)
        say(f"✓ {label(j)} " + ("reused (prompt unchanged)" if res[1].get("cached") else f"{res[1]['seconds']:.0f} s"))
        return res
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as ex:
        return list(ex.map(one, jobs))


def _problem_lines(errors: list[dict]) -> list[str]:
    out = []
    for f in errors:
        sel = f.get("selector") or ""
        at = f" @ t={f['time']:.2f}s" if isinstance(f.get("time"), (int, float)) else ""
        out.append(f"[{f.get('code', '')}] {sel}{at}: {f.get('message', '')}".replace("  ", " "))
    return out


def _brief(items: list[dict], n: int = 30) -> list[dict]:
    return [{k: f.get(k) for k in ("code", "selector", "message") if f.get(k) is not None}
            for f in items[:n]]


def _keep_check(job: Job, rnd: int, errors: list[dict], warnings: list[dict]) -> Path:
    """iterations/r<n>/ holding that round's check result only."""
    out = job.path(f"iterations/r{rnd}")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "check.json").write_text(json.dumps(
        {"round": rnd, "errors": _brief(errors), "warnings": _brief(warnings)}, ensure_ascii=False, indent=2))
    return out


def _keep_iteration(job: Job, cfg: dict, project, rnd: int, times: list[float],
                    errors: list[dict], warnings: list[dict], dur: float = 0.0) -> list[Path]:
    """Keep each round's check result and shot-midpoint stills in iterations/r<n>/, because assemble()
    wipes composition/ every round. Stills are best-effort: a broken round may not snapshot. Returns the stills."""
    out = _keep_check(job, rnd, errors, warnings)
    try:
        return render.snapshot(cfg, project, times, out, timeout=render.scaled_timeout(300, dur, 2))
    except StageError as e:
        (out / "snapshot_error.txt").write_text(str(e))
        return []


def _qa_stills(cfg: dict, project: Path, times: list[float], dur: float, stills: list[Path]) -> list[Path]:
    """The final stills in composition/qa: the last round's stills, which show this very page, copied; taken
    again only when that round's snapshot failed."""
    stills = [Path(p) for p in stills or []]
    if len(stills) == len(times) and all(p.is_file() for p in stills):
        qa = project / "qa"
        qa.mkdir(parents=True, exist_ok=True)
        out = []
        for p in stills:
            shutil.copy2(p, qa / p.name)
            out.append(qa / p.name)
        return out
    return render.snapshot(cfg, project, times, project / "qa", timeout=render.scaled_timeout(300, dur, 2))


# ---------------------------------------------------------------- which part a check error belongs to
# errors the page throws while it runs: no selector or time ties them to a part
RUNTIME_CODES = frozenset({"check_runtime_failure", "console_error", "page_error", "runtime_error", "uncaught_exception"})
_FONT_ERR = re.compile(r"declaration:\s*(.+?)\.\s+(?:These|This|It)\b|declaration:\s*([^.]+)", re.I)
_COMPOUND = re.compile(r"^(?P<tag>[A-Za-z][\w-]*|\*)?(?P<rest>(?:#[\w-]+|\.[\w-]+|:nth-of-type\(\d+\)|:nth-child\(\d+\)|"
                       r":first-child|:last-child|\[[^\]]*\])*)$")
_VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())


class _Dom(HTMLParser):
    """Just enough of the page's element tree to follow a check error's selector to the part it sits in."""

    def __init__(self, text: str):
        super().__init__(convert_charrefs=True)
        self.root = {"tag": "#root", "attrs": {}, "kids": [], "parent": None}
        self.cur = self.root
        self.feed(text)
        self.close()

    def _add(self, tag: str, attrs) -> dict:
        node = {"tag": tag.lower(), "attrs": {k: v or "" for k, v in attrs}, "kids": [], "parent": self.cur}
        self.cur["kids"].append(node)
        return node

    def handle_starttag(self, tag, attrs):
        node = self._add(tag, attrs)
        if node["tag"] not in _VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self._add(tag, attrs)

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n["tag"] != tag.lower():
            n = n["parent"]
        if n is not self.root:
            self.cur = n["parent"]

    def walk(self):
        stack = list(reversed(self.root["kids"]))
        while stack:
            n = stack.pop()
            yield n
            stack.extend(reversed(n["kids"]))


def _index(items: list, node: dict) -> int:
    return next(i for i, x in enumerate(items) if x is node)     # by identity: nodes link to their parents


def _compound_ok(node: dict, comp: str) -> bool:
    m = _COMPOUND.match(comp)
    if not m:
        return False
    tag = m.group("tag")
    if tag and tag != "*" and node["tag"] != tag.lower():
        return False
    classes = set(node["attrs"].get("class", "").split())
    sibs = node["parent"]["kids"] if node["parent"] else [node]
    for tok in re.findall(r"#[\w-]+|\.[\w-]+|:nth-of-type\(\d+\)|:nth-child\(\d+\)|:first-child|:last-child|\[[^\]]*\]",
                          m.group("rest") or ""):
        if tok.startswith("#") and node["attrs"].get("id") != tok[1:]:
            return False
        if tok.startswith(".") and tok[1:] not in classes:
            return False
        if tok.startswith(":nth-of-type"):
            same = [s for s in sibs if s["tag"] == node["tag"]]
            if _index(same, node) + 1 != int(re.search(r"\d+", tok).group()):
                return False
        if tok.startswith(":nth-child") and _index(sibs, node) + 1 != int(re.search(r"\d+", tok).group()):
            return False
        if tok == ":first-child" and sibs[0] is not node or tok == ":last-child" and sibs[-1] is not node:
            return False
        if tok.startswith("["):
            name = re.match(r"\[\s*([\w-]+)", tok)
            if not name or name.group(1) not in node["attrs"]:
                return False
    return True


def _select(dom: _Dom, selector: str) -> list[dict] | None:
    """Elements matching a simple selector (compounds joined by `>` or spaces), None when it is not that simple."""
    toks = re.split(r"(\s*>\s*|\s+)", selector.strip())
    comps, combs = toks[0::2], [">" if ">" in s else " " for s in toks[1::2]]
    if not comps or not all(c and _COMPOUND.match(c) for c in comps):
        return None

    def up(node: dict, i: int) -> bool:          # does comps[i] (and everything left of it) match from node?
        if not _compound_ok(node, comps[i]):
            return False
        if i == 0:
            return True
        p = node["parent"]
        if combs[i - 1] == ">":
            return p is not None and p is not dom.root and up(p, i - 1)
        while p is not None and p is not dom.root:
            if up(p, i - 1):
                return True
            p = p["parent"]
        return False

    return [n for n in dom.walk() if up(n, len(comps) - 1)]


def _part_of_node(node: dict, shot_ids: set[str], set_ids: set[str]) -> str | None:
    """The part an element belongs to: the nearest shot (a follower's wrappers count as that follower) or set."""
    while node is not None:
        nid = node["attrs"].get("id", "")
        if nid in shot_ids:
            return f"shot {nid}"
        for suf in ("-fgw", "-fxw"):
            if nid.endswith(suf) and nid[:-len(suf)] in shot_ids:
                return f"shot {nid[:-len(suf)]}"
        for c in node["attrs"].get("class", "").split():
            if c.startswith("set-") and c[4:] in set_ids:
                return f"setting {c[4:]}"
        node = node["parent"]
    return None


def _on_screen(plan: dict | None, t: float, shot_ids: list[str]) -> list[str]:
    """The shots on screen at `t` (a cut within 50 ms of `t` counts both sides)."""
    out = []
    for s in (plan or {}).get("shots") or []:
        if s.get("id") in shot_ids and float(s["start"]) - 0.05 <= t < float(s["end"]) + 0.05:
            out.append(s["id"])
    return out


def _error_parts(errors: list[dict], shot_ids: list[str], set_ids: list[str], parts: dict | None = None,
                 plan: dict | None = None, page: str | Path | None = None) -> tuple[dict, list[str]]:
    """Attribute check errors to parts. Returns ({part key: [problem lines]}, problem lines no part could be tied to).
    In order: a part named in the selector or message; for a font, the parts whose code names that family
    (`parts`: {part key: part}); the element the selector finds on the page (`page`: its html or path); the shots on
    screen at the error's time (`plan`). Errors the page throws while running (RUNTIME_CODES) are never placed by
    time: the time is only when the check looked."""
    by: dict[str, list[str]] = {}
    glob: list[str] = []
    sids, stids = set(shot_ids), set(set_ids)
    dom: list = []

    def get_dom():
        if not dom:
            text = page.read_text(encoding="utf-8", errors="replace") if isinstance(page, Path) else page
            try:
                dom.append(_Dom(text) if text else None)
            except Exception:  # noqa: BLE001 - a page the parser chokes on just isn't used
                dom.append(None)
        return dom[0]

    for f in errors:
        line = _problem_lines([f])[0]
        sel = f.get("selector") or ""
        msg = f.get("message") or ""
        text = f"{sel} {msg}"
        code = f.get("code") or ""
        keys: list[str] = []
        for sid in shot_ids:
            n = re.escape(sid)
            if re.search(rf"#{n}(?![A-Za-z0-9_])|(?<![A-Za-z0-9_]){n}-|shot {n}:", text):
                keys.append(f"shot {sid}")
        for st in set_ids:
            if re.search(rf"\.set-{re.escape(st)}(?![\w-])", text):
                keys.append(f"setting {st}")
        if not keys and parts and code == "font_family_without_font_face":
            m = _FONT_ERR.search(msg)
            names = [n.strip().strip("\"'").lower() for n in (m.group(1) or m.group(2)).split(",")] if m else []
            for name in filter(None, names):
                hit = [k for k, p in parts.items() if _names_font(k, p, name)]
                hit = hit or [k for k, p in parts.items() if name in json.dumps(p, ensure_ascii=False).lower()]
                keys += [k for k in hit if k not in keys]
        if not keys and page and sel and "data-composition-id" not in sel and code not in RUNTIME_CODES:
            d = get_dom()
            found = _select(d, sel) if d is not None else None
            if found:
                hit = {k for k in (_part_of_node(n, sids, stids) for n in found) if k}
                t = f.get("time")
                if hit and isinstance(t, (int, float)):
                    # the parsed page can differ from the browser's (and a merged group's host stays on screen
                    # under its followers): agreeing with the time narrows it, disagreeing sends to both
                    near = {f"shot {s}" for s in _on_screen(plan, float(t), shot_ids)}
                    if near:
                        hit = (hit & near) or (hit | near)
                keys = sorted(hit)
        t = f.get("time")
        if not keys and plan and isinstance(t, (int, float)) and code not in RUNTIME_CODES:
            keys = [f"shot {s}" for s in _on_screen(plan, float(t), shot_ids)]
        if keys:
            for k in keys:
                by.setdefault(k, []).append(line)
        else:
            glob.append(line)
    return by, glob


def _names_font(key: str, part: dict, name: str) -> bool:
    kind = "setting" if key.startswith("setting ") else "shot"
    fields = {"html": "html", "css": "css"} if kind == "setting" else \
        {"props": "html", "fg": "html", "fx": "html", "css": "css", "js": "js"}
    return any(name in shell.font_names(part.get(f), k) for f, k in fields.items())


def _is_runtime(line: str) -> bool:
    m = re.match(r"\[([\w-]*)\]", line)
    return bool(m) and m.group(1) in RUNTIME_CODES


def fix_targets(by: dict[str, list[str]], glob: list[str], shot_ids: list[str]) -> dict[str, list[str]]:
    """Which parts a fix round re-asks, with their problem lines. Every shot only when an error that can't be placed
    is one the page threw while running (or when nothing could be placed at all); otherwise the unplaced lines go
    along with the placed parts as context."""
    if glob and (not by or any(_is_runtime(x) for x in glob)):
        return {f"shot {sid}": by.get(f"shot {sid}", []) + glob for sid in shot_ids} | \
            {k: v + glob for k, v in by.items() if k.startswith("setting ")}
    return {k: v + glob for k, v in by.items()}


def _combine(settings: dict, shots: dict, plan: dict) -> dict:
    sh = [{"id": s["id"], **{k: shots[s["id"]].get(k, "") for k in ("props", "fg", "fx", "js")}}
          for s in plan["shots"]]
    css = "\n".join(shots[s["id"]].get("css", "") or "" for s in plan["shots"]).strip()
    notes = " | ".join([f"setting {k}: {v.get('notes', '')}" for k, v in settings.items()]
                       + [f"shot {k}: {v.get('notes', '')}" for k, v in shots.items()])
    return {"settings": [{"id": k, "css": v.get("css", ""), "html": v.get("html", "")}
                         for k, v in settings.items()],
            "shots": sh, "css": css, "notes": notes}


def continues_of(shots_plan: list[dict], i: int) -> str | None:
    """Id of the shot this one is merged into (a `continuous` shot with the same setting and angle), else None."""
    if i == 0 or shots_plan[i].get("transition_in") != "continuous":
        return None
    a, b = shots_plan[i - 1], shots_plan[i]
    return a["id"] if (a.get("setting") == b.get("setting") and a.get("angle") == b.get("angle")) else None


def _neighbour(s):
    return {"id": s["id"], "framing": s.get("framing"), "beat": s.get("beat")} if s else None


def kit_overlays(plan: dict, shot: dict, cfg: dict | None = None) -> str:
    """The kit's cards and counter on screen during `shot`, with the box they cover (px, the 1080×1920 frame) and when,
    so the shot's stickers stay out from under them (the hook card is the cover frame: it covers the top of the
    first seconds)."""
    cfg = cfg or {}
    card_y, hud_y = int(cfg.get("card_y", 210)), int(cfg.get("hud_y", 190))
    a, b = float(shot["start"]), float(shot["end"])
    out = []
    for c in plan.get("cards") or []:
        if float(c["start"]) < b and float(c["end"]) > a:
            h = 270 if c["kind"] == "hook" else 160                      # two lines of 84 px / one 62 px pill, tilted
            box = [0, 0, 1080, 1920] if c["kind"] == "outro" else [40, card_y - 20, 1040, card_y + h]
            out.append({"what": f"{c['kind']} card", "text": c.get("text", ""), "start": c["start"], "end": c["end"],
                        "box": box})
    hud = plan.get("hud")
    if hud and float(hud.get("start", 0)) < b and float(hud.get("end", plan.get("duration", b))) > a:
        out.append({"what": "counter", "start": hud.get("start"), "end": hud.get("end"),
                    "box": [240, hud_y - 10, 840, hud_y + 100]})
    return json.dumps(out, ensure_ascii=False) if out else "none"


def camera_view(shot: dict) -> str | None:
    """For a shot framed by its subject's size (staging's `framed` zoom, rule storyboard.framing-sizes): what the
    camera shows once it settles, in words for the shot's animator. None for any other shot (its prompt is unchanged)."""
    z = shot.get("framed")
    cam = shot.get("camera") or {}
    if not isinstance(z, (int, float)) or z <= 1.0:
        return None
    ox, oy = float(cam.get("focus_x", 0.5)) * 1080, float(cam.get("focus_y", 0.5)) * 1920
    box = [round(ox - ox / z), round(oy - oy / z), round(ox + (1080 - ox) / z), round(oy + (1920 - oy) / z)]
    return (f"the camera settles at {z:g}x: only the stage area x {box[0]}-{box[2]}, y {box[1]}-{box[3]} px is on "
            f"screen, and everything in .props, .fx and .fg is magnified {z:g}x. Put cards, labels and stickers on the "
            "screen layer instead (k.toScreen(selector) at build time; frame px, not magnified), above y 1000 or "
            "below y 1260 so they stay off the captions")


def shot_variables(base: dict, plan: dict, bible: dict, i: int, setting_html: str, cfg: dict | None = None) -> dict:
    """The s6_shot prompt variables of plan shot `i` (`base` = kit, story, style, motion_rules)."""
    shots_plan = plan["shots"]
    bchars = {c["id"]: c for c in bible["characters"]}
    bprops = bible.get("props") or {}
    caps = [{"text": c["text"], "start": c["start"], "end": c["end"]} for c in plan.get("captions", [])]
    s = shots_plan[i]
    ids = [c["id"] for c in s.get("characters", [])]
    return dict(base,
                characters=[{k: bchars[c].get(k) for k in _CHAR_KEYS} for c in ids if c in bchars],
                setting_html=setting_html or "(drawn by the kit from the set angle; you do not draw it)",
                angle=s.get("angle") or "none",
                props_library=json.dumps({p["id"]: {k: bprops[p["id"]].get(k) for k in _PROP_KEYS if bprops[p["id"]].get(k) is not None}
                                          for p in s.get("props", []) if p.get("id") in bprops}, ensure_ascii=False),
                continues=continues_of(shots_plan, i) or "no",
                shot=dict(s, camera_view=camera_view(s)) if camera_view(s) else s,
                neighbours={"previous": _neighbour(shots_plan[i - 1] if i > 0 else None),
                            "next": _neighbour(shots_plan[i + 1] if i + 1 < len(shots_plan) else None)},
                captions=[c for c in caps if c["start"] < s["end"] and c["end"] > s["start"]],
                overlays=kit_overlays(plan, s, cfg),
                turns=json.dumps([{"t": b["start"], "beat": b["beat"], "text": b.get("text", ""), "n": b.get("n", 0)}
                                  for b in plan.get("beats", []) if b["start"] < s["end"] and b["end"] > s["start"]],
                                 ensure_ascii=False),
                start=s["start"], end=s["end"], dur=f"{s['end'] - s['start']:.2f}", shot_id=s["id"])


class PartStore:
    """compose_parts/: the latest good answer of every setting and shot, under the key of the prompt it was first
    asked with (a fix round's answer replaces the data, not the key), and whether it passed the page check.
    `_complete` marks a store whose run finished."""

    def __init__(self, d: Path):
        self.dir = d
        d.mkdir(parents=True, exist_ok=True)

    def _file(self, kind: str, pid: str) -> Path:
        return self.dir / f"{kind}_{re.sub(r'[^A-Za-z0-9_.-]', '_', pid)}.json"

    def read(self, kind: str, pid: str) -> dict | None:
        try:
            rec = json.loads(self._file(kind, pid).read_text())
        except (OSError, ValueError):
            return None
        return rec if isinstance(rec, dict) and isinstance(rec.get("data"), dict) else None

    def get(self, kind: str, pid: str, key: str, problems) -> dict | None:
        rec = self.read(kind, pid)
        if not rec or rec.get("key") != key:
            return None
        data = shell.tidy_part(kind, pid, rec["data"])
        return rec if not problems(kind, pid, data) else None

    def put(self, kind: str, pid: str, key: str, data: dict, checked: bool = False, fixed: bool = False) -> None:
        self._file(kind, pid).write_text(json.dumps(
            {"key": key, "data": data, "checked": checked, "fixed": fixed}, ensure_ascii=False))

    def mark_checked(self, kind: str, pid: str) -> None:
        rec = self.read(kind, pid)
        if rec and not rec.get("checked"):
            self.put(kind, pid, rec["key"], rec["data"], True, bool(rec.get("fixed")))

    def drop(self, kind: str, pid: str) -> None:
        self._file(kind, pid).unlink(missing_ok=True)

    @property
    def finished(self) -> bool:
        return (self.dir / "_complete").exists()

    def set_finished(self, done: bool) -> None:
        if done:
            (self.dir / "_complete").write_text("")
        else:
            (self.dir / "_complete").unlink(missing_ok=True)


REUSE_MODES = ("auto", "all", "none")


def reuse_mode(job: Job) -> str | None:
    """job.extra["compose_reuse"]: "auto" reuses every part whose prompt is unchanged, except that a finished run
    with nothing changed is redone (asking again means fresh visuals); "all" reuses even then (a run that resumes);
    "none" always redoes. Unset (the terminal's `--from-stage compose`): fresh after a finished run, and only an
    unfinished run's parts are picked up (crash-resume)."""
    m = str(job.extra.get("compose_reuse") or "").strip().lower()
    return m if m in REUSE_MODES else None


# ---------------------------------------------------------------- the two halves of the step
# write_shots asks the model for every part (it needs the plan and the bible's text only) and saves them in
# SHOTS_FILE; assemble_and_check syncs the drawings, builds the page, checks it, runs the fix rounds and writes
# compose.json. run() calls both.
SHOTS_FILE = "compose_shots.json"
VIDEO_FILE = "video.json"        # an MP4 rendered from the checked page, with the page it shows (see assemble_and_check)


def _composer():
    return importlib.import_module("reelgen.composer")   # looked up at run time: tests stand in for the shell


def kit_spec(job: Job) -> dict | None:
    """The story's kit plan (design_spec.json next to the kit bible), or None."""
    if not job.bible:
        return None
    p = Path(job.bible)
    p = p if p.is_absolute() else ROOT / p
    try:
        spec = json.loads((p.parent / "design_spec.json").read_text())
    except (OSError, ValueError):
        return None
    return spec if isinstance(spec, dict) else None


def promised_angles(job: Job, bible: dict) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """({setting: angles the bible has}, {setting: angles the bible or the kit plan has}). A planned angle counts as
    drawn before its picture exists: the kit draws it, never the model."""
    drawn = {s["id"]: set((s.get("angles") or {}).keys()) for s in bible.get("settings") or [] if s.get("id")}
    promised = {k: set(v) for k, v in drawn.items()}
    for sid, angles in ((kit_spec(job) or {}).get("angles") or {}).items():
        if isinstance(angles, dict):
            promised.setdefault(sid, set()).update(angles)
    return drawn, promised


class _Prompts:
    """Every part prompt the plan needs, as write_shots asks them (also used by stale_shots)."""

    def __init__(self, job: Job, cfg: dict, plan: dict, bible: dict, render_prompt, kit: str | None = None):
        from reelgen import styles
        self.cfg, self.plan, self.bible, self.render_prompt = cfg, plan, bible, render_prompt
        self.shots_plan = plan["shots"]
        kit = kit if kit is not None else (ROOT / "docs" / "compose-kit.md").read_text()
        self.base = {"kit": kit, "story": bible["story"], "style": bible["style"],
                     "motion_rules": styles.section(styles.direction(bible), "Motion")}
        self.note = (job.extra.get("compose_note") or "").strip() or None   # the studio's "redo with a note"
        self.note_tail = f"\n\nNOTE: {self.note}" if self.note else ""
        self.used_sets: list = []
        for s in self.shots_plan:
            if s.get("setting") not in self.used_sets:
                self.used_sets.append(s.get("setting"))
        self.bsets = {s["id"]: s for s in bible["settings"]}
        drawn, promised = promised_angles(job, bible)

        def by_angles(angles, sid):
            used = [s for s in self.shots_plan if s.get("setting") == sid]
            return bool(used) and all(s.get("angle") in angles.get(sid, ()) for s in used)

        # a setting whose used angles all exist (or are planned) is drawn by the kit, so the model is not asked
        self.skipped = [sid for sid in self.used_sets if by_angles(promised, sid)]
        self.on_promise = [sid for sid in self.skipped if not by_angles(drawn, sid)]
        self.asked = [sid for sid in self.used_sets if sid not in self.skipped]

    def setting_vars(self, sid) -> dict:
        used = [s for s in self.shots_plan if s.get("setting") == sid]
        return dict(self.base, setting=self.bsets.get(sid, {"id": sid}), setting_id=sid, shots=[
            {"id": s["id"], "start": s["start"], "end": s["end"], "framing": s.get("framing"),
             "camera": s.get("camera"), "beat": s.get("beat"),
             "props": [p.get("description") or p.get("id") for p in s.get("props", [])],
             "fx": s.get("fx", [])} for s in used])

    def setting_key(self, sid) -> str:
        return part_cache_key(self.cfg, self.render_prompt("s6_setting", self.setting_vars(sid)))

    def shot_vars(self, i, setting_html) -> dict:
        return shot_variables(self.base, self.plan, self.bible, i, setting_html, self.cfg)

    def shot_key(self, i, setting_html) -> str:
        return part_cache_key(self.cfg, self.render_prompt("s6_shot", self.shot_vars(i, setting_html)) + self.note_tail)


def _keep_rejected(job: Job, kind: str, pid: str, e: Exception) -> str | None:
    """The model's rejected answer, kept on disk for later study."""
    data = getattr(e, "data", None)
    if data is None:
        return None
    d = job.path("compose_parts") / "rejected"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{kind}_{re.sub(r'[^A-Za-z0-9_.-]', '_', pid)}.json"
    p.write_text(json.dumps({"part": f"{kind} {pid}", "problems": getattr(e, "problems", []), "error": str(e),
                             "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "data": data}, ensure_ascii=False, indent=1))
    return rel(p)


def _part_checker(plan: dict, settings: dict):
    _c = _composer()
    shot_context = getattr(_c, "shot_context", lambda plan, settings, sid: {})

    def part_problems(kind, pid, part):
        # a shot's literal k.el lookups may also target its set art (and merged shots share a DOM): see shot_context
        ctx = shot_context(plan, settings, pid) if kind == "shot" else {}
        return _c.part_problems(kind, pid, part, **ctx)
    return part_problems


def touches_set(cfg: dict, plan: dict) -> bool:
    """Whether the shots come from the set of touches (reelgen/touches.py) and not from the model: the config says
    `shot_touches: set`, the rule storyboard.touches is published and the plan was made with touches (its `touches`)."""
    return (str(cfg.get("shot_touches") or "model") == "set" and (plan.get("touches") or {}).get("mode") == "set"
            and scriptgen.rule_on(scriptgen.strengths_of(cfg), touches.RULE))


def write_shots(job: Job, cfg: dict, only: list[str] | None = None) -> dict:
    """The model half: every setting and shot the plan needs (a part whose prompt is unchanged is reused, see
    reuse_mode), one bad part salvaged or played plain. Reads plan.json, bible.json (text only), the kit plan
    (design_spec.json, for the set angles it promises), docs/compose-kit.md, the prompts and compose_parts/; needs no
    drawing and no audio. Writes compose_parts/ (each answer), creative_r0.json and SHOTS_FILE. Returns SHOTS_FILE's
    content. `only`: write just these shots now (a run holds the shots whose drawings are not final yet); the files
    then list only them, and a later call without `only` reuses them and writes the rest."""
    say = Console().print
    plan = job.read_json("plan.json")
    bible = job.read_json("bible.json")
    llm = LLM(cfg, job.llm_dir)
    pr = _Prompts(job, cfg, plan, bible, llm.render_prompt)
    shots_plan = pr.shots_plan
    workers = max(1, int(cfg.get("compose_workers", 8)))
    shot_ids = [s["id"] for s in shots_plan]
    compose_note = pr.note
    parts: dict[str, dict] = {}
    settings: dict[str, dict] = {}
    shots: dict[str, dict] = {}
    keys: dict[str, str] = {}                 # part key -> the key of the prompt it was first asked with
    part_problems = _part_checker(plan, settings)

    store = PartStore(job.path("compose_parts"))
    mode = reuse_mode(job)
    reuse = mode in ("auto", "all") or (mode is None and not store.finished)
    was_finished = store.finished
    store.set_finished(False)

    # 1. settings
    for sid in pr.skipped:
        settings[sid] = {"css": "", "html": "", "notes": "drawn from the bible's set angles"}
        parts[f"setting {sid}"] = {"seconds": 0, "attempts": 0, "skipped": True}
        say(f"setting {sid}: drawn from set angles" + (" (planned, not drawn yet)" if sid in pr.on_promise else "")
            + ", no model call")
    asked = pr.asked
    set_vars = {sid: pr.setting_vars(sid) for sid in asked}
    for sid in asked:
        keys[f"setting {sid}"] = part_cache_key(cfg, llm.render_prompt("s6_setting", set_vars[sid]))
    hits: dict[str, dict] = {}
    if reuse:
        for sid in asked:
            rec = store.get("setting", sid, keys[f"setting {sid}"], part_problems)
            if rec:
                hits[f"setting {sid}"] = rec

    if mode == "auto" and was_finished and len(hits) == len(asked):
        # every setting is unchanged: would every shot be reused too? Then this is a plain "do it again": fresh
        known = {**{sid: (hits[f"setting {sid}"]["data"]) for sid in asked}, **settings}
        if all((rec := store.read("shot", shots_plan[i]["id"])) and rec.get("key") == pr.shot_key(
                i, known[shots_plan[i].get("setting")].get("html", "")) for i in range(len(shots_plan))):
            reuse, hits = False, {}
            say("compose: nothing changed since the last run, so every part is redone (fresh visuals)")

    part_warnings: list[dict] = []           # parts that play a fallback, with why (compose.json, the studio)
    call_failures: list[str] = []            # parts whose call failed outright (no answer to judge)

    def warn(key, fallback, reason, rejected=None):
        part_warnings.append({"part": key, "fallback": fallback, "reason": reason[:600], "rejected": rejected})
        say(f"[yellow]{key}: {fallback} ({reason[:160]})[/yellow]")

    def fallback(kind, pid, e: Exception):
        """A part whose call failed: the salvaged answer, else a plain part, never the end of the step."""
        key = f"{kind} {pid}"
        problems = getattr(e, "problems", []) or []
        data = getattr(e, "data", None)
        if data is None:
            call_failures.append(key)
        saved = _keep_rejected(job, kind, pid, e)
        part, how = salvage_part(kind, pid, data, problems, part_problems)
        reason = "; ".join(problems) if problems else (str(e) or e.__class__.__name__)
        warn(key, "played with empty stand-ins for the elements it looks up" if how == "stubbed" else "played plain",
             reason, saved)
        return part, {"seconds": 0, "attempts": 2 if data is not None else 1, "fallback": how}

    def answer(kind, pid, name, v, schema, note=None):
        key = keys[f"{kind} {pid}"]
        if reuse:
            rec = hits.get(f"{kind} {pid}") or store.get(kind, pid, key, part_problems)
            if rec:
                return rec["data"], {"seconds": 0, "attempts": 0, "cached": True}
        try:
            data, meta = _ask_part(llm, name, v, schema, cfg, kind, pid, part_problems, None, note=note)
        except Exception as e:  # noqa: BLE001 - one part's failure must not stop the others
            return fallback(kind, pid, e)
        store.put(kind, pid, key, data)
        if meta.get("mended"):
            part_warnings.append({"part": f"{kind} {pid}", "fallback": MENDED, "reason": meta["mended"], "rejected": None})
            say(f"[dim]{meta['mended']}[/dim]")
        return data, meta

    for sid, (data, meta) in zip(asked, _parallel(
            asked, lambda sid: answer("setting", sid, "s6_setting", set_vars[sid], SETTING_SCHEMA),
            say, lambda sid: f"setting {sid}", workers)):
        settings[sid] = data
        parts[f"setting {sid}"] = meta

    # 2. shots, in parallel (or, with touches on, drawn from the plan by code: instant, no call, nothing cached)
    set_mode = touches_set(cfg, plan)
    shot_v = {}
    if not set_mode:
        for i, s in enumerate(shots_plan):
            shot_v[i] = pr.shot_vars(i, settings[s.get("setting")].get("html", ""))
            keys[f"shot {s['id']}"] = part_cache_key(cfg, llm.render_prompt("s6_shot", shot_v[i]) + pr.note_tail)

    wanted = None if only is None else set(only)
    idx = [i for i in range(len(shots_plan)) if wanted is None or shot_ids[i] in wanted]

    def from_set(i):
        """One shot's part from its touches (and the frame boxes the planner step stored); plain if it fails the check."""
        sh = shots_plan[i]
        try:
            part = touches.render(sh, sh.get("touch_frame"), bible.get("style") or {}, int(cfg.get("fps", 30)))
            problems = part_problems("shot", sh["id"], part)
        except Exception as e:  # noqa: BLE001 - one shot's touches must not stop the step
            part, problems = None, [f"{e.__class__.__name__}: {e}"]
        if problems:
            warn(f"shot {sh['id']}", "played plain", "touches: " + "; ".join(problems))
            part = plain_part("shot", "touches failed")
        return part, {"seconds": 0, "attempts": 0, "set": True, "skipped": True}

    if set_mode:
        for i in idx:
            data, meta = from_set(i)
            shots[shot_ids[i]] = data
            parts[f"shot {shot_ids[i]}"] = meta
        say(f"compose: {len(idx)} shot(s) drawn from the set of touches, no model call")
    else:
        for i, (data, meta) in zip(idx, _parallel(
                idx, lambda i: answer("shot", shot_ids[i], "s6_shot", shot_v[i], SHOT_SCHEMA, note=compose_note),
                say, lambda i: f"shot {shot_ids[i]}", workers)):
            shots[shot_ids[i]] = data
            parts[f"shot {shot_ids[i]}"] = meta
    reused = sum(1 for m in parts.values() if m.get("cached"))
    if reused:
        say(f"compose: reused {reused} part(s) whose prompt is unchanged")
    asked_keys = [k for k, m in parts.items() if not m.get("cached") and not m.get("skipped")]
    if asked_keys and len(call_failures) >= len(asked_keys):
        # every call failed without an answer: that is the model (limit, backend, network), not one bad part
        raise StageError(f"no part could be asked ({len(call_failures)} call(s) failed): "
                         + "; ".join(w["reason"] for w in part_warnings[:3]))

    done = plan if only is None else dict(plan, shots=[x for x in shots_plan if x["id"] in shots])
    job.write_json("creative_r0.json", _combine(settings, shots, done))
    out = {"shot_ids": shot_ids if only is None else [i for i in shot_ids if i in shots], "asked": asked, "on_promise": pr.on_promise, "settings": settings, "shots": shots,
           "parts": parts, "keys": keys, "reused": reused, "part_warnings": part_warnings,
           "written_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    job.write_json(SHOTS_FILE, out)
    return out


def stale_shots(job: Job, plan_before: dict, plan_after: dict, cfg: dict | None = None,
                bible: dict | None = None) -> list[str]:
    """The shots of `plan_after` whose code, written for `plan_before`, can no longer be trusted: a shot whose s6_shot
    prompt (so its part key) changed, a new shot, and every shot of a setting whose own prompt changed or that moved
    between drawn by the kit and drawn by the model. No model call. Re-running write_shots with
    compose_reuse "all" then asks exactly these again."""
    from reelgen.config import load_config
    cfg = cfg or load_config()
    if touches_set(cfg, plan_after):
        # shots drawn from the set of touches cost nothing to draw again and depend on the staging (where the boxes
        # are), so every shot is redrawn
        return [s["id"] for s in plan_after["shots"]]
    bible = bible if bible is not None else job.read_json("bible.json")
    try:
        saved = job.read_json(SHOTS_FILE)
    except (OSError, ValueError, StageError):
        saved = {}
    html = {k: (v or {}).get("html", "") for k, v in ((saved or {}).get("settings") or {}).items()}
    holder = type("_P", (), {"cfg": cfg})()
    render_prompt = lambda name, v: LLM.render_prompt(holder, name, v)    # noqa: E731 - no backend needed
    kit = (ROOT / "docs" / "compose-kit.md").read_text()
    pb = _Prompts(job, cfg, plan_before, bible, render_prompt, kit)
    pa = _Prompts(job, cfg, plan_after, bible, render_prompt, kit)
    before = {s["id"]: i for i, s in enumerate(plan_before["shots"])}
    out = []
    for i, s in enumerate(plan_after["shots"]):
        sid, set_id = s["id"], s.get("setting")
        if sid not in before:
            out.append(sid)
            continue
        if (set_id in pa.asked) != (set_id in pb.asked) or plan_before["shots"][before[sid]].get("setting") != set_id \
                or (set_id in pa.asked and pa.setting_key(set_id) != pb.setting_key(set_id)):
            out.append(sid)
            continue
        h = html.get(set_id, "")
        if pa.shot_key(i, h) != pb.shot_key(before[sid], h):
            out.append(sid)
    return out


def sync_drawings(job: Job) -> dict:
    """The part's copy of the kit's drawings and bible brought up to date (s4_bible.sync_kit); a drawing whose size or
    ground line changed after the storyboard was staged stops the step (the staging is wrong for it)."""
    from reelgen.stages import s4_bible
    changed = s4_bible.sync_kit(job)
    moved = s4_bible.geometry_block(job)
    if moved:
        raise StageError("These drawings changed size or ground line after the storyboard was made: "
                         + ", ".join(moved[:6]) + ". Run the storyboard again, then animate.")
    return changed


def _render_page(cfg: dict, project: Path, video: Path, expected: float) -> dict:
    """Render the checked page to `video` and verify it. {"seconds", "verify"} or {"error"}; never raises."""
    try:
        res = render.render(cfg, project, video, timeout=render.scaled_timeout(900, expected, 10))
        verify = render.verify_output(res["path"], expected, cfg)
        return {"seconds": round(float(res["seconds"]), 1), "verify": verify}
    except Exception as e:  # noqa: BLE001 - the video is extra: the step stands on the page check
        Path(video).unlink(missing_ok=True)
        return {"error": " ".join(str(e).split())[:600]}


def video_current(job: Job, video: Path | None = None) -> dict | None:
    """VIDEO_FILE's record when its MP4 exists and shows the page in composition/ as it is now, else None."""
    if not job.path(VIDEO_FILE).is_file():
        return None
    try:
        rec = job.read_json(VIDEO_FILE)
    except (OSError, ValueError):
        return None
    index = job.path("composition") / "index.html"
    if not isinstance(rec, dict) or not index.is_file():
        return None
    path = job.dir / str(rec.get("path") or "")
    if video is not None and Path(video).resolve() != path.resolve():
        return None
    if not path.is_file() or rec.get("page_mtime_ns") != index.stat().st_mtime_ns:
        return None
    return rec


def assemble_and_check(job: Job, cfg: dict, video: Path | None = None, sync: bool = True) -> dict:
    """The page half: sync the drawings, assemble the page from SHOTS_FILE, run the HyperFrames check and any fix
    rounds, write compose.json. Reads SHOTS_FILE, plan.json, bible.json, the drawings (characters/, sets/, props/,
    synced from the story's kit), audio.wav, envelope.json and compose_parts/. Writes composition/, creative_r<n>.json
    for each fix round, iterations/r<n>/ (the check, and stills of a failed round, taken while its fix calls run),
    compose_parts/ (fixed answers), compose.json; with `video`, also that MP4 (rendered alongside the first check, and
    kept only for the page that passed) and VIDEO_FILE. `sync` False leaves the drawings as they are (the terminal's
    compose stage). Returns {"video": path or None, "render": {...}}."""
    _c = _composer()
    assemble = _c.assemble
    say = Console().print
    if sync and job.bible:
        sync_drawings(job)
    plan = job.read_json("plan.json")
    bible = job.read_json("bible.json")
    if not job.path(SHOTS_FILE).is_file():
        raise StageError(f"no shots written in work/{job.id}/ (write the shots first)")
    saved = job.read_json(SHOTS_FILE)
    shots_plan = plan["shots"]
    shot_ids = [s["id"] for s in shots_plan]
    settings: dict[str, dict] = dict(saved.get("settings") or {})
    shots: dict[str, dict] = dict(saved.get("shots") or {})
    missing = [sid for sid in shot_ids if sid not in shots] + \
        [str(s.get("setting")) for s in shots_plan if s.get("setting") not in settings]
    if missing:
        raise StageError(f"the written shots don't match plan.json (missing: {', '.join(sorted(set(missing))[:8])}): "
                         "write the shots again")
    drawn, _promised = promised_angles(job, bible)
    undrawn = sorted({f"{s.get('setting')}/{s.get('angle')}" for s in shots_plan
                      if s.get("setting") in (saved.get("on_promise") or [])
                      and s.get("angle") not in drawn.get(s.get("setting"), ())})
    if undrawn:
        raise StageError("the kit plan promised these set angles but they were never drawn: " + ", ".join(undrawn[:8])
                         + ". Draw them on the Kit step, then animate.")
    parts: dict[str, dict] = {k: dict(v) for k, v in (saved.get("parts") or {}).items()}
    keys: dict[str, str] = dict(saved.get("keys") or {})
    asked: list[str] = list(saved.get("asked") or [])
    part_warnings: list[dict] = list(saved.get("part_warnings") or [])
    reused = int(saved.get("reused") or 0)
    kit = (ROOT / "docs" / "compose-kit.md").read_text()
    workers = max(1, int(cfg.get("compose_workers", 8)))
    llm = LLM(cfg, job.llm_dir)
    part_problems = _part_checker(plan, settings)
    store = PartStore(job.path("compose_parts"))
    store.set_finished(False)
    stills_always = str(cfg.get("compose_stills", "failed")).lower() == "always"

    def warn(key, fallback, reason, rejected=None):
        part_warnings.append({"part": key, "fallback": fallback, "reason": reason[:600], "rejected": rejected})
        say(f"[yellow]{key}: {fallback} ({reason[:160]})[/yellow]")

    creative = _combine(settings, shots, plan)
    max_rounds = int(cfg.get("compose_fix_rounds", 2))
    project = job.path("composition")
    rounds = 0
    errors: list[dict] = []
    warnings: list[dict] = []
    by: dict[str, list[str]] = {}
    glob: list[str] = []
    times = [round((s["start"] + s["end"]) / 2, 3) for s in shots_plan]
    dur = float(plan.get("duration") or 0)
    try:
        expected = float(job.read_json("envelope.json").get("duration") or dur)
    except (OSError, ValueError, AttributeError, StageError):
        expected = dur
    stills: list[Path] = []
    clean: dict[str, dict] = {}     # part key -> its latest version that was on a checked page the check didn't blame

    def current(key):
        kind, pid = key.split(" ", 1)
        return (settings if kind == "setting" else shots)[pid]

    def put_back(key, data):
        kind, pid = key.split(" ", 1)
        (settings if kind == "setting" else shots)[pid] = data

    # the page's stills of a failed round, and the MP4 of the first page, are made in the background; the next
    # assemble waits for both, because it wipes composition/
    bg = concurrent.futures.ThreadPoolExecutor(max_workers=2)     # not the part-call pool (compose_workers)
    pending: list = []
    rendering: dict = {}            # {"future", "page_mtime_ns"} of the MP4 being made from the page

    def wait_bg():
        while pending:
            pending.pop().result()
        if rendering.get("future") is not None:
            rendering["result"] = rendering.pop("future").result()

    def check_page(rnd):
        wait_bg()
        assemble(job, cfg, plan, bible, creative, project)
        if video is not None and rnd == 0:
            Path(video).unlink(missing_ok=True)
            rendering.clear()
            rendering["page_mtime_ns"] = (project / "index.html").stat().st_mtime_ns
            rendering["future"] = bg.submit(_render_page, cfg, project, Path(video), expected)
        report = render.check(cfg, project, timeout=render.scaled_timeout(300, dur, 4))
        return kit_advisories(*render.findings(report))

    def kit_failure(errs):
        kit_errs = [e for e in errs if KIT_ERROR.search(e.get("message") or "")]
        if kit_errs:
            # the shell (kit.js / composer) failed on the plan: no model can fix that by rewriting its part
            raise StageError("the kit failed on the plan (a code or plan bug, so no fix round was spent):\n"
                             + "\n".join(_problem_lines(kit_errs)))

    def clean_round(rnd):
        # a page that passes needs no stills unless asked for (config compose_stills: always)
        if stills_always:
            return _keep_iteration(job, cfg, project, rnd, times, errors, warnings, dur)
        _keep_check(job, rnd, errors, warnings)
        return []

    try:
        for rnd in range(max_rounds + 1):
            rounds = rnd
            errors, warnings = check_page(rnd)
            if not errors:
                stills = clean_round(rnd)
                break
            pending.append(bg.submit(_keep_iteration, job, cfg, project, rnd, times, errors, warnings, dur))
            say(f"[yellow]compose round {rnd}: {len(errors)} errors[/yellow]")
            kit_failure(errors)
            all_parts = {**{f"setting {k}": v for k, v in settings.items() if k in asked},
                         **{f"shot {k}": v for k, v in shots.items()}}
            by, glob = _error_parts(errors, shot_ids, asked, parts=all_parts, plan=plan, page=project / "index.html")
            targets = fix_targets(by, glob, shot_ids)
            for k in all_parts:
                if k not in targets:
                    clean[k] = all_parts[k]
            if rnd == max_rounds:
                break
            say(f"compose round {rnd}: re-asking {len(targets)} of {len(all_parts)} part(s)")

            def fix(key):
                kind, pid = key.split(" ", 1)
                if kind == "shot" and parts.get(key, {}).get("set"):
                    # drawn by code from the plan's touches: no model rewrites it, the shot plays plain
                    warn(key, "played plain", "page check: " + "; ".join(targets[key])[:400])
                    return (key, plain_part("shot", "touches failed the page check"), None), {"seconds": 0, "attempts": 0}
                prev = current(key)
                schema = SETTING_SCHEMA if kind == "setting" else SHOT_SCHEMA
                v = {"kit": kit, "part": key, "problems": "\n".join(targets[key]), "previous": prev}
                try:
                    data, meta = _ask_part(llm, "s6_fix_part", v, schema, cfg, kind, pid, part_problems)
                except Exception as e:  # noqa: BLE001 - a failed fix keeps the version it was asked to fix
                    _keep_rejected(job, kind, pid, e)
                    reason = "; ".join(getattr(e, "problems", []) or []) or str(e)
                    return (key, None, reason), {"seconds": 0, "attempts": 0}
                return (key, data, None), meta

            for (key, data, failed), meta in _parallel(list(targets), fix, say, lambda k: f"fix {k}", workers):
                kind, pid = key.split(" ", 1)
                if failed is not None:
                    say(f"[yellow]fix {key} failed, kept the version before: {failed[:160]}[/yellow]")
                    continue
                put_back(key, data)
                if key in keys:
                    store.put(kind, pid, keys[key], data, fixed=True)
                m = parts.setdefault(key, {"seconds": 0, "attempts": 0})
                m["seconds"] = round(m["seconds"] + meta["seconds"], 1)
                m["attempts"] += meta["attempts"]
            creative = _combine(settings, shots, plan)
            job.write_json(f"creative_r{rnd + 1}.json", creative)

        # what the check still blames after the last round: its last unblamed version, else plain, then the page is
        # checked again without the model. Only a page that fails as a whole (an error no part can be tied to, or one
        # that stays with every blamed part plain) stops the step.
        for _ in range(2):
            if not errors:
                break
            if not by or any(_is_runtime(x) for x in glob):
                break
            for key, lines in by.items():
                kind, pid = key.split(" ", 1)
                if clean.get(key) is not None and clean[key] is not current(key):
                    put_back(key, clean.pop(key))
                    how = "kept its last version the page check passed"
                else:
                    put_back(key, plain_part(kind, "; ".join(lines)[:300]))
                    how = "played plain"
                store.drop(kind, pid)          # asked afresh next time
                warn(key, how, "page check: " + "; ".join(lines))
            creative = _combine(settings, shots, plan)
            rounds += 1
            job.write_json(f"creative_r{rounds}.json", creative)
            errors, warnings = check_page(rounds)
            kit_failure(errors)
            if errors:
                all_parts = {**{f"setting {k}": v for k, v in settings.items() if k in asked},
                             **{f"shot {k}": v for k, v in shots.items()}}
                by, glob = _error_parts(errors, shot_ids, asked, parts=all_parts, plan=plan,
                                        page=project / "index.html")
            else:
                stills = clean_round(rounds)
    finally:
        wait_bg()
        bg.shutdown(wait=True)

    if errors:
        for key in by:                 # what the last check still blames is asked afresh next time
            kind, pid = key.split(" ", 1)
            store.drop(kind, pid)
        if video is not None:
            Path(video).unlink(missing_ok=True)
        lines = _problem_lines(errors)
        raise StageError(f"composition still has {len(errors)} errors after {rounds} fix round(s) "
                         f"(left in {rel(project)}):\n- " + "\n- ".join(lines[:20]))
    fell_back = {w["part"] for w in part_warnings if w.get("fallback") != MENDED}
    for key in keys:
        if key not in fell_back:
            kind, pid = key.split(" ", 1)
            store.mark_checked(kind, pid)

    snaps = _qa_stills(cfg, project, times, dur, stills) if stills_always else []
    for p in snaps:
        say(f"snapshot {rel(p)}")

    made: dict = {}
    if video is not None:
        page_ns = (project / "index.html").stat().st_mtime_ns
        made = rendering.get("result") or {}
        if rendering.get("page_mtime_ns") != page_ns:
            # the first page was fixed since: render the page that passed now
            made = _render_page(cfg, project, Path(video), expected)
        job.path(VIDEO_FILE).unlink(missing_ok=True)
        if "error" in made:
            say(f"[yellow]compose: the video couldn't be made ({made['error'][:160]})[/yellow]")
        else:
            job.write_json(VIDEO_FILE, {"path": Path(video).relative_to(job.dir).as_posix()
                                        if Path(video).is_relative_to(job.dir) else str(video),
                                        "page_mtime_ns": page_ns, "seconds": made.get("seconds"),
                                        "verify": made.get("verify"), "made_ts": time.time()})

    job.write_json("compose.json", {
        "model": cfg["model_compose"],
        "effort": cfg.get("compose_effort", "medium"),
        "rounds": rounds,
        "parts": parts,
        "reused": reused,
        "errors": _brief(errors),
        # the parts that play a fallback count as warnings of the step, so the studio shows them
        "warnings": [{"code": "part_fallback", "selector": w["part"], "message": f"{w['fallback']}: {w['reason']}"}
                     for w in part_warnings if w.get("fallback") != MENDED] + _brief(warnings),
        "part_warnings": part_warnings,
        **({"shots_from": "set"} if any(m.get("set") for m in parts.values()) else {}),      # touches.render, no model
        "snapshots": [str(p.relative_to(job.dir)) if p.is_relative_to(job.dir) else str(p) for p in snaps],
        "notes": creative.get("notes", ""),
        "rulebook_version": rulebook.version(),   # the rules it was animated with (decision 0022)
        "reel_kind": cfg.get("reel_kind"),
        **({"video": made} if video is not None else {}),
    })
    store.set_finished(True)
    say(f"compose: {rounds} fix round(s), {len(errors)} errors, {len(warnings)} warnings"
        + (f", {n_fb} part(s) on a fallback" if (n_fb := sum(1 for w in part_warnings if w.get("fallback") != MENDED)) else ""))
    ok = video is not None and "error" not in made
    return {"video": Path(video) if ok else None, "render": made}


def run(job: Job, cfg: dict) -> None:
    """The whole step: write_shots, then assemble_and_check (no drawing sync and no video, as the terminal ran it)."""
    write_shots(job, cfg)
    assemble_and_check(job, cfg, sync=False)


# ---------------------------------------------------------------- rebuilding the page without the model
def latest_creative_file(job: Job) -> Path | None:
    """The newest saved creative layer: compose's rounds (creative_r<n>.json) or a later QA / reanimation
    (creative_qa*.json), by time written."""
    files = [p for p in job.dir.glob("creative_r*.json") if re.fullmatch(r"creative_r\d+\.json", p.name)]
    files += list(job.dir.glob("creative_qa*.json"))
    return max(files, key=lambda f: f.stat().st_mtime_ns) if files else None


def rebuild_page(job: Job, cfg: dict) -> dict:
    """Assemble composition/ again from the newest saved creative layer with the current plan.json and bible.json,
    and run the same checks, without calling the model. For changes that only touch the shell (the title or label,
    cards, caption settings, a redrawn set, a remixed sound). Returns what it found:
    {"ok", "creative", "errors", "warnings", "static", "missing_shots"}; compose.json gets the new check result."""
    _composer = importlib.import_module("reelgen.composer")
    assemble, static_problems = _composer.assemble, _composer.static_problems
    src = latest_creative_file(job)
    if src is None:
        raise StageError(f"no creative layer in work/{job.id}/ (animate it first)")
    creative = json.loads(src.read_text())
    plan, bible = job.read_json("plan.json"), job.read_json("bible.json")
    have = {s.get("id") for s in creative.get("shots") or []}
    missing = [s["id"] for s in plan["shots"] if s["id"] not in have]
    static = static_problems(creative, plan)
    project = job.path("composition")
    dur = float(plan.get("duration") or 0)
    assemble(job, cfg, plan, bible, creative, project)
    errors, warnings = render.findings(render.check(cfg, project, timeout=render.scaled_timeout(300, dur, 4)))
    kit_errs = [e for e in errors if KIT_ERROR.search(e.get("message") or "")]
    out = {"ok": not errors and not missing, "creative": src.name, "errors": _brief(errors),
           "warnings": _brief(warnings), "static": static, "missing_shots": missing,
           "kit_errors": _problem_lines(kit_errs)}
    if job.path("compose.json").is_file():
        meta = job.read_json("compose.json")
        if isinstance(meta, dict):
            meta.update(errors=out["errors"], warnings=out["warnings"], snapshots=[],
                        rebuilt={"from": src.name, "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
            job.write_json("compose.json", meta)
    return out
