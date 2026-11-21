"""Score label_parts on the presenter against the hand-made label map of the presenter experiment.

    .venv/bin/python experiments/looks_v3/segment/eval_presenter.py [subject dir, default presenter/presenter]

Ground truth: experiments/looks_v3/presenter/work/part_labels_clean.png (twice the picture's size, value = 14 x part
index in ORDER) and work/figure_mask.png. It is converted to our part ids with GT_TO_OURS; the experiment's collar
(a few fold lines) counts as jacket, and its shadow (never painted in the clean map) as not-the-figure, like ours.
Writes presenter_eval.png (crop | ground truth | ours, mistakes in red) and presenter_eval.json next to this file.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from common import HERE, ROOT, part_colours

GT_DIR = ROOT / "experiments/looks_v3/presenter"
ORDER = ["shadow", "neck", "tshirt", "jacket", "collar", "ears", "earring", "face_skin", "beard", "mouth", "nose",
         "eyes", "brows", "glasses", "cap", "cap_brim", "cap_badge"]
GT_TO_OURS = {"shadow": None, "neck": "neck", "tshirt": "t-shirt", "jacket": "jacket", "collar": "jacket", "ears": "ears",
              "earring": "earring", "face_skin": "face", "beard": "beard", "mouth": "mouth", "nose": "nose", "eyes": "eyes",
              "brows": "brows", "glasses": "glasses", "cap": "cap-crown", "cap_brim": "cap-brim", "cap_badge": "cap-badge"}
NOT_FIGURE = {"halftone-shadow"}          # ours: drawn with the presenter, but outside the experiment's figure


def ground_truth(ids: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """(label map in our numbering at 2x, figure mask at 2x)."""
    raw = np.asarray(Image.open(GT_DIR / "work/part_labels_clean.png")) // 14
    lut = np.zeros(len(ORDER) + 1, dtype=np.uint8)
    for i, name in enumerate(ORDER, 1):
        ours = GT_TO_OURS[name]
        lut[i] = ids.index(ours) + 1 if ours in ids else 0
    fig = Image.open(GT_DIR / "work/figure_mask.png").convert("L")
    fig = np.asarray(fig.resize((fig.width * 2, fig.height * 2), Image.NEAREST)) > 127
    return lut[raw], fig


def ours_on_canvas(sub: Path, shape: tuple[int, int]) -> tuple[np.ndarray, list[dict], dict]:
    meta = json.loads((sub / "labels.json").read_text())
    lab = np.asarray(Image.open(sub / "labels.png"))
    assert meta["scale"] == 2
    ox, oy = meta["origin"][0] * 2, meta["origin"][1] * 2
    canvas = np.zeros(shape, dtype=np.uint8)
    canvas[oy:oy + lab.shape[0], ox:ox + lab.shape[1]] = lab
    return canvas, meta["parts"], meta


def score(ours: np.ndarray, gt: np.ndarray, fig: np.ndarray, ids: list[str]) -> dict:
    mine = ours.copy()
    for name in NOT_FIGURE:
        if name in ids:
            mine[mine == ids.index(name) + 1] = 0
    out = {"accuracy_in_figure": float((mine == gt)[fig].mean()), "figure_px": int(fig.sum()), "parts": {}}
    for i, pid in enumerate(ids, 1):
        if pid in NOT_FIGURE:
            continue
        a, b = mine == i, gt == i
        union = int((a | b).sum())
        out["parts"][pid] = {"iou": round(float((a & b).sum() / union), 3) if union else None,
                            "share_of_figure": round(float(b.sum() / fig.sum()), 4), "ours_px": int(a.sum()), "gt_px": int(b.sum())}
    out["large_parts_under_0.7"] = [p for p, v in out["parts"].items() if v["share_of_figure"] > 0.03 and (v["iou"] or 0) < 0.7]
    out["_mine"] = mine
    return out


def picture(crop2x: Image.Image, mine: np.ndarray, gt: np.ndarray, fig: np.ndarray, ids: list[str], res: dict, dest: Path) -> None:
    pal = part_colours(len(ids))
    wrong = (mine != gt) & (fig | (mine > 0))
    ours_rgb = pal[mine].copy()
    ours_rgb[wrong] = (255, 0, 40)
    h, w = gt.shape
    k = 0.5
    size = (round(w * k), round(h * k))
    font = ImageFont.load_default(size=15)
    row = 21
    legend_w = 330
    out = Image.new("RGB", (size[0] * 3 + 16 + legend_w, max(size[1] + 30, 60 + row * (len(ids) + 3))), (255, 255, 255))
    d = ImageDraw.Draw(out)
    for i, (title, im) in enumerate((("crop", crop2x), ("ground truth (presenter experiment)", Image.fromarray(pal[gt])),
                                     ("ours, mistakes in red", Image.fromarray(ours_rgb)))):
        out.paste(im.resize(size, Image.LANCZOS if i == 0 else Image.NEAREST), (i * (size[0] + 8), 26))
        d.text((i * (size[0] + 8) + 4, 4), title, font=font, fill=(0, 0, 0))
    x = size[0] * 3 + 28
    d.text((x, 4), f"accuracy inside the figure {100 * res['accuracy_in_figure']:.1f}%", font=font, fill=(0, 0, 0))
    d.text((x, 4 + row), "part: IoU (share of the figure)", font=font, fill=(90, 90, 90))
    for i, pid in enumerate(ids, 1):
        y = 4 + row * (i + 1)
        d.rectangle([x, y + 2, x + 14, y + 16], fill=tuple(int(v) for v in pal[i]), outline=(0, 0, 0))
        v = res["parts"].get(pid)
        text = f"{pid}: outside the figure" if v is None else f"{pid}: {v['iou']} ({100 * v['share_of_figure']:.1f}%)"
        bad = v is not None and v["share_of_figure"] > 0.03 and (v["iou"] or 0) < 0.7
        d.text((x + 22, y), text, font=font, fill=(200, 20, 20) if bad else (0, 0, 0))
    out.save(dest)


def main(sub: Path, tag: str = "presenter_eval") -> dict:
    clean = Image.open(GT_DIR / "presenter_clean.png").convert("RGB")
    crop2x = clean.resize((clean.width * 2, clean.height * 2), Image.LANCZOS)
    ours, parts, meta = ours_on_canvas(sub, (clean.height * 2, clean.width * 2))
    ids = [p["id"] for p in parts]
    gt, fig = ground_truth(ids)
    res = score(ours, gt, fig, ids)
    mine = res.pop("_mine")
    picture(crop2x, mine, gt, fig, ids, res, HERE / f"{tag}.png")
    res.update({"regions": meta.get("regions"), "flagged": meta.get("flagged"), "changed": meta.get("changed"),
                "seconds": meta.get("seconds"), "calls": meta.get("calls")})
    (HERE / f"{tag}.json").write_text(json.dumps(res, indent=1))
    print(f"accuracy inside the figure: {100 * res['accuracy_in_figure']:.2f}%   large parts under IoU 0.7: {res['large_parts_under_0.7'] or 'none'}")
    for pid, v in res["parts"].items():
        print(f"  {pid:12s} IoU {v['iou']}  share {100 * v['share_of_figure']:.1f}%  ours {v['ours_px']} gt {v['gt_px']}")
    return res


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "presenter" / "presenter", *(sys.argv[2:3]))
