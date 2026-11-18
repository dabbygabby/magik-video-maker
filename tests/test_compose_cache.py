"""Crash-resume cache for the compose stage's first-pass parts."""
import json

from reelgen.stages import s6_compose


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def render_prompt(self, name, variables):
        return f"{name}:{json.dumps(variables, sort_keys=True)}"

    def ask(self, name, variables, **kw):
        self.calls += 1
        kw["validate"]({"js": "", "n": self.calls})
        return {"js": "", "n": self.calls}


CFG = {"model_compose": "m", "compose_effort": "medium"}


def test_part_cache_reuses_same_prompt_only(tmp_path):
    llm, ok = FakeLLM(), (lambda kind, pid, d: [])
    d1, m1 = s6_compose._ask_part(llm, "s6_shot", {"a": 1}, {}, CFG, "shot", "p1s4_a", ok, tmp_path)
    d2, m2 = s6_compose._ask_part(llm, "s6_shot", {"a": 1}, {}, CFG, "shot", "p1s4_a", ok, tmp_path)
    assert llm.calls == 1 and d2 == d1 and m2["cached"] and not m1.get("cached")
    s6_compose._ask_part(llm, "s6_shot", {"a": 2}, {}, CFG, "shot", "p1s4_a", ok, tmp_path)
    assert llm.calls == 2                                   # changed prompt: asked again
    bad = lambda kind, pid, d: ["broken"] if d["n"] == 2 else []
    s6_compose._ask_part(llm, "s6_shot", {"a": 2}, {}, CFG, "shot", "p1s4_a", bad, tmp_path)
    assert llm.calls == 3                                   # a cached part that no longer passes is redone
    s6_compose._ask_part(llm, "s6_shot", {"a": 1}, {}, CFG, "shot", "p1s4_a", ok, None)
    assert llm.calls == 4                                   # no cache dir: always asks


def test_kit_error_pattern():
    k = s6_compose.KIT_ERROR
    assert k.search("shot p1s4_a: unknown acting action 'undefined'")
    assert k.search("shot p1s4_a walk_to: no ground point")
    assert k.search("shot p1s4_a acting lean_in: bad pivot")
    assert not k.search("shot p1s4_d: beam is not defined")          # the model's own code: it can fix that
    assert not k.search('Error: <circle> attribute cx: Unexpected end of attribute. Expected length, "".')


def test_default_svg_coords():
    from reelgen.composer import default_svg_coords as d
    assert d('<circle class="m" r="2"/>') == '<circle class="m" r="2" cx="0" cy="0"/>'
    assert d('<circle cx="5" cy="6" r="1"/>') == '<circle cx="5" cy="6" r="1"/>'
    assert d('<ellipse cx="1" rx="2" ry="3"></ellipse>') == '<ellipse cx="1" rx="2" ry="3" cy="0"></ellipse>'
    assert 'x="0" y="0"' in d('<rect width="3" height="2"/>') and d("") == ""


def test_split_set_layers_any_quotes():
    from reelgen.composer import split_set_layers
    svg = ("<svg><g id='sky'><rect/></g><g id=\"far\"/><g id='mid'/><g id='ground'/>"
           "<g id='fg-left'/><g id=\"fg-right\"/></svg>")
    bg, fr = split_set_layers(svg)
    assert bg.count('display="none"') == 2 and "id='fg-left' display" in bg and 'id="fg-right" display' in bg
    assert fr.count('display="none"') == 4 and "id='sky' display" in fr and 'id="far" display' in fr
    assert "id='fg-left'/>" in fr


def test_insert_into_group_any_quotes():
    from reelgen.composer import _insert_into_group
    svg, ok = _insert_into_group("<svg><g id='a-arm-r' data-hand='1 2'><path/></g></svg>", "a-arm-r", "<X/>")
    assert ok and svg == "<svg><g id='a-arm-r' data-hand='1 2'><path/><X/></g></svg>"
    svg, ok = _insert_into_group('<svg><g id="a-arm-r"/></svg>', "a-arm-r", "<X/>")
    assert ok and svg == '<svg><g id="a-arm-r"><X/></g></svg>'
    assert _insert_into_group("<svg/>", "nope", "<X/>") == ("<svg/>", False)


def test_changes_at_one_moment_are_one_swap():
    from reelgen.composer import actor_plan
    shot = {"id": "s", "start": 0, "end": 4, "characters": [{"id": "m", "view": "front", "pose": "standing",
            "facing": "right", "actions": [
                {"kind": "turn", "t": 1.5, "facing": "left"}, {"kind": "pose_to", "t": 1.5, "pose": "kneeling"}]}]}
    ev = actor_plan([shot])["m"]["events"]
    assert len(ev) == 1 and ev[0]["kind"] == "pose_to" and ev[0]["from"] == 0
    assert actor_plan([shot])["m"]["variants"][ev[0]["to"]] == ("front", "kneeling", "left")


def test_qa_plan_fixes_go_through_restage():
    from reelgen.stages.s7_qa import apply_plan_fixes
    plan = {"shots": [{"id": "s1", "camera": {}, "characters": [{"id": "kavita", "x": 0.5, "y": 0.5, "scale": 1}]}]}
    issue = {"shot": "s1", "severity": "major", "fix": {"action": "move_character", "character": "kavita", "y": 1.4}}
    calls = []

    def restage(shots):
        calls.append(1)
        shots[0]["characters"][0]["y"] = 0.55          # the solver puts her back on her ground line
        return shots
    out, applied, skipped = apply_plan_fixes(plan, [issue], lambda p: None, restage)
    assert calls and out["shots"][0]["characters"][0]["y"] == 0.55 and applied
