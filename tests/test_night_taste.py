"""The taste judge's code checks and ranking (reelgen/night/taste.py) and the night's idea choice (run.choose)."""
import json
from pathlib import Path

from reelgen.night import run, taste as T

SEED = json.loads((Path(T.__file__).parent / "seeds" / "theredriverr.json").read_text())
TASTE = SEED["taste"]


def _template(root, tid, views, hook):
    p = root / "library" / "templates" / tid
    p.mkdir(parents=True)
    (p / "template.json").write_text(json.dumps({"name": tid.upper(), "stats": {"views": views}, "hook": {"type": hook}}))


def _story(root, sid, template):
    p = root / "work" / sid
    p.mkdir(parents=True)
    (p / "story.json").write_text(json.dumps({"id": sid, "template": template}))


def test_seed_rules_cover_every_checkpoint_and_four_vetoes():
    assert {r["n"] for r in TASTE["rules"]} == set(range(1, 14))
    assert sorted(r["n"] for r in TASTE["rules"] if r["veto"]) == [4, 5, 6, 9]
    for at in ("idea", "take", "words", "frames"):
        assert T.rules_at(TASTE, at)


def test_recent_posts_newest_first_with_templates(tmp_path):
    _template(tmp_path, "t1", 3_000_000, "premise")
    _story(tmp_path, "a", "t1")
    perf = tmp_path / "performance" / "ch"
    perf.mkdir(parents=True)
    (perf / "posts.json").write_text(json.dumps({"posts": [
        {"story": "a", "title": "A", "posted_at": "2026-12-01"},
        {"story": None, "title": "B", "posted_at": "2026-12-05"},
        {"story": "x", "title": "unposted", "posted_at": None}]}))
    posts = T.recent_posts("ch", 5, root=tmp_path)
    assert [p["title"] for p in posts] == ["B", "A"]
    assert posts[1]["template"] == "t1" and posts[1]["hook_type"] == "premise"


def test_variety_and_strong_template(tmp_path):
    _template(tmp_path, "t1", 3_000_000, "premise")
    _template(tmp_path, "t2", 400_000, "scene")
    _template(tmp_path, "t3", 5_000_000, "threat")
    variety = next(r for r in TASTE["rules"] if r["id"] == "variety")
    strong = next(r for r in TASTE["rules"] if r["id"] == "strong_template")
    posts = [{"title": "P1", "template": "tx", "hook_type": "threat"}, {"title": "P2", "template": "ty", "hook_type": "x"},
             {"title": "P3", "template": "t1", "hook_type": "premise"}]
    v = lambda tid, taken=(): T.code_verdict(variety, taste=TASTE, template=tid, posts=posts, taken=taken, root=tmp_path)
    assert v("t1")["verdict"] == "fail"              # template used by the 3rd latest post (window 5)
    assert v("t3")["verdict"] == "fail"              # hook type used by the latest post (window 2)
    assert v("t2")["verdict"] == "pass"
    assert v("t2", [{"template": "t9", "hook_type": "scene"}])["verdict"] == "fail"   # tonight's other reel
    s = lambda tid: T.code_verdict(strong, taste=TASTE, template=tid, posts=[], root=tmp_path)["verdict"]
    assert (s("t1"), s("t2"), s(None)) == ("pass", "fail", "unsure")


def test_rule_hook_templates_are_vetoed(tmp_path):
    _template(tmp_path, "r", 9_000_000, "rule")
    rule4 = next(r for r in TASTE["rules"] if r["id"] == "no_rule_hook")
    assert T.template_veto(rule4, "r", tmp_path)["verdict"] == "fail"
    assert T.template_veto(rule4, None, tmp_path) is None


def test_outcome_counts_rank_rules_and_vetoes():
    rules = T.rules_at(TASTE, "take")
    verdicts = {r["id"]: {"verdict": "pass"} for r in rules}
    full = T.outcome(verdicts, rules, bonus=True)
    assert full["vetoed"] == [] and full["score"] == sum(1 for r in rules if not r["veto"]) + 0.5
    verdicts["no_rule_hook"] = {"verdict": "fail", "fix": "open on a picture"}
    verdicts["legend"] = {"verdict": "fail"}
    o = T.outcome(verdicts, rules)
    assert o["vetoed"] == ["no_rule_hook"] and o["score"] == full["score"] - 1.5
    assert any("open on a picture" in n for n in T.fix_notes(verdicts, rules))


def test_judge_merges_claude_and_code_verdicts(tmp_path):
    _template(tmp_path, "t1", 3_000_000, "premise")

    class FakeLLM:
        def ask(self, name, variables, **kw):
            assert name == "taste_judge" and "Item 1" in variables["material"]
            ids = [r["id"] for r in T.rules_at(TASTE, "take") if r.get("check") != "code"]
            return {"items": [{"index": k, "bonus": k == 1, "summary": "",
                               "verdicts": [{"rule": i, "verdict": "fail" if (k == 0 and i == "no_rule_hook") else "pass",
                                             "why": "", "fix": "x"} for i in ids]} for k in range(2)]}

    out = T.judge("take", [{"template": "t1"}, {"template": "t1"}], material=lambda k, t: "take",
                  template_of=lambda t: t["template"], taste=TASTE, channel={"name": "C"}, posts=[],
                  llm=FakeLLM(), cfg={"model_default": "m"}, root=tmp_path)
    assert out[0]["vetoed"] == ["no_rule_hook"] and not out[1]["vetoed"]
    assert out[1]["verdicts"]["strong_template"]["verdict"] == "pass"
    assert out[1]["score"] > out[0]["score"]


def test_choose_skips_vetoes_and_repeats(tmp_path, monkeypatch):
    infos = {"a": "premise", "b": "premise", "c": "scene"}
    monkeypatch.setattr(T, "template_info", lambda tid, root=None: {"id": tid, "name": tid, "views": 3e6,
                                                                    "hook_type": infos.get(tid)} if tid else None)
    ideas = [{"template": "a"}, {"template": "b"}, {"template": "c"}, {"template": "c"}]
    judged = [{"score": 9, "vetoed": []}, {"score": 8, "vetoed": []}, {"score": 7, "vetoed": ["completes"]},
              {"score": 5, "vetoed": []}]
    assert run.choose(ideas, judged, 2, TASTE, []) == [0, 3]     # b has a's hook type; c (2) is vetoed


def test_frame_times_one_per_shot_spread():
    plan = {"shots": [{"id": f"s{i}", "start": i, "end": i + 1} for i in range(30)],
            "captions": [{"text": "hello", "start": 0.2, "end": 0.8}]}
    times = T.frame_times(plan, limit=10)
    assert len(times) == 10 and times[0]["shot"] == "s0" and times[0]["t"] == 0.5 and times[0]["words"] == "hello"
