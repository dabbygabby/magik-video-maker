"""Jev image (TypeSafe System One) over plain HTTP: find parts as boxes, and judge with Choice / Noul / Score.

    from reelgen.looktrace.jev import ask, box, IMG
    r = ask({"pic": IMG("scene.png")}, {"head": box("the boy's head in `pic`"), "fire": noul("Is there a campfire in `pic`?")})
    r["answers"]["head"]["box"]  ->  {"top", "bottom", "left", "right"} as fractions of the image

Images must be 280-1568 px per side: IMG() resizes and re-encodes as JPEG. The key is read from TYPESAFE_API_KEY
(.env at the repo root). TypeSafe marks image support as not production-ready, so shapes can change: on an error the
response body is printed in full.
"""
from __future__ import annotations

import base64
import io
import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from reelgen.config import ROOT
URL = "https://api.typesafe.ai/v1/systemone"


def _key() -> str:
    key = os.environ.get("TYPESAFE_API_KEY")
    if not key:
        for line in (ROOT / ".env").read_text().splitlines():
            if line.startswith("TYPESAFE_API_KEY="):
                key = line.split("=", 1)[1].strip()
    if not key:
        raise RuntimeError("TYPESAFE_API_KEY is not set")
    return key


class IMG:
    """An image to send: a path or a PIL image, fitted into 280-1568 px per side."""

    def __init__(self, src, max_side: int = 1568):
        from PIL import Image
        im = Image.open(src) if not hasattr(src, "size") else src
        im = im.convert("RGB")
        k = min(1.0, max_side / max(im.size))
        if k < 1.0:
            im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
        if min(im.size) < 280:                       # pad small crops rather than upscaling them into mush
            k = 280 / min(im.size)
            im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=92)
        self.size = im.size
        self.data = base64.b64encode(buf.getvalue()).decode()
        self.ref = "img-" + uuid.uuid4().hex[:10]


def box(instructions: str) -> dict:
    return {"type": "box", "instructions": instructions}


def noul(instructions: str, criteria=None) -> dict:
    q = {"type": "noul", "instructions": instructions}
    if criteria is not None:
        q["criteria"] = criteria
    return q


def choice(instructions: str, criteria) -> dict:
    return {"type": "choice", "instructions": instructions, "criteria": criteria}


def score(instructions: str, criteria) -> dict:
    return {"type": "score", "instructions": instructions, "criteria": criteria}


def ask(state: dict, questions: dict, model: str = "jev-latest", timeout: float = 60.0) -> dict:
    """One System One request. IMG values anywhere in `state` are uploaded as assets and replaced by their reference."""
    assets: dict[str, dict] = {}

    def walk(v):
        if isinstance(v, IMG):
            assets[v.ref] = {"type": "image", "format": "jpeg", "data_base64": v.data}
            return v.ref
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    body = {"model": model, "state": walk(state), "questions": walk(questions)}
    if assets:
        body["assets"] = assets
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {_key()}", "Content-Type": "application/json",
        "TypeSafe-Danger-Zone-Images": "true", "User-Agent": "ReelGen-studio"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"TypeSafe {e.code}: {e.read().decode('utf-8', 'replace')[:1500]}") from None


def pixels(b: dict, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """A Box answer's edges as (left, top, right, bottom) pixels of an image of `size`."""
    w, h = size
    return round(b["left"] * w), round(b["top"] * h), round(b["right"] * w), round(b["bottom"] * h)
