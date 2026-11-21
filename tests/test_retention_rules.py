"""Retention rules as data: loading, every kind, timing estimates, schema/prompt from the file (no network)."""
from __future__ import annotations

import copy
import json

import pytest

from reelgen import retention as rt

CFG = {"voice_wps": 2.65, "voice_lead_in": 0.2, "voice_line_gap": 0.15, "voice_scene_gap": 0.45, "voice_tail": 0.6}


def L(text, beat="", start=0.0, end=1.0, key="k"):
    return {"key": key, "scene": "s", "line": 0, "beat": beat, "speaker": "narrator", "start": start, "end": end,
            "hinglish": text}


def good():
    return [L("hook", "hook", 0, 2, "h"), L("proof", "proof", 3, 5, "p"), L("lekin", "turn", 7, 10, "t"),
            L("reveal", "reveal", 11, 14, "r"), L("bhejo", "cta", 15, 17, "c")]


RULES = rt.load_rules()
LABELS = {"proof_label": "answers", "hook_kind": "felt_loss", "tool_line": ""}


def res(lines, dur=32.0, labels=None, rules=RULES):
    return {c["id"]: c for c in rt.check_part(rules, lines, dur, labels)}


def write(tmp_path, mutate):
    d = copy.deepcopy(RULES)
    mutate(d)
    p = tmp_path / "r.json"
    p.write_text(json.dumps(d))
    return p


def rule(d, rid):
    return next(r for r in d["rules"] if r["id"] == rid)


def test_real_file_loads():
    r = rt.load_rules()
    assert r["version"] >= 1 and {x["kind"] for x in r["rules"]} <= set(rt.KINDS)
    assert {x["kind"] for x in r["rules"]} == set(rt.KINDS)


def test_all_pass():
    c = res(good(), labels=LABELS)
    assert {k: v["status"] for k, v in c.items()} == {f"R{i}": "pass" for i in range(1, 12)}


def test_label_rules_left_out_without_labels():
    assert set(res(good())) == {"R1", "R3", "R6", "R8", "R9", "R10", "R11"}


def test_beat_after_hook():
    ls = good()
    ls[1]["start"] = 5.0
    assert res(ls)["R1"]["status"] == "fail" and "5.0 s" in res(ls)["R1"]["detail"]
    ls = good()
    ls[1]["beat"] = ""
    assert res(ls)["R1"]["status"] == "fail"
    assert res([L("only", "hook", 0, 1)])["R1"]["status"] == "fail"


def test_no_patterns_before():
    ls = good()
    ls[1]["hinglish"] = "Hua ye ki ek din"
    c = res(ls)["R3"]
    assert c["status"] == "fail" and c["line"]["scene"] == "s"
    ls = good()
    ls[3].update(hinglish="Team ne kaam kiya", start=16.0, end=17.0)
    assert res(ls)["R3"]["status"] == "pass"
    ls[1]["hinglish"] = "3 saal pehle"
    assert res(ls)["R3"]["status"] == "fail"


def test_length_range():
    assert res(good(), 29.9)["R6"]["status"] == "warn"
    assert res(good(), 36.1)["R6"]["status"] == "fail"
    assert res(good(), 30.0)["R6"]["status"] == "pass"
    assert "words/s" in res(good(), 31)["R6"]["detail"]


def test_max_beat_length_last_body_no_beat_after():
    ls = good()
    ls[4]["end"] = 18.5
    assert res(ls)["R8"]["status"] == "warn"
    ls = good()
    ls[3]["beat"] = ""
    assert res(ls)["R9"]["status"] == "fail"
    assert res(good() + [L("again", "rehook", 8.5, 9)])["R10"]["status"] == "warn"
    assert res(good() + [L("again", "rehook", 8.0, 9)])["R10"]["status"] == "pass"


def test_max_beat_gap():
    ls = good()
    ls[2]["beat"] = ""
    assert res(ls)["R11"]["status"] == "warn"
    ls = [L("h", "hook", 0, 2), L("p", "proof", 3, 5), L("x", "item", 5, 13), L("r", "reveal", 13, 14)]
    assert res(ls)["R11"]["status"] == "warn"
    ls = [L("h", "hook", 0, 2), L("p", "proof", 3, 5), L("x", "turn", 5, 7), L("r", "reveal", 7, 9)]
    assert res(ls)["R11"]["status"] == "pass"


def test_label_rules():
    c = res(good(), labels={**LABELS, "proof_label": "restates_hook", "hook_kind": "vague"})
    assert c["R2"]["status"] == "warn" and c["R4"]["status"] == "warn" and c["R5"]["status"] == "fail"
    assert c["R2"]["detail"] == "What the first line after the hook does: says the hook again in other words"
    assert c["R5"]["line"]["scene"] == "s"
    assert res(good(), labels={**LABELS, "proof_label": "more_pain"})["R4"]["status"] == "pass"


def test_label_line_outside():
    c = res(good(), labels={**LABELS, "tool_line": "p"})
    assert c["R7"]["status"] == "warn" and "3.0" in c["R7"]["detail"]
    assert res(good(), labels={**LABELS, "tool_line": "r"})["R7"]["status"] == "pass"
    assert res(good(), labels={**LABELS, "tool_line": "nope"})["R7"]["status"] == "pass"


def test_load_rules_rejects(tmp_path):
    with pytest.raises(ValueError, match="unknown kind"):
        rt.load_rules(write(tmp_path, lambda d: rule(d, "R1").update(kind="bogus")))
    with pytest.raises(ValueError, match="duplicate"):
        rt.load_rules(write(tmp_path, lambda d: rule(d, "R2").update(id="R1")))
    with pytest.raises(ValueError, match="unknown label"):
        rt.load_rules(write(tmp_path, lambda d: rule(d, "R2")["params"].update(label="nope")))
    with pytest.raises(ValueError, match="version"):
        rt.load_rules(write(tmp_path, lambda d: d.update(version="x")))
    with pytest.raises(ValueError, match="broken"):
        rt.load_rules(write(tmp_path, lambda d: rule(d, "R1").update(broken="maybe")))


def test_estimate_timing():
    part = {"part": 2, "scenes": [
        {"id": "a", "lines": [{"hinglish": "ek do teen chaar paanch chhe saat", "beat": "Hook"}, {"hinglish": "ok..."}]},
        {"id": "b", "lines": [{"hinglish": "x", "speaker": "papa"}]}]}
    rows, dur = rt.estimate_timing(part, {**CFG, "voice_wps": 2.65, "voice_ellipsis_pause": 0.25})
    d0 = 7 / 2.65
    assert [r["key"] for r in rows] == ["p2:a:0", "p2:a:1", "p2:b:0"] and rows[0]["beat"] == "hook"
    assert rows[0]["start"] == pytest.approx(0.2) and rows[0]["end"] == pytest.approx(0.2 + d0)
    assert rows[1]["start"] == pytest.approx(0.2 + d0 + 0.15)
    assert rows[1]["end"] - rows[1]["start"] == pytest.approx(0.4 + 0.25)   # min length + one ellipsis
    assert rows[2]["start"] == pytest.approx(rows[1]["end"] + 0.45) and rows[2]["speaker"] == "papa"
    assert dur == pytest.approx(rows[2]["end"] + 0.6)


def test_schema_and_prompt_follow_the_file(tmp_path):
    s = rt.labels_schema(RULES)["properties"]["parts"]["items"]
    assert s["properties"]["proof_label"]["enum"][0] == "answers" and s["properties"]["tool_line"] == {"type": "string"}
    assert s["properties"]["fixes"]["items"]["properties"]["check"]["enum"] == ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"]
    assert set(s["required"]) == set(s["properties"])

    def mutate(d):
        d["labels"]["mood"] = {"question": "The mood", "values": {"sad": "sad one", "glad": "glad one"}}
        d["rules"].append({"id": "R12", "title": "Mood", "kind": "label", "params": {"label": "mood", "pass": ["glad"]},
                           "broken": "warn", "why": "w", "fix": "cheer up"})
        rule(d, "R1")["enabled"] = False
    r2 = rt.load_rules(write(tmp_path, mutate))
    s2 = rt.labels_schema(r2)["properties"]["parts"]["items"]
    assert s2["properties"]["mood"]["enum"] == ["sad", "glad"]
    assert "R12" in s2["properties"]["fixes"]["items"]["properties"]["check"]["enum"]
    assert "R1" not in s2["properties"]["fixes"]["items"]["properties"]["check"]["enum"]
    v = rt.prompt_variables(r2, "P", "F", "T")
    assert "`mood`: The mood: `sad` (sad one), `glad` (glad one)" in v["labels"] and "- R12 (Mood): cheer up" in v["rules"]
    assert "R1 (" not in v["rules"] and v["parts"] == "P" and v["failures"] == "F" and v["timing_note"] == "T"
    assert v["version"] == str(r2["version"]) and v["evidence"].startswith("- ")
    assert "- `tool_line`: " in v["labels"]


def test_changing_a_threshold_changes_the_verdict(tmp_path):
    ls = good()
    ls[1]["start"] = 5.0
    assert res(ls)["R1"]["status"] == "fail"
    r2 = rt.load_rules(write(tmp_path, lambda d: rule(d, "R1")["params"].update(by_s=6.0)))
    assert res(ls, rules=r2)["R1"]["status"] == "pass"
    r3 = rt.load_rules(write(tmp_path, lambda d: rule(d, "R6")["params"].update(max_s=40)))
    assert res(good(), 38, rules=r3)["R6"]["status"] == "pass"


def test_disabled_rule_skipped(tmp_path):
    r2 = rt.load_rules(write(tmp_path, lambda d: rule(d, "R9").update(enabled=False)))
    ls = good()
    ls[3]["beat"] = ""
    assert "R9" not in res(ls, rules=r2) and res(ls)["R9"]["status"] == "fail"
