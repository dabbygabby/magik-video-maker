import copy
import json
import shutil
import sys
import types

import pytest

import reelgen.stages.s4_bible as s4
from reelgen.job import WORK, Job, StageError
from reelgen.stages.s4_bible import BIBLE_SCHEMA, SVG_SCHEMA, validate_bible

PAL = {"skin": "#c68642", "hair": "#222222", "outfit": "#eeeeee", "outfit_accent": "#aa3333", "detail": "#111111"}


def char(i, name="A"):
    return {"id": i, "name": name, "role": "dad", "age": "40", "look": "l", "outfit": "o",
            "accessories": [], "palette": dict(PAL), "personality": "p", "acting_notes": "n",
            "gestures": ["g"], "signature": "a huge moustache", "stance": "hip", "scale": 1.0}


def setting(i):
    return {"id": i, "name": "N", "description": "d", "time_of_day": "night", "lighting": "l",
            "palette": ["#111111", "#222222", "#333333"], "background": ["b"], "midground": [],
            "foreground": []}


def good():
    return {"story": {k: "x" for k in ("title", "logline", "genre", "mood", "part_summary")},
            "style": {"ground": "#101010", "ink": "#202020", "accent": "#ff0000", "shadow": "#000000",
                      "lighting": "l", "texture": "t", "motion": "m", "mood_rules": "r"},
            "characters": [char("papa"), char("mohit")],
            "settings": [setting("room"), setting("street")]}


def fails(mut, text):
    d = good()
    mut(d)
    with pytest.raises(ValueError) as e:
        validate_bible(d)
    assert text in str(e.value)


def test_validate_ok():
    validate_bible(good())


def test_validate_rules():
    fails(lambda d: d["characters"].pop(), "2-4 characters")
    fails(lambda d: d["characters"].extend([char("a1"), char("b1"), char("c1")]), "2-4 characters")
    fails(lambda d: d["settings"].pop(), "2-3 settings")
    fails(lambda d: d["characters"][0].update(id="Bad Id"), "must match")
    fails(lambda d: d["characters"][1].update(id="papa"), "duplicate character id")
    fails(lambda d: d["settings"][1].update(id="room"), "duplicate setting id")
    fails(lambda d: d["style"].update(ink="red"), "style.ink")
    fails(lambda d: d["characters"][0]["palette"].update(skin="#12"), "palette.skin")
    fails(lambda d: d["settings"][0]["palette"].__setitem__(0, "nope"), "palette[0]")
    fails(lambda d: d["characters"][0].update(scale=2.0), "scale")
    fails(lambda d: d["settings"][0].update(palette=["#111111"]), "3-6 colours")
    fails(lambda d: d["story"].update(title=" "), "story.title")


def walk(node, path="root"):
    if isinstance(node, dict):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False, path
            assert list(node["required"]) == list(node["properties"]), path
            for k, v in node["properties"].items():
                walk(v, f"{path}.{k}")
        if node.get("type") == "array":
            walk(node["items"], path + "[]")
        assert "pattern" not in node and "minItems" not in node


def test_schemas():
    walk(BIBLE_SCHEMA)
    walk(SVG_SCHEMA)
    json.dumps(BIBLE_SCHEMA)


# ---- run() with mocks --------------------------------------------------------
class FakeLLM:
    bible = None
    svg_plan: dict = {}   # id -> number of failing attempts before success ("always" = inf)
    calls: list = []

    def __init__(self, cfg, log_dir):
        pass

    def ask(self, name, variables, *, schema=None, validate=None, retries=1, **kw):
        FakeLLM.calls.append(name)
        if name == "s4_bible":
            data = copy.deepcopy(FakeLLM.bible)
            validate(data)
            return data
        cid = variables["character"]["id"]
        for attempt in range(retries + 1):
            data = {"svg": f"<svg id='{cid}'/>", "notes": f"notes {cid}"}
            if FakeLLM.fail_count[cid] > 0:
                FakeLLM.fail_count[cid] -= 1
            else:
                data["svg"] += "ok"
            try:
                validate(data)
                return data
            except ValueError as e:
                last = str(e)
        raise s4.StageError(f"{name}: failed after {retries + 1} attempts: {last}")


@pytest.fixture
def env(monkeypatch):
    jid = "pytest-bible"
    shutil.rmtree(WORK / jid, ignore_errors=True)
    job = Job(id=jid, video="v.mp4", transcript="t.srt")
    job.dir.mkdir(parents=True)
    job.write_json("transcript.json", {"segments": [
        {"start": float(i), "end": i + 1.0, "text": f"line {i}"} for i in range(45)]})
    job.write_json("select.json", {"start": 3.0, "end": 9.0, "title": "T", "part_label": "PART 1",
                                   "segments": [{"start": 3, "end": 4, "text": "hello"}]})
    svgkit = types.ModuleType("reelgen.svgkit")
    svgkit.validate_svg = lambda t, **kw: [] if t.endswith("ok'/>") or "ok" in t else ["missing #head"]
    svgkit.parts_info = lambda t: {"pivots": {"arm-l": [1, 2]}, "accessories": ["moustache"], "bytes": len(t)}
    pre = types.ModuleType("reelgen.preview")
    pre.measure_svgs = lambda cfg, svgs: {k: {"bbox": [0, 0, 10, 10], "parts": {}} for k in svgs}
    pre.geometry_problems = lambda m, scale_hint=None: []

    def render_previews(cfg, bible, svgs, out):
        res = {}
        for k in svgs:
            p = out / f"preview_{k}.png"
            p.write_bytes(b"png")
            res[k] = p
        res["lineup"] = out / "lineup.png"
        res["lineup"].write_bytes(b"png")
        return res
    pre.render_previews = render_previews
    monkeypatch.setitem(sys.modules, "reelgen.svgkit", svgkit)
    monkeypatch.setitem(sys.modules, "reelgen.preview", pre)
    monkeypatch.setattr(s4, "LLM", FakeLLM)
    FakeLLM.bible = good()
    FakeLLM.fail_count = {"papa": 0, "mohit": 0}
    FakeLLM.calls = []
    yield job
    shutil.rmtree(job.dir, ignore_errors=True)


CFG = {"model_compose": "m", "fps": 30}


def test_run_writes_everything(env):
    s4.run(env, CFG)
    b = env.read_json("bible.json")
    for c in b["characters"]:
        assert (env.dir / "characters" / f"{c['id']}.svg").exists()
        assert c["svg"] == f"characters/{c['id']}.svg"
        assert c["rig"]["bbox"] == [0, 0, 10, 10] and c["rig"]["accessories"] == ["moustache"]
        assert c["design_notes"].startswith("notes")
    assert b["previews"]["lineup"] == "characters/lineup.png"
    assert b["previews"]["papa"] == "characters/preview_papa.png"
    assert b["model"] == "m" and b["source"] == {"video": "v.mp4", "transcript": "t.srt"}
    assert FakeLLM.calls.count("s4_character_svg") == 2


def test_retry_then_ok(env):
    FakeLLM.fail_count["papa"] = 2
    s4.run(env, CFG)
    assert env.path("bible.json").exists()


def test_failure_raises_and_no_bible(env):
    FakeLLM.fail_count["papa"] = 99
    with pytest.raises(StageError, match="papa"):
        s4.run(env, CFG)
    assert not env.path("bible.json").exists()
    assert (env.dir / "characters" / "mohit.svg").exists()


def test_reuse_makes_no_llm_calls(env):
    s4.run(env, CFG)
    old = env.dir
    other = Job(id="pytest-bible-2", video="v.mp4", transcript="t.srt", bible=str(old / "bible.json"))
    shutil.rmtree(other.dir, ignore_errors=True)
    other.dir.mkdir(parents=True)
    FakeLLM.calls.clear()
    try:
        s4.run(other, CFG)
        assert FakeLLM.calls == []
        b = other.read_json("bible.json")
        from reelgen.job import rel
        assert b["reused_from"] == rel(old / "bible.json")
        assert (other.dir / "characters" / "papa.svg").exists()
    finally:
        shutil.rmtree(other.dir, ignore_errors=True)


def test_reuse_copies_pose_files(env):
    s4.run(env, CFG)
    old = env.dir
    (old / "characters" / "papa_lying.svg").write_text("<svg>lying ok</svg>")
    (old / "characters" / "poses_papa.png").write_bytes(b"png")
    b = env.read_json("bible.json")
    b["characters"][0]["poses"] = {"standing": {"svg": "characters/papa.svg"}, "lying": {"svg": "characters/papa_lying.svg"}}
    b["previews"]["poses_papa"] = "characters/poses_papa.png"
    env.write_json("bible.json", b)
    other = Job(id="pytest-bible-3", video="v.mp4", transcript="t.srt", bible=str(old / "bible.json"))
    shutil.rmtree(other.dir, ignore_errors=True)
    other.dir.mkdir(parents=True)
    try:
        s4.run(other, CFG)
        assert (other.dir / "characters" / "papa_lying.svg").read_text() == "<svg>lying ok</svg>"
        nb = other.read_json("bible.json")
        assert nb["characters"][0]["poses"]["lying"]["svg"] == "characters/papa_lying.svg"
        assert nb["previews"]["poses_papa"] == "characters/poses_papa.png"
        assert (other.dir / "characters" / "poses_papa.png").exists()
    finally:
        shutil.rmtree(other.dir, ignore_errors=True)
