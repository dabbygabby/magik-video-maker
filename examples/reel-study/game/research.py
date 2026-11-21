"""Research passes: rules found across all the reels together, covering every aspect of a reel.

    python research.py due              # is a pass due? (every EVERY newly taken-apart reels)
    python research.py run [--force]    # run one pass now

One Opus call reads every reel's anatomy, the numbers measured across them, what the two players kept failing to
predict in each reel, the playbook's patterns and the rulebook's beliefs, and works through a fixed checklist of
aspects (ASPECTS). It
  1. keeps, changes or drops each of the playbook's patterns and adds new ones; each names the reels that show it and
     the reels that go against it, and code keeps it only when it holds for at least half of the reels in its scope;
  2. proposes up to MAX_HYPOTHESES general beliefs, which join the rulebook as hypotheses (source "research pass N")
     and are tested by the prediction game on the reels still to come.
The researcher never sees Instagram stats. Each pass is saved in game/research/pass_<n>.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import anatomy  # noqa: E402
import claude_call  # noqa: E402
import ledger  # noqa: E402
import playbook  # noqa: E402

RUNS = anatomy.RUNS
FOLDER = HERE / "research"
BRIEF = HERE / "briefs" / "researcher.md"
TIMEOUT = 1500          # one pass reads every anatomy: allow 25 minutes


def _ask(blocks: list[dict], schema: dict) -> dict:
    return claude_call.ask(blocks, schema, timeout=TIMEOUT)


CALL = _ask              # tests replace it: CALL(blocks, schema) -> {"data", "seconds", "model", "cost_usd"}
EVERY = 5             # a pass is due once this many reels have been taken apart since the last one
MAX_HYPOTHESES = 5
MIN_EVIDENCE = 3
MIN_SHARE = 0.5
MAX_MISSES = 25          # per reel
MAX_ATTEMPTS = 3
ASPECTS = [
    ("hook", "Hook: the first 3 seconds; what is said, shown and written, and how fast"),
    ("promise_proof", "Promise and proof: when the viewer learns what they will get, and when it is first backed up"),
    ("structure", "Structure: the skeleton, the roles of the beats, where the payoff sits"),
    ("pacing", "Pacing: words a second, beat length, pauses, length of the reel"),
    ("turns", "Turns: how and how often the direction changes"),
    ("visuals", "Visuals: framing, faces, how often the picture changes, camera movement (cuts, zooms, pans)"),
    ("on_screen_text", "On-screen text: captions (where, how big, how many words, highlight), titles, labels, counters"),
    ("sound", "Sound: music (share, under the voice, how loud), sound effects and whether they land on turns, voice"),
    ("ending_ask", "Ending and ask: how it ends, what it asks for, whether it loops"),
    ("emotion", "Emotion and tone"),
    ("language", "Language and delivery: word choice, sentence length, how the lines are said (pitch, loudness, emphasis, pause before the payoff)"),
]
ASPECT_KEYS = [k for k, _ in ASPECTS]
SCOPES = ["all"] + playbook.FORMATS


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _text(s: str) -> dict:
    return {"type": "text", "text": s}


def _load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ when

def covered(pb: dict) -> set[str]:
    out: set[str] = set()
    for p in pb.get("passes") or []:
        out |= set(p.get("reels") or [])
    return out


def due(pb: dict, anatomies: dict) -> dict:
    new = sorted(set(anatomies) - covered(pb))
    return {"due": len(new) >= EVERY, "new_reels": new, "every": EVERY, "reels": len(anatomies),
            "passes": len(pb.get("passes") or []), "wait_for": max(0, EVERY - len(new))}


# ------------------------------------------------------------------ inputs

def misses(runs: Path, reel: str) -> list[str]:
    """What neither player saw coming, round by round (the judges' both_missed notes)."""
    out = []
    rounds = sorted((Path(runs) / reel / "rounds").glob("round_*"), key=lambda p: int(p.name.split("_")[1]))
    for rd in rounds:
        v = rd / "judge" / "verdict_1.json"
        if not v.exists():
            continue
        try:
            data = _load(v)
        except (OSError, ValueError):
            continue
        k = int(rd.name.split("_")[1])
        for text in data.get("both_missed") or []:
            out.append(("the opening" if k == 0 else f"round {k}") + f": {text}")
    return out[:MAX_MISSES]


def _beliefs_md(book: dict) -> str:
    L = ["### Active (being tested, or ranked)"]
    for e in ledger.active_entries(book):
        checks, share = playbook.held(e)
        L.append(f"- {e['id']} [{e['applies_to']}] ({e['rank']}; held {round(100 * share)}% of {checks} checks) "
                 f"{e['statement']}")
    L += ["", "### Confirmed (common sense, or retired but held in most checks)"]
    for e in playbook.confirmed(book):
        L.append(f"- {e['id']} [{e['applies_to']}] (held {round(100 * e['held_share'])}% of {e['checks']} checks) "
                 f"{e['statement']}")
    conf = {e["id"] for e in playbook.confirmed(book)}
    L += ["", "### Retired (failed the game)"]
    for e in book["entries"]:
        if e.get("status") == "retired" and e["id"] not in conf:
            why = (e.get("history") or [{}])[-1].get("why", "")
            L.append(f"- {e['id']} [{e['applies_to']}] {e['statement']} (retired: {why})")
    return "\n".join(L)


def _patterns_md(pb: dict) -> str:
    pats = playbook.active_patterns(pb)
    if not pats:
        return "None yet: this is the first pass."
    return "\n".join(f"- {p['id']} ({p['aspect']}, [{p['applies_to']}]) {p['statement']}"
                     + (f" Target: {p['number']}." if p.get("number") else "")
                     + f" Evidence: {', '.join(p['evidence'])}." + (f" Against: {', '.join(p['against'])}."
                                                                     if p.get("against") else "")
                     for p in pats)


def _numbers_md(anatomies: dict) -> str:
    L = []
    cols = [None] + [f for f, n in playbook.formats_present(anatomies) if n >= playbook.MIN_FORMAT_REELS]
    for c in cols:
        nums = playbook.numbers(anatomies, c)
        L.append(f"**{c or 'all formats'}** ({nums['reels']} reels)")
        L += [playbook._number_line(r) for r in nums["rows"]]
        L.append("")
    L.append("**Most common choices (all reels)**")
    for ch in playbook.choices(anatomies):
        L.append(f"- {ch['label']}: " + ", ".join(f"{v} {n}" for v, n in ch["counts"]))
    return "\n".join(L)


def _v(x, unit=""):
    return "n/a" if x is None else f"{x:g}{unit}"


def _pc(x):
    return "n/a" if x is None else f"{round(100 * x)}%"


def media_md(an: dict) -> str:
    """Two compact lines per reel for the pass: the measured sound, voice and movement, and how the captions look.
    Empty when the reel has no media.json and no captions.json yet."""
    out = []
    m = an.get("media") or {}
    snd, vc, mv = m.get("sound") or {}, m.get("voice") or {}, m.get("movement") or {}
    if m:
        sfx = ", ".join(f"{k} {n}" for k, n in sorted((snd.get("sfx_labels") or {}).items(), key=lambda kv: -kv[1])[:4])
        out.append(
            f"- Measured sound: music {_pc(snd.get('music_share'))} of the reel, {_pc(snd.get('music_under_voice'))} of "
            f"the speech has music under it ({_v(snd.get('music_level_db'), ' dB')} vs speech; "
            f"{', '.join(snd.get('music_labels') or []) or 'no labels'}); {_v(snd.get('sfx_per_10s'))} sound effects per "
            f"10 s ({sfx or 'none named'}), {_pc(snd.get('hit_on_turn_share'))} of turns have one")
        out.append(
            f"- Measured voice: pitch range {_v(vc.get('pitch_range_st'), ' st')}, loudness range "
            f"{_v(vc.get('loudness_range_db'), ' dB')}, {_v(vc.get('emphasis_per_10s'))} emphasised words per 10 s, pause "
            f"before the payoff {_v(vc.get('pause_before_payoff_s'), ' s')}")
        out.append(
            f"- Measured movement: {_v(mv.get('cuts_per_10s'))} cuts, {_v(mv.get('zooms_per_10s'))} zooms, "
            f"{_v(mv.get('pans_per_10s'))} pans per 10 s; camera moves in {_pc(mv.get('camera_move_share'))} of seconds, "
            f"still in {_pc(mv.get('still_share'))}")
    c = an.get("captions") or {}
    if c:
        if c.get("captions") == "no":
            out.append(f"- Captions (read from screenshots): none; other text {c.get('other_text')}"
                       + (f"; {c['notes']}" if c.get("notes") else ""))
        else:
            out.append(
                f"- Captions (read from screenshots): {c.get('band')} of the frame (centre {_pc(c.get('band_y'))} down), "
                f"letters {_pc(c.get('text_height'))} of the height, {_v(c.get('words_per_caption'))} words at once on "
                f"{c.get('lines')} line(s), {c.get('case')} case, highlight {c.get('highlight')}"
                + (f" ({', '.join(c.get('highlight_colours') or [])})" if c.get("highlight_colours") else "")
                + f", outline {c.get('outline')}, emoji {c.get('emoji')}; other text {c.get('other_text')}"
                + (f"; {c['notes']}" if c.get("notes") else ""))
    return ("\n" + "\n".join(out)) if out else ""


def blocks(anatomies: dict, pb: dict, book: dict, runs: Path) -> list[dict]:
    fmts = ", ".join(f"{f} {n}" for f, n in playbook.formats_present(anatomies))
    text = [BRIEF.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip(), "",
            "## The checklist of aspects", ""] + [f"- `{k}`: {label}" for k, label in ASPECTS] + [
        "", f"## The reels ({len(anatomies)}: {fmts})", "",
        "\n\n".join(anatomy.summary_md(a) + media_md(a) for _, a in sorted(anatomies.items())), "",
        "## Numbers measured across the reels", "", _numbers_md(anatomies), "",
        "## What the players kept failing to predict", ""]
    for reel in sorted(anatomies):
        m = misses(runs, reel)
        if m:
            text.append(f"### {reel}")
            text += [f"- {x}" for x in m]
            text.append("")
    text += ["## The playbook's patterns now", "", _patterns_md(pb), "",
             "## The rulebook's beliefs", "", _beliefs_md(book)]
    return [_text("\n".join(text))]


# ------------------------------------------------------------------ the answer

def _s() -> dict:
    return {"type": "string"}


def _obj(props: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "properties": props, "required": list(props)}


def schema(reel_ids: list[str], limit: int = MAX_HYPOTHESES, lead_ids: list[str] | None = None) -> dict:
    reel = {"type": "string", "enum": list(reel_ids)}
    asp = {"type": "string", "enum": ASPECT_KEYS}
    lead = {"type": "string", "enum": list(lead_ids)} if lead_ids else _s()
    return _obj({
        "aspects": {"type": "array", "items": _obj({"aspect": asp, "finding": _s()})},
        "patterns": {"type": "array", "items": _obj({
            "id": _s(), "action": {"type": "string", "enum": ["keep", "change", "new"]}, "aspect": asp,
            "applies_to": {"type": "string", "enum": SCOPES}, "statement": _s(), "number": _s(),
            "evidence": {"type": "array", "items": reel}, "against": {"type": "array", "items": reel}})},
        "dropped": {"type": "array", "items": _obj({"id": _s(), "why": _s()})},
        "hypotheses": {"type": "array", "maxItems": limit, "items": _obj({
            "statement": _s(), "applies_to": _s(), "aspect": asp, "why": _s(), "from_advice": _s()})},
        "advice": {"type": "array", "maxItems": len(lead_ids or []), "items": _obj({
            "id": lead, "verdict": {"type": "string", "enum": ["pattern", "hypothesis", "not_seen"]}, "why": _s()})},
    })


def leads_md(lds: list[dict]) -> str:
    """The creator-advice leads for a pass: what reels that teach content creation say, not yet checked."""
    L = ["## What creators teach (leads to check against the reels)", "",
         "Some reels teach content creation. Each lead below is advice one of them gives that we have no pattern or "
         "belief for yet, or that clashes with one. Advice is not evidence: what the winning reels above really do "
         "decides. Give every lead one verdict in `advice`:",
         "- `pattern`: most reels in its scope already do it; make sure a pattern in your answer covers it;",
         "- `hypothesis`: some reels do it and it would predict something concrete; propose it as a hypothesis with "
         "`from_advice` set to the lead's id (it counts toward the hypothesis limit);",
         "- `not_seen`: the winning reels do not show it (or it does not apply to short videos). Say why.", ""]
    for x in lds:
        clash = f"; clashes with {', '.join(x['contradicts'])}" if x.get("contradicts") else ""
        L.append(f"- **{x['id']}** ({x['aspect']}, for {x['platform']}{clash}; the reel itself follows it: "
                 f"{x.get('followed_here')}) {x['advice']}")
    return "\n".join(L)


def _guards(runs: Path, anatomies: dict, book: dict):
    import runner  # the proposal checks: no quotes of a reel, no creator names
    words = {r: runner._words_of(" ".join(w.get("w", "") for w in anatomy.transcript(Path(runs) / r).get("words", [])))
             for r in anatomies}
    creators = {str(x.get("creator") or "").strip().lower().lstrip("@") for x in book.get("reels") or []}
    creators = {c for c in creators if len(c) > 2}

    def bad(statement: str, what: str) -> list[str]:
        out = []
        for r, ws in words.items():
            runs_ = runner.quoted_runs(statement, ws)
            if runs_:
                out.append(f"{what} quotes {r} ('{runs_[0]}'): say it in general words")
                break
        low = statement.lower()
        for c in creators:
            if c in low:
                out.append(f"{what} names a creator ({c}): state it for any creator")
                break
        return out
    return bad


def check(data: object, anatomies: dict, pb: dict, book: dict, bad_words=None,
          limit: int = MAX_HYPOTHESES, lead_ids: list[str] | None = None,
          advice_only: bool = False) -> tuple[list[str], dict]:
    """Problems with the answer, and the parts of it that are fine on their own (used after the last try)."""
    if not isinstance(data, dict):
        return ["the answer must be an object"], {"patterns": [], "dropped": [], "hypotheses": [], "advice": []}
    problems: list[str] = []
    got = [a.get("aspect") for a in data.get("aspects") or []]
    for k in ASPECT_KEYS:
        if got.count(k) != 1:
            problems.append(f"give exactly one finding for the aspect '{k}' (got {got.count(k)})")
    old = {p["id"]: p for p in playbook.active_patterns(pb)}
    seen_old: set[str] = set()
    good_patterns = []
    for i, p in enumerate(data.get("patterns") or [], 1):
        pid, act = str(p.get("id") or "").strip(), p.get("action")
        name = f"pattern {i} ({pid or 'new'})"
        mine = []
        if act == "new" and pid not in ("", "new"):
            mine.append(f"{name}: a new pattern has id \"new\"")
        if act in ("keep", "change"):
            if pid not in old:
                mine.append(f"{name}: there is no active pattern {pid} to {act}")
            elif pid in seen_old:
                mine.append(f"{name}: {pid} comes back twice")
            seen_old.add(pid)
        if not str(p.get("statement") or "").strip():
            mine.append(f"{name}: the statement is empty")
        scope = p.get("applies_to") or "all"
        in_scope = playbook.in_scope(anatomies, scope)
        ev, ag = list(dict.fromkeys(p.get("evidence") or [])), list(dict.fromkeys(p.get("against") or []))
        outside = [r for r in ev + ag if r not in in_scope]
        if outside:
            mine.append(f"{name}: {', '.join(outside[:4])} are not {scope} reels")
        if set(ev) & set(ag):
            mine.append(f"{name}: a reel cannot be both evidence and against")
        if len(in_scope) < MIN_EVIDENCE:
            mine.append(f"{name}: only {len(in_scope)} {scope} reels are taken apart; make it apply to all")
        elif len(ev) < MIN_EVIDENCE or len(ev) / len(in_scope) < MIN_SHARE:
            mine.append(f"{name}: {len(ev)} of {len(in_scope)} {scope} reels is not a pattern (needs at least "
                        f"{MIN_EVIDENCE} and half): drop it, narrow its scope or say it more exactly")
        if bad_words:
            mine += [f"{name}: {x}" for x in bad_words(str(p.get("statement") or ""), "it")]
        problems += mine
        if not mine:
            good_patterns.append({**p, "id": pid if act != "new" else "new", "evidence": ev, "against": ag})
    dropped = []
    for d in data.get("dropped") or []:
        if d.get("id") not in old:
            problems.append(f"dropped {d.get('id')}: there is no active pattern with that id")
        elif d["id"] in seen_old:
            problems.append(f"{d['id']} is both kept and dropped")
        else:
            seen_old.add(d["id"])
            dropped.append(d)
    for pid in old:
        if pid not in seen_old:
            problems.append(f"pattern {pid} is neither kept, changed nor dropped")
    statements = {e["statement"].strip().lower() for e in book["entries"]}
    good_h = []
    for i, h in enumerate((data.get("hypotheses") or [])[:limit], 1):
        mine = []
        if not all(str(h.get(k) or "").strip() for k in ("statement", "applies_to", "why")):
            mine.append(f"hypothesis {i} needs a statement, applies_to and why")
        elif h["statement"].strip().lower() in statements:
            mine.append(f"hypothesis {i} is already in the rulebook")
        if bad_words:
            mine += [f"hypothesis {i}: {x}" for x in bad_words(str(h.get("statement") or ""), "it")]
        fa = str(h.get("from_advice") or "").strip()
        if fa and fa not in (lead_ids or []):
            mine.append(f"hypothesis {i}: from_advice {fa!r} is not one of the creator-advice leads")
        if advice_only and not fa:
            mine.append(f"hypothesis {i}: no reel was added since the last pass, so a hypothesis may only come from "
                        "a creator-advice lead (set from_advice)")
        problems += mine
        if not mine:
            good_h.append(h)
    if len(data.get("hypotheses") or []) > limit:
        problems.append(f"at most {limit} hypotheses" + (" (no new reels since the last pass)" if not limit else ""))
    # every creator-advice lead gets one verdict; "hypothesis" needs a hypothesis that names it in from_advice
    good_adv = []
    seen_leads: set = set()
    from_adv = {str(h.get("from_advice") or "").strip() for h in good_h}
    for a in data.get("advice") or []:
        lid = a.get("id")
        if lid not in (lead_ids or []):
            problems.append(f"advice {lid!r} is not one of the leads")
            continue
        if lid in seen_leads:
            problems.append(f"advice {lid} has two verdicts")
            continue
        seen_leads.add(lid)
        if a.get("verdict") == "hypothesis" and lid not in from_adv:
            problems.append(f"advice {lid}: the verdict is hypothesis, but no hypothesis has from_advice {lid}")
            continue
        good_adv.append(a)
    for lid in lead_ids or []:
        if lid not in seen_leads:
            problems.append(f"creator-advice lead {lid} has no verdict (pattern, hypothesis or not_seen)")
    return problems, {"patterns": good_patterns, "dropped": dropped, "hypotheses": good_h, "advice": good_adv}


# ------------------------------------------------------------------ applying a pass

def apply(pb: dict, book: dict, parts: dict, anatomies: dict, n: int, today: str) -> dict:
    """Write the checked parts into the playbook and the rulebook (both in memory); return what changed."""
    old = {p["id"]: p for p in pb.get("patterns") or []}
    top = max((int(p["id"][1:]) for p in pb.get("patterns") or [] if p["id"][1:].isdigit()), default=0)
    mentioned: set[str] = set()
    kept, changed, new = [], [], []
    for p in parts["patterns"]:
        scope = playbook.in_scope(anatomies, p["applies_to"])
        support = round(len(p["evidence"]) / len(scope), 2) if scope else 0.0
        fields = {"aspect": p["aspect"], "applies_to": p["applies_to"], "statement": p["statement"].strip(),
                  "number": (p.get("number") or "").strip(), "evidence": sorted(p["evidence"]),
                  "against": sorted(p["against"]), "scope_reels": len(scope), "support": support,
                  "strength": playbook.strength(support), "last_pass": n}
        if p["action"] == "new":
            top += 1
            pid = f"P{top:02d}"
            pb.setdefault("patterns", []).append({"id": pid, "status": "active", "added": today, "pass": n,
                                                  **fields, "history": [{"pass": n, "what": "added"}]})
            new.append(pid)
        else:
            cur = old[p["id"]]
            mentioned.add(p["id"])
            if p["action"] == "change" and cur["statement"] != fields["statement"]:
                cur.setdefault("history", []).append({"pass": n, "what": "changed", "was": cur["statement"]})
                changed.append(p["id"])
            else:
                kept.append(p["id"])
            cur.update(fields)
    dropped = []
    for d in parts["dropped"]:
        cur = old[d["id"]]
        cur["status"] = "dropped"
        cur.setdefault("history", []).append({"pass": n, "what": "dropped", "why": d.get("why", "")})
        dropped.append(d["id"])
        mentioned.add(d["id"])
    # an old pattern the answer left out (only after the last try) stays as it was
    hyp = []
    room = int(book["thresholds"].get("cap_active", 40)) - len(ledger.active_entries(book))
    from_lead = {}
    for h in parts["hypotheses"][:max(0, room)]:
        fa = str(h.get("from_advice") or "").strip()
        e = ledger.add_entry(book, h["statement"].strip(), h["applies_to"].strip(),
                             source=f"research pass {n}" + (f" (creator advice {fa})" if fa else ""),
                             born_from=f"research-{n}", today=today,
                             note=f"research pass {n} ({h.get('aspect', '')}): {h.get('why', '')}")
        if fa:
            e["from_advice"] = fa
            from_lead[fa] = e["id"]
        hyp.append(e["id"])
    verdicts = pb.setdefault("advice_verdicts", {})
    for a in parts.get("advice") or []:
        verdicts[a["id"]] = {"pass": n, "verdict": a["verdict"], "why": a.get("why", ""),
                             "hypothesis": from_lead.get(a["id"])}
    return {"kept": kept, "changed": changed, "new": new, "dropped": dropped, "hypotheses": hyp,
            "advice": {v: [a["id"] for a in parts.get("advice") or [] if a["verdict"] == v]
                       for v in ("pattern", "hypothesis", "not_seen")}}


def running() -> dict | None:
    return anatomy.task_running("research", FOLDER)


def run(force: bool = False, runs: Path = RUNS, rulebook: Path = ledger.RULEBOOK, path: Path = playbook.PLAYBOOK,
        folder: Path = FOLDER, log=print) -> dict | None:
    other = anatomy.task_running("research", folder)
    if other and int(other["pid"]) != os.getpid():
        log(f"Research pass skipped: another one is running (pid {other['pid']})")
        return None
    with anatomy.task_lock("research", folder):
        return _run(force, runs, rulebook, path, folder, log)


def _run(force: bool, runs: Path, rulebook: Path, path: Path, folder: Path, log) -> dict | None:
    pb = playbook.load(path)
    anatomies = anatomy.load_all(runs)
    d = due(pb, anatomies)
    if not d["due"] and not force:
        log(f"Research pass not due: {len(d['new_reels'])} new reels since the last pass (one every {EVERY})")
        return None
    if len(anatomies) < MIN_EVIDENCE:
        log("Research pass skipped: fewer than 3 reels are taken apart")
        return None
    book = ledger.load_rulebook(rulebook)
    n = len(pb.get("passes") or []) + 1
    import advice as adv
    try:
        adv.rematch(runs, rulebook, path, log)     # patterns and beliefs moved since the advice was matched
    except Exception as exc:  # noqa: BLE001
        log(f"Research pass {n}: creator advice not compared again ({type(exc).__name__}: {str(exc)[:160]})")
    lds = adv.leads(adv.load_all(runs), pb.get("advice_verdicts") or {})
    lead_ids = [x["id"] for x in lds]
    advice_only = not d["new_reels"]
    limit = MAX_HYPOTHESES if (d["new_reels"] or lds) else 0    # no new evidence, no new hypotheses
    bl = blocks(anatomies, pb, book, runs)
    if lds:
        bl.append(_text(leads_md(lds)))
    if advice_only:
        bl.append(_text("No reel has been added since the last pass: re-check the patterns, and propose hypotheses "
                        "only from the creator-advice leads (each with from_advice), if any."))
    sch = schema(sorted(anatomies), limit, lead_ids)
    bad_words = _guards(runs, anatomies, book)
    extra: list[dict] = []
    attempts, seconds, cost, started = 0, 0.0, 0.0, time.time()
    log(f"Research pass {n}: reading {len(anatomies)} anatomies")
    while True:
        attempts += 1
        res = CALL(bl + extra, sch)
        seconds += float(res.get("seconds") or 0.0)
        cost += float(res.get("cost_usd") or 0.0)
        problems, parts = check(res["data"], anatomies, pb, book, bad_words, limit, lead_ids, advice_only)
        if not problems or attempts >= MAX_ATTEMPTS:
            break
        log(f"Research pass {n}: answer {attempts} had {len(problems)} problems; asking again")
        extra = [_text("Your last answer had these problems; fix them and answer in full again:\n"
                       + "\n".join(f"- {p}" for p in problems))]
    today = datetime.now().strftime("%Y-%m-%d")
    changes = apply(pb, book, parts, anatomies, n, today)
    try:
        squeeze = compress(book, pb, anatomies, runs, n, today, log, bad_words)
    except Exception as exc:  # noqa: BLE001  (a failed compression never loses the patterns)
        log(f"Research pass {n}: compression skipped ({type(exc).__name__}: {str(exc)[:200]})")
        squeeze = None
    squeeze_answer = squeeze.pop("answer", None) if squeeze else None
    record = {"n": n, "at": _now(), "reels": sorted(anatomies), "attempts": attempts,
              "left_out": problems, "model": res.get("model"), "seconds": round(seconds, 1),
              "cost_usd": round(cost, 4), "findings": (res["data"] or {}).get("aspects") or [], **changes,
              "compress": squeeze}
    pb.setdefault("passes", []).append(record)
    pb["version"] = int(pb.get("version") or 0) + 1
    pb["updated"] = _now()
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"pass_{n}.json").write_text(json.dumps({
        "record": record, "prompt_text": bl[0]["text"], "answer": res["data"],
        "compress_answer": squeeze_answer}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    if changes["hypotheses"] or (squeeze and (squeeze["families"] or squeeze["techniques"])):
        book["version"] = int(book.get("version") or 1) + 1
        book["updated"] = today
        ledger.save_rulebook(book, rulebook)
        Path(rulebook).with_name("RULEBOOK.md").write_text(ledger.readable(book), encoding="utf-8")
    playbook.save(pb, path)
    try:
        Path(path).with_name("PLAYBOOK.md").write_text(playbook.readable(book, pb, anatomies), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    if lds:
        log(f"Research pass {n}: creator advice: " + ", ".join(f"{len(v)} {k.replace('_', ' ')}"
                                                              for k, v in changes["advice"].items()))
    log(f"Research pass {n} done in {round(time.time() - started)} s: {len(changes['new'])} new patterns, "
        f"{len(changes['changed'])} changed, {len(changes['kept'])} kept, {len(changes['dropped'])} dropped; "
        f"new hypotheses for the game: {', '.join(changes['hypotheses']) or 'none'}"
        + (f"; {len(problems)} parts left out after {attempts} tries" if problems else ""))
    return record


# ------------------------------------------------------------------ compressing one-reel hypotheses

COMPRESS_BRIEF = HERE / "briefs" / "compressor.md"
KINDS = ["all", "hook"] + playbook.FORMATS


def candidates(book: dict) -> list[dict]:
    """Hypotheses written from one reel that are still in play (active, waiting or on the bench)."""
    return [e for e in book["entries"] if e.get("rank") == "hypothesis" and e.get("status") in ("active", "bench")
            and str(e.get("born_from") or "").startswith("reel-")]


def _candidate_md(e: dict, book: dict, anatomies: dict) -> str:
    t, reel = e["tally"], e["born_from"]
    an = anatomies.get(reel)
    kind = f"{an.get('format')}, {an.get('production') or (an.get('read') or {}).get('production')}" if an else str(
        next((r.get("format") for r in book["reels"] if r["id"] == reel), "?"))
    state = ("waiting for a reel of its kind" if ledger.is_waiting(e, book)
             else "on the bench" if e["status"] == "bench" else "active")
    return (f"- {e['id']} [{e['applies_to']}] (from {reel}: {kind}; {state}; {t['wins']} wins, {t['losses']} losses, "
            f"{t['obvious']} obvious, {t['shared_misses']} shared misses) {e['statement']}")


def compress_blocks(cands: list[dict], book: dict, pb: dict, anatomies: dict) -> list[dict]:
    general = [e for e in book["entries"] if e["status"] in ("active", "common_sense") and e not in cands]
    text = [COMPRESS_BRIEF.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip(), "",
            f"## The hypotheses to decide ({len(cands)})", ""] + [_candidate_md(e, book, anatomies) for e in cands] + [
            "", "## Beliefs already in the rulebook (general; do not repeat them)", ""] + [
            f"- {e['id']} [{e['applies_to']}] {e['statement']}" for e in general] + [
            "", "## The playbook's patterns (do not repeat them)", ""] + [
            f"- {p['id']} [{p['applies_to']}] {p['statement']}" for p in playbook.active_patterns(pb)]
    return [_text("\n".join(text))]


def compress_schema(ids: list[str]) -> dict:
    return _obj({
        "decisions": {"type": "array", "items": _obj({
            "id": {"type": "string", "enum": ids}, "decision": {"type": "string", "enum": ["keep", "family", "technique"]},
            "family": _s(), "technique": _s()})},
        "families": {"type": "array", "items": _obj({
            "key": _s(), "statement": _s(), "applies_to": {"type": "string", "enum": KINDS},
            "aspect": {"type": "string", "enum": ASPECT_KEYS}, "why": _s()})},
    })


def check_compress(data: object, cands: list[dict], book: dict, bad_words=None) -> tuple[list[str], dict]:
    """Problems with a compression answer, and the parts that are fine on their own."""
    empty = {"families": [], "techniques": [], "kept": []}
    if not isinstance(data, dict):
        return ["the answer must be an object"], empty
    born = {e["id"]: e["born_from"] for e in cands}
    problems: list[str] = []
    got: dict[str, dict] = {}
    for d in data.get("decisions") or []:
        if d.get("id") in got:
            problems.append(f"{d.get('id')} has two decisions")
        got[d.get("id")] = d
    for eid in born:
        if eid not in got:
            problems.append(f"{eid} has no decision")
    bad_ids: set = set()
    for eid, d in got.items():
        if eid not in born:
            continue
        if d.get("decision") in ("family", "technique"):
            tech = str(d.get("technique") or "").strip()
            mine = [] if tech else [f"{eid}: a {d['decision']} needs its `technique` line"]
            if bad_words and tech:
                mine += [f"{eid}'s technique: {x}" for x in bad_words(tech, "it")]
            problems += mine
            if mine:
                bad_ids.add(eid)
    fams = {f.get("key"): f for f in data.get("families") or []}
    statements = {e["statement"].strip().lower() for e in book["entries"]}
    good_fams = []
    for key, f in fams.items():
        members = [eid for eid, d in got.items() if d.get("decision") == "family" and d.get("family") == key
                   and eid in born]
        mine = []
        if len({born[m] for m in members}) < 2:
            mine.append(f"family {key}: its members ({', '.join(members) or 'none'}) come from "
                        f"{len({born[m] for m in members})} reel(s); a family needs members from at least 2 reels "
                        "(make them techniques instead)")
        if not str(f.get("statement") or "").strip():
            mine.append(f"family {key}: the statement is empty")
        elif f["statement"].strip().lower() in statements:
            mine.append(f"family {key}: the statement is already in the rulebook")
        if bad_words:
            mine += [f"family {key}: {x}" for x in bad_words(str(f.get("statement") or ""), "it")]
        problems += mine
        ok_members = [m for m in members if m not in bad_ids]
        if not mine and len({born[m] for m in ok_members}) >= 2:
            good_fams.append({**f, "members": ok_members})
    for eid, d in got.items():
        if d.get("decision") == "family" and d.get("family") not in fams:
            problems.append(f"{eid} is in family {d.get('family')!r}, which is not described in `families`")
    in_good = {m for f in good_fams for m in f["members"]}
    techniques = {eid: str(got[eid]["technique"]).strip() for eid in born if eid in got and eid not in bad_ids
                  and (got[eid].get("decision") == "technique" or eid in in_good)}
    kept = [eid for eid in born if eid not in techniques]
    return problems, {"families": good_fams, "techniques": techniques, "kept": kept}


def apply_compress(book: dict, parts: dict, n: int, today: str) -> dict:
    by_id = {e["id"]: e for e in book["entries"]}
    moves: list[dict] = []
    families = []
    for f in parts["families"]:
        parent = ledger.add_entry(book, f["statement"].strip(), f["applies_to"],
                                  source=f"research pass {n}: family of {', '.join(f['members'])}",
                                  born_from=f"research-{n}", today=today,
                                  note=f"research pass {n} ({f.get('aspect', '')}): {f.get('why', '')}")
        parent["family_of"] = list(f["members"])
        families.append({"id": parent["id"], "statement": parent["statement"], "members": list(f["members"])})
        for m in f["members"]:
            by_id[m]["merged_into"] = parent["id"]
    for eid, text in parts["techniques"].items():
        e = by_id[eid]
        e["technique"] = text
        why = (f"merged into {e['merged_into']} (a family the game tests instead); kept as a technique for the writer"
               if e.get("merged_into") else "too specific to test; kept as a technique for the writer")
        ledger._move(e, today, "", e["status"], "technique", f"research pass {n}: {why}", moves)
        e["status"] = "technique"
    ledger._cap(book, book["thresholds"], today, "", moves)
    return {"families": families, "techniques": sorted(parts["techniques"], key=ledger._idnum),
            "kept": parts["kept"]}


def compress(book: dict, pb: dict, anatomies: dict, runs: Path, n: int, today: str, log=print,
             bad_words=None) -> dict | None:
    """One call: every hypothesis written from one reel is kept, folded into a family, or kept as a technique."""
    cands = candidates(book)
    if not cands:
        return None
    bl = compress_blocks(cands, book, pb, anatomies)
    sch = compress_schema([e["id"] for e in cands])
    extra: list[dict] = []
    attempts, seconds, cost = 0, 0.0, 0.0
    while True:
        attempts += 1
        res = CALL(bl + extra, sch)
        seconds += float(res.get("seconds") or 0.0)
        cost += float(res.get("cost_usd") or 0.0)
        problems, parts = check_compress(res["data"], cands, book, bad_words)
        if not problems or attempts >= MAX_ATTEMPTS:
            break
        extra = [_text("Your last answer had these problems; fix them and answer in full again:\n"
                       + "\n".join(f"- {p}" for p in problems))]
    out = apply_compress(book, parts, n, today)
    log(f"Research pass {n}: {len(cands)} one-reel hypotheses compressed into {len(out['families'])} families; "
        f"{len(out['techniques'])} kept as techniques for the writer, {len(out['kept'])} kept in the game"
        + (f"; {len(problems)} parts left as they were after {attempts} tries" if problems else ""))
    return {**out, "left_out": problems, "attempts": attempts, "seconds": round(seconds, 1),
            "cost_usd": round(cost, 4), "answer": res["data"]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("due")
    r = sub.add_parser("run")
    r.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.cmd == "due":
        print(json.dumps(due(playbook.load(), anatomy.load_all()), indent=2))
        return
    run(force=a.force)
    try:
        import db
        db.sync()
    except Exception as exc:  # noqa: BLE001
        print(f"(game.db not updated: {exc})")


if __name__ == "__main__":
    main()
