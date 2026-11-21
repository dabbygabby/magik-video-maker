"""The rulebook (decision 0022): v1 reproduces every prompt, the retention rules and the rule numbers exactly as they
were before the rules moved in (tests/fixtures/before_rulebook), and drafts, publishing, prompt slots and settings
work. When a prompt's scaffolding is edited on purpose, update its fixture with it."""
from __future__ import annotations

import copy
import json
import re
import shutil
from pathlib import Path

import pytest
import yaml

from reelgen import config, retention, rulebook
from reelgen.config import ROOT
from reelgen.llm import LLM

BEFORE = ROOT / "tests" / "fixtures" / "before_rulebook"
PROMPTS = ("s0_script", "s0_hooks", "s5_plan_script", "s6_compose", "s6_shot", "studio_retention", "studio_sound_plan")
MOVED = ("part_seconds", "script_words_min", "script_words_max", "script_scenes_min", "script_scenes_max",
         "part_words_max", "turn_max_gap_words", "proof_by_words", "cta_vote", "shot_min", "shot_max", "voice_tempo",
         "voice_line_gap", "voice_scene_gap", "voice_sudden_extra", "voice_lead_in", "voice_tail", "turn_hits",
         "turn_hit_query")


@pytest.fixture()
def v1():
    return rulebook.published(1)


# ------------------------------------------------------------------------------------------ v1 changes nothing

@pytest.mark.parametrize("name", PROMPTS)
def test_v1_rebuilds_each_prompt_exactly(v1, name):
    template = (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")
    assert "{{rules:" in template
    assert rulebook.expand(template, v1) == (BEFORE / f"{name}.md").read_text(encoding="utf-8")


def test_v1_holds_the_retention_rules_exactly(v1):
    before = json.loads((BEFORE / "retention.json").read_text(encoding="utf-8"))
    assert json.dumps(rulebook.retention(v1), ensure_ascii=False) == json.dumps(before, ensure_ascii=False)
    assert not (ROOT / "rules" / "retention.json").exists()     # one place only


def test_v1_holds_the_rule_numbers_and_config_no_longer_does(v1):
    before = yaml.safe_load((BEFORE / "config.yaml").read_text())
    assert rulebook.settings(v1) == {k: before[k] for k in MOVED}
    now = yaml.safe_load((ROOT / "config.yaml").read_text())
    assert not set(MOVED) & set(now)
    cfg = config.load_config()
    assert all(cfg[k] == before[k] for k in MOVED)


def test_every_slot_has_a_section_and_every_section_a_slot(v1):
    slots = set()
    for f in (ROOT / "prompts").glob("*.md"):
        slots |= set(rulebook.SLOT.findall(f.read_text(encoding="utf-8")))
    assert slots == set(v1["sections"])


def test_v1_rules_are_well_formed(v1):
    rulebook.validate(v1)
    ids = [r["id"] for r in v1["rules"]]
    assert len(ids) == len(set(ids))
    steps = {s for r in v1["rules"] for s in rulebook.steps_of(r, v1)}
    assert steps == set(rulebook.STEPS)                          # every step is steered by some rule
    assert all(r["history"] and r["history"][0]["version"] == 1 for r in v1["rules"])


# ------------------------------------------------------------------------------------------ drafts and publishing

@pytest.fixture()
def book_dir(tmp_path, monkeypatch):
    folder = tmp_path / "rulebook"
    folder.mkdir()
    shutil.copy(rulebook.FOLDER / "v1.json", folder / "v1.json")
    monkeypatch.setattr(rulebook, "FOLDER", folder)
    return folder


def test_publishing_a_draft_changes_the_prompt_the_settings_and_the_checks(book_dir, monkeypatch):
    d = rulebook.draft()
    assert d["version"] == 1 and d["note"] == "" and "published_at" not in d
    proof = rulebook.rule(d, "script.proof-early")
    proof["placements"][0]["text"] = "- **Proof within 3 seconds.** Show it at once."
    proof["settings"][0]["value"] = 8
    rulebook.rule(d, "script.no-cta")["status"] = "retired"
    rulebook.rule(d, "retention.r6")["check"]["params"]["max_s"] = 99
    rulebook.save_draft(d)
    assert set(rulebook.changed(rulebook.draft(), rulebook.published(1))) == {
        "script.proof-early", "script.no-cta", "retention.r6"}

    book = rulebook.publish("faster proof")
    assert book["version"] == 2 and rulebook.version() == 2 and rulebook.versions()[0]["note"] == "faster proof"
    assert rulebook.draft()["version"] == 2 and rulebook.changed(rulebook.draft(), book) == []

    text = LLM.render_prompt(object.__new__(LLM), "s0_script", _vars("s0_script"))
    assert "Proof within 3 seconds" in text and "Proof within ~5 seconds" not in text and "**No CTA.**" not in text
    assert config.load_config()["proof_by_words"] == 8
    assert next(r for r in retention.load_rules()["rules"] if r["id"] == "R6")["params"]["max_s"] == 99
    # v1 is never edited
    assert rulebook.rule(rulebook.published(1), "script.proof-early")["settings"][0]["value"] == 12


def test_a_new_rule_lands_in_its_section(book_dir):
    d = rulebook.draft()
    d["rules"].append({"id": "script.new-idea", "title": "A new idea", "source": "creator", "evidence": "",
                       "kinds": {}, "status": "active", "settings": [], "check": None, "history": [],
                       "placements": [{"section": "s0_script.structure", "order": 999, "text": "- **New.** Try it."}]})
    rulebook.save_draft(d)
    rulebook.publish()
    section = rulebook.section_text(rulebook.current(), "s0_script.structure")
    assert section.endswith("\n- **New.** Try it.")


def test_validation_refuses_broken_rulebooks(v1):
    def bad(change):
        b = copy.deepcopy(v1)
        change(b)
        with pytest.raises(ValueError):
            rulebook.validate(b)
    bad(lambda b: b["rules"].append(copy.deepcopy(b["rules"][0])))                          # duplicate id
    bad(lambda b: b["rules"][0]["placements"][0].update(section="nowhere"))                  # unknown section
    bad(lambda b: b["rules"][0].update(source="vibes"))                                      # unknown source
    bad(lambda b: b["rules"][0].update(title=" "))                                           # no title
    bad(lambda b: b["rules"][0].update(placements=[], settings=[], check=None))              # steers nothing
    bad(lambda b: rulebook.rule(b, "voices.pace-and-pauses")["settings"][0].update(step="x"))  # unknown step


def test_steps_of_a_rule(v1):
    assert rulebook.steps_of(rulebook.rule(v1, "script.word-budget"), v1) == ["script"]
    assert rulebook.steps_of(rulebook.rule(v1, "retention.r6"), v1) == ["retention"]
    assert rulebook.steps_of(rulebook.rule(v1, "voices.pace-and-pauses"), v1) == ["voices"]


def test_nothing_published_means_no_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(rulebook, "FOLDER", tmp_path)
    assert rulebook.version() is None
    with pytest.raises(FileNotFoundError):
        rulebook.current()
    assert "part_seconds" not in config.load_config()


def _vars(name: str) -> dict:
    """Every {{variable}} of a prompt (after its rules are filled) set to a dummy value."""
    text = rulebook.expand((ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8"))
    return {v: "x" for v in re.findall(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}", text)}
