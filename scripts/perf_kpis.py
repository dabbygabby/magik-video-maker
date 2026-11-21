"""Share-first KPIs from a stats snapshot CSV (performance/*.csv).

usage: .venv/bin/python scripts/perf_kpis.py performance/<snapshot>.csv

Prints one row per post, sorted by shares per 1,000 reached (the send rate Instagram ranks on), with saves and
likes per 1,000 reached, average watch time and how much of the video that is. "Reached" is the `reach` column, or
`viewers_or_engaged` (Instagram viewers / YouTube engaged views) in older snapshots.
"""
import csv
import sys


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def per_k(n, reach):
    return round(1000 * n / reach, 1) if n is not None and reach else None


def main(path: str) -> None:
    rows = []
    for r in csv.DictReader(open(path, encoding="utf-8")):
        reach = num(r.get("reach") or r.get("viewers_or_engaged") or "")
        length, watch = num(r.get("length_s", "")), num(r.get("avg_watch_s", ""))
        rows.append({
            "post": f"{r.get('platform', '')[:2].upper()} {r.get('series', '')} {r.get('part', '')}".strip(),
            "reach": reach, "shares/1k": per_k(num(r.get("shares", "")), reach),
            "saves/1k": per_k(num(r.get("saves", "")), reach), "likes/1k": per_k(num(r.get("likes", "")), reach),
            "avg watch s": watch, "watched %": round(100 * watch / length) if watch and length else None,
            "follows": num(r.get("follows_or_subs", "")),
        })
    rows.sort(key=lambda r: -(r["shares/1k"] or -1))
    cols = list(rows[0]) if rows else []
    print("| " + " | ".join(cols) + " |")
    print("|" + "|".join("---" if c == "post" else "---:" for c in cols) + "|")
    for r in rows:
        print("| " + " | ".join("—" if r[c] is None else (f"{r[c]:g}" if isinstance(r[c], float) else str(r[c]))
                                for c in cols) + " |")


if __name__ == "__main__":
    main(sys.argv[1])
