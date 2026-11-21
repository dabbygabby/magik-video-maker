"""Would Sonnet do as well as Opus? Replays stored Opus work with Sonnet and measures agreement. Changes no game data.

    python model_test.py [--rechecks 60] [--anatomies reel-007,reel-013,reel-015,reel-004]

1. Re-checks: rounds whose unsure claims Opus re-checked (jobs/<job>/calls/rNN-claims.json). The same prompt is
   rebuilt from the round's judge folder (brief, what really came next, the screenshots, the claims, the other
   player's top guess) and sent to Sonnet. Note: the screenshots were shrunk to 540 px after play; Opus saw them full
   size, so Sonnet is slightly handicapped.
2. Anatomies: the reel's run folder is copied to a scratch folder and taken apart again by Sonnet; the result is
   compared with the Opus anatomy in runs/<reel>/anatomy.json.
Writes game/research/model_test.json and game/research/model_test.md.
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import statistics
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import anatomy  # noqa: E402
import claude_call  # noqa: E402
import ledger  # noqa: E402
import runner  # noqa: E402

SONNET = "claude-sonnet-5-5"
ROOT = HERE.parent
OUT = HERE / "research"


def sonnet(blocks, schema):
    return claude_call.ask(blocks, schema, model=SONNET)


# ------------------------------------------------------------------ re-checks

def recheck_cases(n: int, seed: int = 7) -> list[dict]:
    cases = []
    for job in sorted((ROOT / "jobs").glob("job-*/job.json")):
        d = json.loads(job.read_text())
        reel = d.get("reel")
        if not reel:
            continue
        for f in sorted((job.parent / "calls").glob("r*-claims.json")):
            k = int(f.name[1:3])
            jdir = ROOT / "runs" / reel / "rounds" / f"round_{k}" / "judge"
            if (jdir / "claims.json").exists() and list(jdir.glob("actual_*.jpg")):
                cases.append({"job": job.parent.name, "reel": reel, "round": k, "call": f, "jdir": jdir})
    rnd = random.Random(seed)
    by_reel: dict[str, list] = {}
    for c in cases:
        by_reel.setdefault(c["reel"], []).append(c)
    picked = []
    while len(picked) < n and any(by_reel.values()):     # round-robin over reels so no reel dominates
        for reel in sorted(by_reel):
            if by_reel[reel] and len(picked) < n:
                picked.append(by_reel[reel].pop(rnd.randrange(len(by_reel[reel]))))
    return picked


def one_recheck(case: dict) -> dict:
    saved = json.loads(case["call"].read_text())
    opus = {c["id"]: c for c in saved["answer"]["claims"]}
    ids = list(opus)
    jdir = case["jdir"]
    doc = json.loads((jdir / "claims.json").read_text())
    claims = sorted([c for c in doc.get("claims", []) if c["id"] in opus], key=lambda c: ids.index(c["id"]))
    blocks = [runner._text(runner.render_brief("judge_claims.md")),
              runner._text("## What really came next\n" + (jdir / "actual.md").read_text())]
    blocks += runner._shot_blocks(jdir, "actual", [])
    blocks.append(runner._text("## The claims\n" + json.dumps(claims, indent=2, ensure_ascii=False)))
    blocks.append(runner._text("## The other player's top guess\n" + json.dumps(
        doc.get("other_guessers_top_guess"), indent=2, ensure_ascii=False)))
    schema = runner.claims_schema(ids)
    started = time.time()
    res = sonnet(blocks, schema)
    if runner._v2_problems(res["data"], ids):
        res = sonnet(blocks + [runner._text("Your last answer had these problems; fix them:\n"
                                            + "\n".join(runner._v2_problems(res["data"], ids)))], schema)
    son = {c["id"]: c for c in (res["data"] or {}).get("claims", [])}
    case["sonnet_model"] = res.get("model")
    rows = []
    for i in ids:
        o, s = opus[i], son.get(i) or {}

        def result(c):
            if not c:
                return None
            ct, th = ledger.entry_view(c["came_true"], bool(c["twin_had_it"]), bool(c.get("inverted")))
            return ledger.claim_result(ct, th)
        rows.append({"id": i, "opus": result(o), "sonnet": result(s),
                     "came_true": (o.get("came_true"), s.get("came_true")),
                     "twin_had_it": (o.get("twin_had_it"), s.get("twin_had_it")),
                     "inverted": (o.get("inverted"), s.get("inverted")),
                     "opus_why": o.get("why"), "sonnet_why": s.get("why")})
    return {"reel": case["reel"], "round": case["round"], "claims": rows, "sonnet_model": res.get("model"),
            "sonnet_seconds": round(time.time() - started, 1), "opus_seconds": saved.get("seconds"),
            "sonnet_cost": res.get("cost_usd"), "opus_cost": saved.get("cost_usd")}


# ------------------------------------------------------------------ anatomies

def one_anatomy(reel: str, scratch: Path) -> dict:
    src = ROOT / "runs" / reel
    dst = scratch / "runs" / reel
    (dst / "vault").mkdir(parents=True)
    shutil.copy(src / "vault" / "reel.json", dst / "vault" / "reel.json")
    shutil.copy(src / "seal.json", dst / "seal.json")
    for f in src.glob("rounds/round_*/judge/*"):
        if f.name.startswith("actual_") or f.name == "verdict_1.json":
            (dst / f.relative_to(src)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f, dst / f.relative_to(src))
    an = anatomy.make(reel, scratch / "runs", force=True, log=lambda *_: None)
    return {"reel": reel, "sonnet": an, "opus": json.loads((src / "anatomy.json").read_text())}


NUM_KEYS = ["beats", "beat_length_s", "turns_per_min", "devices_per_min", "face_share", "text_share",
            "payoff_position", "first_proof_s", "promise_clear_s"]
CAT_KEYS = [("format", ("read", "format")), ("production", ("read", "production")),
            ("hook type", ("read", "hook", "type")), ("ending", ("read", "ending", "type")),
            ("ask", ("read", "ending", "ask")), ("text style", ("read", "on_screen_text_style"))]


def _get(d, path):
    for k in path:
        d = (d or {}).get(k)
    return d


def compare_anatomy(pair: dict) -> dict:
    o, s = pair["opus"], pair["sonnet"]
    nums = {k: (o["derived"].get(k), s["derived"].get(k)) for k in NUM_KEYS}
    cats = {label: (_get(o, p), _get(s, p)) for label, p in CAT_KEYS}
    of = {f["t"]: f for f in o["read"]["frames"]}
    sf = {f["t"]: f for f in s["read"]["frames"]}
    both = sorted(set(of) & set(sf))
    face = sum(of[t]["face"] == sf[t]["face"] for t in both) / len(both) if both else None
    text = sum(bool(of[t]["text"].strip()) == bool(sf[t]["text"].strip()) for t in both) / len(both) if both else None
    return {"reel": pair["reel"], "numbers": nums, "labels": cats, "frames": len(both),
            "face_agree": round(face, 2) if face is not None else None,
            "text_agree": round(text, 2) if text is not None else None,
            "opus_seconds": o.get("seconds"), "sonnet_seconds": s.get("seconds")}


# ------------------------------------------------------------------ report

def report(rechecks: list[dict], anas: list[dict]) -> str:
    claims = [c for r in rechecks for c in r["claims"]]
    agree = sum(c["opus"] == c["sonnet"] for c in claims)
    decisive = [c for c in claims if c["opus"] in ("win", "loss")]
    flips = [c for c in decisive if c["sonnet"] in ("win", "loss") and c["sonnet"] != c["opus"]]
    ct = sum(c["came_true"][0] == c["came_true"][1] for c in claims)
    th = sum(c["twin_had_it"][0] == c["twin_had_it"][1] for c in claims)
    L = ["# Sonnet against Opus on stored work", "",
         f"## Re-checks: {len(rechecks)} rounds, {len(claims)} claims", "",
         f"- Same result (win / obvious / loss / shared miss / cannot tell): **{agree} of {len(claims)} "
         f"({round(100 * agree / max(1, len(claims)))}%)**",
         f"- Same 'came true': {ct} of {len(claims)} ({round(100 * ct / max(1, len(claims)))}%); "
         f"same 'other player had it': {th} ({round(100 * th / max(1, len(claims)))}%)",
         f"- Where Opus gave a win or a loss ({len(decisive)} claims): Sonnet agreed on "
         f"{sum(c['sonnet'] == c['opus'] for c in decisive)}, flipped win and loss on {len(flips)}",
         f"- Time per round: Opus median {statistics.median([r['opus_seconds'] or 0 for r in rechecks]):.0f} s, "
         f"Sonnet median {statistics.median([r['sonnet_seconds'] for r in rechecks]):.0f} s", ""]
    table: dict = {}
    for c in claims:
        table[(c["opus"], c["sonnet"])] = table.get((c["opus"], c["sonnet"]), 0) + 1
    L += ["| Opus said | Sonnet said | Claims |", "|---|---|---|"]
    L += [f"| {o} | {s} | {n} |" for (o, s), n in sorted(table.items(), key=lambda kv: -kv[1])]
    L += ["", "Disagreements (first 12):", ""]
    for c, r in [(c, r) for r in rechecks for c in r["claims"] if c["opus"] != c["sonnet"]][:12]:
        L.append(f"- {r['reel']} round {r['round']} {c['id']}: Opus {c['opus']} ({c['opus_why']}); "
                 f"Sonnet {c['sonnet']} ({c['sonnet_why']})")
    L += ["", f"## Anatomies: {len(anas)} reels", ""]
    for a in anas:
        L.append(f"### {a['reel']} (Opus {a['opus_seconds']} s, Sonnet {a['sonnet_seconds']} s)")
        L.append("- Labels: " + "; ".join(f"{k} {o} / {s}" + ("" if o == s else " ✗") for k, (o, s) in a["labels"].items()))
        L.append("- Numbers (Opus / Sonnet): " + "; ".join(f"{k} {o} / {s}" for k, (o, s) in a["numbers"].items()))
        L.append(f"- Per-second agreement on {a['frames']} screenshots: face {a['face_agree']}, text on screen "
                 f"{a['text_agree']}")
        L.append("")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rechecks", type=int, default=60)
    ap.add_argument("--anatomies", default="reel-007,reel-013,reel-015,reel-004")
    a = ap.parse_args()
    anatomy.CALL = sonnet
    cases = recheck_cases(a.rechecks)
    reels = [r for r in a.anatomies.split(",") if r]
    print(f"{len(cases)} re-checks from {len({c['reel'] for c in cases})} reels; {len(reels)} anatomies", flush=True)
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(6) as pool:   # the queue may be playing too
        an_futs = [pool.submit(one_anatomy, r, Path(tmp) / r) for r in reels]
        rc_futs = [pool.submit(one_recheck, c) for c in cases]
        rechecks, errors = [], []
        for f in rc_futs:
            try:
                rechecks.append(f.result())
            except Exception as exc:  # noqa: BLE001
                errors.append(f"re-check: {type(exc).__name__}: {exc}")
        anas = []
        for f in an_futs:
            try:
                anas.append(compare_anatomy(f.result()))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"anatomy: {type(exc).__name__}: {exc}")
    OUT.mkdir(exist_ok=True)
    (OUT / "model_test.json").write_text(json.dumps({"rechecks": rechecks, "anatomies": anas, "errors": errors},
                                                    indent=2, ensure_ascii=False, default=str))
    md = report(rechecks, anas) + ("\n## Errors\n" + "\n".join(f"- {e}" for e in errors) if errors else "")
    (OUT / "model_test.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
