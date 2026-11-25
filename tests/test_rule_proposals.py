"""The reel study's proposals for the rulebook (decision 0022, stage 3): which lessons need judging, turning Claude's
answer into proposals, approving into the draft, rejecting and bringing back, the automatic start after a research
pass, and trying proposals on a story (no network, no Claude)."""
from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from reelgen import playbook, rulebook
from reelgen.llm import LLM
from reelgen.studio import library, proposals as P, server


def lesson(lid="P08", kind="pattern", text="Change the picture every 3 s.", evidence="most: 28 of 36 reels",
           applies_to="all"):
    return {"id": lid, "kind": kind, "aspect": "visuals", "applies_to": applies_to, "text": text, "target": "",
            "evidence": evidence}


EXPORT = {"reels": 38, "formats": {"list": 17}, "languages": {"eng": 35, "hin": 3}, "items": [
    lesson("P20", text="Say the payoff number twice.", evidence="nearly all: 30 of 36 reels"),
    lesson("E50", kind="confirmed", text="Open on a question.", evidence="held in 80% of 10 checks"),
    lesson("N04", kind="number", text="Words a second", evidence="median 3.4 on 38 reels"),
    lesson("E99", kind="technique", text="Use a mirror shot.", evidence="seen in reel-003"),
    lesson("E98", kind="hypothesis", text="Shout.", evidence="unproven: 1 wins, 9 losses so far")]}


def item(lid, action, **kw):
    base = {"lesson": lid, "action": action, "target": "", "title": "", "section": "", "text": "",
            "kinds": {"format": [], "production": [], "language": []}, "settings": [],
            "check": {"measure": "", "pass": "", "low": 0, "high": 0, "median": 0, "n": 0},
            "recommendation": "approve", "why": "Because the reels show it."}
    base.update(kw)
    return base


ANSWER = {"items": [
    item("P20", "add", title="Say the payoff number twice", section="s0_script.structure",
         text="- **Say the payoff number twice.** Once in the line, once as the card.",
         kinds={"format": ["list"], "production": [], "language": ["english"]}),
    item("E50", "change", target="script.proof-early", section="s0_script.structure",
         text="- **Proof within ~4 seconds.** Show it at once.", settings=[{"key": "proof_by_words", "value": "10"}],
         recommendation="reject", why="Your own numbers back 12 words; 10 checks are fewer."),
    item("N04", "covered", target="script.word-budget", recommendation="reject", why="The word budget covers it.")]}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    folder = tmp_path / "rulebook"
    folder.mkdir()
    for f in rulebook.FOLDER.glob("v*.json"):
        shutil.copy(f, folder / f.name)
    monkeypatch.setattr(rulebook, "FOLDER", folder)
    monkeypatch.setattr(library, "LIB", tmp_path / "library")
    study = tmp_path / "game"
    study.mkdir()
    (study / "playbook.json").write_text(json.dumps({"version": 7}))
    monkeypatch.setattr(playbook, "SOURCE", study)
    monkeypatch.setattr(playbook, "fetch", lambda source=None: json.loads(json.dumps(EXPORT)))
    monkeypatch.setattr(P, "running", lambda: None)
    return SimpleNamespace(folder=folder, study=study)


def fake_ask(monkeypatch, answer, seen=None):
    def ask(self, name, variables, **kw):
        if seen is not None:
            seen.append((name, variables, kw))
        kw["validate"](answer)
        return json.loads(json.dumps(answer))
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    monkeypatch.setattr(LLM, "ask", ask)


def refresh():
    return P.run_refresh({"id": "t"}, {"model_default": "m", "model_compose": "m"}, lambda s: None)


# ------------------------------------------------------------------------------------------ lessons

def test_support_reads_the_evidence():
    assert P.support("nearly all: 34 of 36 reels") == 36
    assert P.support("19 wins against 15 losses on 10 creators") == 34
    assert P.support("held in 86% of 7 checks") == 7
    assert P.support("median 3.55 on 38 reels") == 38
    assert P.support("") == 0


def test_only_lessons_past_the_evidence_bar_are_judged(env):
    ids = [le["id"] for le in P.lessons(EXPORT)]
    assert ids == ["P20", "E50", "N04"]                    # no technique, no hypothesis


def test_pending_skips_what_is_decided_unless_it_changed_or_grew(env):
    ls = P.lessons(EXPORT)
    st = P._blank()
    assert [le["id"] for le in P.pending(st, ls)] == ["P20", "E50", "N04"]
    st["decisions"] = {"P20": {"decision": "approved", "support": 36, "text": "Say the payoff number twice."},
                       "E50": {"decision": "rejected", "support": 10, "text": "Open on a question."}}
    st["covered"] = [{"lesson": {"id": "N04", "text": "Words a second"}, "rule": "x", "rule_title": "", "note": ""}]
    assert P.pending(st, ls) == []
    st["decisions"]["E50"]["support"] = 2                   # 10 checks now against 2 then: grown
    assert [le["id"] for le in P.pending(st, ls)] == ["E50"]
    st["decisions"]["E50"]["support"] = 10
    st["decisions"]["P20"]["text"] = "an older wording"      # the study rewrote it
    assert [le["id"] for le in P.pending(st, ls)] == ["P20"]


# ------------------------------------------------------------------------------------------ the refresh

def test_refresh_turns_the_answer_into_proposals_and_notes(env, monkeypatch):
    seen = []
    fake_ask(monkeypatch, ANSWER, seen)
    assert refresh()["judged"] == 3
    name, variables, kw = seen[0]
    assert name == "studio_rule_proposals" and "{{" not in variables["rules"]      # quoted placeholders neutralised
    assert "### P20 · pattern · seen in all reels" in variables["lessons"]
    st = P.load()
    assert st["last_version"] == 7 and [p["lesson"]["id"] for p in st["proposals"]] == ["P20", "E50"]
    add, change = st["proposals"]
    assert add["action"] == "add" and add["steps"] == ["script"] and add["kinds"] == {"format": ["list"],
                                                                                         "language": ["english"]}
    assert change["target_title"] == rulebook.rule(rulebook.current(), "script.proof-early")["title"] and change["before"]
    assert change["settings"] == [{"key": "proof_by_words", "value": 10, "before": 20, "label": change["settings"][0]
                                   ["label"], "unit": "words", "step": "script"}]
    assert change["recommendation"] == "reject" and not change["overturns_your_decision"]
    assert st["covered"][0]["rule"] == "script.word-budget" and st["covered"][0]["lesson"]["id"] == "N04"
    assert P.pending(P.load(), P.lessons(EXPORT)) == []          # nothing to judge again


def test_the_answer_is_checked_before_it_is_kept(env, monkeypatch):
    bad = {"items": [item("P20", "change", target="script.nope", section="s0_script.structure", text="x"),
                     item("E50", "add", title="t", section="nowhere", text="x",
                          settings=[{"key": "made_up", "value": "1"}]),
                     item("N04", "add", title="t", section="s0_script.structure", text="x",
                          kinds={"format": ["podcast"], "production": [], "language": []})]}
    with pytest.raises(ValueError) as e:
        P._validator(rulebook.draft(), ["P20", "E50", "N04"])(bad)
    msg = str(e.value)
    assert "script.nope" in msg and "nowhere" in msg and "made_up" in msg and "podcast" in msg


def test_a_failed_refresh_is_not_restarted_automatically(env, monkeypatch):
    def boom(self, *a, **k):
        raise RuntimeError("limit")
    monkeypatch.setattr(LLM, "__init__", lambda self, cfg, log_dir: None)
    monkeypatch.setattr(LLM, "ask", boom)
    with pytest.raises(RuntimeError):
        refresh()
    started = []
    monkeypatch.setattr(P, "AUTO", True)
    monkeypatch.setattr(P, "start_refresh", lambda: started.append(1))
    P.maybe_refresh()
    assert started == [] and P.load()["failed_version"] == 7
    (env.study / "playbook.json").write_text(json.dumps({"version": 8}))    # the next research pass
    P.maybe_refresh()
    assert started == [1]


# ------------------------------------------------------------------------------------------ deciding

def test_approving_puts_the_change_in_the_draft(env, monkeypatch):
    fake_ask(monkeypatch, ANSWER)
    refresh()
    add, change = P.load()["proposals"]
    P.approve(add["id"], {"text": "- **Say the payoff number twice.** Edited.", "title": None, "kinds": None})
    d = rulebook.draft()
    r = rulebook.rule(d, "study.p20")
    assert r["source"] == "reel_study" and r["kinds"] == {"format": ["list"], "language": ["english"]}
    assert r["placements"][0]["text"].endswith("Edited.") and "Reel study lesson P20" in r["evidence"]
    P.approve(change["id"])
    r = rulebook.rule(rulebook.draft(), "script.proof-early")
    assert r["placements"][0]["text"].startswith("- **Proof within ~4 seconds.**")
    assert r["settings"][0]["value"] == 10 and r["source"] == "reel_study" and r["evidence"].startswith("Was research")
    st = P.load()
    assert {p["status"] for p in st["proposals"]} == {"approved"} and st["decisions"]["P20"]["decision"] == "approved"
    with pytest.raises(ValueError):
        P.approve(add["id"])                                   # already decided
    assert rulebook.version() == rulebook.versions()[0]["version"]   # nothing published by approving


def test_retiring_and_overturning_a_creator_rule(env, monkeypatch):
    fake_ask(monkeypatch, {"items": [item("P20", "retire", target="script.no-cta", why="Winners end on an ask.")]})
    monkeypatch.setattr(playbook, "fetch", lambda source=None: {**EXPORT, "items": EXPORT["items"][:1]})
    refresh()
    p = P.load()["proposals"][0]
    assert p["overturns_your_decision"] and p["action"] == "retire"
    P.approve(p["id"])
    assert rulebook.rule(rulebook.draft(), "script.no-cta")["status"] == "retired"


def test_rejecting_remembers_and_bringing_back(env, monkeypatch):
    fake_ask(monkeypatch, ANSWER)
    refresh()
    add = P.load()["proposals"][0]
    P.reject(add["id"])
    st = P.load()
    assert st["decisions"]["P20"] == {"decision": "rejected", "support": 36, "text": add["lesson"]["text"],
                                      "at": st["decisions"]["P20"]["at"], "proposal": add["id"]}
    assert rulebook.changed(rulebook.draft(), rulebook.current()) == []
    P.reopen(add["id"])
    assert P.load()["proposals"][0]["status"] == "open" and "P20" not in P.load()["decisions"]
    with pytest.raises(ValueError):
        P.reopen(add["id"])                                    # only a rejected one comes back


def test_a_rejected_lesson_with_more_evidence_says_it_came_back(env, monkeypatch):
    fake_ask(monkeypatch, ANSWER)
    refresh()
    P.reject(P.load()["proposals"][0]["id"])
    st = P.load()
    st["decisions"]["P20"]["support"] = 12
    P.save(st)
    fake_ask(monkeypatch, {"items": ANSWER["items"][:1]})
    refresh()
    again = next(p for p in P.load()["proposals"] if p["status"] == "open" and p["lesson"]["id"] == "P20")
    assert "when 12 reels or checks backed it; now 36" in again["came_back"]


# ------------------------------------------------------------------------------------------ the API

def test_the_proposals_api(env, monkeypatch):
    fake_ask(monkeypatch, ANSWER)
    refresh()
    c = TestClient(server.app)
    v = c.get("/api/rules/proposals").json()
    assert len(v["open"]) == 2 and v["study_version"] == 7 and v["covered"][0]["rule"] == "script.word-budget"
    assert c.get("/api/rules").json()["open_proposals"] == 2
    pid = v["open"][0]["id"]
    v = c.post(f"/api/rules/proposals/{pid}/approve", json={"title": "Twice"}).json()
    assert len(v["open"]) == 1 and v["decided"][0]["status"] == "approved"
    assert rulebook.rule(rulebook.draft(), "study.p20")["title"] == "Twice"
    assert c.post(f"/api/rules/proposals/{pid}/reject").status_code == 400
    assert c.post("/api/rules/proposals/nope/reject").status_code == 404


# ------------------------------------------------------------------------------------------ trying on a story

def test_a_trial_writes_the_part_with_both_rulebooks(env, monkeypatch):
    from reelgen import scriptgen
    from reelgen.studio import stories
    fake_ask(monkeypatch, ANSWER)
    refresh()
    add = P.load()["proposals"][0]
    monkeypatch.setattr(stories, "load_raw", lambda sid: {"id": sid, "title": "T", "language": "english",
                                                          "kind": {"format": "list", "production": "animation"},
                                                          "source": {"kind": "transcript", "transcript": "x.srt"}})
    monkeypatch.setattr(stories, "abs_path", lambda rel: env.folder / rel)
    monkeypatch.setattr(stories, "story_dir", lambda sid: env.folder)
    seen = []

    def draft_script(transcript, bible, cfg, parts, llm_dir, note=None, previous=None, language="hinglish"):
        book = cfg.get("rulebook")
        seen.append((any(r["id"] == "study.p20" for r in book["rules"]), cfg["reel_kind"], language))
        line = {"speaker": "narrator", "hinglish": "one two three four five", "devanagari": "x", "beat": "proof",
                "delivery": "", "picture": ""}
        return {"parts": [{"part": 1, "title": "P", "scenes": [{"id": "s1", "lines": [line]}]}]}
    monkeypatch.setattr(scriptgen, "draft_script", draft_script)
    out = P.run_trial({"id": "trial1", "params": {"story": "s", "proposals": [add["id"]]}}, {"voice_wps": 2.5},
                      lambda s: None)
    assert out == {"kind": "rules", "id": "trial1"}
    assert sorted(x[0] for x in seen) == [False, True]          # once without, once with the proposal
    assert all(x[1]["format"] == "list" and x[2] == "english" for x in seen)
    saved = json.loads((P.trials_dir() / "trial1.json").read_text())
    assert saved["current"]["lines"][0]["text"] == "one two three four five" and saved["with_proposals"]["checks"]
    with pytest.raises(ValueError):
        P.start_trial("s", [])
