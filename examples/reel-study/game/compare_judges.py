"""Compare the judge the game used with a second judge (Jev) on the same rounds of a reel.

    python compare_judges.py <reel-id> [--runs DIR] [--other jev]

Writes runs/<reel>/judge_compare.md and judge_compare.json and prints the headline numbers.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import ledger
from ledger import LAYERS, LAYER_NAMES, claim_result, closeness, entry_view

VERDICTS = ("yes", "no", "cannot_tell")
VERDICT_TEXT = {"yes": "yes", "no": "no", "cannot_tell": "can't tell"}
RESULTS = ["win", "obvious", "loss", "shared_miss", "cannot_tell"]
RESULT_TEXT = {"win": "win", "obvious": "obvious", "loss": "loss", "shared_miss": "shared miss",
               "cannot_tell": "can't tell"}
PRICE_PER_MILLION = 0.042


def _read(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _said(text: str) -> str:
    m = re.search(r'^Said:\s*(.*)$', text, re.M)
    return m.group(1).strip().strip('"') if m else ""


def _cell(s) -> str:
    return str(s).replace("|", "/").replace("\n", " ").strip()


def _probs(p: dict | None) -> str:
    p = p or {}
    return " · ".join(f"{VERDICT_TEXT[k]} {float(p.get(k, 0.0)):.2f}" for k in VERDICTS)


def compare(run: Path, other: str = "jev", rulebook_path: Path | None = None) -> dict:
    run = Path(run)
    reel = _read(run / "vault" / "reel.json")
    if reel is None:
        raise SystemExit(f"no vault/reel.json in {run}")
    book = ledger.load_rulebook(rulebook_path) if rulebook_path else ledger.load_rulebook()
    born_here = {e["id"] for e in book.get("entries", []) if e.get("born_from") == reel.get("id")}
    belief_text = {e["id"]: e.get("statement", "") for e in book.get("entries", [])}

    gaps = {k: [] for k in LAYERS}
    pairs = []          # every (candidate, layer) pair, for the disagreements list
    per_round = []
    claims_rows = []
    for rd in sorted(reel.get("rounds", []), key=lambda r: r["round"]):
        k = rd["round"]
        d = run / "rounds" / f"round_{k}"
        j = d / "judge"
        a1, b1 = _read(j / "verdict_1.json"), _read(j / other / "verdict_1.json")
        ab, gb, gt = _read(d / "ab.json"), _read(d / "guess_book.json"), _read(d / "guess_twin.json")
        if not (a1 and b1 and ab and gb and gt):
            continue
        actual_text = ""
        if (j / "actual.md").exists():
            actual_text = _said((j / "actual.md").read_text(encoding="utf-8"))
        side = {ab["A"]: ("A", gb if ab["A"] == "book" else gt), ab["B"]: ("B", gb if ab["B"] == "book" else gt)}
        row = {"round": k, "hook": bool(rd.get("hook")) or k == 0}
        for who in ("book", "twin"):
            letter, g = side[who]
            confs = [c["confidence"] for c in g["candidates"]]
            sa, sb = a1.get(letter, []), b1.get(letter, [])
            if len(sa) != len(sb) or len(sa) != len(confs):
                raise SystemExit(f"round {k}: the two judges scored different numbers of {letter} candidates")
            row[who] = {"opus": closeness(sa, confs)["expected"]["total"],
                        "jev": closeness(sb, confs)["expected"]["total"]}
            for i, (x, y, c) in enumerate(zip(sa, sb, g["candidates"])):
                for layer in LAYERS:
                    gap = float(y[layer]) - float(x[layer])
                    gaps[layer].append(gap)
                    pairs.append({"round": k, "who": who, "layer": layer, "candidate": i + 1,
                                  "opus": float(x[layer]), "jev": float(y[layer]), "gap": abs(gap),
                                  "predicted": c.get("said", ""), "actual": actual_text,
                                  "note": x.get("note", "")})
        row["lead"] = {"opus": round(row["book"]["opus"] - row["twin"]["opus"], 2),
                       "jev": round(row["book"]["jev"] - row["twin"]["jev"], 2)}
        per_round.append(row)

        v2a, v2b = _read(j / "verdict_2.json"), _read(j / other / "verdict_2.json")
        if v2a and v2b:
            jev_by_id = {c["id"]: c for c in v2b.get("claims", [])}
            rules = {c["id"]: c for c in (_read(j / "claims.json") or {}).get("claims", [])}
            for c in v2a.get("claims", []):
                y = jev_by_id.get(c["id"])
                if y is None:
                    continue
                r_op = claim_result(*entry_view(c["came_true"], bool(c.get("twin_had_it")), bool(c.get("inverted"))))
                r_jv = claim_result(*entry_view(y["came_true"], bool(y.get("twin_had_it")), bool(y.get("inverted"))))
                claims_rows.append({
                    "round": k, "id": c["id"], "claim": rules.get(c["id"], {}).get("claim", ""),
                    "opus": c["came_true"], "jev": y["came_true"],
                    "opus_other": bool(c.get("twin_had_it")), "jev_other": bool(y.get("twin_had_it")),
                    "opus_result": r_op, "jev_result": r_jv,
                    "counted": c["id"] not in born_here,
                    "opus_why": c.get("why", ""), "jev_p_true": y.get("p_true"),
                    "jev_why": y.get("why", "")})

    n = len(per_round)
    layer_rows = {}
    for layer in LAYERS:
        g = gaps[layer]
        layer_rows[layer] = {"average_gap": round(_mean([abs(x) for x in g]), 2),
                             "within_half": round(_mean([1.0 if abs(x) <= 0.5 else 0.0 for x in g]), 3),
                             "within_one": round(_mean([1.0 if abs(x) <= 1 else 0.0 for x in g]), 3),
                             "jev_higher_by": round(_mean(g), 2), "pairs": len(g)}
    allg = [x for layer in LAYERS for x in gaps[layer]]
    layer_rows["all"] = {"average_gap": round(_mean([abs(x) for x in allg]), 2),
                         "within_half": round(_mean([1.0 if abs(x) <= 0.5 else 0.0 for x in allg]), 3),
                         "within_one": round(_mean([1.0 if abs(x) <= 1 else 0.0 for x in allg]), 3),
                         "jev_higher_by": round(_mean(allg), 2), "pairs": len(allg)}

    game = {}
    for j_ in ("opus", "jev"):
        bk = round(_mean([r["book"][j_] for r in per_round]), 2)
        tw = round(_mean([r["twin"][j_] for r in per_round]), 2)
        hook_rows = [r for r in per_round if r["hook"]]
        game[j_] = {"book": bk, "twin": tw, "lead": round(bk - tw, 2),
                    "hook_lead": round(hook_rows[0]["lead"][j_], 2) if hook_rows else None}
    same_sign = sum(1 for r in per_round if _sign(r["lead"]["opus"]) == _sign(r["lead"]["jev"]))

    m = len(claims_rows)
    came_matrix = {o: {v: 0 for v in VERDICTS} for o in VERDICTS}
    for c in claims_rows:
        if c["opus"] in came_matrix and c["jev"] in came_matrix[c["opus"]]:
            came_matrix[c["opus"]][c["jev"]] += 1
    came_same = sum(1 for c in claims_rows if c["opus"] == c["jev"])
    other_same = sum(1 for c in claims_rows if c["opus_other"] == c["jev_other"])
    counted = [c for c in claims_rows if c["counted"]]
    result_same = sum(1 for c in counted if c["opus_result"] == c["jev_result"])
    nets: dict = {}
    for c in counted:
        t = nets.setdefault(c["id"], {"opus": {"wins": 0, "losses": 0, "shared_misses": 0},
                                      "jev": {"wins": 0, "losses": 0, "shared_misses": 0}})
        for who in ("opus", "jev"):
            key = {"win": "wins", "loss": "losses", "shared_miss": "shared_misses"}.get(c[f"{who}_result"])
            if key:
                t[who][key] += 1
    net_rows = []
    for rid, t in sorted(nets.items(), key=lambda kv: (ledger._idnum(kv[0]), kv[0])):
        no, nj = ledger.net(t["opus"]), ledger.net(t["jev"])
        net_rows.append({"id": rid, "belief": belief_text.get(rid, ""), "opus": no, "jev": nj})
    net_diff = [r for r in net_rows if r["opus"] != r["jev"]]

    usage = _read(run / f"judge_{other}_usage.json")
    top_pairs = sorted(pairs, key=lambda p: (-p["gap"], p["round"], p["who"], p["layer"], p["candidate"]))[:8]
    claim_diffs = [c for c in claims_rows if c["opus"] != c["jev"]]
    return {"reel": reel.get("id", run.name), "other": other, "rounds_compared": n, "layers": layer_rows,
            "game": game, "same_sign_rounds": same_sign, "per_round": per_round,
            "claims": {"count": m, "came_true_same": came_same, "came_true_matrix": came_matrix,
                       "other_same": other_same, "result_counted": len(counted), "result_same": result_same,
                       "not_counted": sorted({c["id"] for c in claims_rows if not c["counted"]}),
                       "net_differs": net_diff, "disagreements": claim_diffs},
            "top_pairs": top_pairs, "usage": usage,
            "cost": (round(usage["input_tokens"] / 1e6 * PRICE_PER_MILLION, 4) if usage else None)}


def _f(x, nd=2) -> str:
    return "-" if x is None else f"{x:.{nd}f}"


def _pct(x: int, n: int) -> str:
    return f"{round(100 * x / n)}%" if n else "-"


def render(r: dict) -> str:
    L = [f"# {r['reel']}: Opus judge against {r['other'].capitalize()}", "",
         f"{r['rounds_compared']} rounds compared. Opus is the judge the game used; {r['other'].capitalize()} "
         "judged the same rounds afterwards from the same material.", "",
         "## Layer scores (each 0-3, every candidate of both guesses)", "",
         f"| Layer | Average gap | Within 0.5 | Within 1 | {r['other'].capitalize()} higher on average by |",
         "|---|---|---|---|---|"]
    for key, name in [(k, LAYER_NAMES[k]) for k in LAYERS] + [("all", "All layers")]:
        x = r["layers"][key]
        L.append(f"| {name} | {_f(x['average_gap'])} | {round(100 * x['within_half'])}% | "
                 f"{round(100 * x['within_one'])}% | {x['jev_higher_by']:+.2f} |")
    g = r["game"]
    O, J = r["other"].capitalize(), r["other"].capitalize()
    L += ["", "## What it does to the game", "", f"| | With Opus | With {J} |", "|---|---|---|",
          f"| Rulebook guess (average of 12) | {_f(g['opus']['book'])} | {_f(g['jev']['book'])} |",
          f"| Guess without it | {_f(g['opus']['twin'])} | {_f(g['jev']['twin'])} |",
          f"| Lead | {g['opus']['lead']:+.2f} | {g['jev']['lead']:+.2f} |",
          f"| Hook lead | {_f(g['opus']['hook_lead'])} | {_f(g['jev']['hook_lead'])} |",
          f"| Rounds where the lead has the same sign | {r['same_sign_rounds']} of {r['rounds_compared']} | |"]
    c = r["claims"]
    m = c["count"]
    L += ["", f"## Rulebook claims ({m} claims)", ""]
    L.append(f"- Came true: same verdict on {c['came_true_same']} of {m} ({_pct(c['came_true_same'], m)}). "
             f"Opus (rows) against {J} (columns):")
    L += ["", f"| Opus \\ {J} | yes | no | can't tell |", "|---|---|---|---|"]
    for o in VERDICTS:
        L.append(f"| {VERDICT_TEXT[o]} | " + " | ".join(str(c["came_true_matrix"][o][v]) for v in VERDICTS) + " |")
    L.append("")
    L.append(f"- Other guess had it: same on {c['other_same']} of {m}.")
    L.append(f"- Result for the belief (win / obvious / loss / shared miss / can't tell): same on "
             f"{c['result_same']} of {c['result_counted']}"
             + (f" (not counted, born in this reel: {', '.join(c['not_counted'])})" if c["not_counted"] else "") + ".")
    L += ["- Beliefs whose net over this reel would differ:"]
    if c["net_differs"]:
        L += ["", f"| Belief | Net with Opus | Net with {J} |", "|---|---|---|"]
        for x in c["net_differs"]:
            L.append(f"| {x['id']} {_cell(x['belief'])[:80]} | {x['opus']:+.1f} | {x['jev']:+.1f} |")
    else:
        L.append("  none.")
    L += ["", "## Biggest disagreements", "", "### Layer scores", ""]
    if r["top_pairs"]:
        L += [f"| Round | Guesser | Layer | Opus | {J} | Predicted line | Really said | Opus's note |",
              "|---|---|---|---|---|---|---|---|"]
        for p in r["top_pairs"]:
            who = "with the rulebook" if p["who"] == "book" else "without it"
            L.append(f"| {p['round']} | {who} | {LAYER_NAMES[p['layer']]} | {p['opus']:g} | {p['jev']:g} | "
                     f"{_cell(p['predicted'])} | {_cell(p['actual'])} | {_cell(p['note'])} |")
    else:
        L.append("none.")
    L += ["", "### Claims", ""]
    if c["disagreements"]:
        L += [f"| Round | Belief | Claim | Opus | {J} | Opus's why |", "|---|---|---|---|---|---|"]
        for x in c["disagreements"]:
            L.append(f"| {x['round']} | {x['id']} | {_cell(x['claim'])} | {VERDICT_TEXT.get(x['opus'], x['opus'])} | "
                     f"{VERDICT_TEXT.get(x['jev'], x['jev'])} ({_probs(x['jev_p_true'])}) | {_cell(x['opus_why'])} |")
    else:
        L.append("The two judges agree on every claim.")
    L += ["", "## Cost", ""]
    if r["usage"]:
        L.append(f"{J} used {r['usage']['input_tokens']:,} input tokens in {r['usage'].get('requests', '?')} "
                 f"requests, about ${r['cost']:.4f} at $0.042 per million.")
    else:
        L.append(f"No token count was recorded for {J} on this reel.")
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compare two judges on a reel.")
    ap.add_argument("reel")
    ap.add_argument("--runs", type=Path, default=ledger.RUNS)
    ap.add_argument("--other", default="jev")
    a = ap.parse_args(argv)
    run = a.runs / a.reel
    r = compare(run, a.other)
    (run / "judge_compare.md").write_text(render(r), encoding="utf-8")
    (run / "judge_compare.json").write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    al = r["layers"]["all"]
    print(f"{r['rounds_compared']} rounds compared; average layer gap {al['average_gap']:.2f}, "
          f"within 1 on {round(100 * al['within_one'])}%")
    print(f"lead: Opus {r['game']['opus']['lead']:+.2f}, {a.other} {r['game']['jev']['lead']:+.2f}; "
          f"same sign in {r['same_sign_rounds']} of {r['rounds_compared']} rounds")
    c = r["claims"]
    print(f"claims: came-true same on {c['came_true_same']} of {c['count']}, "
          f"belief result same on {c['result_same']} of {c['result_counted']}")
    print(f"wrote {run / 'judge_compare.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
