"""Complete the five damaged subjects and draw before / after.

    .venv/bin/python experiments/looks_v3/complete/run.py [subject id ...]

Needs overlaps.py to have run (it reads <look>/overlaps_r<n>.json). No Claude call, no Jev request. Per subject it
writes <look>/<subject>/: hidden.png, complete_*.png, complete.json, model.json, completed.svg, completed.png and
before_after.png (crop | traced before | completed, on a checker where nothing is drawn | what was hidden).
"""
from __future__ import annotations

import json
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from common import CASES, HERE, look_rows

from reelgen.looktrace import complete as cp
from reelgen.looktrace import render, tidy


def checker(size, cell=24):
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    a = np.where(((xx // cell) + (yy // cell)) % 2 == 0, 235, 205).astype(np.uint8)
    return Image.fromarray(np.stack([a, a, a], axis=-1))


def diff(a: np.ndarray, b: np.ndarray, where: np.ndarray) -> float:
    return float(np.abs(a.astype(np.float32) - b.astype(np.float32))[where].mean() / 255) if where.any() else 0.0


def main() -> None:
    wanted = set(sys.argv[1:])
    summary = {}
    for look, sid in CASES:
        if wanted and sid not in wanted:
            continue
        td, rows = look_rows(look)
        me = next(r for r in rows if r["id"] == sid)
        subjects = [r for r in rows if r["ref"] == me["ref"]]
        folders = {r["id"]: td / r["id"] for r in subjects if (td / r["id"] / "labels.png").is_file()}
        overlaps = json.loads((HERE / look / f"overlaps_r{me['ref']}.json").read_text())["overlaps"]
        out = HERE / look / sid
        t = time.time()
        res = cp.complete_subject(sid, subjects, folders, overlaps, out)
        secs = time.time() - t
        model = res["model"]
        (out / "model.json").write_text(json.dumps(model))
        w, h = model["viewBox"][2:]
        (out / "completed.svg").write_text(tidy.compose_svg(model, paper=False))
        render.svg_to_png(out / "completed.svg", out / "completed.png", w, h)
        render.svg_to_png(tidy.compose_svg(model, paper=True), out / "completed_paper.png", w, h)
        crop = Image.open(td / sid / "crop.png").convert("RGB")
        before = Image.open(td / sid / "tidy.png").convert("RGB").resize(crop.size)
        after = Image.open(out / "completed.png").convert("RGBA")
        after_paper = Image.open(out / "completed_paper.png").convert("RGB")
        on_checker = checker(crop.size)
        on_checker.paste(after, (0, 0), after)
        hid = np.asarray(Image.open(out / "hidden.png"))
        f = cp.front_of(sid, subjects, folders, overlaps)
        front = f["front"] | (hid > 0)
        rgb = np.asarray(crop).astype(np.float32)
        what = rgb * 0.35 + 255 * 0.65
        what[front] = rgb[front] * 0.5 + np.array([120, 120, 120]) * 0.5       # in front, not over the subject
        what[hid == 255] = rgb[hid == 255] * 0.35 + np.array([30, 190, 70]) * 0.65   # hidden and filled
        what[hid == 128] = rgb[hid == 128] * 0.35 + np.array([230, 30, 30]) * 0.65   # hidden, left open
        c, b, a = np.asarray(crop), np.asarray(before), np.asarray(after_paper)
        comparable = ~front
        fig_before = np.asarray(Image.open(td / sid / "figure.png").convert("L")) > 127
        drawn = np.asarray(after)[..., 3] > 127
        whole = fig_before | (hid > 0)
        nums = {**{k: res[k] for k in ("hidden", "covered", "seen_through", "open", "filled", "cut", "chord", "line", "flag", "by", "parts")},
                "diff_before_all": round(diff(c, b, np.ones(hid.shape, bool)), 4), "diff_after_all": round(diff(c, a, np.ones(hid.shape, bool)), 4),
                "diff_before_comparable": round(diff(c, b, comparable), 4), "diff_after_comparable": round(diff(c, a, comparable), 4),
                "outline_drawn_before": round(float((fig_before & ~(hid > 0)).sum() / max(1, whole.sum())), 4),
                "outline_drawn_after": round(float((drawn & whole).sum() / max(1, whole.sum())), 4),
                "shapes": len(model["shapes"]), "guessed_shapes": sum(1 for s in model["shapes"] if s.get("guessed")),
                "seconds": round(secs, 1)}
        (out / "numbers.json").write_text(json.dumps(nums, indent=1))
        summary[sid] = nums
        panels = [("screenshot crop", crop), ("traced before", before), ("completed (checker = nothing drawn)", on_checker),
                  ("green = hidden and filled, red = hidden and left open, grey = in front", Image.fromarray(what.astype(np.uint8)))]
        k = min(1.0, 900 / crop.height)
        size = (round(crop.width * k), round(crop.height * k))
        font = ImageFont.load_default(size=16)
        sheet = Image.new("RGB", (len(panels) * (size[0] + 8), size[1] + 56), "white")
        d = ImageDraw.Draw(sheet)
        for i, (title, im) in enumerate(panels):
            sheet.paste(im.resize(size, Image.LANCZOS), (i * (size[0] + 8), 28))
            d.text((i * (size[0] + 8) + 4, 5), title[:max(20, size[0] // 8)], font=font, fill=(0, 0, 0))
        d.text((4, size[1] + 32), f"{sid}: {res['line']}; {round(100 * res['filled'])}% of that filled" + (f"; FLAG: {res['flag']}" if res["flag"] else ""),
               font=font, fill=(180, 20, 20) if res["flag"] else (0, 0, 0))
        sheet.save(out / "before_after.png")
        print(f"{sid}: {res['line']} | hidden {res['hidden']:.3f} (covered {res['covered']:.3f}, seen through {res['seen_through']:.3f}, open {res['open']:.3f}), "
              f"filled {res['filled']:.3f}, cut {res['cut']:.3f}, chord {res['chord']:.3f} | outline drawn {nums['outline_drawn_before']:.3f} -> {nums['outline_drawn_after']:.3f} | diff where comparable "
              f"{nums['diff_before_comparable']:.4f} -> {nums['diff_after_comparable']:.4f}, whole {nums['diff_before_all']:.4f} -> {nums['diff_after_all']:.4f} | "
              f"{nums['guessed_shapes']} of {nums['shapes']} shapes guessed | {secs:.1f}s | flag: {res['flag']}")
    if not wanted:
        (HERE / "summary.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
