"""The ceiling: run label_parts on the presenter with a stand-in for Claude that answers every region with the part
most of its pixels have in the ground truth. What is lost then is lost by the region splitting, not by the labelling.

    .venv/bin/python experiments/looks_v3/segment/oracle_presenter.py
"""
from __future__ import annotations

import json

import numpy as np
from PIL import Image

from common import HERE, ROOT, cached_ask
import eval_presenter as ev

from reelgen.looktrace import segment as sg


class Oracle:
    def __init__(self, sub, subject):
        self.sub, self.subject, self.prompt = sub, subject, None

    def render(self, name, variables):
        text = (ROOT / "prompts" / f"{name}.md").read_text()
        for k, v in variables.items():
            text = text.replace("{{" + k + "}}", v)
        return text

    def ask(self, name, variables, *, validate=None, **kw):
        self.prompt = self.render(name, variables)
        crop = Image.open(self.sub / "crop.png").convert("RGB")
        nmap, regions, _, _ = sg.regions_of(np.asarray(crop), scale=2)
        ids = [p["id"] for p in self.subject["parts"]]
        gt, fig = ev.ground_truth(ids)
        x0, y0, _, _ = sg.crop_box(self.subject["box"], (gt.shape[1] // 2, gt.shape[0] // 2))
        g = gt[y0 * 2:y0 * 2 + nmap.shape[0], x0 * 2:x0 * 2 + nmap.shape[1]]
        joint = np.bincount(nmap.ravel().astype(np.int64) * (len(ids) + 1) + g.ravel(), minlength=(len(regions) + 1) * (len(ids) + 1))
        best = joint.reshape(len(regions) + 1, len(ids) + 1).argmax(axis=1)
        data = {"regions": [{"n": r["n"], "part": ids[best[r["n"]] - 1] if best[r["n"]] else "background"} for r in regions]}
        if validate:
            validate(data)
        return data


def main() -> None:
    subject = next(s for s in json.loads((HERE / "presenter/subjects.json").read_text()) if s["kind"] == "character")
    sub = HERE / "presenter" / "_oracle"
    llm = Oracle(sub, subject)
    res = sg.label_parts(ROOT / "experiments/looks_v3/presenter/presenter_clean.png", subject, sub, llm=llm, model="oracle", ask=cached_ask)
    (sub / "prompt.txt").write_text(llm.prompt)
    print("regions", res["regions"], "sheets", res["sheets"], "folded", res["unlabelled"], "flagged", res["flagged"], "seconds", res["seconds"])
    ev.main(sub, "presenter_oracle")


if __name__ == "__main__":
    main()
