"""Step 3: ask Jev for a box per part, then sort the traced shapes (medium level) into those parts.

    .venv/bin/python experiments/looks_v3/trace/s3_parts.py

Per picture writes
  <name>_part_boxes.json   every box with its confidence, and latency + tokens per request
  <name>_part_boxes.png    the boxes on the clean picture (solid = used, dashed = the other ask of the same part)
  <name>_parts.svg         one <g id="part-..."> per part; shapes keep the trace's stacking order inside a group
  parts/<name>/<part>.png  each group rendered alone (transparent)
  <name>_parts_sheet.png   contact sheet: per part the reference crop with its box, and the group alone on a loud colour

Asks (all on the CLEAN picture)
  whole   one request, every part as its own Box question on the whole picture
  inner   one request on a close crop of the character (boy / presenter): the parts inside it again, bigger
  single  (low-poly picture only) every part again as its own request, to see what batching costs or saves
The box that is used: `inner` for the parts inside the character when its confidence is at least that of `whole`,
otherwise `whole`.

The sorting is done twice: on the stacked medium trace (`<name>_parts.svg`, as asked) and on the cutout medium trace
(`<name>_parts_cutout.svg`, `<name>_parts_cutout_sheet.png`, `parts_cutout/`). In a stacked trace shapes lie on top
of each other, so drawing them group by group changes the picture; in a cutout trace no two shapes overlap, so the
groups can be drawn in any order. `regroup_changed_px` measures exactly that.

Sorting rule: a shape goes to the smallest used box that contains its centre (centroid of its outline), provided at
least half of the shape's own bounding box lies inside that box (without this guard the full-canvas background shape,
whose centre is the middle of the picture, lands in whichever part sits there). Everything else goes to `rest`.
"""
from __future__ import annotations

import json

import numpy as np
from PIL import Image, ImageDraw

from common import HERE, PICS, font, jev, jev_ask, path_geometry, svg_paths, svg_to_png

# key, what to box, parent (the character whose close crop is used for the `inner` ask) or None
PARTS = {
    "lowpoly_scene_art": {
        "character": "boy",
        "parts": [
            ("boy", "the whole boy sitting on the log in `pic`, from the top of his hair to his shoes, without the laptop", None),
            ("head", "the boy's whole head in `pic`: hair, face, ear and glasses", "boy"),
            ("hair", "the boy's dark hair in `pic`", "boy"),
            ("glasses", "the boy's black glasses in `pic`", "boy"),
            ("jacket", "the boy's blue jacket in `pic`", "boy"),
            ("legs", "the boy's legs in `pic`: the dark trousers and the shoes", "boy"),
            ("laptop", "the open laptop in `pic`", None),
            ("creature", "the round orange creature with two black eyes and pink cheeks in `pic`", None),
            ("log", "the big brown log the boy and the creature sit on in `pic`", None),
            ("tent", "the glowing orange tent in `pic`", None),
            ("fire", "the campfire flames in `pic`", None),
            ("moon", "the moon in `pic`", None),
        ],
        "sheet_bg": (40, 255, 90),
    },
    "paper_editorial_1": {
        "character": "presenter",
        "parts": [
            ("headline", "the big headline text near the top of `pic`", None),
            ("label_left", "the small grey monospace label text at the top left of `pic`", None),
            ("label_right", "the small grey monospace label text at the top right of `pic`", None),
            ("note_card", "the white paper note card with tape on its corners in `pic`, tape included", None),
            ("phone", "the phone mock-up in `pic`", None),
            ("presenter", "the whole cartoon man at the bottom right of `pic`, from the top of his cap to the bottom edge", None),
            ("cap", "the man's cap in `pic`, the whole cap with its brim", "presenter"),
            ("cap_badge", "the square badge with a dog on the front of the man's cap in `pic`", "presenter"),
            ("face", "the man's face in `pic`: from under the cap's brim down to the chin, ears included", "presenter"),
            ("glasses", "the man's black glasses in `pic`", "presenter"),
            ("beard", "the man's beard and moustache in `pic`", "presenter"),
            ("jacket", "the man's dark green jacket in `pic`", "presenter"),
            ("tshirt", "the man's dark t-shirt under the jacket in `pic`", "presenter"),
        ],
        "sheet_bg": (0, 150, 255),
    },
}
SINGLE = {"lowpoly_scene_art"}
PALETTE = [(255, 80, 80), (80, 220, 255), (255, 210, 0), (140, 255, 120), (255, 120, 230), (255, 160, 60), (170, 150, 255),
           (0, 255, 200), (255, 255, 255), (255, 60, 160), (120, 200, 60), (90, 160, 255), (255, 230, 150)]


def to_px(ans: dict, size, offset=(0, 0)) -> list[int]:
    l, t, r, b = jev.pixels(ans["box"], size)
    return [l + offset[0], t + offset[1], r + offset[0], b + offset[1]]


def iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def ask_boxes(name: str) -> dict:
    spec = PARTS[name]
    im = Image.open(HERE / f"{name}_clean.png").convert("RGB")
    W, H = im.size
    tag = name.split("_")[0]
    reqs, parts = [], {}

    def log(r):
        reqs.append({"tag": r["tag"], "latency_s": r["latency_s"], "usage": r["usage"], "questions": r["questions"],
                     "image_size": r["image_size"]})

    r = jev_ask(f"{tag}_parts_whole", im, {k: jev.box(what) for k, what, _ in spec["parts"]})
    log(r)
    for k, what, parent in spec["parts"]:
        a = r["answers"][k]
        parts[k] = {"parent": parent, "whole": to_px(a, (W, H)), "whole_confidence": a.get("confidence") or 0.0}
    # inner: close crop of the character, its inner parts again
    cx0, cy0, cx1, cy1 = parts[spec["character"]]["whole"]
    mx, my = round((cx1 - cx0) * 0.08), round((cy1 - cy0) * 0.08)
    crop = (max(0, cx0 - mx), max(0, cy0 - my), min(W, cx1 + mx), min(H, cy1 + my))
    sub = im.crop(crop)
    inner = [(k, what) for k, what, parent in spec["parts"] if parent]
    r = jev_ask(f"{tag}_parts_inner", sub, {k: jev.box(what) for k, what in inner},
                note="`pic` is a close crop of one character from a larger illustration.")
    log(r)
    for k, _ in inner:
        a = r["answers"][k]
        parts[k]["inner"] = to_px(a, sub.size, crop[:2])
        parts[k]["inner_confidence"] = a.get("confidence") or 0.0
        parts[k]["inner_crop"] = list(crop)
    if name in SINGLE:
        for k, what, _ in spec["parts"]:
            r = jev_ask(f"{tag}_part_single_{k}", im, {k: jev.box(what)})
            log(r)
            a = r["answers"][k]
            parts[k]["single"] = to_px(a, (W, H))
            parts[k]["single_confidence"] = a.get("confidence") or 0.0
            parts[k]["single_latency_s"] = r["latency_s"]
            parts[k]["single_tokens"] = r["usage"]
            parts[k]["single_vs_whole_iou"] = round(iou(parts[k]["single"], parts[k]["whole"]), 3)
    for k, p in parts.items():
        use_inner = "inner" in p and p["inner_confidence"] >= p["whole_confidence"]
        p["source"] = "inner" if use_inner else "whole"
        p["box"] = p["inner"] if use_inner else p["whole"]
        p["confidence"] = p["inner_confidence"] if use_inner else p["whole_confidence"]
    return {"size": [W, H], "parts": parts, "requests": reqs}


def dashed(d, box, c, width=2):
    x0, y0, x1, y1 = box
    for i in range(x0, x1, 18):
        d.line([(i, y0), (min(i + 9, x1), y0)], fill=c, width=width)
        d.line([(i, y1), (min(i + 9, x1), y1)], fill=c, width=width)
    for j in range(y0, y1, 18):
        d.line([(x0, j), (x0, min(j + 9, y1))], fill=c, width=width)
        d.line([(x1, j), (x1, min(j + 9, y1))], fill=c, width=width)


def draw_boxes(name: str, data: dict) -> None:
    im = Image.open(HERE / f"{name}_clean.png").convert("RGB")
    d = ImageDraw.Draw(im)
    f = font(20)
    for i, (k, p) in enumerate(data["parts"].items()):
        c = PALETTE[i % len(PALETTE)]
        other = p.get("whole") if p["source"] == "inner" else p.get("inner")
        if other:
            dashed(d, other, c)
        d.rectangle(p["box"], outline=c, width=4)
        label = f"{k} {p['confidence']:.2f}"
        tw = d.textlength(label, font=f)
        lx, ly = min(max(4, p["box"][0] + 4), im.width - tw - 8), p["box"][1] + 4 + 26 * (i % 3)
        d.rectangle([lx - 3, ly - 1, lx + tw + 3, ly + 23], fill=(0, 0, 0))
        d.text((lx, ly), label, fill=c, font=f)
    im.save(HERE / f"{name}_part_boxes.png")


MODES = {   # mode: (traced svg, its render, suffix of the outputs)
    "stacked": ("{name}_trace_medium.svg", "{name}_trace_medium.png", ""),
    "cutout": ("variants/{name}_medium_cutout.svg", "variants/{name}_medium_cutout.png", "_cutout"),
}


def sort_shapes(name: str, data: dict, mode: str = "stacked") -> dict:
    W, H = data["size"]
    src_svg, src_png, suffix = (t.format(name=name) for t in MODES[mode])
    paths = svg_paths((HERE / src_svg).read_text())
    boxes = sorted(((k, p["box"]) for k, p in data["parts"].items()),
                   key=lambda kb: (kb[1][2] - kb[1][0]) * (kb[1][3] - kb[1][1]))
    groups: dict[str, list[int]] = {"rest": []}
    guard_moved = guard_area = 0
    for i, (dpath, _) in enumerate(paths):
        g = path_geometry(dpath)
        cx, cy = g["centroid"]
        bx0, by0, bx1, by1 = g["bbox"]
        barea = max((bx1 - bx0) * (by1 - by0), 1e-6)
        chosen, literal = None, None
        for k, (x0, y0, x1, y1) in boxes:
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                literal = literal or k
                inside = max(0, min(bx1, x1) - max(bx0, x0)) * max(0, min(by1, y1) - max(by0, y0)) / barea
                if inside >= 0.5:
                    chosen = k
                    break
        if literal and not chosen:
            guard_moved += 1
            guard_area += g["area"]
        groups.setdefault(chosen or "rest", []).append(i)
    order = ["rest"] + sorted((k for k in groups if k != "rest"), key=lambda k: groups[k][0])
    body = []
    for k in order:
        body.append(f'<g id="part-{k}">\n' + "\n".join(f'<path d="{paths[i][0]}" fill="{paths[i][1]}"/>' for i in groups[k]) + "\n</g>")
    head = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n'
    (HERE / f"{name}_parts{suffix}.svg").write_text(head + "\n".join(body) + "\n</svg>\n")
    out_dir = HERE / f"parts{suffix}" / name
    out_dir.mkdir(parents=True, exist_ok=True)
    stats = {}
    for k, block in zip(order, body):
        png = svg_to_png(head + block + "\n</svg>\n", out_dir / f"{k}.png", W, H)
        alpha = np.asarray(Image.open(png).convert("RGBA"))[..., 3] > 127
        st = {"shapes": len(groups[k]), "visible_px": int(alpha.sum())}
        if k != "rest":
            x0, y0, x1, y1 = data["parts"][k]["box"]
            inside = int(alpha[max(0, y0):y1, max(0, x0):x1].sum())
            st["spill"] = round(1 - inside / max(1, st["visible_px"]), 3)          # drawn outside its own box
            st["box_fill"] = round(inside / max(1, (x1 - x0) * (y1 - y0)), 3)      # how much of the box it covers
        stats[k] = st
    # how much does regrouping change the picture? (groups are drawn one after the other, not shape by shape)
    whole = svg_to_png(HERE / f"{name}_parts{suffix}.svg", HERE / f"parts{suffix}" / f"{name}_regrouped.png", W, H)
    a = np.asarray(Image.open(whole).convert("RGB"), dtype=np.float32)
    b = np.asarray(Image.open(HERE / src_png).convert("RGB").resize((W, H)), dtype=np.float32)
    diff = np.abs(a - b).sum(axis=2) > 24
    changed = float(diff.mean())
    view = np.asarray(Image.open(whole).convert("RGB")).copy()
    view[diff] = (255, 0, 255)
    pair = Image.new("RGB", (2 * W + 12, H), (24, 24, 28))
    pair.paste(Image.open(HERE / src_png).convert("RGB").resize((W, H)), (0, 0))
    pair.paste(Image.fromarray(view), (W + 12, 0))
    pair.resize((pair.width // 2, pair.height // 2), Image.LANCZOS).save(HERE / f"{name}_parts{suffix}_regroup_damage.png")
    return {"mode": mode, "order": order, "groups": stats, "shapes": len(paths), "guard_moved": guard_moved,
            "guard_area_share": round(guard_area / (W * H), 3), "regroup_changed_px": round(changed, 4)}


def sheet(name: str, data: dict, sorted_: dict) -> None:
    W, H = data["size"]
    suffix = MODES[sorted_["mode"]][2]
    clean = Image.open(HERE / f"{name}_clean.png").convert("RGB")
    bg = PARTS[name]["sheet_bg"]
    cell_w, cell_h, pad, cap = 300, 330, 14, 58
    keys = sorted_["order"][1:] + ["rest"]
    cols = 4
    rows = -(-len(keys) // cols)
    tile_w = 2 * cell_w + 3 * pad
    out = Image.new("RGB", (cols * tile_w, rows * (cell_h + cap + 2 * pad)), (24, 24, 28))
    d = ImageDraw.Draw(out)
    f, fs = font(22), font(16)
    for n, k in enumerate(keys):
        ox, oy = (n % cols) * tile_w, (n // cols) * (cell_h + cap + 2 * pad)
        if k == "rest":
            box = [0, 0, W, H]
        else:
            x0, y0, x1, y1 = data["parts"][k]["box"]
            m = round(max(x1 - x0, y1 - y0) * 0.12) + 8
            box = [max(0, x0 - m), max(0, y0 - m), min(W, x1 + m), min(H, y1 + m)]
        part = Image.open(HERE / f"parts{suffix}" / name / f"{k}.png").convert("RGBA")
        solo = Image.new("RGB", (W, H), bg)
        solo.paste(part, (0, 0), part)
        ref = clean.copy()
        if k != "rest":
            ImageDraw.Draw(ref).rectangle(data["parts"][k]["box"], outline=(255, 0, 255), width=5)
        for j, src in enumerate((ref, solo)):
            c = src.crop(box)
            s = min(cell_w / c.width, cell_h / c.height)
            c = c.resize((max(1, round(c.width * s)), max(1, round(c.height * s))), Image.LANCZOS)
            out.paste(c, (ox + pad + j * (cell_w + pad) + (cell_w - c.width) // 2, oy + pad + (cell_h - c.height) // 2))
        st = sorted_["groups"][k]
        line1 = f"{k}  ·  {st['shapes']} shapes"
        if k != "rest":
            p = data["parts"][k]
            line2 = f"box conf {p['confidence']:.2f} ({p['source']})  ·  {st['spill'] * 100:.0f}% drawn outside box  ·  fills {st['box_fill'] * 100:.0f}% of box"
        else:
            line2 = "everything no box claimed"
        d.text((ox + pad, oy + pad + cell_h + 6), line1, fill=(255, 255, 255), font=f)
        d.text((ox + pad, oy + pad + cell_h + 34), line2, fill=(190, 190, 200), font=fs)
    out.save(HERE / f"{name}_parts{suffix}_sheet.png")


def main() -> None:
    for name in PICS:
        data = ask_boxes(name)
        draw_boxes(name, data)
        data["sorting"] = sort_shapes(name, data, "stacked")
        sheet(name, data, data["sorting"])
        data["sorting_cutout"] = sort_shapes(name, data, "cutout")
        sheet(name, data, data["sorting_cutout"])
        (HERE / f"{name}_part_boxes.json").write_text(json.dumps(data, indent=1))
        s, c = data["sorting"], data["sorting_cutout"]
        print(f"\n{name}: {s['shapes']} shapes; the size guard sent {s['guard_moved']} shapes "
              f"({s['guard_area_share'] * 100:.0f}% of the canvas by outline area) to rest; regrouping changes "
              f"{s['regroup_changed_px'] * 100:.2f}% of the pixels (stacked) vs {c['regroup_changed_px'] * 100:.2f}% (cutout, "
              f"{c['shapes']} shapes, guard moved {c['guard_moved']})")
        print("  cutout: " + ", ".join(f"{k} {v['shapes']}/{v.get('spill', 0) * 100:.0f}%" for k, v in c["groups"].items())
              + "   (shapes / drawn outside its box)")
        print(f"  {'part':12s} {'conf':>5s} {'from':>6s} {'whole':>6s} {'inner':>6s} {'single':>6s} {'IoU s/w':>7s} {'shapes':>6s} {'spill':>6s} {'fill':>5s}  box")
        for k, p in data["parts"].items():
            st = s["groups"].get(k, {"shapes": 0, "spill": 0, "box_fill": 0})
            print(f"  {k:12s} {p['confidence']:5.2f} {p['source']:>6s} {p['whole_confidence']:6.2f} "
                  f"{p.get('inner_confidence', float('nan')):6.2f} {p.get('single_confidence', float('nan')):6.2f} "
                  f"{p.get('single_vs_whole_iou', float('nan')):7.2f} {st['shapes']:6d} {st.get('spill', 0) * 100:5.0f}% {st.get('box_fill', 0) * 100:4.0f}%  {p['box']}")
        print(f"  {'rest':12s} {'':33s} {s['groups']['rest']['shapes']:14d}")
        for r in data["requests"]:
            print(f"  request {r['tag']:30s} {r['latency_s']:5.2f} s  in {r['usage']['input_tokens']:5d}  out {r['usage']['output_tokens']:4d}  questions {r['questions']:2d}  image {r['image_size']}")


if __name__ == "__main__":
    main()
