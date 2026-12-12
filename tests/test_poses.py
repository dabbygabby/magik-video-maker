import json
import shutil
import threading
import time
from pathlib import Path

import pytest

from reelgen import poses
from reelgen.job import StageError

SVG = (Path(__file__).parent / "fixtures" / "sample_character.svg").read_text()
CFG = {"model_compose": "opus-x", "model_bible": "bible-m", "fonts": {}}


def make_bible(tmp_path, ids=("kavita", "mohit")):
    (tmp_path / "characters").mkdir()
    chars = []
    for i in ids:
        (tmp_path / "characters" / f"{i}.svg").write_text(SVG)
        chars.append({"id": i, "name": i.title(), "role": "r", "svg": f"characters/{i}.svg",
                      "rig": {"pivots": {}, "accessories": [], "bbox": [1, 2, 3, 4]}, "design_notes": "n"})
    p = tmp_path / "bible.json"
    p.write_text(json.dumps({"style": {"ground": "#111111"}, "characters": chars, "previews": {"lineup": "characters/lineup.png"}}))
    return p


class FakeLLM:
    calls: list = []
    lock = threading.Lock()
    active = 0
    peak = 0
    fail_first: set = set()
    always_bad: set = set()
    reply = None        # callable(key, attempt) -> svg, instead of the plain sample

    def __init__(self, cfg, log_dir):
        self.cfg = cfg

    def ask(self, name, variables, *, schema, model, effort, max_tokens, validate, retries):
        cls = FakeLLM
        key = (variables["character"]["id"], variables["pose"])
        with cls.lock:
            cls.active += 1
            cls.peak = max(cls.peak, cls.active)
            cls.calls.append({"key": key, "name": name, "vars": variables, "model": model,
                              "effort": effort, "max_tokens": max_tokens, "retries": retries, "schema": schema})
        time.sleep(0.05)
        last = ""
        try:
            for attempt in range(retries + 1):
                svg = SVG + ("<!--bad-->" if (key in cls.always_bad or (key in cls.fail_first and attempt == 0)) else "")
                if cls.reply:
                    svg = cls.reply(key, attempt)
                data = {"svg": svg, "notes": "n"}
                try:
                    validate(data)
                    return data
                except ValueError as e:
                    last = str(e)
            raise StageError(f"{name}: failed: {last}")
        finally:
            with cls.lock:
                cls.active -= 1


@pytest.fixture
def stub(monkeypatch):
    FakeLLM.calls, FakeLLM.peak, FakeLLM.active = [], 0, 0
    FakeLLM.fail_first, FakeLLM.always_bad, FakeLLM.reply = set(), set(), None
    monkeypatch.setattr(poses, "LLM", FakeLLM)
    seen = {"validate": [], "geom": []}

    def validate_svg(text, viewbox=(600, 900), limits=None):
        seen["validate"].append(tuple(viewbox))
        return ["comment found"] if "<!--bad-->" in text else []

    def measure(cfg, svgs, viewboxes=None):
        return {k: {"bbox": [10, 10, 500, 300], "parts": {"head": [200, 20, 50, 50]}} for k in svgs}

    def geom(m, scale_hint=None, viewbox=(600, 900), min_fill=("h", 0.7)):
        seen["geom"].append((tuple(viewbox), tuple(min_fill)))
        return []

    sheets = {}

    def sheets_fn(cfg, bible, pose_svgs, out_dir):
        out = {}
        for cid, d in pose_svgs.items():
            sheets[cid] = sorted(d)
            p = Path(out_dir) / f"poses_{cid}.png"
            p.write_bytes(b"png")
            out[cid] = p
        return out

    monkeypatch.setattr(poses, "validate_svg", validate_svg)
    monkeypatch.setattr(poses, "measure_svgs", measure)
    monkeypatch.setattr(poses, "geometry_problems", geom)
    monkeypatch.setattr(poses, "render_pose_sheets", sheets_fn)
    seen["sheets"] = sheets
    return seen


def test_ensure_poses_writes_everything(tmp_path, stub):
    bp = make_bible(tmp_path)
    res = poses.ensure_poses(bp, CFG)
    assert len(res["added"]) == 6 and res["failed"] == []
    assert FakeLLM.peak > 1                      # asked in parallel
    c0 = FakeLLM.calls[0]
    assert c0["name"] == "s4_pose_svg" and c0["model"] == "bible-m" and c0["effort"] == "high"
    assert c0["max_tokens"] == 64000 and c0["retries"] == 2 and set(c0["schema"]["properties"]) == {"svg", "notes"}
    v = next(c["vars"] for c in FakeLLM.calls if c["key"] == ("kavita", "lying"))
    assert v["viewbox"] == "0 0 900 600" and v["ground"] == "450 560" and "Lying" in v["pose_brief"]
    assert v["standing_svg"] == SVG
    assert not ({"svg", "rig", "poses"} & set(v["character"]))
    assert (tmp_path / "characters" / "kavita_lying.svg").read_text() == SVG
    assert ((900, 600) in stub["validate"]) and (((900, 600), ("w", 0.65)) in stub["geom"])
    b = json.loads(bp.read_text())
    k = b["characters"][0]["poses"]
    assert list(k) == ["standing", "sitting", "kneeling", "lying"]
    assert k["lying"] == {"svg": "characters/kavita_lying.svg", "viewbox": [900, 600], "ground": [450, 560],
                          "rig": k["lying"]["rig"], "brief": poses.POSES["lying"]["brief"]}   # what the drawing shows
    assert set(k["lying"]["rig"]) == {"pivots", "bbox", "head_bbox", "accessories", "drag"} and k["lying"]["rig"]["drag"] == []
    assert k["lying"]["rig"]["head_bbox"] == [200, 20, 50, 50] and k["lying"]["rig"]["pivots"]["arm-l"] == [215.0, 365.0]
    assert k["standing"]["svg"] == "characters/kavita.svg" and k["standing"]["viewbox"] == [600, 900]
    assert k["standing"]["ground"] == [300, 880]
    assert k["standing"]["rig"]["head_bbox"] == [200, 20, 50, 50] and k["standing"]["rig"]["bbox"] == [1, 2, 3, 4]
    assert b["previews"]["poses_kavita"] == "characters/poses_kavita.png" and b["previews"]["lineup"]
    assert (tmp_path / "characters" / "poses_mohit.png").exists()
    assert stub["sheets"]["kavita"] == ["kneeling", "lying", "sitting", "standing"]
    assert not list(tmp_path.glob("*.tmp"))


def test_skips_existing_unless_force(tmp_path, stub):
    bp = make_bible(tmp_path, ("kavita",))
    poses.ensure_poses(bp, CFG)
    FakeLLM.calls.clear()
    poses.ensure_poses(bp, CFG)
    assert FakeLLM.calls == []
    poses.ensure_poses(bp, CFG, poses=("lying",), force=True)
    assert [c["key"] for c in FakeLLM.calls] == [("kavita", "lying")]
    FakeLLM.calls.clear()
    b = json.loads(bp.read_text())
    del b["characters"][0]["poses"]["sitting"]
    bp.write_text(json.dumps(b))
    poses.ensure_poses(bp, CFG)
    assert [c["key"] for c in FakeLLM.calls] == [("kavita", "sitting")]


def test_character_filter(tmp_path, stub):
    bp = make_bible(tmp_path)
    res = poses.ensure_poses(bp, CFG, poses=("lying",), characters=["mohit"])
    assert res["added"] == [("mohit", "lying")]
    b = json.loads(bp.read_text())
    assert "poses" not in b["characters"][0] and "lying" in b["characters"][1]["poses"]
    with pytest.raises(ValueError):
        poses.ensure_poses(bp, CFG, characters=["nobody"])
    with pytest.raises(ValueError):
        poses.ensure_poses(bp, CFG, poses=("flying",))


def test_retry_carries_problems_and_failure_is_reported(tmp_path, stub):
    bp = make_bible(tmp_path, ("kavita",))
    FakeLLM.fail_first = {("kavita", "lying")}
    FakeLLM.always_bad = {("kavita", "sitting")}
    res = poses.ensure_poses(bp, CFG)
    assert ("kavita", "lying") in res["added"] and ("kavita", "kneeling") in res["added"]
    assert [f[:2] for f in res["failed"]] == [("kavita", "sitting")] and "comment found" in res["failed"][0][2]
    b = json.loads(bp.read_text())
    assert set(b["characters"][0]["poses"]) == {"standing", "kneeling", "lying"}
    assert not (tmp_path / "characters" / "kavita_sitting.svg").exists()


def test_pose_drawing_with_a_broken_floppy_part_is_sent_back_and_parts_are_recorded(tmp_path, stub):
    bp = make_bible(tmp_path, ("kavita",))
    ring = '<circle cx="213" cy="655" r="30" fill="#c4835a"/>'
    assert ring in SVG
    good = SVG.replace('<g id="arm-l"', '<g id="braid" data-drag="0.7" data-pivot="300 120"><path d="M290 120 L310 120 L305 300 L295 300 Z" fill="#222"/></g>\n    <g id="arm-l"')
    bad = SVG.replace(ring, ring + '<g id="braid" data-drag="0.7" data-pivot="300 120"><path d="M290 120 L310 120 L305 300 Z" fill="#222"/></g>')
    FakeLLM.reply = lambda key, attempt: bad if attempt == 0 else good
    res = poses.ensure_poses(bp, CFG, poses=("kneeling",))
    assert res["failed"] == [] and res["added"] == [("kavita", "kneeling")]
    assert FakeLLM.calls[0]["vars"]["pose"] == "kneeling"
    saved = (tmp_path / "characters" / "kavita_kneeling.svg").read_text()
    assert 'id="braid"' in saved and saved.index('id="braid"') < saved.index('id="arm-l"')
    rig = json.loads(bp.read_text())["characters"][0]["poses"]["kneeling"]["rig"]
    assert [p["id"] for p in rig["drag"]] == ["braid"] and rig["drag"][0]["drag"] == 0.7
    # a part that stays broken fails the pose with the reason
    FakeLLM.reply = lambda key, attempt: bad
    res = poses.ensure_poses(bp, CFG, poses=("lying",))
    assert [f[:2] for f in res["failed"]] == [("kavita", "lying")] and "arm" in res["failed"][0][2]


def test_pose_prompt_slot_is_filled_with_the_drag_parts_rule():
    from reelgen import rulebook
    root = Path(__file__).parent.parent
    text = (root / "prompts" / "s4_pose_svg.md").read_text(encoding="utf-8")
    assert "{{rules:s4_pose_svg.drawing}}" in text
    out = rulebook.expand(text, rulebook.draft())
    assert "{{rules:" not in out and "**Keep the floppy parts.**" in out and "in this pose too" in out
    assert out.index("Under 30 KB.") < out.index("Keep the floppy parts") < out.index("Return JSON")
