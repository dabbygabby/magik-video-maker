import copy
import math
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
                      shot(3, 4.8, 7.2), shot(4, 7.2, 10.0, "medium")],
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
    fails(lambda d: d["shots"].__delitem__(slice(1, None)), "Use 3-8 shots")
    fails(lambda d: d["shots"][1].update(id="s1"), "duplicate shot id")
    fails(lambda d: d["shots"][0].update(end=1.0), "at least 1.2 s")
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
    fails(lambda d: d["shots"][0]["camera"].update(to=1.4), "outside 1.0-1.35")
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
    assert seen["kw"]["retries"] == 2 and seen["kw"]["effort"] == "medium" and seen["kw"]["max_tokens"] == 64000
    assert "cap-0" in seen["variables"]["caption_groups"]


def test_repair_clamps_near_misses():
    d = good()
    c = d["shots"][0]["characters"][0]
    c["acting"][0].update(t=-1, dur=9)
    d["shots"][0]["props"].append({"id": "p", "description": "d", "x": .5, "y": .5, "enter_t": 9, "motion": "m"})
    d["shots"][0]["camera"]["to"] = 1.6
    c.update(y=0.7)     # keeps the head in the band at the clamped 1.35 zoom
    out = s5.repair_shots(d["shots"])
    assert out[0]["characters"][0]["acting"][0] == {"t": 0, "do": "nod", "dur": 6.0}
    assert out[0]["props"][0]["enter_t"] == 2.4 and out[0]["camera"]["to"] == 1.35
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


# ---------------------------------------------------------------- long-form
import threading
import time as _time

LONG_DUR = 180.0
LONG_SENTS = [{"text": f"Sentence number {i} yahan hai", "start": round(i * 6.0, 3), "end": round(i * 6.0 + 5.5, 3)}
              for i in range(30)]
LONG_WORDS = [{"w": w, "start": round(s["start"] + j * 1.0, 3), "end": round(s["start"] + j * 1.0 + 0.8, 3)}
              for s in LONG_SENTS for j, w in enumerate(s["text"].split())]


def test_split_acts_long():
    acts = s5.split_acts(LONG_SENTS, LONG_DUR, 30, 20, 40)
    assert 5 <= len(acts) <= 7
    assert acts[0][0] == 0 and acts[-1][1] == LONG_DUR
    starts = {s["start"] for s in LONG_SENTS}
    for (a0, a1), (b0, _) in zip(acts, acts[1:]):
        assert a1 == b0 and b0 in starts
    assert all(20 <= b - a <= 40 for a, b in acts)


def test_split_acts_short_tail_merged_and_forced():
    sents = [{"text": "x", "start": float(t), "end": float(t) + 1} for t in (0, 10, 20, 30, 40, 50, 60, 70)]
    acts = s5.split_acts(sents, 80, 30, 20, 40)  # greedy 0-30,30-60 leaves a 20 s tail: fine
    assert acts[-1][1] == 80 and all(b - a >= 20 for a, b in acts)
    acts = s5.split_acts(sents, 66, 30, 20, 40)  # tail of 6 s merges back
    assert acts == [(0.0, 30.0), (30.0, 66.0)]
    one = s5.split_acts([{"text": "x", "start": 0, "end": 99}], 100, 30, 20, 40)  # one sentence forces it
    assert one == [(0.0, 100.0)]


def test_snap_shots_window():
    out = s5.snap_shots_window([shot(1, 20.2, 25), shot(2, 25, 31)], LONG_WORDS, 20.0, 40.0)
    assert out[0]["start"] == 20.0 and out[-1]["end"] == 40.0
    assert out[0]["end"] == out[1]["start"] == 25.0  # nearest word start inside the window


def wctx(window, ids):
    return dict(CTX, window=window, caption_ids=set(ids), caption_texts={i: "Kaun hai" for i in ids})


def test_validate_window():
    d = good()
    with pytest.raises(ValueError) as e:
        validate_plan(d, wctx((1.0, 10.0), ["cap-0"]))
    assert "outside this act's window" in str(e.value)
    d = good()
    d["emphasis"] = [{"id": "cap-9", "word": "Kaun"}]
    with pytest.raises(ValueError) as e:
        validate_plan(d, wctx((0.0, 10.0), ["cap-0"]))
    assert "not a caption group id" in str(e.value)
    validate_plan(good(), dict(CTX, min_shots=2, max_shots=4))
    with pytest.raises(ValueError, match="Use 5-6 shots"):
        validate_plan(good(), dict(CTX, min_shots=5, max_shots=6))


def test_validate_outline():
    ctx = {"settings": {"forest", "room"}, "characters": {"mohit": 1}}
    ok = {"acts": [{"act": 1, "setting": "forest", "characters": ["mohit"]},
                   {"act": 2, "setting": "room", "characters": []}]}
    s5.validate_outline(ok, 2, ctx)
    for bad, text in [({"acts": ok["acts"][:1]}, "exactly one entry"),
                      ({"acts": [dict(ok["acts"][0], act=2), ok["acts"][1]]}, "act must be 1"),
                      ({"acts": [dict(ok["acts"][0], setting="mars"), ok["acts"][1]]}, "unknown setting"),
                      ({"acts": [dict(ok["acts"][0], characters=["x"]), ok["acts"][1]]}, "unknown character"),
                      ({"acts": [dict(ok["acts"][0], characters=["mohit"] * 4), ok["acts"][1]]}, "at most 3")]:
        with pytest.raises(ValueError) as e:
            s5.validate_outline(bad, 2, ctx)
        assert text in str(e.value)


def test_check_act_outline_rules():
    window = (0.0, 10.0)
    ol = {"setting": "room", "characters": ["mohit"]}
    with pytest.raises(ValueError) as e:
        s5.check_act(good(), WORDS, window, wctx(window, ["cap-0"]), ol)
    assert "outline's setting" in str(e.value)
    ol = {"setting": "forest", "characters": ["other"]}
    with pytest.raises(ValueError) as e:
        s5.check_act(good(), WORDS, window, wctx(window, ["cap-0"]), ol)
    assert "not in this act's outline" in str(e.value)


def test_merge_acts():
    a1 = {"act": 1, "start": 0, "end": 10, "outline": {"o": 1}, "emphasis": [{"id": "cap-0", "word": "Kaun"}],
          "shots": [shot(1, 0, 4), shot(2, 4, 10)]}
    a2 = {"act": 2, "start": 10, "end": 20, "outline": {"o": 2}, "emphasis": [{"id": "cap-9", "word": " "}, {"id": "cap-5", "word": "x"}],
          "shots": [shot(1, 10, 15), shot(2, 15, 20)]}
    shots, emph, recs = s5.merge_acts([a2, a1])
    assert [s["id"] for s in shots] == ["s1", "s2", "s3", "s4"]
    assert all(x["end"] == y["start"] for x, y in zip(shots, shots[1:])) and shots[-1]["end"] == 20
    assert emph == {"cap-0": "Kaun", "cap-5": "x"}
    assert recs[1] == {"act": 2, "start": 10, "end": 20, "outline": {"o": 2}, "shots": ["s3", "s4"]}


@pytest.fixture
def long_job():
    j = Job(id="pytest-plan-long")
    shutil.rmtree(j.dir, ignore_errors=True)
    j.dir.mkdir(parents=True)
    j.write_json("select.json", {"part_label": "PART 1"})
    j.write_json("words.json", {"words": LONG_WORDS, "sentences": LONG_SENTS})
    j.write_json("envelope.json", {"duration": LONG_DUR})
    j.write_json("bible.json", {
        "story": {"title": "T", "logline": "l"}, "style": {"ground": "#111111"},
        "characters": [{"id": "mohit", "name": "M", "role": "r", "look": "l" * 300, "acting_notes": "n",
                        "gestures": ["g"], "scale": 1.0, "rig": {"pivots": {"head": [300, 350]}}}],
        "settings": [{"id": s, "name": s, "description": "d", "time_of_day": "n", "lighting": "l"}
                     for s in ("forest", "room")]})
    yield j
    shutil.rmtree(j.dir, ignore_errors=True)


def test_run_long(long_job, monkeypatch):
    calls, lock = [], threading.Lock()
    live = {"now": 0, "max": 0}

    def act_plan(v):
        a0, a1 = float(v["act_start"]), float(v["act_end"])
        n = math.ceil((a1 - a0) / 3.0)
        step = (a1 - a0) / n
        shots = []
        for i in range(n):
            s = shot(i + 1, round(a0 + i * step, 3), round(a0 + (i + 1) * step, 3), ["wide", "medium"][i % 2],
                     setting=v["outline"]["setting"])
            shots.append(s)
        return {"shots": shots, "emphasis": [{"id": g.split()[0], "word": ""} for g in v["caption_groups"].splitlines()[:1]]}

    class FakeLLM:
        def __init__(self, cfg, log_dir):
            pass

        def ask(self, name, variables, **kw):
            with lock:
                calls.append(name)
                live["now"] += 1
                live["max"] = max(live["max"], live["now"])
            _time.sleep(0.15)
            try:
                if name == "s5_outline":
                    n = variables["acts"].count("\nAct ") + 1
                    data = {"acts": [{"act": i, "setting": "forest", "characters": ["mohit"], "mood": "m",
                                      "through_line": "t", "opening_framing": "wide", "closing_framing": "close_up",
                                      "continuity": "c"} for i in range(1, n + 1)]}
                    assert "..." in variables["characters"][0]["look"]
                else:
                    assert name == "s5_plan_act"
                    data = act_plan(variables)
                kw["validate"](data)
                return data
            finally:
                with lock:
                    live["now"] -= 1

    monkeypatch.setattr(s5, "LLM", FakeLLM)
    monkeypatch.setattr(s5, "_measure_heads", lambda *a, **k: {})
    s5.run(long_job, {"model_default": "m", "fps": 30, "plan_act_target": 30, "plan_act_min": 20,
                      "plan_act_max": 40, "plan_workers": 6})
    plan = long_job.read_json("plan.json")
    n_acts = len(plan["acts"])
    assert calls[0] == "s5_outline" and calls.count("s5_plan_act") == n_acts and n_acts >= 5
    assert live["max"] > 1  # act calls ran in parallel
    shots = plan["shots"]
    assert [s["id"] for s in shots] == [f"s{i}" for i in range(1, len(shots) + 1)]
    assert shots[0]["start"] == 0 and shots[-1]["end"] == LONG_DUR
    assert all(x["end"] == y["start"] for x, y in zip(shots, shots[1:]))
    assert sum(len(a["shots"]) for a in plan["acts"]) == len(shots)
    assert plan["acts"][0]["outline"]["setting"] == "forest" and plan["duration"] == LONG_DUR
    assert len(plan["captions"]) > 30


# ---------------------------------------------------------------- pacing (shot_min / shot_max)
def test_shot_range_maths():
    assert s5.shot_range(30, 1.2, 4.0) == (8, 16)       # ceil(7.5) .. min(16, 25)
    assert s5.shot_range(10, 1.2, 4.0) == (3, 8)
    assert s5.shot_range(40, 1.2, 4.0) == (10, 16)
    assert s5.shot_range(4.0, 1.2, 4.0) == (1, 3)
    assert s5.shot_range(2.0, 1.2, 4.0) == (1, 1)
    lo, hi = s5.shot_range(5.0, 3.0, 4.0)               # lo never exceeds hi
    assert lo <= hi


def test_too_long_and_too_short_reported():
    d = good()
    d["shots"] = [shot(1, 0, 5.0), shot(2, 5.0, 7.5, "close_up"), shot(3, 7.5, 10.0)]
    with pytest.raises(ValueError, match=r"s1: lasts 5.00 s .* at most 4 s"):
        validate_plan(d, CTX)
    fails(lambda d: d["shots"][1].update(end=3.0), "at least 1.2 s")  # s2 = 0.6 s
    # the last shot of the window may be stretched by snapping (<= 0.5 s); the others may not
    d["shots"] = [shot(1, 0, 3.0), shot(2, 3.0, 6.0, "close_up"), shot(3, 6.0, 10.4)]
    validate_plan(d, dict(CTX, duration=10.4))
    d["shots"] = [shot(1, 0, 4.4), shot(2, 4.4, 7.0, "close_up"), shot(3, 7.0, 10.0)]
    with pytest.raises(ValueError, match="s1: lasts 4.40 s"):
        validate_plan(d, CTX)


def test_shot_count_follows_ctx_thresholds():
    ctx = dict(CTX, shot_min=2.0, shot_max=3.0)  # 10 s -> 4..5 shots
    with pytest.raises(ValueError, match="Use 4-5 shots"):
        d = good()
        d["shots"] = d["shots"][:3]
        validate_plan(d, ctx)


def test_variety_rule():
    d = good()
    d["shots"][1].update(framing="wide")
    d["shots"][1]["characters"][0].update(y=0.62, scale=1.0)
    with pytest.raises(ValueError) as e:
        validate_plan(d, CTX)
    assert ("s2 repeats s1's wide shot of mohit; change the framing, who is in frame, or cut to a detail."
            in str(e.value))
    # allowed: same framing but a different pose, or a different cast, or a different framing
    d["shots"][1]["characters"][0]["pose"] = "standing"
    d["shots"][0]["characters"][0]["pose"] = "standing"
    with pytest.raises(ValueError, match="repeats"):
        validate_plan(d, CTX)
    ctx = dict(CTX, characters={"mohit": dict(mohit(), poses={"kneeling": {"svg": "k.svg"}})})
    d["shots"][1]["characters"][0]["pose"] = "kneeling"
    validate_plan(d, ctx)
    d2 = good()
    d2["shots"][1]["framing"] = d2["shots"][0]["framing"]
    d2["shots"][1]["characters"] = []                       # different cast (empty scene)
    validate_plan(d2, CTX)
    assert "variety" not in str(PLAN_SCHEMA)
    validate_plan(d, dict(ctx, variety=False))


def test_static_camera_becomes_drift():
    d = good()
    d["shots"][0]["camera"].update(type="static", **{"from": 1.0, "to": 1.0})
    out = s5.repair_shots(d["shots"])
    assert out[0]["camera"]["type"] == "drift"
    assert (out[0]["camera"]["from"], out[0]["camera"]["to"]) == (1.0, 1.04)
    assert d["shots"][0]["camera"]["type"] == "static"
    validate_plan(d, CTX)  # static itself is still allowed by validation


def test_repair_never_changes_shot_times():
    d = good()
    out = s5.repair_shots(d["shots"])
    assert [(x["start"], x["end"]) for x in out] == [(x["start"], x["end"]) for x in d["shots"]]


def test_prompt_vars_pacing_and_poses():
    bible = {"story": {}, "style": {}, "settings": [],
             "characters": [dict(mohit(), name="M", role="r", look="l", acting_notes="n", gestures=[], scale=1.0,
                                 poses={"lying": LYING, "kneeling": dict(LYING, ground=[300, 880], viewbox=[600, 900])}),
                            dict(mohit(), id="tall_figure", name="T", role="r", look="l", acting_notes="n",
                                 gestures=[], scale=1.4)]}
    v = s5._prompt_vars({}, {"sentences": [], "words": []}, bible, 30.0, [], {"shot_min": 1.2, "shot_max": 4.0})
    assert v["shot_range"] == "8–16" and v["shot_min"] == "1.2" and v["shot_max"] == "4"
    assert v["poses"] == "mohit: standing, kneeling, lying; tall_figure: standing"
    head = v["characters"][0]["head"]
    assert "standing:" in head and "lying:" in head and "ground point" in head
    assert "head" in v["characters"][1] and "standing:" not in v["characters"][1]["head"]


def test_act_vars_use_act_length():
    base = {"duration": "180", "story": {}, "style": {}}
    out = s5.act_prompt_vars(base, 1, 6, (0.0, 20.0), [{"x": 1}] * 6, {"sentences": [], "words": []}, [],
                             {"shot_min": 1.2, "shot_max": 4.0})
    assert out["shot_range"] == "5–16"


def test_run_passes_shot_vars(job, monkeypatch):
    seen = {}

    class FakeLLM:
        def __init__(self, cfg, log_dir):
            pass

        def ask(self, name, variables, **kw):
            seen.update(variables)
            data = good()
            kw["validate"](data)
            return data

    monkeypatch.setattr(s5, "LLM", FakeLLM)
    monkeypatch.setattr(s5, "_measure_heads", lambda *a, **k: {})
    s5.run(job, {"model_default": "m", "fps": 30, "shot_min": 1.2, "shot_max": 4.0})
    assert seen["shot_range"] == "3–8" and seen["poses"] == "mohit: standing"


# ---------------------------------------------------------------- poses
LYING = {"svg": "characters/mohit_lying.svg", "viewbox": [900, 600], "ground": [450, 560],
         "rig": {"head_bbox": [85, 295, 230, 250], "bbox": [85, 295, 700, 270]}}


def test_schema_pose_enum():
    ch = PLAN_SCHEMA["properties"]["shots"]["items"]["properties"]["characters"]["items"]
    assert ch["properties"]["pose"] == {"type": "string", "enum": ["standing", "sitting", "kneeling", "lying"]}
    assert "pose" in ch["required"]


def flat(d):
    for sh in d["shots"]:
        sh["camera"].update(**{"from": 1.0, "to": 1.0})
    return d


def lying_ctx():
    return dict(CTX, characters={"mohit": dict(mohit(), poses={"lying": LYING})})


def test_unknown_pose_lists_available():
    d = flat(good())
    d["shots"][0]["characters"][0]["pose"] = "kneeling"
    with pytest.raises(ValueError) as e:
        validate_plan(d, lying_ctx())
    assert "mohit has no 'kneeling' pose. Available poses for mohit: standing, lying." in str(e.value)
    d["shots"][0]["characters"][0]["pose"] = "lying"
    d["shots"][0]["characters"][0].update(y=0.5, scale=1.0)
    validate_plan(d, lying_ctx())
    d["shots"][0]["characters"][0]["pose"] = "standing"  # standing always exists
    d["shots"][0]["characters"][0].update(y=0.62)
    validate_plan(d, lying_ctx())


def test_head_span_per_pose():
    c = {"y": 0.5, "scale": 1.0}
    top_s, bot_s = s5.head_span(c, [183, 151, 117, 101])                      # standing, ground y 880
    top_l, bot_l = s5.head_span(c, LYING["rig"]["head_bbox"], None, LYING["ground"])
    assert top_s == pytest.approx(960 - (880 - 151)) and bot_s == pytest.approx(960 - (880 - 252))
    # a lying head sits near the ground line (ground y 560, head 295-545): bottom 15 px above it
    assert top_l == pytest.approx(960 - (560 - 295)) and bot_l == pytest.approx(960 - 15)
    assert bot_l > bot_s - 1 and (bot_l - top_l) == pytest.approx(250)
    assert s5.pose_geometry(lying_ctx()["characters"]["mohit"], "lying") == ((900.0, 600.0), (450.0, 560.0))
    assert s5.pose_geometry(mohit(), "standing") == ((600.0, 900.0), (300.0, 880.0))
    assert s5.head_key("a") == "a" and s5.head_key("a", "lying") == "a:lying"


def test_lying_head_band_message_uses_pose_numbers():
    d = flat(good())
    c = d["shots"][0]["characters"][0]
    c.update(pose="lying", y=0.95, scale=1.0)   # head bottom 1824-15 -> far below the captions
    with pytest.raises(ValueError) as e:
        validate_plan(d, lying_ctx())
    msg = str(e.value)
    assert "(lying) head would span y≈1559-1809" in msg and "below the captions" in msg
    # the suggested y range comes from the lying numbers: (260 + 265)/1920 .. (950 + 15)/1920
    assert "y between 0.27 and 0.50" in msg


def test_measured_head_wins_over_stored_per_pose():
    d = flat(good())
    d["shots"][0]["characters"][0].update(pose="lying", y=0.3, scale=1.0)
    ctx = dict(lying_ctx(), heads={"mohit:lying": [0, 0, 100, 100]})   # head at top of the viewBox: way too high
    with pytest.raises(ValueError, match="too near the top"):
        validate_plan(d, ctx)


def test_measure_heads_measures_each_pose(job, monkeypatch):
    import reelgen.preview as pv
    (job.dir / "characters").mkdir(exist_ok=True)
    (job.dir / "characters/mohit.svg").write_text("<svg/>")
    (job.dir / "characters/mohit_lying.svg").write_text("<svg viewBox='0 0 900 600'/>")
    bible = job.read_json("bible.json")
    bible["characters"][0].update(svg="characters/mohit.svg", poses={"lying": LYING})
    seen = {}

    def fake(cfg, svgs, viewboxes=None):
        seen.update(svgs=svgs, viewboxes=viewboxes)
        return {k: {"parts": {"head": [1, 2, 3, 4] if k.endswith("standing") else [5, 6, 7, 8]}} for k in svgs}

    monkeypatch.setattr(pv, "measure_svgs", fake)
    heads = s5._measure_heads(job, {}, bible)
    assert heads == {"mohit": [1, 2, 3, 4], "mohit:lying": [5, 6, 7, 8]}
    assert seen["viewboxes"] == {"mohit__standing": [600.0, 900.0], "mohit__lying": [900.0, 600.0]}
    ctx = s5.build_ctx(job, {}, bible, WORDS, {"duration": DUR})
    assert bible["characters"][0]["poses"]["lying"]["rig"]["head_bbox"] == [5, 6, 7, 8]
    assert bible["characters"][0]["rig"]["head_bbox"] == [1, 2, 3, 4] and ctx["shot_max"] == 4.0
    # an older measure_svgs without `viewboxes=` is still called without it
    monkeypatch.setattr(pv, "measure_svgs", lambda cfg, svgs: {k: {"parts": {"head": [9, 9, 9, 9]}} for k in svgs})
    assert s5._measure_heads(job, {}, bible)["mohit:lying"] == [9, 9, 9, 9]


# ---- fit_heads: deterministic head-band repair (orchestrator) -------------------------------------
def test_fit_heads_fixes_near_miss_at_top():
    from reelgen.stages.s5_plan import fit_heads, head_span, HEAD_TOP_MIN, HEAD_BOTTOM_MAX, _head_bbox
    s = shot(1, 0, 2.4, framing="close_up", y=0.80, scale=1.8)  # head top lands just above 260 px
    s["camera"] = {"type": "push_in", "from": 1.0, "to": 1.1, "focus_x": .5, "focus_y": .5}
    out = fit_heads([s], CTX)
    c = out[0]["characters"][0]
    top, bot = head_span(c, _head_bbox(mohit()), out[0]["camera"])
    assert HEAD_TOP_MIN <= top and bot <= HEAD_BOTTOM_MAX
    assert s["characters"][0]["y"] == 0.80  # input not mutated


def test_fit_heads_shrinks_when_head_cannot_fit():
    from reelgen.stages.s5_plan import fit_heads, head_span, HEAD_TOP_MIN, HEAD_BOTTOM_MAX, _head_bbox
    s = shot(1, 0, 2.4, framing="close_up", y=1.4, scale=3.0)
    s["camera"] = {"type": "push_in", "from": 1.0, "to": 1.3, "focus_x": .5, "focus_y": .2}
    fixed = fit_heads([s], CTX)[0]
    c = fixed["characters"][0]
    top, bot = head_span(c, _head_bbox(mohit()), fixed["camera"])
    assert HEAD_TOP_MIN <= top and bot <= HEAD_BOTTOM_MAX
    assert fixed["camera"]["focus_y"] != 0.2  # the push was re-aimed at the head


def test_fit_heads_leaves_good_shots_alone():
    from reelgen.stages.s5_plan import fit_heads
    good_plan = good()
    assert fit_heads(good_plan["shots"], CTX) == good_plan["shots"]


def test_fit_heads_moves_the_group_together():
    from reelgen.stages.s5_plan import fit_heads
    s = shot(1, 0, 2.4, framing="medium", y=0.98, scale=1.4)
    s["camera"] = {"type": "drift", "from": 1.0, "to": 1.0, "focus_x": .5, "focus_y": .5}
    second = dict(s["characters"][0], id="mohit2", x=.7)  # same ground line as the first character
    s["characters"].append(second)
    ctx = dict(CTX, characters={"mohit": mohit(), "mohit2": dict(mohit(), id="mohit2")})
    out = fit_heads([s], ctx)[0]["characters"]
    assert out[0]["y"] == out[1]["y"]  # moved together: nobody floats off the shared ground


def test_fit_heads_keeps_heads_inside_the_frame_sideways():
    from reelgen.stages.s5_plan import fit_heads, head_span_x, _head_bbox, HEAD_SIDE_MARGIN
    s = shot(1, 0, 2.4, framing="close_up", y=0.62, scale=1.0)
    s["characters"][0]["x"] = 0.02  # head hangs off the left edge
    s["camera"] = {"type": "push_in", "from": 1.0, "to": 1.2, "focus_x": .5, "focus_y": .5}
    c = fit_heads([s], CTX)[0]["characters"][0]
    left, right = head_span_x(c, _head_bbox(mohit()), s["camera"])
    assert left >= HEAD_SIDE_MARGIN - 0.5 and right <= 1080 - HEAD_SIDE_MARGIN + 0.5 and c["x"] > 0.02


def test_head_span_x_mirrors_for_left_facing():
    from reelgen.stages.s5_plan import head_span_x
    hb = [100, 0, 100, 100]  # head left of the ground x=300
    r = head_span_x({"x": .5, "scale": 1.0}, hb)
    l = head_span_x({"x": .5, "scale": 1.0, "facing": "left"}, hb)
    assert r == (340.0, 440.0) and l == (640.0, 740.0)
