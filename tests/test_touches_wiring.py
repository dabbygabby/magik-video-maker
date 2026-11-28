"""Touches wired into the planner and the shot step (config shot_touches, rule storyboard.touches). Off by default: the
slim prompt, the plan and the shot step are exactly as before; on, the planner's touches survive code's repairs and the
shot step draws them with no model call."""
import json
import copy
import sys
from pathlib import Path

import pytest

import reelgen.stages.s5_plan as s5
from reelgen import rulebook, touches
from reelgen.llm import LLM
from reelgen.stages import s6_compose

from test_series_plan import DUR, actor, bible, ctx, good, job, lines_json, shot  # noqa: F401 - fixtures
from test_plan_slim import slim_answer  # noqa: F401
from test_compose_halves import BIBLE, CFG, PLAN, draw, stub  # noqa: F401 - fixtures
from test_compose_halves import job as halves_job  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import add_touches_rule  # noqa: E402


def book_with_rule():
    book = copy.deepcopy(rulebook.current())
    book["sections"][add_touches_rule.SECTION] = dict(add_touches_rule.SECTION_DEF)
    book["rules"] = [r for r in book["rules"] if r["id"] != touches.RULE] + [add_touches_rule.make_rule()]
    return book


def set_cfg(**kw):
    return {"shot_touches": "set", "plan_answer": "slim", "rulebook": book_with_rule(), "touches_per_shot": 2, **kw}


def ctx_for(job, cfg):
    c = s5.series_ctx(job, cfg, job.read_json("bible.json"), job.read_json("words.json"),
                      job.read_json("envelope.json"), job.read_json("part.json"), lines_json())
    return s5.slim_ctx(c, bible())


def with_touches(slim):
    slim = copy.deepcopy(slim)
    slim["shots"][0]["touches"] = [{"kind": "glow", "on": "mohit", "color": "warm", "mode": "flicker", "t": 0.2},
                                   {"kind": "fog", "where": "low", "t": 0.0},
                                   {"kind": "sparkle", "t": 1.0},
                                   {"kind": "card", "text": "one two three four", "near": "ghost", "t": 1.5}]
    slim["shots"][1]["touches"] = [{"kind": "word", "text": "chhan", "on": "mohit", "style": "sound", "t": 0.4,
                                    "color": "", "sub": ""}]
    return slim


def prompt_vars(job, ctx, cfg):
    return s5.series_prompt_vars(job.read_json("select.json"), job.read_json("bible.json"), job.read_json("part.json"),
                                 lines_json(), ctx, cfg, numbered=True)


# ------------------------------------------------------------------------------------------------ the switch
def test_default_mode_is_untouched(job, ctx):
    assert ctx["touches_on"] is False
    v = prompt_vars(job, ctx, {})
    assert v["touches"] == ""
    text = LLM.render_prompt(None, s5.SLIM_PROMPT, dict(v, task=s5.WHOLE_TASK))
    assert "touches" not in text.lower() and "{{" not in text
    assert s5.slim_schemas(ctx) == (s5.SLIM_SCHEMA, s5.SLIM_FIX_SCHEMA)
    assert "touches" not in s5.SLIM_SCHEMA["properties"]["shots"]["items"]["properties"]


def test_each_half_of_the_switch_is_needed(job):
    assert ctx_for(job, set_cfg(shot_touches="model"))["touches_on"] is False          # rule published, switch off
    no_rule = set_cfg()
    no_rule["rulebook"]["rules"] = [r for r in no_rule["rulebook"]["rules"] if r["id"] != touches.RULE]
    assert ctx_for(job, no_rule)["touches_on"] is False                                  # switch on, rule not published
    assert ctx_for(job, set_cfg(plan_answer="full"))["touches_on"] is False             # the full shape has no touches
    assert ctx_for(job, set_cfg())["touches_on"] is True


def test_default_plan_ignores_touches_a_model_might_write(job, ctx):
    ctx = s5.slim_ctx(ctx, bible())
    plain = s5.expand_slim(s5.assign_ids(slim_answer(), ctx), ctx)
    odd = s5.expand_slim(s5.assign_ids(with_touches(slim_answer()), ctx), ctx)
    assert plain == odd and all("touches" not in s for s in odd["shots"])
    a = s5.check_series(copy.deepcopy(plain), ctx)
    b = s5.check_series(copy.deepcopy(odd), ctx)
    assert a == b


# ------------------------------------------------------------------------------------------------ the planner
def test_set_mode_puts_the_rules_text_in_the_prompt(job):
    cfg = set_cfg()
    ctx = ctx_for(job, cfg)
    v = prompt_vars(job, ctx, cfg)
    assert v["touches"].startswith("\n- `touches`") and "At most 2 touches a shot." in v["touches"]
    text = LLM.render_prompt(type("_L", (), {"cfg": cfg})(), s5.SLIM_PROMPT, dict(v, task=s5.WHOLE_TASK))
    assert "- `touches` (optional)" in text and "{{" not in text
    assert text.index("`about` (optional)") < text.index("- `touches`") < text.index("`emphasis`")
    assert "touches" in s5.slim_schemas(ctx)[0]["properties"]["shots"]["items"]["properties"]
    assert "touches" in s5.slim_schemas(ctx)[1]["properties"]["shots"]["items"]["properties"]


def test_the_rule_text_is_about_150_to_200_words_and_names_every_kind():
    words = len(add_touches_rule.TEXT.split())
    assert 150 <= words <= 260, words
    for k in touches.KINDS:
        assert k in add_touches_rule.TEXT


def test_touches_survive_expand_repairs_and_staging(job):
    cfg = set_cfg()
    ctx = ctx_for(job, cfg)
    full = s5.expand_slim(s5.assign_ids(with_touches(slim_answer()), ctx), ctx)
    assert [t["kind"] for t in full["shots"][0]["touches"]] == ["glow", "fog", "sparkle", "card"]
    assert full["shots"][0]["touches"][0]["t"] == 0.2 and "touches" not in full["shots"][2]
    shots = s5.check_series(copy.deepcopy(full), ctx)                      # snapping, repairs, staging
    assert [t["kind"] for t in shots[0]["touches"]] == ["glow", "fog", "sparkle", "card"]
    assert shots[1]["touches"][0]["text"] == "chhan"
    # a restage runs the same code on the saved answer again
    again = s5.check_series(copy.deepcopy(full), ctx)
    assert [s.get("touches") for s in again] == [s.get("touches") for s in shots]


def test_stage_touches_cleans_them_records_repairs_and_stores_the_frame(job):
    cfg = set_cfg()
    ctx = ctx_for(job, cfg)
    full = s5.expand_slim(s5.assign_ids(with_touches(slim_answer()), ctx), ctx)
    log = []
    shots = s5.check_series(copy.deepcopy(full), ctx, log=log)
    s5.stage_touches(shots, ctx, bible(), log)
    first = shots[0]
    assert [t["kind"] for t in first["touches"]] == ["glow", "fog"]       # unknown kind dropped; cut to touches_per_shot 2
    assert first["touches"][0]["color"].startswith("#")                    # colour names resolved
    notes = [r for r in log if r["kind"] == "touch"]
    assert any("sparkle" in r["what"] for r in notes) and any("first 2" in r["what"] for r in notes)
    assert all(r["shot"] == first["id"] for r in notes if "sparkle" in r["what"])
    frame = first["touch_frame"]
    assert frame["samples"] and "mohit" in frame["samples"][0]["actors"]
    assert set(frame["samples"][0]["actors"]["mohit"]) == {"head", "face", "body"}
    assert "touch_frame" not in shots[2] and "touches" not in shots[2]
    # what it stores is enough to draw the shot
    part = touches.render(first, first["touch_frame"], bible()["style"])
    assert part["fx"] and "glow" in part["notes"]


def test_a_second_pass_of_stage_touches_changes_nothing(job):
    cfg = set_cfg()
    ctx = ctx_for(job, cfg)
    full = s5.expand_slim(s5.assign_ids(with_touches(slim_answer()), ctx), ctx)
    shots = s5.check_series(copy.deepcopy(full), ctx)
    s5.stage_touches(shots, ctx, bible(), [])
    again = copy.deepcopy(shots)
    log = []
    s5.stage_touches(again, ctx, bible(), log)
    assert [s.get("touches") for s in again] == [s.get("touches") for s in shots] and log == []


def test_a_split_shot_keeps_a_touch_on_the_half_its_time_falls_in():
    s = {"id": "a", "start": 10.0, "end": 16.0, "camera": {"type": "push_in", "from": 1.0, "to": 1.3},
         "characters": [], "props": [], "touches": [{"kind": "glow", "t": 1.0}, {"kind": "flash", "t": 4.0},
                                                   {"kind": "card", "text": "1", "t": 2.0}]}
    one, two = s5._split_at(s, 13.0, "a_2")
    assert [t["kind"] for t in one["touches"]] == ["glow", "card"]
    assert two["touches"] == [{"kind": "flash", "t": 1.0}]                   # 4.0 s into the shot = 1.0 s into the second half
    assert [t["kind"] for t in s["touches"]] == ["glow", "flash", "card"]    # the input is not changed
    one2, two2 = s5._split_at(dict(s, touches=[{"kind": "glow", "t": 0.5}]), 13.0, "a_3")
    assert "touches" not in two2 and one2["touches"][0]["kind"] == "glow"


def test_a_merged_short_shot_keeps_its_touches_on_their_moments():
    shots = [{"id": "a", "start": 0.0, "end": 4.0, "scene": "s1", "transition_in": "cut", "characters": [],
              "touches": [{"kind": "glow", "t": 3.0}]},
             {"id": "b", "start": 4.0, "end": 5.0, "scene": "s1", "transition_in": "continuous", "characters": [],
              "touches": [{"kind": "flash", "t": 0.5}]},
             {"id": "c", "start": 5.0, "end": 9.0, "scene": "s1", "transition_in": "continuous", "characters": [],
              "touches": [{"kind": "card", "text": "1", "t": 1.0}]}]
    out = s5.merge_short_shots(shots, 1.5)
    assert [s["id"] for s in out] == ["a", "c"]
    c = out[1]
    assert c["start"] == 4.0
    # b's flash was 0.5 s in (clip 4.5 s) and still is; c's card was 1.0 s into c (clip 6.0 s), now 2.0 s into the shot
    assert {t["kind"]: t["t"] for t in c["touches"]} == {"flash": 0.5, "card": 2.0}
    assert out[0]["touches"] == [{"kind": "glow", "t": 3.0}]


def test_the_full_answer_shape_falls_back_with_a_line(job, monkeypatch):
    cfg = set_cfg(plan_answer="full")
    said = []
    asked = {}

    def fake_plan_answer(llm, variables, ctx, cfg, note=None, previous=None, say=None, meta=None):
        asked["on"] = ctx["touches_on"]
        raise RuntimeError("stop after the line")

    monkeypatch.setattr(s5, "plan_answer", fake_plan_answer)
    monkeypatch.setattr(s5, "LLM", lambda cfg, d: object())
    monkeypatch.setattr(s5, "_inputs", lambda j: {"select": job.read_json("select.json"), "bible": job.read_json("bible.json"),
                                                  "part": job.read_json("part.json"), "lines": lines_json(),
                                                  "wdata": job.read_json("words.json"),
                                                  "envelope": job.read_json("envelope.json")})
    with pytest.raises(RuntimeError, match="stop after"):
        s5.plan_series(job, cfg, say=said.append)
    assert asked["on"] is False and any("planning without touches" in m for m in said)


# ------------------------------------------------------------------------------------------------ the shot step
def planned(halves_job, touches_on=True):
    plan = copy.deepcopy(PLAN)
    plan["shots"][0]["touches"] = [{"kind": "glow", "on": "mohit", "color": "#ffbe5a", "size": "normal", "mode": "flicker",
                                    "t": 0.1}, {"kind": "card", "text": "50", "sub": "BAL", "tone": "bad", "t": 0.5}]
    plan["shots"][0]["touch_frame"] = {"samples": [{"t": 2.0, "actors": {"mohit": {
        "head": [300, 300, 600, 700], "face": [350, 400, 550, 650], "body": [200, 300, 700, 1400]}}, "props": {}}]}
    plan["shots"][1]["touches"] = [{"kind": "flash", "color": "#ffbe5a", "strength": "soft", "t": 1.0}]
    if touches_on:
        plan["touches"] = {"mode": "set", "rule": touches.RULE, "limit": 3}
    halves_job.write_json("plan.json", plan)
    return plan


def test_the_shot_step_draws_touches_without_a_model_call(halves_job, stub):
    planned(halves_job)
    cfg = dict(CFG, shot_touches="set", rulebook=book_with_rule())
    saved = s6_compose.write_shots(halves_job, cfg)
    assert stub.asks == [("s6_setting", "hut")]                             # the setting is asked as before; no shot is
    s1, s2, s3 = (saved["shots"][k] for k in ("s1", "s2", "s3"))
    assert s1["notes"].startswith("Touches: ") and "glow" in s1["notes"] and s1["fx"]
    assert s2["notes"].startswith("Touches: ") and s3 == s6_compose.plain_part("shot")
    assert all(saved["parts"][f"shot {k}"]["set"] for k in ("s1", "s2", "s3"))
    from reelgen import composer
    for k, part in saved["shots"].items():
        assert composer.part_problems("shot", k, part) == []
    assert halves_job.read_json("creative_r0.json")["shots"][0]["id"] == "s1"
    # again: nothing is cached, nothing is asked
    stub.asks.clear()
    s6_compose.write_shots(halves_job, cfg, only=["s2"])
    assert [a for a in stub.asks if a[0] == "s6_shot"] == []


def test_the_page_step_records_the_set_and_never_asks_the_model_for_a_fix(halves_job, stub):
    planned(halves_job)
    cfg = dict(CFG, shot_touches="set", rulebook=book_with_rule())
    s6_compose.write_shots(halves_job, cfg)
    draw(halves_job)
    stub.asks.clear()
    stub.checks = [{"lint": {"findings": [{"code": "boom", "severity": "error", "selector": "#s2-x", "time": 5.0,
                                           "message": "kaput"}]}}, {"lint": {"findings": []}}]
    s6_compose.assemble_and_check(halves_job, cfg)
    assert [a for a in stub.asks if a[0] == "s6_fix_part"] == []             # a set shot is never rewritten by a model
    c = halves_job.read_json("compose.json")
    assert c["shots_from"] == "set" and c["rounds"] == 1
    assert any(w["part"] == "shot s2" and w["fallback"] == "played plain" for w in c["part_warnings"])
    fixed = halves_job.read_json("creative_r1.json")["shots"][1]
    assert fixed["id"] == "s2" and fixed["fx"] == "" and fixed["js"] == ""            # the plain shot, not the flash


def test_a_touch_that_breaks_the_part_check_plays_plain(halves_job, stub, monkeypatch):
    planned(halves_job)
    cfg = dict(CFG, shot_touches="set", rulebook=book_with_rule())
    import sys as _sys
    _sys.modules["reelgen.composer"].part_problems = lambda kind, pid, part, **kw: ["boom"] if pid == "s1" else []
    saved = s6_compose.write_shots(halves_job, cfg)
    assert saved["shots"]["s1"] == s6_compose.plain_part("shot", "touches failed")
    assert saved["shots"]["s2"]["notes"].startswith("Touches: ")
    assert any(w["part"] == "shot s1" and w["fallback"] == "played plain" for w in saved["part_warnings"])


def test_without_the_switch_the_model_writes_every_shot_as_before(halves_job, stub):
    planned(halves_job)                                                     # a plan with touches, but the switch is off
    s6_compose.write_shots(halves_job, CFG)
    assert sorted(stub.asks) == [("s6_setting", "hut"), ("s6_shot", "s1"), ("s6_shot", "s2"), ("s6_shot", "s3")]
    planned(halves_job, touches_on=False)                                   # switch on and rule published, plan without
    stub.asks.clear()
    halves_job.extra["compose_reuse"] = "none"
    s6_compose.write_shots(halves_job, dict(CFG, shot_touches="set", rulebook=book_with_rule()), only=None)
    assert ("s6_shot", "s1") in stub.asks


def test_stale_shots_redraws_every_shot_in_set_mode(halves_job, stub):
    plan = planned(halves_job)
    cfg = dict(CFG, shot_touches="set", rulebook=book_with_rule())
    assert s6_compose.stale_shots(halves_job, plan, plan, cfg) == ["s1", "s2", "s3"]


# ------------------------------------------------------------------------------------------------ the rule's script
def _copy_before(tmp_path, rule=None):
    """A copy of the real rulebook as it was before the rule: whatever the real one has published or drafted now, the
    copy's newest version has no touches rule and no section (or, with `rule`, that older form of it), and its draft
    is that version (no other unpublished change)."""
    import shutil
    folder = tmp_path / "rulebook"
    shutil.copytree(ROOT / "rules" / "rulebook", folder)
    (folder / "draft.json").unlink(missing_ok=True)
    newest = max(folder.glob("v*.json"), key=lambda p: int(p.stem[1:]))
    for p in (newest,):
        d = json.loads(p.read_text(encoding="utf-8"))
        d["rules"] = [r for r in d["rules"] if r["id"] != touches.RULE] + ([copy.deepcopy(rule)] if rule else [])
        if rule:
            d.setdefault("sections", {})[add_touches_rule.SECTION] = dict(add_touches_rule.SECTION_DEF)
        else:
            (d.get("sections") or {}).pop(add_touches_rule.SECTION, None)
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return folder


def test_the_rule_script_adds_the_rule_once_and_the_section(tmp_path):
    folder = _copy_before(tmp_path)
    before = rulebook.published(folder=folder)["version"]
    assert add_touches_rule.main(["--folder", str(folder)]) == 0
    pub = rulebook.published(folder=folder)
    assert pub["version"] == before + 1
    rule = next(r for r in pub["rules"] if r["id"] == touches.RULE)
    assert pub["sections"][add_touches_rule.SECTION]["prompt"] == "s5_plan_slim"
    assert {p["section"] for p in rule["placements"]} == {add_touches_rule.SECTION}
    assert [p["order"] for p in rule["placements"]] == [10, 11, 12]
    assert rule["kinds"] == {"production": ["animation"]}
    assert [(s["key"], s["value"]) for s in rule["settings"]] == [("touches_per_shot", 3), ("touch_words_per_shot", 0)]
    version = pub["version"]
    assert add_touches_rule.main(["--folder", str(folder)]) == 0               # idempotent
    assert rulebook.published(folder=folder)["version"] == version
    rulebook.validate(pub)


def test_the_rule_script_updates_the_older_one_line_rule(tmp_path):
    old = add_touches_rule.make_rule()
    old["placements"] = [{"section": add_touches_rule.SECTION, "order": 10, "text": "- `touches` (optional): old"}]
    old["settings"] = old["settings"][:1]
    folder = _copy_before(tmp_path, rule=old)
    before = rulebook.published(folder=folder)["version"]
    assert add_touches_rule.main(["--folder", str(folder)]) == 0
    pub = rulebook.published(folder=folder)
    rule = next(r for r in pub["rules"] if r["id"] == touches.RULE)
    assert pub["version"] == before + 1 and len(rule["placements"]) == 3
    assert ("touch_words_per_shot", 0) in [(s["key"], s["value"]) for s in rule["settings"]]


def test_words_off_leaves_the_words_lines_out_of_the_prompt():
    book = book_with_rule()
    expand = lambda **cfg: rulebook.expand("{{rules:s5_plan_slim.touches}}", book, cfg=dict(cfg, touches_per_shot=3))  # noqa: E731
    off, on = expand(touch_words_per_shot=0), expand(touch_words_per_shot=1)
    assert off.startswith("- `touches` (optional)") and "At most 3 touches a shot." in off
    for word in ("card (", "label (", "note (", "`near`", "`to`", "words-touch"):
        assert word not in off and word in on
    assert "glow (" in off and "Lights and air" in off
    assert "at most 1 words-touch a shot" in on
    assert on.index("Lights and air") < on.index("Words, 1-3") < on.index("Almost every shot")


def test_words_off_drops_the_word_kinds():
    shot = {"id": "s1", "start": 0.0, "end": 3.0, "characters": [{"id": "mohit"}], "props": []}
    raw = [{"kind": "glow", "on": "mohit"}, {"kind": "card", "text": "7 din", "near": "mohit"},
           {"kind": "label", "text": "Dadi", "on": "mohit"}, {"kind": "note", "text": "yeh"},
           {"kind": "word", "text": "dhadam", "on": "mohit"}, {"kind": "fog"}]
    clean, notes = touches.normalize(raw, shot, None, 6, words=0)
    assert [c["kind"] for c in clean] == ["glow", "fog"]
    assert any("words are off" in n for n in notes)
    one, _ = touches.normalize(raw, shot, None, 6, words=1)
    assert [c["kind"] for c in one] == ["glow", "card", "fog"]
    every, notes = touches.normalize(raw, shot, None, 6)                    # no setting: as before
    assert [c["kind"] for c in every] == ["glow", "card", "label", "note", "word", "fog"]
    assert not any("word touch" in n for n in notes)


def test_stage_touches_drops_words_when_the_setting_is_0(job):
    cfg = set_cfg(touch_words_per_shot=0)
    ctx = ctx_for(job, cfg)
    assert ctx["touch_words"] == 0
    full = s5.expand_slim(s5.assign_ids(with_touches(slim_answer()), ctx), ctx)
    log = []
    shots = s5.check_series(copy.deepcopy(full), ctx, log=log)
    s5.stage_touches(shots, ctx, bible(), log)
    kinds = [t["kind"] for s in shots for t in s.get("touches") or []]
    assert "card" not in kinds and "word" not in kinds and "glow" in kinds
    assert ctx_for(job, set_cfg())["touch_words"] is None


def test_the_rule_script_refuses_other_unpublished_changes(tmp_path):
    folder = _copy_before(tmp_path)
    draft = rulebook.draft(folder=folder)
    draft["rules"][0]["title"] = draft["rules"][0]["title"] + " (edited)"
    rulebook.save_draft(draft, folder=folder)
    assert add_touches_rule.main(["--folder", str(folder)]) == 2
