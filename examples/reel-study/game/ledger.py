"""Bookkeeper for the reel prediction game: rulebook, scoring, promotions, reports."""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RULEBOOK = HERE / "rulebook.json"
RUNS = ROOT / "runs"
RANKS = ["hypothesis", "rule", "core_rule"]
RANK_NAMES = {"hypothesis": "Hypothesis", "rule": "Rule", "core_rule": "Core rule"}
LAYERS = ["job", "shape", "picture", "topic"]
LAYER_NAMES = {"job": "The line's job", "shape": "Shape and pace", "picture": "Picture", "topic": "Topic"}
DEFAULT_THRESHOLDS = {"promote_rule": {"wins": 3, "net": 3, "creators": 2},
                      "promote_core": {"wins": 8, "net": 8, "creators": 4, "max_miss_share": 0.25},
                      "demote": {"recent": 6, "net": -2}, "promote_recent": 0, "retire_net": -3, "retire_reels": 2,
                      "retire_reels_lost": 3, "retire_fast_net": -10, "retire_unwon_net": -6,
                      "retire_idle": 5, "common_sense_obvious": 5, "common_sense_reels": 2, "cap_active": 40,
                      "max_new_per_reel": 3}
FORMAT_ALIASES = {"rant": "opinion"}   # applies_to words that name the same kind of reel as a game format
TALLY_KEYS = ["wins", "obvious", "losses", "shared_misses", "cannot_tell"]
RESULT_KEY = {"win": "wins", "obvious": "obvious", "loss": "losses",
              "shared_miss": "shared_misses", "cannot_tell": "cannot_tell"}
RESULT_TEXT = {"win": "win", "obvious": "obvious", "loss": "loss",
               "shared_miss": "shared miss", "cannot_tell": "cannot tell"}
STATUSES = ["active", "bench", "common_sense", "technique", "retired"]
# technique: too specific to test; kept for the writer as a move seen in a winning reel (research.compress)


def _today() -> str:
    return date.today().isoformat()


def _idnum(eid: str) -> int:
    digits = "".join(ch for ch in str(eid) if ch.isdigit())
    return int(digits) if digits else 0


def _id_key(entry: dict):
    return (_idnum(entry["id"]), entry["id"])


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


# ---------------------------------------------------------------- load / save

def load_rulebook(path: Path = RULEBOOK) -> dict:
    book = json.loads(Path(path).read_text(encoding="utf-8"))
    book.setdefault("version", 1)
    book.setdefault("updated", _today())
    book["thresholds"] = _merge(DEFAULT_THRESHOLDS, book.get("thresholds") or {})
    book.setdefault("reels", [])
    book.setdefault("entries", [])
    for e in book["entries"]:
        e.setdefault("applies_to", "all")
        e.setdefault("rank", "hypothesis")
        e.setdefault("status", "active")
        e.setdefault("source", "")
        e.setdefault("born_from", None)
        e.setdefault("added", book["updated"])
        e.setdefault("note", "")
        tally = e.get("tally") or {}
        e["tally"] = {k: tally.get(k, 0) for k in TALLY_KEYS}
        for k, v in tally.items():
            e["tally"].setdefault(k, v)
        e.setdefault("reels", [])
        e.setdefault("win_creators", [])
        e.setdefault("log", [])
        e.setdefault("history", [])
    return book


def save_rulebook(book: dict, path: Path = RULEBOOK) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(book, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def entry_kind(e: dict) -> str:
    a = e.get("applies_to") or "all"
    return FORMAT_ALIASES.get(a, a)


def _reels_since_added(e: dict, book: dict) -> list[str]:
    """The reels played after the entry was written."""
    order = [r["id"] for r in book["reels"]]
    if isinstance(e.get("added_at_reel"), int):
        return order[e["added_at_reel"]:]
    born = e.get("born_from")
    if born in order:
        return order[order.index(born) + 1:]
    return order if not born else []      # written at the start, or by a research pass after every reel so far


def is_waiting(e: dict, book: dict) -> bool:
    """An active hypothesis for one kind of reel that no reel of its kind has met since it was written. It stays in the
    guessers' rulebook (tagged with its kind, so it is tested the moment such a reel comes) but takes no place under
    the cap, and the page lists it under the reels wanted."""
    if e.get("status") != "active" or e.get("rank") != "hypothesis" or entry_kind(e) in ("all", "hook"):
        return False
    if any((e.get("tally") or {}).get(k) for k in TALLY_KEYS):
        return False
    fmt = {r["id"]: r.get("format") for r in book["reels"]}
    return not any(applies_to_reel(e, fmt.get(r)) for r in _reels_since_added(e, book))


def active_entries(book: dict) -> list[dict]:
    out = []
    for rank in reversed(RANKS):
        group = [e for e in book["entries"] if e.get("status") == "active" and e.get("rank") == rank]
        out.extend(sorted(group, key=_id_key))
    return out


# ---------------------------------------------------------------- small maths

def entry_view(came_true: str, twin_had_it: bool, inverted: bool = False) -> tuple[str, bool]:
    """A claim normally says what its entry predicts. When the guesser wrote the opposite (the entry being broken),
    the judge marks the claim inverted and the verdict is turned round so that it is about the entry: the claim
    coming true means the entry failed here, and the other guesser having the claim means it did not share the
    entry's view."""
    if not inverted or came_true == "cannot_tell":
        return came_true, twin_had_it
    return ("no" if came_true == "yes" else "yes"), (not twin_had_it)


def claim_result(came_true: str, twin_had_it: bool) -> str:
    if came_true == "cannot_tell":
        return "cannot_tell"
    if came_true == "yes":
        return "obvious" if twin_had_it else "win"
    return "shared_miss" if twin_had_it else "loss"


def net(tally: dict) -> float:
    """Wins minus losses: only the claims where the two players differed. An obvious hit (both right) and a shared
    miss (both made the same wrong call) say nothing about beating plain Claude, so they count for neither side.
    (Until 21 Nov 2026 a shared miss cost half a loss; that retired E10 with 46 wins against 31 losses.)"""
    return tally.get("wins", 0) - tally.get("losses", 0)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _record(tally: dict) -> str:
    parts = []
    if tally.get("wins"):
        parts.append(_plural(tally["wins"], "win", "wins"))
    if tally.get("losses"):
        parts.append(_plural(tally["losses"], "loss", "losses"))
    if tally.get("shared_misses"):
        parts.append(_plural(tally["shared_misses"], "shared miss", "shared misses"))
    return f" ({', '.join(parts)})" if parts else ""


def _mmss(t) -> str:
    s = int(float(t))
    return f"{s // 60}:{s % 60:02d}"


def _cell(x) -> str:
    return str(x).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ") if x is not None else ""


def _f1(x: float) -> str:
    return f"{x:.1f}"


# ---------------------------------------------------------------- views

def guesser_view(book: dict, exclude_born_from: str | None = None) -> str:
    lines = [f"# Rulebook (version {book.get('version', 1)})", "",
             "Beliefs about how winning reels are built. The rank says how proven each one is: "
             "a core rule has held on many reels, a rule on a few, a hypothesis is unproven.", ""]
    headings = {"core_rule": "## Core rules", "rule": "## Rules", "hypothesis": "## Hypotheses (unproven)"}
    act = [e for e in active_entries(book)
           if exclude_born_from is None or e.get("born_from") != exclude_born_from]
    for rank in reversed(RANKS):
        group = [e for e in act if e["rank"] == rank]
        if not group:
            continue
        lines.append(headings[rank])
        for e in group:
            lines.append(f"- **{e['id']}** [{e['applies_to']}] {e['statement']}{_record(e['tally'])}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _entry_table(entries: list[dict]) -> list[str]:
    if not entries:
        return ["None yet.", ""]
    out = ["| Entry | Statement | Applies to | Wins | Obvious | Losses | Shared misses | Net | Reels | Source |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for e in entries:
        t = e["tally"]
        out.append("| " + " | ".join(_cell(x) for x in [
            e["id"], e["statement"], e["applies_to"], t["wins"], t["obvious"], t["losses"],
            t["shared_misses"], _f1(net(t)), len(e["reels"]), e.get("source", "")]) + " |")
    out.append("")
    return out


def readable(book: dict) -> str:
    T = book["thresholds"]
    act = active_entries(book)
    pr, pc, dm = T["promote_rule"], T["promote_core"], T["demote"]
    L = [f"# The reel rulebook", "",
         f"Version {book.get('version', 1)}, updated {book.get('updated', '')}. "
         f"{len(act)} active entries, {len(book['reels'])} reels played.", "",
         "## How entries move",
         "Every claim an entry made is checked against what really happened. "
         "A claim that came true and the guesser without the rulebook did not have is a win; "
         "a false claim the other guesser did not make is a loss. Net is wins minus losses. "
         "A claim both guessers made counts for neither side: obvious when it came true, a shared miss when it did not "
         "(both still show how often the belief holds, which the playbook uses). "
         f"A hypothesis becomes a rule at {pr['wins']} wins, net {pr['net']}, on {pr['creators']} creators, "
         f"as long as its recent form is at least {T.get('promote_recent', 0)}: over its last {dm['recent']} reels with "
         "a win or a loss, reels won minus reels lost (each reel counts once, since a reel's rounds repeat its structure). "
         f"A rule becomes a core rule at {pc['wins']} wins, net {pc['net']}, on {pc['creators']} creators, "
         f"with losses at most {int(round(pc['max_miss_share'] * 100))}% of its decisive claims. "
         f"An entry drops a rank when that recent form is {dm['net']} or worse. "
         f"A hypothesis is retired when it has lost on at least {T.get('retire_reels_lost', 3)} reels and on more reels "
         f"than it won, at net {T['retire_net']} or worse; at once when it is plainly wrong (net "
         f"{T.get('retire_fast_net', -10)} or worse, or {T.get('retire_unwon_net', -6)} or worse without winning on a "
         f"single reel) and has lost on {T['retire_reels']} reels; or when it makes no claim on "
         f"{T.get('retire_idle')} reels of its kind in a row. "
         f"{T['common_sense_obvious']} obvious hits on {T['common_sense_reels']} reels and no win moves an entry to common sense. "
         "One reel alone never retires or shelves an entry, because the rounds of one reel repeat the same structure. "
         f"At most {T['cap_active']} entries stay active; the weakest hypotheses wait on the bench.", ""]
    for rank, title in (("core_rule", "Core rules"), ("rule", "Rules"), ("hypothesis", "Hypotheses")):
        L.append(f"## {title}")
        L.extend(_entry_table([e for e in act if e["rank"] == rank]))
    bench = sorted([e for e in book["entries"] if e["status"] == "bench"], key=_id_key)
    L.append("## On the bench")
    if bench:
        L += ["| Entry | Statement | Applies to | Note |", "|---|---|---|---|"]
        for e in bench:
            L.append("| " + " | ".join(_cell(x) for x in [e["id"], e["statement"], e["applies_to"], e["note"]]) + " |")
        L.append("")
    else:
        L += ["None yet.", ""]
    waiting = [e for e in act if is_waiting(e, book)]
    L.append("## Waiting for a reel of their kind")
    L += ([f"- {e['id']} [{e['applies_to']}] {e['statement']}" for e in waiting] or ["None."]) + [""]
    techs = sorted([e for e in book["entries"] if e["status"] == "technique"], key=_id_key)
    L.append("## Techniques (too specific to test; the writer gets them as ideas)")
    L += ([f"- {e['id']} [{e['applies_to']}] {e.get('technique') or e['statement']} (from {e.get('born_from')}"
           + (f"; merged into {e['merged_into']}" if e.get("merged_into") else "") + ")" for e in techs]
          or ["None yet."]) + [""]
    for status, title in (("common_sense", "Common sense (true, but guessed without the rulebook too)"),
                          ("retired", "Retired")):
        group = sorted([e for e in book["entries"] if e["status"] == status], key=_id_key)
        L.append(f"## {title}")
        if group:
            L += ["| Entry | Statement | Applies to | Tally | Note |", "|---|---|---|---|---|"]
            for e in group:
                t = e["tally"]
                tl = (f"{t['wins']} wins, {t['obvious']} obvious, {t['losses']} losses, "
                      f"{t['shared_misses']} shared misses")
                L.append("| " + " | ".join(_cell(x) for x in [e["id"], e["statement"], e["applies_to"], tl, e["note"]]) + " |")
            L.append("")
        else:
            L += ["None yet.", ""]
    L.append("## Reels played")
    if book["reels"]:
        L += ["| Reel | Creator | Views | Format | Played | With the rulebook | Without it | Lead | Hook lead |",
              "|---|---|---|---|---|---|---|---|---|"]
        for r in book["reels"]:
            lead = r.get("lead", 0)
            L.append("| " + " | ".join(_cell(x) for x in [
                r.get("id", ""), r.get("creator") or "", r.get("views") if r.get("views") is not None else "",
                r.get("format") or "", r.get("played", ""),
                f"{r['book']['total']:.2f}", f"{r['twin']['total']:.2f}", f"{lead:+.2f}",
                f"{r['hook']['lead']:+.2f}" if r.get("hook") else ""]) + " |")
        L.append("")
    else:
        L += ["None yet.", ""]
    L.append("## Latest movements")
    reel_idx = {r.get("id"): i for i, r in enumerate(book["reels"])}
    moves = []
    pos = 0
    for e in sorted(book["entries"], key=_id_key):
        for h in e["history"]:
            moves.append(((h.get("date", ""), reel_idx.get(h.get("reel"), -1), pos), e, h))
            pos += 1
    moves.sort(key=lambda m: m[0], reverse=True)
    if moves:
        for _, e, h in moves[:20]:
            L.append(f"- {h.get('date', '')} · {h.get('reel') or 'by hand'} · **{e['id']}** "
                     f"{h.get('from')} → {h.get('to')}: {h.get('why', '')}")
    else:
        L.append("None yet.")
    return "\n".join(L).rstrip() + "\n"


# ---------------------------------------------------------------- closeness

def closeness(scores: list[dict], confidences: list[int]) -> dict:
    exp = {k: sum(c * s[k] for s, c in zip(scores, confidences)) / 100 for k in LAYERS}
    ends = sum(c * (1 if s["ends_right"] else 0) for s, c in zip(scores, confidences)) / 100
    expected = {k: round(v, 2) for k, v in exp.items()}
    expected["total"] = round(sum(exp.values()), 2)
    expected["ends"] = round(ends, 2)
    first = scores[0]
    top = {k: first[k] for k in LAYERS}
    top["total"] = sum(first[k] for k in LAYERS)
    top["ends"] = 1.0 if first["ends_right"] else 0.0
    best = max(sum(s[k] for k in LAYERS) for s in scores)
    return {"expected": expected, "top": top, "best_total": round(float(best), 2)}


# ---------------------------------------------------------------- apply_reel

def _move(entry: dict, today: str, reel_id: str, frm: str, to: str, why: str, moves: list[dict]) -> None:
    entry["history"].append({"date": today, "reel": reel_id, "from": frm, "to": to, "why": why})
    moves.append({"id": entry["id"], "statement": entry["statement"], "from": frm, "to": to, "why": why})


def _reels_with(entry: dict, kinds: tuple[str, ...]) -> int:
    """How many different reels gave this entry a result of one of these kinds."""
    return len({x["reel"] for x in entry["log"] if x["result"] in kinds})


def recent_net(entry: dict, n: int) -> int:
    """Recent form over the entry's last n reels with a decisive claim (a win or a loss): each reel counts once,
    +1 when it won more than it lost there, -1 when it lost more, 0 for a tie. Per reel, not per claim, because the
    rounds of one reel repeat its structure: E10 lost 15 claims on one talking-head reel and would otherwise have
    been judged on that reel alone."""
    per: dict[str, int] = {}
    for x in entry["log"]:
        if x["result"] in ("win", "loss"):
            per[x["reel"]] = per.get(x["reel"], 0) + (1 if x["result"] == "win" else -1)
    last = list(per.values())[-n:]
    return sum((v > 0) - (v < 0) for v in last)


def reel_record(entry: dict) -> tuple[int, int]:
    """(reels won, reels lost): per reel, did its wins outnumber its losses there, or the other way round."""
    per: dict[str, int] = {}
    for x in entry["log"]:
        if x["result"] in ("win", "loss"):
            per[x["reel"]] = per.get(x["reel"], 0) + (1 if x["result"] == "win" else -1)
    return sum(v > 0 for v in per.values()), sum(v < 0 for v in per.values())


def retire_reason(e: dict, T: dict) -> str | None:
    """Why a hypothesis should be retired, or None. Counted per reel, like recent form (since 21 Nov 2026):
    it lost on at least retire_reels_lost reels, on more reels than it won, at net retire_net or worse; or, the fast
    lane for a belief that is plainly wrong (net retire_fast_net or worse, or retire_unwon_net or worse without winning
    on a single reel), once it has lost on retire_reels reels. One reel alone never retires it.
    (Before: net -3 with a loss on any 2 reels, which retired E73 after 4 losses on two reels it barely touched.)"""
    t = e["tally"]
    n = net(t)
    won, lost = reel_record(e)
    plain = n <= T.get("retire_fast_net", -10) or (won == 0 and n <= T.get("retire_unwon_net", -6))
    if plain and lost >= T["retire_reels"]:
        return (f"net {_f1(n)} ({t['wins']} wins, {t['losses']} losses), lost on {lost} reels and won on {won}: "
                "plainly wrong")
    if lost >= T.get("retire_reels_lost", 3) and lost > won and n <= T["retire_net"]:
        return f"lost on {lost} reels and won on {won}; net {_f1(n)} ({t['wins']} wins, {t['losses']} losses)"
    return None


def _decide(e: dict, T: dict, today: str, reel_id: str, moves: list[dict]) -> None:
    """Move one active entry by its record: retire, demote, promote or shelve as common sense."""
    t = e["tally"]
    n = net(t)
    rank = e["rank"]
    window = T["demote"]["recent"]
    recent = recent_net(e, window)
    why = retire_reason(e, T) if rank == "hypothesis" else None
    if why:
        _move(e, today, reel_id, "active", "retired", why, moves)
        e["status"] = "retired"
        return
    if rank in ("rule", "core_rule") and recent <= T["demote"]["net"]:
        new = RANKS[RANKS.index(rank) - 1]
        _move(e, today, reel_id, rank, new, f"form over its last {window} reels {recent:+d} "
              f"(reels won minus reels lost)", moves)
        e["rank"] = new
        return
    steady = recent >= T.get("promote_recent", 0)   # no promotion on a losing streak (E10 went up and down twice)
    if rank == "hypothesis":
        pr = T["promote_rule"]
        if t["wins"] >= pr["wins"] and n >= pr["net"] and len(e["win_creators"]) >= pr["creators"] and steady:
            _move(e, today, reel_id, "hypothesis", "rule",
                  f"{t['wins']} wins against {t['losses']} losses on {len(e['win_creators'])} creators "
                  f"(form over its last {window} reels {recent:+d})", moves)
            e["rank"] = "rule"
            return
    if rank == "rule":
        pc = T["promote_core"]
        decisive = t["wins"] + t["losses"]
        share = t["losses"] / decisive if decisive else 0.0
        if (t["wins"] >= pc["wins"] and n >= pc["net"] and len(e["win_creators"]) >= pc["creators"]
                and share <= pc["max_miss_share"] and steady):
            _move(e, today, reel_id, "rule", "core_rule",
                  f"{t['wins']} wins against {t['losses']} losses on {len(e['win_creators'])} creators, "
                  f"losses {int(round(share * 100))}% of decisive claims", moves)
            e["rank"] = "core_rule"
            return
    obvious_on = _reels_with(e, ("obvious",))
    if t["obvious"] >= T["common_sense_obvious"] and t["wins"] == 0 and obvious_on >= T["common_sense_reels"]:
        _move(e, today, reel_id, "active", "common_sense",
              f"{t['obvious']} obvious hits on {obvious_on} reels and no wins", moves)
        e["status"] = "common_sense"


def applies_to_reel(e: dict, fmt: str | None) -> bool:
    a = FORMAT_ALIASES.get(e.get("applies_to") or "all", e.get("applies_to") or "all")
    return a in ("all", "hook") or (bool(fmt) and a == fmt)


def _idle(book: dict, reel: dict, touched: set, T: dict, today: str, moves: list[dict]) -> None:
    """A hypothesis that makes no claim on RETIRE_IDLE reels of its kind in a row never applies: retire it."""
    limit = int(T.get("retire_idle") or 0)
    for e in book["entries"]:
        if e["status"] != "active" or e["rank"] != "hypothesis" or e.get("born_from") == reel["id"]:
            continue
        if not applies_to_reel(e, reel.get("format")):
            continue
        e["idle_reels"] = 0 if e["id"] in touched else int(e.get("idle_reels") or 0) + 1
        if limit and e["idle_reels"] >= limit:
            _move(e, today, reel["id"], "active", "retired",
                  f"made no claim on its last {e['idle_reels']} {reel.get('format') or ''} reels: it never applies", moves)
            e["status"] = "retired"


def rerank(book: dict, today: str, why: str = "scoring changed", may_revive=None) -> list[dict]:
    """Judge every entry again on its record so far under the current rules (no claim is re-scored): retired entries
    that only fell on shared misses come back as hypotheses, then every active entry is decided as after a reel, and
    each hypothesis's idle count is rebuilt from the reels played since it was added."""
    moves: list[dict] = []
    revived: set = set()
    T = book["thresholds"]
    order = [r["id"] for r in book["reels"]]
    fmt = {r["id"]: r.get("format") for r in book["reels"]}
    for e in book["entries"]:
        last = (e.get("history") or [{}])[-1]
        by_record = e["status"] == "retired" and str(last.get("why", "")).startswith(("net ", "lost on "))
        if by_record and not retire_reason(e, T) and (may_revive is None or may_revive(e)):
            won, lost = reel_record(e)
            _move(e, today, "", "retired", "active", f"{why}: net {_f1(net(e['tally']))} "
                  f"({e['tally']['wins']} wins, {e['tally']['losses']} losses), lost on {lost} reels and won on "
                  f"{won}; that no longer retires it", moves)
            e["status"], e["rank"] = "active", "hypothesis"
            e["idle_reels"] = 0          # it could make no claim while retired
            revived.add(e["id"])
    for e in sorted(book["entries"], key=lambda x: (_idnum(x["id"]), x["id"])):
        if e["status"] == "active":
            _decide(e, T, today, "", moves)
        if e["status"] == "active" and e["rank"] == "hypothesis" and e["id"] not in revived:
            born = e.get("born_from")
            after = order[order.index(born) + 1:] if born in order else (order if not born else [])
            claimed = {x["reel"] for x in e["log"]}
            run = 0
            for rid in after:
                if applies_to_reel(e, fmt.get(rid)):
                    run = 0 if rid in claimed else run + 1
            e["idle_reels"] = run
    _cap(book, T, today, "", moves)
    return moves


def _cap(book: dict, T: dict, today: str, reel_id: str, moves: list[dict]) -> None:
    """At most cap_active entries stay active: the weakest hypotheses wait on the bench, the best come back.
    Hypotheses still waiting for a reel of their kind take no place under the cap."""
    cap = T["cap_active"]
    while True:
        active = [e for e in book["entries"] if e["status"] == "active" and not is_waiting(e, book)]
        if len(active) <= cap:
            break
        hyps = [e for e in active if e["rank"] == "hypothesis"]
        if not hyps:
            break
        weakest = min(hyps, key=lambda e: (net(e["tally"]), len(e["reels"]), e.get("added", ""), _idnum(e["id"]), e["id"]))
        _move(weakest, today, reel_id, "active", "bench",
              f"over the cap of {cap} active entries; weakest hypothesis (net {_f1(net(weakest['tally']))})", moves)
        weakest["status"] = "bench"
    while True:
        active = [e for e in book["entries"] if e["status"] == "active" and not is_waiting(e, book)]
        if len(active) >= cap:
            break
        cands = [e for e in book["entries"]
                 if e["status"] == "bench" and not str(e.get("note", "")).startswith("waiting")]
        if not cands:
            break
        best = min(cands, key=lambda e: (-net(e["tally"]), _idnum(e["id"]), e["id"]))
        _move(best, today, reel_id, "bench", "active",
              f"room under the cap of {cap}; best benched entry (net {_f1(net(best['tally']))})", moves)
        best["status"] = "active"


def apply_reel(book: dict, reel: dict, results: list[dict], today: str) -> list[dict]:
    T = book["thresholds"]
    reel_id = reel["id"]
    creator = (reel.get("creator") or "").strip().lower() or reel_id
    by_id = {e["id"]: e for e in book["entries"]}
    touched: set[str] = set()
    for r in results:
        e = by_id.get(r.get("id"))
        if e is None or e.get("born_from") == reel_id:
            continue
        res = claim_result(r["came_true"], bool(r.get("twin_had_it")))
        e["tally"][RESULT_KEY[res]] = e["tally"].get(RESULT_KEY[res], 0) + 1
        e["log"].append({"reel": reel_id, "round": r.get("round"), "t": _mmss(r.get("t0", 0)),
                         "claim": r.get("claim", ""), "result": res, "why": r.get("why", "")})
        if reel_id not in e["reels"]:
            e["reels"].append(reel_id)
        if res == "win" and creator not in e["win_creators"]:
            e["win_creators"].append(creator)
        touched.add(e["id"])

    moves: list[dict] = []
    for eid in sorted(touched, key=lambda i: (_idnum(i), i)):
        e = by_id[eid]
        if e["status"] == "active":
            _decide(e, T, today, reel_id, moves)
    _idle(book, reel, touched, T, today, moves)

    _cap(book, T, today, reel_id, moves)
    return moves


def add_entry(book: dict, statement: str, applies_to: str = "all", source: str = "",
              born_from: str | None = None, today: str | None = None, note: str = "") -> dict:
    top = max((_idnum(e["id"]) for e in book["entries"]), default=0)
    entry = {"id": f"E{top + 1:02d}", "statement": statement, "applies_to": applies_to,
             "added_at_reel": len(book.get("reels") or []),
             "rank": "hypothesis", "status": "active", "source": source, "born_from": born_from,
             "added": today or _today(), "note": note,
             "tally": {k: 0 for k in TALLY_KEYS}, "reels": [], "win_creators": [], "log": [], "history": []}
    book["entries"].append(entry)
    return entry


# ---------------------------------------------------------------- score_reel

def _read(path: Path, problems: list[str]):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        problems.append(f"missing file: {path}")
    except (ValueError, OSError) as exc:
        problems.append(f"unreadable file {path}: {exc}")
    return None


def _avg(rows: list[dict]) -> dict:
    keys = LAYERS + ["total", "ends"]
    return {k: round(sum(r[k] for r in rows) / len(rows), 2) for k in keys}


def _load_round(run: Path, rd: dict, problems: list[str]) -> tuple:
    k = rd["round"]
    d = run / "rounds" / f"round_{k}"
    lock = _read(d / "lock.json", problems)
    ab = _read(d / "ab.json", problems)
    gb = _read(d / "guess_book.json", problems)
    gt = _read(d / "guess_twin.json", problems)
    v1 = _read(d / "judge" / "verdict_1.json", problems)
    v2 = _read(d / "judge" / "verdict_2.json", problems)
    out = (rd, lock, ab, gb, gt, v1, v2)
    if ab is not None and (ab.get("A") not in ("book", "twin") or ab.get("B") not in ("book", "twin")
                           or ab.get("A") == ab.get("B")):
        problems.append(f"round {k}: ab.json must map A and B to book and twin")
        ab = None
    if v1 is not None:
        for letter in ("A", "B"):
            who = ab.get(letter) if ab else None
            g = {"book": gb, "twin": gt}.get(who)
            lst = v1.get(letter)
            if not isinstance(lst, list):
                problems.append(f"round {k}: verdict_1 has no list for {letter}")
                continue
            if g is not None and len(lst) != len(g.get("candidates", [])):
                problems.append(f"round {k}: verdict_1 {letter} has {len(lst)} scores for "
                                f"{len(g.get('candidates', []))} candidates")
            for i, s in enumerate(lst):
                for layer in LAYERS:
                    v = s.get(layer) if isinstance(s, dict) else None
                    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 3:
                        problems.append(f"round {k}: verdict_1 {letter}[{i}].{layer} must be a number 0-3, got {v!r}")
                if not isinstance(s, dict) or not isinstance(s.get("ends_right"), bool):
                    problems.append(f"round {k}: verdict_1 {letter}[{i}].ends_right must be a bool")
    if v2 is not None and gb is not None:
        claims = {c.get("id"): c for c in v2.get("claims", [])}
        for c in v2.get("claims", []):
            if c.get("came_true") not in ("yes", "no", "cannot_tell"):
                problems.append(f"round {k}: verdict_2 {c.get('id')} came_true must be yes, no or cannot_tell")
        for u in gb.get("rules_used", []):
            if u.get("id") not in claims:
                problems.append(f"round {k}: rules_used {u.get('id')} has no claim in verdict_2")
    return out


def _is_hook(rd: dict) -> bool:
    return rd["round"] == 0 or bool(rd.get("hook"))


def score_reel(run: Path, rulebook_path: Path = RULEBOOK, fmt: str | None = None,
               today: str | None = None, redo: bool = False, only_rounds: list[int] | None = None) -> dict:
    run = Path(run)
    rulebook_path = Path(rulebook_path)
    today = today or _today()
    if redo and only_rounds is not None:
        raise SystemExit("use --redo without --rounds")
    problems: list[str] = []
    reel = _read(run / "vault" / "reel.json", problems)
    pieces_doc = _read(run / "vault" / "pieces.json", problems)
    book = load_rulebook(rulebook_path)
    rec = None
    scored_before: list[int] = []
    if reel is not None:
        rec = next((r for r in book["reels"] if r.get("id") == reel["id"]), None)
        if rec is not None:
            scored_before = sorted(rec["scored_rounds"]) if "scored_rounds" in rec else sorted(
                r["round"] for r in reel.get("rounds", []) if r["round"] != 0)
    if only_rounds is not None and reel is not None:
        if not only_rounds:
            raise SystemExit("no rounds given")
        if rec is None:
            raise SystemExit(f"{reel['id']} has not been scored yet; score it without --rounds first")
        have = {r["round"] for r in reel.get("rounds", [])}
        for k in only_rounds:
            if k in scored_before:
                raise SystemExit(f"round {k} of {reel['id']} is already scored")
            if k not in have:
                raise SystemExit(f"round {k} is not in the reel.json of {reel['id']}")
    rounds_data = []
    apply_set: set[int] = set()
    if reel is not None:
        all_rounds = {r["round"]: r for r in reel.get("rounds", [])}
        if only_rounds is None:
            want = sorted(all_rounds)
            apply_set = set(want)
        else:
            want = sorted((set(scored_before) | set(only_rounds)) & set(all_rounds))
            apply_set = set(only_rounds)
        for k in want:
            rounds_data.append(_load_round(run, all_rounds[k], problems))
    if problems:
        raise SystemExit("Cannot score the reel:\n" + "\n".join(f"- {p}" for p in problems))

    reel_id = reel["id"]
    if only_rounds is None:
        if rec is not None:
            if not redo:
                raise SystemExit(f"{reel_id} is already scored; use --redo")
            before = run / "rulebook_before.json"
            if not before.exists():
                raise SystemExit(f"cannot redo {reel_id}: {before} is missing")
            shutil.copyfile(before, rulebook_path)
            book = load_rulebook(rulebook_path)
            rec = None
        shutil.copyfile(rulebook_path, run / "rulebook_before.json")

    born_here = {e["id"] for e in book["entries"] if e.get("born_from") == reel_id}
    pieces = {p["i"]: p for p in pieces_doc.get("pieces", [])}
    per_round = []
    results = []
    for rd, lock, ab, gb, gt, v1, v2 in rounds_data:
        side = {ab["A"]: ("A", gb if ab["A"] == "book" else gt), ab["B"]: ("B", gb if ab["B"] == "book" else gt)}
        cl = {}
        for who in ("book", "twin"):
            letter, g = side[who]
            cl[who] = closeness(v1[letter], [c["confidence"] for c in g["candidates"]])
        twin_letter = side["twin"][0]
        book_letter = side["book"][0]
        seen = None
        if _is_hook(rd):
            sp = run / "rounds" / f"round_{rd['round']}" / "judge" / "seen.md"
            if sp.exists():
                seen = sp.read_text(encoding="utf-8")
        per_round.append({
            "letters": {"book": book_letter, "twin": twin_letter},
            "rd": rd, "lock": lock, "gb": gb, "gt": gt, "v1": v1, "v2": v2, "cl": cl, "seen": seen,
            "not_counted": sorted({c["id"] for c in v2.get("claims", []) if c["id"] in born_here}),
            "both_missed": list(v1.get("both_missed", [])),
            "only_twin_got": list(v1.get(f"only_{twin_letter}_got", [])),
            "only_book_got": list(v1.get(f"only_{book_letter}_got", [])),
            "piece": pieces.get(rd.get("predict"))})
        if rd["round"] not in apply_set:
            continue
        claim_text = {u.get("id"): u.get("claim", "") for u in gb.get("rules_used", [])}
        for c in v2.get("claims", []):
            ct, th = entry_view(c["came_true"], bool(c.get("twin_had_it")), bool(c.get("inverted")))
            why = c.get("why", "") + (" (the claim said the opposite of the entry, so the verdict is turned round)"
                                      if c.get("inverted") else "")
            results.append({"round": rd["round"], "t0": rd["t0"], "id": c["id"],
                            "claim": claim_text.get(c["id"], ""), "came_true": ct, "twin_had_it": th, "why": why})
    if fmt:
        reel["format"] = fmt
    elif rec is not None and rec.get("format"):
        reel["format"] = rec["format"]
    dealt = rec.get("rulebook_version", book["version"]) if rec is not None else reel.get("rulebook_version", book["version"])
    played = rec.get("played", today) if rec is not None else today
    movements = apply_reel(book, reel, results, today)
    not_counted = sorted({r["id"] for r in results if r["id"] in born_here}, key=lambda i: (_idnum(i), i))

    avg = {who: _avg([pr["cl"][who]["expected"] for pr in per_round]) for who in ("book", "twin")}
    lead = round(avg["book"]["total"] - avg["twin"]["total"], 2)
    lead_layers = {k: round(avg["book"][k] - avg["twin"][k], 2) for k in LAYERS + ["total", "ends"]}
    hook_pr = next((pr for pr in per_round if pr["rd"]["round"] == 0), None)
    hook = None
    if hook_pr is not None:
        hb, ht = hook_pr["cl"]["book"]["expected"]["total"], hook_pr["cl"]["twin"]["expected"]["total"]
        hook = {"book": hb, "twin": ht, "lead": round(hb - ht, 2)}
    new_rec = {"id": reel_id, "creator": reel.get("creator", ""), "views": reel.get("views"),
               "url": reel.get("url", ""), "format": reel.get("format"), "played": played,
               "rulebook_version": dealt, "rounds": len(per_round),
               "scored_rounds": sorted(pr["rd"]["round"] for pr in per_round), "hook": hook,
               "book": avg["book"], "twin": avg["twin"], "lead": lead}
    if only_rounds is not None:
        idx = next(i for i, r in enumerate(book["reels"]) if r.get("id") == reel_id)
        book["reels"][idx] = new_rec
    else:
        book["reels"].append(new_rec)
    book["version"] = book.get("version", 1) + 1
    book["updated"] = today
    save_rulebook(book, rulebook_path)
    (rulebook_path.parent / "RULEBOOK.md").write_text(readable(book), encoding="utf-8")
    moved_title = "Entries that moved"
    if only_rounds is not None:
        moved_title += f" (scoring round{'s' if len(only_rounds) > 1 else ''} {', '.join(str(k) for k in sorted(only_rounds))})"
    report = _report(reel, dealt, played, per_round, avg, lead_layers, movements, moved_title, hook)
    (run / "report.md").write_text(report, encoding="utf-8")
    return {"reel": reel_id, "book": avg["book"], "twin": avg["twin"], "lead": lead, "hook": hook,
            "movements": movements, "not_counted": not_counted,
            "results": [{"id": r["id"], "round": r["round"],
                         "result": "not_counted" if r["id"] in born_here
                         else claim_result(r["came_true"], r["twin_had_it"])} for r in results]}


def _candidate_lines(guess: dict, scores: list[dict]) -> list[str]:
    out = []
    for c, s in zip(guess["candidates"], scores):
        tot = sum(s[k] for k in LAYERS)
        n = lambda x: f"{x:g}" if isinstance(x, int) else f"{x:.1f}"
        line = (f"- {c['confidence']}%: said \"{c.get('said', '')}\" · shown: {c.get('shown', '')} · "
                f"on screen: \"{c.get('on_screen_text', '')}\" · job {c.get('job', '')} · "
                f"ends: {'yes' if c.get('ends') else 'no'} → job {n(s['job'])}, shape {n(s['shape'])}, "
                f"picture {n(s['picture'])}, topic {n(s['topic'])} = {n(tot)}.")
        if s.get("note"):
            line += f" {s['note']}"
        out.append(line)
    return out


def _judge_line(per_round: list[dict]) -> str:
    """Who judged: Opus (reels 1-3), or Jev with Opus re-checking the claims Jev was unsure of."""
    jev = [pr for pr in per_round if str((pr.get("v1") or {}).get("judge", "")).startswith("jev")]
    if not jev:
        return "Judged by Opus."
    rechecked = sum(len((pr.get("v2") or {}).get("rechecked_ids") or []) for pr in jev)
    claims = sum(len((pr.get("v2") or {}).get("claims") or []) for pr in jev)
    return (f"Judged by Jev ({jev[0]['v1']['judge']}); Opus re-checked the {rechecked} of {claims} rulebook claims "
            "Jev was unsure of.")


def _report(reel: dict, dealt, today: str, per_round: list[dict], avg: dict, lead: dict,
            movements: list[dict], moved_title: str = "Entries that moved", hook: dict | None = None) -> str:
    views = reel.get("views")
    try:
        views_txt = f"{int(views):,}" if views not in (None, "") else "not given"
    except (TypeError, ValueError):
        views_txt = str(views)
    n = len(per_round)
    L = [f"# {reel['id']}: game report", "",
         f"Played {today} against rulebook version {dealt}. Creator: {reel.get('creator') or 'not given'}. "
         f"Views: {views_txt}. Format: {reel.get('format') or 'not labelled'}. "
         f"Length: {float(reel.get('duration') or 0):.2f} s. {_judge_line(per_round)}", "",
         f"## Score (average over {n} rounds, each layer 0-3)", "",
         "| Layer | With the rulebook | Without it | Lead |", "|---|---|---|---|"]
    for k in LAYERS:
        L.append(f"| {LAYER_NAMES[k]} | {avg['book'][k]:.2f} | {avg['twin'][k]:.2f} | {lead[k]:+.2f} |")
    L.append(f"| **Total (of 12)** | {avg['book']['total']:.2f} | {avg['twin']['total']:.2f} | {lead['total']:+.2f} |")
    if hook:
        L.append(f"| Hook round alone (of 12) | {hook['book']:.2f} | {hook['twin']:.2f} | {hook['lead']:+.2f} |")
    L.append(f"| Called the ending right (share) | {avg['book']['ends']:.2f} | {avg['twin']['ends']:.2f} | {lead['ends']:+.2f} |")
    L += ["", "## Round by round", ""]
    for pr in per_round:
        rd = pr["rd"]
        label = "Hook round" if _is_hook(rd) else f"Round {rd['round']}"
        L.append(f"### {label}: predicting {_mmss(rd['t0'])} to {_mmss(rd['t1'])}")
        L.append("")
        if pr.get("seen"):
            L.append("**What the guessers were told:**")
            L.append("")
            L.extend(("> " + ln).rstrip() for ln in pr["seen"].strip().splitlines())
            L.append("")
        actual = (pr["v1"].get("actual") or {}).get("summary", "")
        said = f" Said: \"{pr['piece'].get('said', '')}\"" if pr["piece"] else ""
        L.append(f"**What really happened:** {actual}{said}")
        L.append("")
        for who, label, g in (("book", "With the rulebook", pr["gb"]), ("twin", "Without it", pr["gt"])):
            L.append(f"**{label}** (expected {pr['cl'][who]['expected']['total']:.2f}/12)")
            L.extend(_candidate_lines(g, pr["v1"]["A" if _letter_of(pr, who) == "A" else "B"]))
            L.append("")
        if pr["both_missed"]:
            L.append("**Both missed:** " + "; ".join(pr["both_missed"]))
        if pr["only_book_got"]:
            L.append("**Only the rulebook guess got:** " + "; ".join(pr["only_book_got"]))
        if pr["only_twin_got"]:
            L.append("**Only the guess without it got:** " + "; ".join(pr["only_twin_got"]))
        L.append("")
        claims = pr["v2"].get("claims", [])
        if claims:
            text = {u.get("id"): u.get("claim", "") for u in pr["gb"].get("rules_used", [])}
            L += ["| Entry | Its claim | Came true | Other guesser had it | Result for the entry | Why |",
                  "|---|---|---|---|---|---|"]
            for c in claims:
                inv = bool(c.get("inverted"))
                res = claim_result(*entry_view(c["came_true"], bool(c.get("twin_had_it")), inv))
                shown = "not counted" if c["id"] in pr["not_counted"] else RESULT_TEXT[res]
                L.append("| " + " | ".join(_cell(x) for x in [
                    c["id"], text.get(c["id"], "") + (" (the opposite of what the entry says)" if inv else ""),
                    c["came_true"], "yes" if c.get("twin_had_it") else "no",
                    shown, c.get("why", "")]) + " |")
            L.append("")
            if pr["not_counted"]:
                L.append("Not counted (born from this reel): " + ", ".join(pr["not_counted"]))
                L.append("")
    L.append(f"## {moved_title}")
    if movements:
        for m in movements:
            L.append(f"- **{m['id']}** {m['from']} → {m['to']}: {m['why']}")
    else:
        L.append("None this reel.")
    L += ["", "## Surprises (raw material for new hypotheses)"]
    any_surprise = False
    for pr in per_round:
        items = list(pr["both_missed"]) + ["the guess without the rulebook got: " + x for x in pr["only_twin_got"]]
        for it in items:
            L.append(f"- Round {pr['rd']['round']} ({_mmss(pr['rd']['t0'])}): {it}")
            any_surprise = True
    if not any_surprise:
        L.append("None recorded.")
    L += ["", "## Fair play",
          "| Round | Guesses locked at | Vault sealed while guessing | Rulebook guess fingerprint | "
          "Other guess fingerprint | Files the rulebook guesser opened | Files the other opened |",
          "|---|---|---|---|---|---|---|"]
    for pr in per_round:
        lk = pr["lock"]

        def files(g):
            fs = g.get("files_opened", []) or []
            return f"{len(fs)}" + (": " + ", ".join(fs) if fs else "")
        L.append("| " + " | ".join(_cell(x) for x in [
            f"{pr['rd']['round']} (hook)" if _is_hook(pr["rd"]) else pr["rd"]["round"], lk.get("locked_at", ""), "yes" if lk.get("sealed_when_locked") else "no",
            str(lk.get("book_sha256", ""))[:12], str(lk.get("twin_sha256", ""))[:12],
            files(pr["gb"]), files(pr["gt"])]) + " |")
    return "\n".join(L).rstrip() + "\n"


def _letter_of(pr: dict, who: str) -> str:
    return pr["letters"][who]


# ---------------------------------------------------------------- CLI

def _cmd_score(a) -> int:
    rounds = [int(x) for x in a.rounds.split(",") if x.strip()] if a.rounds else None
    out = score_reel(Path(a.runs) / a.reel_id, Path(a.rulebook), fmt=a.format, redo=a.redo, only_rounds=rounds)
    print(f"{out['reel']}: with the rulebook {out['book']['total']:.2f}/12, without it "
          f"{out['twin']['total']:.2f}/12, lead {out['lead']:+.2f}")
    for k in LAYERS:
        print(f"  {LAYER_NAMES[k]}: {out['book'][k]:.2f} vs {out['twin'][k]:.2f}")
    print(f"  Called the ending right: {out['book']['ends']:.2f} vs {out['twin']['ends']:.2f}")
    if out.get("hook"):
        print(f"  Hook round alone: {out['hook']['book']:.2f} vs {out['hook']['twin']:.2f}")
    for m in out["movements"]:
        print(f"  moved {m['id']} {m['from']} -> {m['to']}: {m['why']}")
    print(f"report: {Path(a.runs) / a.reel_id / 'report.md'}")
    return 0


def _cmd_render(a) -> int:
    p = Path(a.rulebook)
    (p.parent / "RULEBOOK.md").write_text(readable(load_rulebook(p)), encoding="utf-8")
    print(p.parent / "RULEBOOK.md")
    return 0


def _cmd_add(a) -> int:
    p = Path(a.rulebook)
    book = load_rulebook(p)
    e = add_entry(book, a.statement, a.applies_to, a.source, a.born_from, note=a.note)
    save_rulebook(book, p)
    (p.parent / "RULEBOOK.md").write_text(readable(book), encoding="utf-8")
    print(e["id"])
    return 0


def _cmd_set(a) -> int:
    p = Path(a.rulebook)
    book = load_rulebook(p)
    e = next((x for x in book["entries"] if x["id"] == a.entry_id), None)
    if e is None:
        raise SystemExit(f"no entry {a.entry_id}")
    if a.status and a.status != e["status"]:
        e["history"].append({"date": _today(), "reel": None, "from": e["status"], "to": a.status,
                             "why": "set by hand"})
        e["status"] = a.status
    if a.note is not None:
        e["note"] = a.note
    if a.statement is not None:
        e["statement"] = a.statement
    if a.applies_to is not None:
        e["applies_to"] = a.applies_to
    save_rulebook(book, p)
    (p.parent / "RULEBOOK.md").write_text(readable(book), encoding="utf-8")
    print(f"{e['id']}: {e['status']}")
    return 0


def _creator_key(creator: str | None, reel_id: str) -> str:
    return (creator or "").strip().lower() or reel_id


def set_reel_info(book: dict, reel_id: str, creator: str | None = None, views: int | None = None,
                  url: str | None = None) -> list[str]:
    """Record who made a scored reel and how it did. The creator also re-labels the wins this reel gave
    (`win_creators` holds the reel id while the creator is unknown). Returns warnings for any rule or core rule
    that no longer has wins on enough creators; ranks are never changed here."""
    rec = next((r for r in book["reels"] if r.get("id") == reel_id), None)
    if rec is None:
        raise SystemExit(f"{reel_id} has not been scored yet")
    if creator is not None:
        old, new = _creator_key(rec.get("creator"), reel_id), _creator_key(creator, reel_id)
        rec["creator"] = creator.strip()
        for e in book["entries"]:
            if old in e["win_creators"]:
                e["win_creators"] = list(dict.fromkeys(new if c == old else c for c in e["win_creators"]))
    if views is not None:
        rec["views"] = views
    if url is not None:
        rec["url"] = url
    T, warn = book["thresholds"], []
    for e in book["entries"]:
        need = {"rule": T["promote_rule"]["creators"], "core_rule": T["promote_core"]["creators"]}.get(e["rank"])
        if need and e["status"] == "active" and len(e["win_creators"]) < need:
            warn.append(f"{e['id']} is a {RANK_NAMES[e['rank']].lower()} but now has wins on only "
                        f"{len(e['win_creators'])} creator(s); its rank was left as it is.")
    return warn


def update_reel_info(reel_id: str, creator: str | None = None, views: int | None = None, url: str | None = None,
                     rulebook_path: Path = RULEBOOK, runs: Path = RUNS) -> list[str]:
    """set_reel_info plus everything that must follow it: the saved rulebook, RULEBOOK.md, the run's vault
    reel.json and the report.md header line. Returns the warnings."""
    p, run = Path(rulebook_path), Path(runs) / reel_id
    book = load_rulebook(p)
    warnings = list(set_reel_info(book, reel_id, creator, views, url))
    save_rulebook(book, p)
    (p.parent / "RULEBOOK.md").write_text(readable(book), encoding="utf-8")
    rec = next(r for r in book["reels"] if r["id"] == reel_id)
    vault = run / "vault" / "reel.json"
    try:   # the run's own record, so a later redo keeps it
        reel = json.loads(vault.read_text(encoding="utf-8"))
        reel.update({k: rec.get(k) for k in ("creator", "views", "url")})
        vault.write_text(json.dumps(reel, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        warnings.append(f"{vault} could not be updated (missing, or the run is sealed)")
    report = run / "report.md"
    if report.exists():
        v = rec.get("views")
        line = (f"Creator: {rec.get('creator') or 'not given'}. "
                f"Views: {f'{int(v):,}' if v not in (None, '') else 'not given'}. ")
        text = re.sub(r"Creator: .*?\. Views: [^.]*\. ", lambda _m: line, report.read_text(encoding="utf-8"), count=1)
        report.write_text(text, encoding="utf-8")
    return warnings


def _cmd_reel(a) -> int:
    for w in update_reel_info(a.reel_id, a.creator, a.views, a.url, Path(a.rulebook), Path(a.runs)):
        print("warning:", w)
    rec = next(r for r in load_rulebook(Path(a.rulebook))["reels"] if r["id"] == a.reel_id)
    print(f"{a.reel_id}: creator {rec.get('creator') or 'not given'}, views {rec.get('views')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Reel game ledger")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--rulebook", default=str(RULEBOOK))
        p.add_argument("--runs", default=str(RUNS))
        return p
    p = common(sub.add_parser("score"))
    p.add_argument("reel_id")
    p.add_argument("--format")
    p.add_argument("--redo", action="store_true")
    p.add_argument("--rounds", help="comma-separated round numbers to add to an already scored reel, e.g. 0,3")
    p.set_defaults(fn=_cmd_score)
    common(sub.add_parser("render")).set_defaults(fn=_cmd_render)
    p = common(sub.add_parser("add"))
    p.add_argument("--statement", required=True)
    p.add_argument("--applies-to", default="all")
    p.add_argument("--source", default="")
    p.add_argument("--born-from")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_add)
    p = common(sub.add_parser("set"))
    p.add_argument("entry_id")
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--note")
    p.add_argument("--statement")
    p.add_argument("--applies-to")
    p.set_defaults(fn=_cmd_set)
    p = common(sub.add_parser("reel", help="record a scored reel's creator, views or link"))
    p.add_argument("reel_id")
    p.add_argument("--creator")
    p.add_argument("--views", type=int)
    p.add_argument("--url")
    p.set_defaults(fn=_cmd_reel)
    a = ap.parse_args(argv)
    code = a.fn(a)
    if Path(a.rulebook).resolve() == RULEBOOK.resolve() and Path(a.runs).resolve() == RUNS.resolve():
        try:   # the page reads game.db, rebuilt from the rulebook and the runs after every change
            sys.path.insert(0, str(HERE))
            import db  # noqa: E402
            db.sync()
        except Exception as exc:  # noqa: BLE001
            print(f"(game.db not updated: {exc})")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
