"""Shared by the segment experiment's scripts: Claude and Jev with answers cached on disk, and a call counter.

Every Claude call and Jev request is keyed by what was sent (prompt text, pictures, schema / questions). A repeat of
the same request is read from `cache/` and costs nothing; `spend.json` keeps the running totals of real requests.
"""
from __future__ import annotations

import colorsys
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from reelgen.config import load_config  # noqa: E402
from reelgen.llm import LLM  # noqa: E402
from reelgen.looktrace import jev  # noqa: E402

CACHE = HERE / "cache"
SPEND = HERE / "spend.json"


def _spend(kind: str, seconds: float, what: str) -> None:
    data = json.loads(SPEND.read_text()) if SPEND.is_file() else {"claude": 0, "jev": 0, "log": []}
    data[kind] += 1
    data["log"].append({"kind": kind, "what": what, "seconds": round(seconds, 1), "at": time.strftime("%H:%M:%S")})
    SPEND.write_text(json.dumps(data, indent=1))


def spent() -> dict:
    data = json.loads(SPEND.read_text()) if SPEND.is_file() else {"claude": 0, "jev": 0}
    return {"claude": data["claude"], "jev": data["jev"]}


class CachedLLM:
    """`reelgen.llm.LLM` with the answers kept on disk. Counts one Claude call per attempt the real LLM logged."""

    def __init__(self, tag: str):
        self.cfg = load_config()
        self.log_dir = HERE / "llm" / tag
        self.real = None
        self.seconds: list[float] = []

    def ask(self, name, variables, *, images=None, schema=None, model=None, validate=None, **kw):
        real = self.real or LLM(self.cfg, self.log_dir)
        self.real = real
        h = hashlib.sha256()
        h.update(real.render_prompt(name, variables).encode())
        h.update(json.dumps(schema, sort_keys=True).encode())
        h.update(str(model).encode() + str(kw.get("effort")).encode())
        for p in images or []:
            h.update(hashlib.sha256(Path(p).read_bytes()).digest())
        path = CACHE / f"claude_{name}_{h.hexdigest()[:16]}.json"
        if path.is_file():
            data = json.loads(path.read_text())
            if validate:
                validate(data)
            return data
        before = len(list(self.log_dir.glob("*.json"))) if self.log_dir.is_dir() else 0
        t = time.time()
        try:
            data = real.ask(name, variables, images=images, schema=schema, model=model, validate=validate, **kw)
        finally:
            after = len(list(self.log_dir.glob("*.json"))) if self.log_dir.is_dir() else 0
            for _ in range(max(1, after - before)):
                _spend("claude", time.time() - t, name)
        self.seconds.append(time.time() - t)
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False))
        return data


def cached_ask(state: dict, questions: dict, **kw) -> dict:
    """`jev.ask` with the answers kept on disk (keyed by the pictures' bytes and the questions)."""
    h = hashlib.sha256()

    def walk(v):
        if isinstance(v, jev.IMG):
            h.update(v.data.encode())
        elif isinstance(v, dict):
            for k in sorted(v):
                h.update(str(k).encode())
                walk(v[k])
        elif isinstance(v, list):
            for x in v:
                walk(x)
        else:
            h.update(str(v).encode())
    walk(state)
    walk(questions)
    path = CACHE / f"jev_{h.hexdigest()[:16]}.json"
    if path.is_file():
        return json.loads(path.read_text())
    t = time.time()
    try:
        reply = jev.ask(state, questions, **kw)
    finally:
        _spend("jev", time.time() - t, f"{len(questions)} questions")
    CACHE.mkdir(exist_ok=True)
    path.write_text(json.dumps(reply, indent=1))
    return reply


def model_for(cfg: dict) -> str:
    return cfg.get("model_look") or cfg["model_compose"]


def part_colours(n: int) -> np.ndarray:
    """Colour 0 is the background (light grey), 1..n are the parts."""
    pal = np.zeros((n + 1, 3), dtype=np.uint8)
    pal[0] = (238, 238, 238)
    for i in range(1, n + 1):
        r, g, b = colorsys.hsv_to_rgb((i * 0.618034) % 1.0, 0.78, 0.95 if i % 2 else 0.62)
        pal[i] = (int(r * 255), int(g * 255), int(b * 255))
    return pal


def overlay(crop: Image.Image, labels: np.ndarray, parts: list[dict], dest: Path) -> None:
    """crop | parts coloured over the crop, with a legend: so a wrong part is seen at a glance."""
    from PIL import ImageDraw, ImageFont
    pal = part_colours(len(parts))
    rgb = np.asarray(crop.convert("RGB")).astype(np.float32)
    tint = pal[labels].astype(np.float32)
    mixed = np.where((labels > 0)[..., None], 0.35 * rgb + 0.65 * tint, 0.55 * rgb + 0.45 * 255)
    edge = np.zeros(labels.shape, dtype=bool)
    edge[:, 1:] |= labels[:, 1:] != labels[:, :-1]
    edge[1:] |= labels[1:] != labels[:-1]
    mixed[edge] = (20, 20, 20)
    w, h = crop.size
    font = ImageFont.load_default(size=max(14, h // 55))
    row = font.size + 8
    legend_w = max(260, int(font.size * 16))
    out = Image.new("RGB", (w * 2 + legend_w + 24, max(h, row * (len(parts) + 2))), (255, 255, 255))
    out.paste(crop.convert("RGB"), (0, 0))
    out.paste(Image.fromarray(mixed.astype(np.uint8)), (w + 8, 0))
    d = ImageDraw.Draw(out)
    count = np.bincount(labels.ravel(), minlength=len(parts) + 1)
    for i, p in enumerate(parts, 1):
        y = 8 + (i - 1) * row
        d.rectangle([2 * w + 20, y, 2 * w + 20 + font.size, y + font.size], fill=tuple(int(v) for v in pal[i]), outline=(0, 0, 0))
        d.text((2 * w + 28 + font.size, y - 2), f"{p['id']}{' (thin)' if p.get('thin') else ''}  {count[i]:,} px", font=font,
               fill=(0, 0, 0) if count[i] else (200, 30, 30))
    out.save(dest)
