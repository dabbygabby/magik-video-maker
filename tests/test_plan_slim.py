"""The slim storyboard answer (plan_answer: slim) and planning per scene (plan_split: scenes), with a fake model. Both
are off by default; the default path must stay as it was."""
import copy
import importlib.util
import json
import threading
from pathlib import Path

import pytest

import reelgen.stages.s5_plan as s5
from reelgen.llm import LLM

from test_series_plan import DUR, actor, bible, ctx, good, job, lines_json, shot  # noqa: F401 - fixtures

ROOT = Path(__file__).resolve().parent.parent


def sctx(ctx):
    return s5.slim_ctx(ctx, bible())


def slim_answer():
    """What a planner writes in the slim shape for the fixture's two scenes (lines L1-L3 in sA, L4-L5 in sB)."""
    return {"shots": [
        {"line": 1, "set": "forest/wide", "framing": "medium", "camera": "push_in", "beat": "Mohit alone",
         "cast": [{"id": "mohit", "x": 0.5, "scale": 1.0, "acting": ["0.4 brows_raise big", "1.0 nod small slow 0.8s"]}]},
        {"line": 2, "set": "forest/wide", "framing": "close_up", "camera": "crash_zoom", "strength": "strong",
         "beat": "Mohit speaks", "cast": [{"id": "mohit", "x": 0.5, "scale": 1.6,
                                           "acting": ["0 eyes_wide huge snap", "1.5 hold end"]}]},
        {"line": 3, "set": "forest/wide", "framing": "wide", "camera": "drift", "beat": "Mohit walks off",
         "cast": [{"id": "mohit", "x": 0.4, "scale": 1.0, "heading": "right",
                   "actions": [{"kind": "walk_to", "t": 0.5, "x": 0.7, "dur": 1.5}]}]},
        {"line": 4, "set": "forest/reverse", "framing": "wide", "camera": "pull_out", "beat": "Both, from behind",
         "cast": [{"id": "mohit", "x": 0.3, "scale": 1.0, "heading": "right"},
                  {"id": "kavita", "x": 0.7, "scale": 1.0, "heading": "left"}]},
        {"line": 5, "set": "forest/reverse", "framing": "medium", "camera": "push_in", "beat": "Kavita answers",
         "cast": [{"id": "mohit", "x": 0.3, "scale": 1.0, "heading": "right"},
                  {"id": "kavita", "x": 0.7, "scale": 1.0, "heading": "left", "acting": ["0.2 head_tilt_left"]}]}],
        "emphasis": [{"id": "cap-0", "word": "w0"}]}


# ------------------------------------------------------------------------------------------------ the slim shape
def test_scene_list_is_numbered_only_when_asked(job, ctx):
    args = (job.read_json("select.json"), job.read_json("bible.json"), job.read_json("part.json"), lines_json(), ctx)
    plain, numbered = s5.series_prompt_vars(*args), s5.series_prompt_vars(*args, numbered=True)
    assert "L1 " not in plain["scenes"]
    assert "L1 [0.30–3.00] (narrator, calm) line 0" in numbered["scenes"] and "L5 [12.75–15.50]" in numbered["scenes"]
    assert {k: v for k, v in plain.items() if k != "scenes"} == {k: v for k, v in numbered.items() if k != "scenes"}
    text = LLM.render_prompt(None, s5.SLIM_PROMPT, dict(numbered, task=s5.WHOLE_TASK))
    assert "{{" not in text and text.endswith(s5.WHOLE_TASK)
    assert LLM.render_prompt(None, s5.SLIM_PROMPT, dict(numbered, task="")) == text[:-len(s5.WHOLE_TASK)]


def test_acting_strings():
    p = lambda t: s5.parse_acting(t, 10.0, 13.0)  # noqa: E731
    assert p("0.4 eyes_wide huge snap") == {"t": 10.4, "do": "eyes_wide", "dur": 0.8, "speed": "snap", "size": "huge"}
    assert p("1.2 nod small slow") == {"t": 11.2, "do": "nod", "dur": 0.8, "speed": "slow", "size": "small"}
    assert p("0 scared end")["dur"] == 3.0
    assert p("0.5 hold 1.2s") == {"t": 10.5, "do": "hold", "dur": 1.2, "speed": "auto", "size": "auto"}
    assert p("0.4 nod normal") == {"t": 10.4, "do": "nod", "dur": 0.8, "speed": "auto", "size": "normal"}
    assert p("0.4 nod auto normal")["speed"] == "normal" and p("0.4 nod auto normal")["size"] == "auto"
    assert p("+0.3 brows_raise big quick 0.9")["dur"] == 0.9
    assert p("11.5 nod")["t"] == 11.5                    # clip seconds by mistake: past the shot's length, inside it
    log = []
    assert s5.parse_acting("0.4 dance wildly", 10.0, 13.0, log) is None and log[0]["kind"] == "slim"


def test_slim_answer_expands_to_the_full_shape_and_passes(ctx):
    ctx = sctx(ctx)
    slim = s5.assign_ids(slim_answer(), ctx)
    assert [s["id"] for s in slim["shots"]] == ["sA_a", "sA_b", "sA_c", "sB_a", "sB_b"]
    full = s5.expand_slim(slim, ctx)
    assert s5.schema_problems(full, s5.PLAN_SCHEMA_V2) == []
    a, b, c, d, e = full["shots"]
    assert (a["start"], a["end"], b["start"], d["start"], e["end"]) == (0.0, 3.3, 3.3, 9.6, DUR)
    assert [s["transition_in"] for s in full["shots"]] == ["cut", "continuous", "continuous", "cross_dissolve",
                                                          "continuous"]
    assert b["camera"]["from"] == 1.0 and b["camera"]["to"] == 1.35 and d["camera"]["from"] > d["camera"]["to"]
    assert a["characters"][0]["acting"][0] == {"t": 0.4, "do": "brows_raise", "dur": 1.2, "speed": "auto",
                                               "size": "big"}
    assert b["characters"][0]["acting"][1]["dur"] == pytest.approx(6.25 - 4.8)        # hold to the end of the shot
    assert c["characters"][0]["actions"][0]["t"] == 6.75 and c["characters"][0]["actions"][0]["x"] == 0.7
    # mouths on the character's own lines only, derived
    assert b["characters"][0]["speaking"] == [{"start": 3.3, "end": 6.0}]
    assert e["characters"][1]["speaking"] == [{"start": 12.75, "end": 15.5}] and not e["characters"][0]["speaking"]
    assert a["characters"][0]["y"] == pytest.approx(0.785) and a["characters"][0]["heading"] == "camera"
    shots = s5.check_series(full, ctx)
    assert len(shots) == 5


def test_a_shot_may_start_on_a_word_inside_a_line(ctx):
    ctx = sctx(ctx)
    long_line = {"scene": "sA", "i": 2, "speaker": "narrator", "start": 6.25, "end": 9.0}
    word = next(w for w in ctx["words"] if 7.2 <= w["start"] <= 7.9)
    assert s5._word_time(long_line, word["w"], ctx["words"], None, None) == word["start"]
    log = []
    assert s5._word_time(long_line, "nothere", ctx["words"], log, {"id": "x"}) == 6.25 and log


def test_a_quiet_character_keeps_its_mouth_shut(ctx):
    ctx = sctx(ctx)
    d = slim_answer()
    d["shots"][1]["cast"][0]["quiet"] = True
    full = s5.expand_slim(s5.assign_ids(d, ctx), ctx)
    assert full["shots"][1]["characters"][0]["speaking"] == []


def test_recorded_shape_round_trips(ctx):
    """A full answer put in the slim shape and expanded again plays the same."""
    ctx = sctx(ctx)
    g = good()
    slim = s5.to_slim(g, ctx)
    assert s5.schema_problems(slim, s5.SLIM_SCHEMA) == []
    assert len(json.dumps(slim)) < 0.7 * len(json.dumps(g))
    a = s5.check_series(copy.deepcopy(g), ctx)
    b = s5.check_series(s5.expand_slim(s5.assign_ids(slim, ctx), ctx), ctx)
    key = lambda s: (s["id"], s["start"], s["end"], s["scene"], s["setting"], s["angle"], s["transition_in"],  # noqa: E731
                     [(c["id"], c["x"], c["view"], c["facing"]) for c in s["characters"]])
    assert [key(s) for s in a] == [key(s) for s in b]


def test_the_schema_takes_every_value_the_prompt_allows():
    shot = {"line": 3, "word": "w#2", "set": "a/b", "framing": "close_up", "cut": True, "camera": "crash_zoom",
            "strength": "very strong", "focus": [0.4, 0.6], "shake": 0.3, "height": "eye", "room": "ahead",
            "beat": "b", "fx": ["fog"], "fidgets": False,
            "cast": [{"id": "c", "x": 0.5, "scale": 2.2, "y": 0.7, "pose": "sitting", "heading": "none",
                      "facing": "left", "acting": ["0 eyes_wide huge snap"], "quiet": True, "fidgets": False,
                      "actions": [{"kind": "turn", "t": 0.5, "heading": "", "facing": "right"},
                                  {"kind": "reach", "t": 1, "hand": "l", "to": "mouth", "dur": 1, "speed": "auto"},
                                  {"kind": "walk_to", "t": 0, "x": 0.3, "y": 0.7, "dur": 1, "mood": "none"}]}],
            "props": [{"id": "p", "held_by": "c", "hand": "r", "aim": "", "t": 0.2, "motion": "", "heading": "none"}]}
    assert s5.schema_problems({"shots": [shot]}, s5.SLIM_SCHEMA) == []
    assert s5.schema_problems({"shots": [shot], "emphasis": [{"id": "cap-1", "word": ""}]}, s5.SLIM_SCHEMA) == []
    assert s5._strength("very strong") == "normal" and s5._strength("light") == "gentle"


# ------------------------------------------------------------------------------------------------ per scene
def _windows(*durs):
    t, scenes = 0.0, []
    for i, d in enumerate(durs):
        scenes.append({"id": f"s{i}", "first_start": t, "lines": [], "transition_in": "cut"})
        t += d
    return {"scenes": scenes, "duration": t}


def test_scenes_are_grouped_so_no_call_is_longer_than_needed():
    # short scenes join while the group stays within the longest scene (+25 %): 3 calls, not 9
    assert s5.group_scenes(_windows(3.3, 8.7, 5.7, 3.8, 4.4, 2.3, 8.9, 24.4, 4.2)) == \
        [["s0", "s1", "s2"], ["s3", "s4", "s5", "s6"], ["s7", "s8"]]
    assert s5.group_scenes(_windows(12.2, 25.6)) == [["s0"], ["s1"]]
    assert s5.group_scenes(_windows(5, 5, 5)) == [["s0"], ["s1"], ["s2"]]
    assert s5.group_scenes(_windows(2, 2, 9, 2)) == [["s0", "s1"], ["s2", "s3"]]
    assert s5.group_scenes(_windows(10, 10, 10, 10, 10, 10, 10, 10), calls_max=4) == \
        [["s0", "s1"], ["s2", "s3"], ["s4", "s5"], ["s6", "s7"]]
    assert s5.group_scenes(_windows(30)) == [["s0"]]


def test_the_note_goes_to_the_scenes_it_quotes(ctx):
    ctx = sctx(ctx)
    ctx["slim_lines"][3]["line"] = dict(ctx["slim_lines"][3]["line"], hinglish="Kavita ne darwaza khola, dheere se.")
    note = ("In the first 20 seconds every shot is close.\n"
            "On 'darwaza khola' push in on Kavita's hand.\n"
            "Keep scene sA dark.\n"
            "In s3 make the scare bigger.")
    previous = {"shots": [{"id": "s3", "scene": "sA"}]}
    r = s5.route_note(note, ctx, previous)
    assert r["global"] == ["In the first 20 seconds every shot is close."]
    assert r["scenes"]["sB"] == ["On 'darwaza khola' push in on Kavita's hand."]
    assert r["scenes"]["sA"] == ["Keep scene sA dark.", "In s3 make the scare bigger."]
    assert s5.route_note("", ctx) == {"global": [], "scenes": {}}
    assert s5.route_note("Arjun's laptop glows.", ctx)["global"] == ["Arjun's laptop glows."]     # an apostrophe


OUTLINE = {"scenes": [
    {"scene": "sA", "shots": 3, "sets": ["forest/wide"], "camera": "push in", "big_moves": ["crash_zoom on L2"],
     "start": [{"id": "mohit", "x": 0.5}], "end": [{"id": "mohit", "x": 0.7, "heading": "right"}],
     "notes": ["make it dark"]},
    {"scene": "sB", "shots": 2, "sets": ["forest/reverse"], "camera": "pull out", "big_moves": [],
     "start": [{"id": "mohit", "x": 0.3}, {"id": "kavita", "x": 0.7}], "end": [{"id": "kavita", "x": 0.7}]}]}


class FakeLLM:
    """Answers by the task: the outline, then each scene's shots; `broken` scenes come back wrong once."""
    calls: list = []
    broken: set = set()

    def __init__(self, cfg, log_dir):
        self.lock = threading.Lock()

    def render_prompt(self, name, variables):
        return LLM.render_prompt(None, name, variables)

    def ask(self, name, variables, **kw):
        task = variables.get("task") or ""
        with self.lock:
            FakeLLM.calls.append({"name": name, "task": task, "vars": variables, "kw": kw})
        if name == "s5_plan_fix":
            shots = [copy.deepcopy(s) for s in slim_answer()["shots"][3:]]
            for s, sid in zip(shots, ("sB_a", "sB_b")):
                s["id"] = sid
            return {"shots": [s for s in shots if s["id"] in variables["ask"]]}
        if "Your job now: the outline" in task:
            return copy.deepcopy(OUTLINE)
        assert kw["shared"] and kw["priority"] == "critical"
        mine = slim_answer()
        if "scene sA" in task and "scene sB" not in task:
            return {"shots": mine["shots"][:3], "emphasis": mine["emphasis"]}
        if "scene sB" in task:
            shots = copy.deepcopy(mine["shots"][3:])
            if "sB" in FakeLLM.broken:
                FakeLLM.broken.discard("sB")
                shots[1]["cast"][1]["id"] = "nobody"            # an unknown character: code can't repair it
            return {"shots": shots}
        d = mine
        if kw.get("validate"):
            kw["validate"](d)
        return d


@pytest.fixture
def fake(monkeypatch):
    FakeLLM.calls, FakeLLM.broken = [], set()
    monkeypatch.setattr(s5, "LLM", FakeLLM)
    return FakeLLM


def test_scenes_planned_apart_join_into_one_valid_plan(job, fake):
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, "plan_split": "scenes"})
    assert [c["name"] for c in fake.calls] == ["s5_plan_slim"] * 3
    outline, *scenes = fake.calls
    assert "Your job now: the outline" in outline["task"] and outline["kw"]["schema"] is s5.OUTLINE_SLIM_SCHEMA
    a = next(c for c in scenes if "scene sA" in c["task"])
    assert "lines L1–L3" in a["task"] and "◀ " in a["task"] and "crash_zoom on L2" in a["task"]
    assert "(sA, from the outline) make it dark" in a["task"] and "cap-0" in a["task"]
    assert all(c["kw"]["shared"] == scenes[0]["kw"]["shared"] for c in fake.calls)       # one cached start
    assert [s["id"] for s in plan["shots"]] == ["sA_a", "sA_b", "sA_c", "sB_a", "sB_b"]
    assert plan["shots"][3]["transition_in"] == "cross_dissolve" and plan["captions"][0]["emphasis"] == "w0"
    raw = job.read_json(s5.RAW_FILE)
    assert raw["shape"] == "slim" and raw["split"] == "scenes" and raw["groups"] == [["sA"], ["sB"]]
    assert raw["calls"] == 3 and raw["outline"] == OUTLINE and raw["slim"]["shots"][0]["line"] == 1
    assert s5.schema_problems(raw["answer"], s5.PLAN_SCHEMA_V2) == []
    assert s5.restage(job, {"model_default": "m", "fps": 30}, sync=False)["problems"] == []     # restage unchanged


def test_a_failing_scene_is_asked_again_alone(job, fake):
    fake.broken = {"sB"}
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, "plan_split": "scenes"})
    fixes = [c for c in fake.calls if c["name"] == "s5_plan_fix"]
    assert len(fixes) == 1 and len(fake.calls) == 4
    v = fixes[0]["vars"]
    assert "Your share of the work: scene sB" in v["base"] and "scene sA" not in v["base"].split("## Your share")[1]
    assert "FIX     sB_b" in v["shots"] and "FIX     sA" not in v["shots"] and "nobody" in v["problems"]
    assert fixes[0]["kw"]["schema"] is s5.SLIM_FIX_SCHEMA
    assert [c["id"] for c in plan["shots"][4]["characters"]] == ["mohit", "kavita"]


def test_the_whole_part_in_the_slim_shape(job, fake):
    plan = s5.plan_series(job, {"model_default": "m", "fps": 30, "plan_answer": "slim"})
    assert len(fake.calls) == 1 and fake.calls[0]["kw"]["schema"] is s5.SLIM_SCHEMA
    assert fake.calls[0]["task"] == s5.WHOLE_TASK
    assert len(plan["shots"]) == 5 and job.read_json(s5.RAW_FILE)["split"] == "whole"


def test_the_note_is_routed_to_the_scene_calls(job, fake):
    job.extra["plan_note"] = "Every shot is close.\nOn 'line 2' Mohit points at the sky."
    s5.plan_series(job, {"model_default": "m", "fps": 30, "plan_split": "scenes"})
    outline, *scenes = fake.calls
    assert "On 'line 2' Mohit points" in outline["task"] and outline["kw"].get("note") is None
    a = next(c for c in scenes if "scene sA" in c["task"])
    b = next(c for c in scenes if "scene sB" in c["task"])
    assert "- Every shot is close." in a["task"] and "- Every shot is close." in b["task"]
    assert "Mohit points" in a["task"] and "Mohit points" not in b["task"]      # "line 2" is a line of sA only
    assert all(c["kw"].get("note") is None for c in scenes)


def test_the_default_path_is_unchanged(job, monkeypatch):
    seen = []

    class OldLLM(FakeLLM):
        def ask(self, name, variables, **kw):
            seen.append((name, variables, kw))
            d = copy.deepcopy(good())
            kw["validate"](d)
            return d
    monkeypatch.setattr(s5, "LLM", OldLLM)
    s5.plan_series(job, {"model_default": "m", "fps": 30})
    assert len(seen) == 1
    name, variables, kw = seen[0]
    assert name == "s5_plan_script" and kw["schema"] is s5.PLAN_SCHEMA_V2 and "task" not in variables
    assert "L1 " not in variables["scenes"] and "priority" not in kw and "shared" not in kw
    assert set(job.read_json(s5.RAW_FILE)) == {"id", "answer", "provisional_on", "provisional", "timing", "note"}
    assert s5.answer_shape({}) == ("full", "whole") and s5.answer_shape({"plan_split": "scenes"}) == ("slim", "scenes")


def test_a_retry_without_ids_replaces_its_targets(ctx):
    """teen-seeti-2: the retry left the ids out, so its shots came back as new ones next to the old."""
    data = s5.assign_ids(slim_answer(), sctx(ctx))
    fixed = [dict(copy.deepcopy(data["shots"][3]), beat="fixed 4"), dict(copy.deepcopy(data["shots"][4]), beat="fixed 5")]
    for f in fixed:
        f.pop("id")
    out = s5.merge_slim(data, fixed, ["sB_a", "sB_b"])
    assert [s["id"] for s in out["shots"]] == ["sA_a", "sA_b", "sA_c", "sB_a", "sB_b"]
    assert [s["beat"] for s in out["shots"][3:]] == ["fixed 4", "fixed 5"]
    moved = dict(copy.deepcopy(data["shots"][4]), line=4, word="w16", beat="split half")
    moved.pop("id")
    out = s5.merge_slim(data, [moved, {**data["shots"][4], "beat": "kept id"}], ["sB_b"])
    assert len(out["shots"]) == 6 and out["shots"][4]["beat"] == "kept id" and out["shots"][5]["beat"] == "split half"
    schema = s5.SLIM_FIX_SCHEMA["properties"]["shots"]["items"]
    assert "id" in schema["required"] and "id" not in s5.SLIM_SCHEMA["properties"]["shots"]["items"]["required"]


def test_a_long_note_is_not_split_inside_a_quote():
    note = ("OPENING STYLE, follow it exactly. In the first 20 seconds every shot is close. Shot list: (1) 'Ek. Do': "
            "place a, a push-in. (2) 'Teen chaar. Paanch!': place b, no characters. After the opening: only close and "
            "medium shots, and a face fills the frame on every reaction. No counter and no HUD at any point at all.")
    items = s5.note_items(note)
    assert "(2) 'Teen chaar. Paanch!': place b, no characters." in items
    assert any(i.startswith("Shot list: (1) 'Ek. Do': place a") for i in items) and len(items) == 6


def test_boundary_jumps():
    a = shot(1, 0, 3, "sA", "cut", chars=[actor("mohit", 0.2, heading="right",
                                                actions=[{"kind": "walk_to", "t": 1, "x": 0.6, "dur": 1}])])
    b = shot(2, 3, 6, "sB", "cut", chars=[actor("mohit", 0.65, heading="right")])
    c = shot(3, 6, 9, "sC", "cut", chars=[actor("mohit", 0.1, pose="sitting", heading="left")])
    j = s5.boundary_jumps([a, b, c])
    assert j[0]["jumps"] == [] and j[1]["jumps"] == ["pose standing->sitting", "x 0.65->0.1", "heading right->left"]


# ------------------------------------------------------------------------------------------------ real answers
def _real_work() -> Path | None:
    for w in (ROOT / "work", ROOT.parents[2] / "work" if len(ROOT.parents) > 2 else None):
        if w and (w / "teen-seeti-2-p1" / "llm" / "004_s5_plan_script.json").is_file():
            return w
    return None


WORK_REAL = _real_work()


@pytest.mark.skipif(WORK_REAL is None, reason="needs the recorded storyboard answers in work/")
@pytest.mark.parametrize("rec", ["teen-seeti-2-p1/llm/004_s5_plan_script.json", "jhaadu-p1/llm/001_s5_plan_script.json",
                                 "show-it-once-p1/llm/002_s5_plan_script.json"])
def test_recorded_answers_in_the_slim_shape_play_the_same(rec, monkeypatch):
    spec = importlib.util.spec_from_file_location("replay_plans_for_slim", ROOT / "scripts" / "replay_plans.py")
    rp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rp)
    monkeypatch.setattr(s5, "_measure_heads", lambda *a, **k: {})
    r = rp.slim_size(str(WORK_REAL / rec), WORK_REAL, rp.load_config())
    assert r["status"] == "ok", r["status"]
    assert r["full_check"] == r["slim_check"] == "pass"
    assert r["slim_chars"] < 0.62 * r["full_chars"] and r["same_setups"] >= 0.9
