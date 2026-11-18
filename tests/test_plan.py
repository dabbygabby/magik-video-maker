import copy
import shutil

import pytest

import reelgen.stages.s5_plan as s5
from reelgen.job import WORK, Job
from reelgen.stages.s5_plan import (PLAN_SCHEMA, caption_groups, cut_points, face_y, snap_shots,
                                    validate_plan)

WORDS = [{"w": w, "start": round(i * 0.6, 3), "end": round(i * 0.6 + 0.4, 3)}
         for i, w in enumerate("Kaun hai saamne aa mera naam kyon leta hai tum kaun ho abhi bolo sach".split())]
DUR = 10.0


def mohit():
    return {"id": "mohit", "rig": {"pivots": {"head": [300, 350]}}}


def shot(i, a, b, framing="wide", y=0.62, scale=1.0, **kw):
    s = {"id": f"s{i}", "start": a, "end": b, "setting": "forest", "framing": framing,
         "camera": {"type": "push_in", "from": 1.0, "to": 1.1, "focus_x": .5, "focus_y": .5},
         "characters": [{"id": "mohit", "x": .5, "y": y, "scale": scale, "facing": "right",
                         "acting": [{"t": a + .2, "do": "nod", "dur": .8}], "speaking": []}],
         "props": [], "fx": ["dust"], "transition_out": "cut", "beat": "b"}
    s.update(kw)
    return s


def good():
    return {"shots": [shot(1, 0, 2.4), shot(2, 2.4, 4.8, "close_up", y=0.95, scale=1.6),
                      shot(3, 4.8, 7.2), shot(4, 7.2, 10.0)],
            "emphasis": [{"id": "cap-0", "word": "Kaun"}]}


CTX = {"duration": DUR, "words": WORDS, "caption_ids": {"cap-0", "cap-1", "cap-2", "cap-3", "cap-4"},
       "caption_texts": {"cap-0": "Kaun hai", "cap-1": "saamne aa", "cap-2": "mera naam", "cap-3": "kyon", "cap-4": "x"},
       "characters": {"mohit": mohit()}, "settings": {"forest", "room"}}


def fails(mut, text):
    d = good()
    mut(d)
    with pytest.raises(ValueError) as e:
        validate_plan(d, CTX)
    assert text in str(e.value)


def test_good_passes():
    validate_plan(good(), CTX)


def test_snap():
    shots = [shot(2, 2.5, 5), shot(1, 0.3, 2.5), shot(3, 5, 9.4)]
    out = snap_shots(shots, WORDS, DUR)
    assert [s["id"] for s in out] == ["s1", "s2", "s3"]
    assert out[0]["start"] == 0 and out[-1]["end"] == DUR
    assert out[0]["end"] == out[1]["start"] == 2.4  # 2.5 -> word start 2.4
    assert out[1]["end"] == out[2]["start"] == 4.8
    assert shots[0]["start"] == 2.5  # input untouched


def test_snap_far_boundary_kept():
    words = [{"w": "a", "start": 0.0, "end": 0.2}, {"w": "b", "start": 5.0, "end": 5.2}]
    out = snap_shots([shot(1, 0, 2.5), shot(2, 2.5, 6)], words, 6)
    assert out[0]["end"] == 2.5


def test_cut_points_and_groups():
    assert cut_points(WORDS)[0] == 0 and len(cut_points(WORDS)) == len(WORDS) + 1
    g = caption_groups(WORDS)
    assert g and all(len(x["text"]) <= 16 for x in g)


def test_face_y():
    c = {"y": 1.0, "scale": 1.0}
    assert face_y(c, mohit()) == pytest.approx(1920 - 610)
    assert face_y(c, {}) == pytest.approx(1920 - 630)
    assert face_y({"y": .5, "scale": 2}, mohit()) == pytest.approx(960 - 1220)


def test_rules():
    fails(lambda d: d["shots"].pop(), "4-8 shots")
    fails(lambda d: d["shots"][1].update(id="s1"), "duplicate shot id")
    fails(lambda d: d["shots"][0].update(end=1.0), "at least 1.5 s")
    fails(lambda d: d["shots"][0].update(setting="mars"), "unknown setting")
    fails(lambda d: [s.update(framing="wide") for s in d["shots"]], "2 different framings")
    fails(lambda d: d["shots"][0]["characters"][0].update(id="ghost"), "unknown character")
    fails(lambda d: d["shots"][0]["characters"].append(copy.deepcopy(d["shots"][0]["characters"][0])), "twice")
    fails(lambda d: d["shots"][0]["characters"][0].update(x=1.5), "x=1.5")
    fails(lambda d: d["shots"][0]["characters"][0].update(y=3), "y=3")
    fails(lambda d: d["shots"][0]["characters"][0].update(scale=5), "scale=5")
    fails(lambda d: d["shots"][0]["characters"][0].update(y=1.0, scale=0.4), "below the captions")  # head ~1616-1708 px
    fails(lambda d: d["shots"][0]["characters"][0].update(y=0.906, scale=1.0), "inside the caption band")
    fails(lambda d: d["shots"][0]["characters"][0].update(y=.3, scale=1.0), "too near the top")
    fails(lambda d: d["shots"][0]["characters"][0]["acting"][0].update(t=9), "outside the shot")
    fails(lambda d: d["shots"][0]["characters"][0]["acting"][0].update(dur=9), "dur=9")
    fails(lambda d: d["shots"][0]["characters"][0].update(speaking=[{"start": 1, "end": 5}]), "outside the shot")
    fails(lambda d: d["shots"][0]["characters"][0].update(speaking=[{"start": 1, "end": .5}]), "start < end")
    fails(lambda d: d["shots"][0]["characters"][0].update(speaking=[{"start": .45, "end": .55}]), "no spoken word")
    fails(lambda d: d["shots"][0]["props"].append({"id": "p", "description": "d", "x": 2, "y": .5, "enter_t": 1, "motion": "m"}), "x=2")
    fails(lambda d: d["shots"][0]["props"].append({"id": "p", "description": "d", "x": .5, "y": .5, "enter_t": 9, "motion": "m"}), "enter_t=9")
    fails(lambda d: d["shots"][0]["camera"].update(to=1.6), "camera.to")
    fails(lambda d: d["shots"][0]["camera"].update(focus_x=2), "focus_x")
    fails(lambda d: d["shots"][0].update(fx=["lava"]), "unknown fx")
    fails(lambda d: d["emphasis"].append({"id": "cap-9", "word": "x"}), "not a caption group id")
    fails(lambda d: d["emphasis"].__setitem__(0, {"id": "cap-0", "word": "zzz"}), "does not appear")
    fails(lambda d: d.update(emphasis=[{"id": f"cap-{i}", "word": ""} for i in range(2)]
                             + [{"id": "cap-0", "word": "Kaun"}, {"id": "cap-1", "word": "saamne"},
                                {"id": "cap-2", "word": "mera"}]), "too many")


def test_good_speaking_and_punct_emphasis():
    d = good()
    d["shots"][0]["characters"][0]["speaking"] = [{"start": 0.0, "end": 1.0}]
    d["emphasis"] = [{"id": "cap-0", "word": "hai?"}]
    validate_plan(d, CTX)


def test_all_errors_listed():
    d = good()
    d["shots"][0]["setting"] = "mars"
    d["shots"][1]["characters"][0]["x"] = 7
    with pytest.raises(ValueError) as e:
        validate_plan(d, CTX)
    assert "mars" in str(e.value) and "x=7" in str(e.value)


def test_schema_closed():
    def walk(n):
        if isinstance(n, dict):
            if n.get("type") == "object":
                assert n["additionalProperties"] is False
                assert sorted(n["required"]) == sorted(n["properties"])
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(PLAN_SCHEMA)
    assert "pattern" not in str(PLAN_SCHEMA) and "minItems" not in str(PLAN_SCHEMA)


@pytest.fixture
def job():
    j = Job(id="pytest-plan")
    shutil.rmtree(j.dir, ignore_errors=True)
    j.dir.mkdir(parents=True)
    j.write_json("select.json", {"part_label": "PART 1"})
    j.write_json("words.json", {"words": WORDS, "sentences": [{"text": "Kaun hai", "start": 0, "end": 1}]})
    j.write_json("envelope.json", {"duration": DUR})
    pal = {"skin": "#000000"}
    j.write_json("bible.json", {
        "story": {"title": "T", "logline": "l"}, "style": {"ground": "#111111"},
        "characters": [{"id": "mohit", "name": "M", "role": "r", "look": "l", "acting_notes": "n",
                        "gestures": ["g"], "scale": 1.0, "rig": {"pivots": {"head": [300, 350]}}}],
        "settings": [{"id": s, "name": s, "description": "d", "time_of_day": "n", "lighting": "l"}
                     for s in ("forest", "room")]})
    yield j
    shutil.rmtree(j.dir, ignore_errors=True)


def test_run(job, monkeypatch):
    seen = {}

    class FakeLLM:
        def __init__(self, cfg, log_dir):
            pass

        def ask(self, name, variables, **kw):
            seen.update(variables=variables, kw=kw)
            data = good()
            kw["validate"](data)
            return data

    monkeypatch.setattr(s5, "LLM", FakeLLM)
    s5.run(job, {"model_default": "m", "fps": 30})
    plan = job.read_json("plan.json")
    assert plan["title"] == "T" and plan["fps"] == 30 and plan["duration"] == DUR
    assert len(plan["shots"]) == 4 and plan["shots"][-1]["end"] == DUR
    assert plan["captions"][0]["emphasis"] == "Kaun"
    assert plan["captions"][1]["emphasis"] is None
    assert plan["captions"][0]["words"][0] == "Kaun"
    assert seen["kw"]["retries"] == 2 and seen["kw"]["effort"] == "high"
    assert "cap-0" in seen["variables"]["caption_groups"]


def test_repair_clamps_near_misses():
    d = good()
    c = d["shots"][0]["characters"][0]
    c["acting"][0].update(t=-1, dur=9)
    d["shots"][0]["props"].append({"id": "p", "description": "d", "x": .5, "y": .5, "enter_t": 9, "motion": "m"})
    d["shots"][0]["camera"]["to"] = 1.6
    out = s5.repair_shots(d["shots"])
    assert out[0]["characters"][0]["acting"][0] == {"t": 0, "do": "nod", "dur": 6.0}
    assert out[0]["props"][0]["enter_t"] == 2.4 and out[0]["camera"]["to"] == 1.3
    assert c["acting"][0]["dur"] == 9  # input untouched
    validate_plan(dict(d, shots=out), CTX)


def test_head_span_includes_camera_zoom():
    from reelgen.stages.s5_plan import head_span
    hb = [183, 151, 117, 101]  # the Tall One's measured head on lucknow-p1
    c = {"y": 1.2, "scale": 2.0}
    top0, bot0 = head_span(c, hb)
    top, bot = head_span(c, hb, {"from": 1.05, "to": 1.18, "focus_y": 0.35})
    assert bot > bot0  # pushing in about a focus above the head drags it down towards the captions
    assert bot > 990   # the s6 case that put the head on the first caption line


def test_head_on_first_caption_line_fails():
    fails(lambda d: d["shots"][1]["characters"][0].update(y=1.0, scale=1.6), "inside the caption band")
