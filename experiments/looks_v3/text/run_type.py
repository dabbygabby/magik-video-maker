"""Read every type subject of both looks as type set in a font: <look>/<subject>/type.json, compare.png, crop.png,
then types_sheet.png (all compare pictures) and types.json (one row per subject).

    .venv/bin/python experiments/looks_v3/text/run_type.py [--no-pool] [subject-id ...]

Claude answers are cached in cache/ (a repeat costs nothing); spend.json counts the real calls.
"""
from __future__ import annotations

import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw

from common import HERE, LOOKS, CachedLLM, clean_png, model_for, spent, type_subjects
from reelgen import fonts
from reelgen.looktrace import text

LOCK = threading.Lock()


def install(family, weight=400, italic=False):
    with LOCK:                                  # fonts.json is one file: one writer at a time
        return fonts.install(family, weight, italic)


def one(job):
    look, s, pool = job
    llm = CachedLLM(f"{look}-{s['id']}")
    out = HERE / look / s["id"]
    try:
        reading = json.loads((out / "type.json").read_text()).get("reading") if pool is not None else None
        r = text.read_type(clean_png(look, s["ref"]), s, out, llm=llm, model=model_for(llm.cfg), install=install,
                           reading=reading, more_fonts=pool)
    except Exception as exc:  # noqa: BLE001
        return {"look": look, "id": s["id"], "error": f"{type(exc).__name__}: {exc}"[:300]}
    row = {"look": look, "id": s["id"], "found": r["found"]}
    if r["found"]:
        row.update(text=r["text"], case=r["case"], align=r["align"], slant=r["slant"], letter_height=r["letter_height"],
                   line_height=r["line_height"], outline=r["outline"], soft_edge=r["soft_edge"], diff=r["diff"],
                   drawn_by=r["drawn_by"], seconds=r["seconds"],
                   styles=[{"text": st["text"], "fill": st["fill"],
                            "font": st["font"] and f'{st["font"]["family"]} {st["font"]["weight"]}{" italic" if st["font"]["italic"] else ""}',
                            "pick": st["font"] and {k: st["font"][k] for k in ("family", "weight", "italic")},
                            "score": st["font"] and st["font"]["score"], "margin": st["font"] and st["font"]["margin"],
                            "match": st["font"] and st["font"]["match"],
                            "tried": [f'{c["family"]} {c["weight"]}{"i" if c["italic"] else ""}: {c.get("score", 0):.2f}'
                                      + (" (" + c["error"] + ")" if c.get("error") else "") for c in st["candidates"]]}
                           for st in r["styles"]])
    return row


def main() -> None:
    want = set(a for a in sys.argv[1:] if not a.startswith("--"))
    subjects = [(look, s) for look in LOOKS for s in type_subjects(look) if not want or s["id"] in want]
    with ThreadPoolExecutor(max_workers=4) as pool:
        first = list(pool.map(one, [(look, s, None) for look, s in subjects]))
    rows = first
    if "--no-pool" not in sys.argv:
        # second pass, no model: every style also tries the fonts that won elsewhere in the same look
        won: dict[str, list[dict]] = {}
        for r in first:
            for st in r.get("styles") or []:
                if st["pick"] and st["match"] != "poor" and st["pick"] not in won.setdefault(r["look"], []):
                    won[r["look"]].append(st["pick"])
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(one, [(look, s, won.get(look, [])) for look, s in subjects]))
        for a, b in zip(first, rows):
            for sa, sb in zip(a.get("styles") or [], b.get("styles") or []):
                sb["first_pass"] = f'{sa["font"]} ({sa["score"]})'
        if not want:
            (HERE / "types_first_pass.json").write_text(json.dumps(first, indent=1, ensure_ascii=False))
    jobs = subjects
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    if not want:
        (HERE / "types.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
        tiles = []
        for look, s in jobs:
            p = HERE / look / s["id"] / "compare.png"
            if p.is_file():
                im = Image.open(p).convert("RGB")
                k = min(1.0, 1180 / im.width, 300 / im.height)
                tiles.append((f"{look} / {s['id']}", im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)))
        sheet = Image.new("RGB", (1200, sum(t.height + 26 for _, t in tiles) + 6), (60, 60, 60))
        d, y = ImageDraw.Draw(sheet), 4
        for name, t in tiles:
            d.text((6, y), name, fill=(255, 255, 0))
            sheet.paste(t, (6, y + 14))
            y += t.height + 26
        sheet.save(HERE / "types_sheet.png")
    print("spent", spent())


if __name__ == "__main__":
    main()
