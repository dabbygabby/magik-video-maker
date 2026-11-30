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

STUDY = ("s0_script", "s0_hooks", "s5_plan_script")   # their {{playbook}} block became the study's rules in v2


@pytest.mark.parametrize("name", PROMPTS)
def test_each_prompt_rebuilds_exactly(v1, name):
    """v1 rebuilds the prompts as they were; v2 only swaps the playbook block for the same lessons as rules."""
    template = (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")
    before = (BEFORE / f"{name}.md").read_text(encoding="utf-8")
    assert "{{rules:" in template
    if name not in STUDY:
        assert rulebook.expand(template, v1) == before
        return
    v2 = rulebook.published(2)
    at = template.index("## What winning reels")
    block = rulebook.expand(template[at:template.rindex("}}") + 2], v2)
    assert rulebook.expand(template, v2) == before.replace("{{playbook}}\n\n", block)


def test_v2_holds_the_published_lessons_word_for_word():
    v2, old = rulebook.published(2), json.loads((BEFORE / "playbook_v1.json").read_text(encoding="utf-8"))
    texts = {p["text"] for r in rulebook.active(v2) if r["id"].startswith("study.") for p in r["placements"]}
    for i in old["items"]:
        assert any(i["text"] in t for t in texts), i["id"]
    script = rulebook.step_prompts("script", v2)[0][1]
    for heading in ("### Proven rules (follow them)", "### Patterns most winning reels follow",
                    "### Also true of winning reels", "### Numbers to aim for", "### Being tested"):
        assert heading in script
    hooks = rulebook.step_prompts("hooks", v2)[0][1]
    assert "### Proven rules" in hooks and "### Patterns" not in hooks      # an empty group shows no heading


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
    # the config follows the newest published version's numbers for its own kind of reel: a number tied to another
    # kind (v27: the narrator reads every quote only in horror and mystery) reaches a story through `for_kind`
    current = rulebook.settings(kind=cfg.get("reel_kind"))
    assert all(cfg[k] == current[k] for k in current)
    horror = rulebook.for_kind(cfg, rulebook.kind_of("story", "animation", "hinglish", "horror"))
    everywhere = rulebook.settings()
    assert all(horror[k] == v for k, v in rulebook.settings(kind=horror["reel_kind"]).items())
    assert set(everywhere) >= set(current)


def test_every_slot_has_a_section_and_every_section_a_slot():
    slots = set()
    for f in (ROOT / "prompts").glob("*.md"):
        slots |= set(rulebook.SLOT.findall(f.read_text(encoding="utf-8")))
    # the mechanic sections are filled by code (common.mechanic_text) for the story's mechanic, not by a slot; the touches
    # section by s5_plan (`{{touches}}`, only while touches are on)
    coded = lambda book: {s for s in book["sections"] if s.endswith((".mechanic", ".touches"))}
    assert slots == set(rulebook.draft()["sections"]) - coded(rulebook.draft())            # the prompts follow the draft
    assert set(rulebook.current()["sections"]) - coded(rulebook.current()) <= slots           # and still hold every published section


def test_v1_rules_are_well_formed(v1):
    rulebook.validate(v1)
    ids = [r["id"] for r in v1["rules"]]
    assert len(ids) == len(set(ids))
    steps = {s for r in v1["rules"] for s in rulebook.steps_of(r, v1)}
    assert steps == set(rulebook.STEPS) - {"cast"}               # every step of the time is steered by some rule
    assert all(r["history"] and r["history"][0]["version"] == 1 for r in v1["rules"])


def test_every_step_has_rules_in_the_draft():
    book = rulebook.draft()
    assert {s for r in rulebook.active(book) for s in rulebook.steps_of(r, book)} == set(rulebook.STEPS)


# ------------------------------------------------------------------------------------------ drafts and publishing

@pytest.fixture()
def book_dir(tmp_path, monkeypatch):
    folder = tmp_path / "rulebook"
    folder.mkdir()
    for f in rulebook.FOLDER.glob("v*.json"):
        shutil.copy(f, folder / f.name)
    monkeypatch.setattr(rulebook, "FOLDER", folder)
    return folder


def test_publishing_a_draft_changes_the_prompt_the_settings_and_the_checks(book_dir, monkeypatch):
    d = rulebook.draft()
    latest = rulebook.version()
    assert d["version"] == latest and d["note"] == "" and "published_at" not in d
    proof = rulebook.rule(d, "script.proof-early")
    proof["placements"][0]["text"] = "- **Proof within 3 seconds.** Show it at once."
    proof["settings"][0]["value"] = 8
    rulebook.rule(d, "script.no-cta")["status"] = "retired"
    rulebook.rule(d, "retention.r6")["check"]["params"]["max_s"] = 99
    rulebook.save_draft(d)
    assert set(rulebook.changed(rulebook.draft(), rulebook.published(latest))) == {
        "script.proof-early", "script.no-cta", "retention.r6"}

    book = rulebook.publish("faster proof")
    assert book["version"] == latest + 1 and rulebook.version() == latest + 1
    assert rulebook.versions()[0]["note"] == "faster proof"
    assert rulebook.draft()["version"] == latest + 1 and rulebook.changed(rulebook.draft(), book) == []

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


# ------------------------------------------------------------------------------------------ rules by kind of reel

STORY = {"format": "story", "production": "animation", "language": "hinglish", "genre": None, "writer": "room", "goal": "story"}
LIST_EN = {"format": "list", "production": "animation", "language": "english", "genre": None, "writer": "room", "goal": "story"}


def tagged(book: dict, rid: str, **kinds) -> dict:
    rulebook.rule(book, rid)["kinds"] = kinds
    return book


def test_a_rule_without_kinds_applies_to_every_reel(v1):
    r = rulebook.rule(v1, "script.proof-early")
    assert rulebook.applies(r, STORY) and rulebook.applies(r, LIST_EN) and rulebook.applies(r, None)
    assert rulebook.specificity(r) == 0


def test_a_tagged_rule_applies_only_to_its_kind(v1):
    b = tagged(copy.deepcopy(v1), "script.adapt-freely", format=["story"])
    r = rulebook.rule(b, "script.adapt-freely")
    assert rulebook.applies(r, STORY) and not rulebook.applies(r, LIST_EN) and rulebook.applies(r, None)
    assert "**Adapt freely.**" in rulebook.section_text(b, "s0_script.adapt-and-share", STORY)
    assert "**Adapt freely.**" not in rulebook.section_text(b, "s0_script.adapt-and-share", LIST_EN)
    b = tagged(b, "script.adapt-freely", format=["story", "list"], language=["hindi"])
    assert not rulebook.applies(rulebook.rule(b, "script.adapt-freely"), LIST_EN)   # every part must match


def test_the_more_specific_number_wins(v1):
    b = copy.deepcopy(v1)
    b["rules"].append({"id": "script.list-length", "title": "Lists are shorter", "source": "creator", "evidence": "",
                       "kinds": {"format": ["list"]}, "status": "active", "placements": [], "check": None,
                       "history": [], "settings": [{"key": "part_seconds", "value": 30, "step": "script",
                                                    "label": "", "unit": "s"}]})
    rulebook.validate(b)
    assert rulebook.settings(b, LIST_EN)["part_seconds"] == 30
    assert rulebook.settings(b, STORY)["part_seconds"] == 40


def test_retention_checks_follow_the_kind(v1):
    b = tagged(copy.deepcopy(v1), "retention.r3", format=["story"])
    assert "R3" in {r["id"] for r in rulebook.retention(b, STORY)["rules"]}
    assert "R3" not in {r["id"] for r in rulebook.retention(b, LIST_EN)["rules"]}


def test_unknown_kind_values_are_refused(v1):
    with pytest.raises(ValueError):
        rulebook.validate(tagged(copy.deepcopy(v1), "script.no-cta", format=["podcast"]))
    with pytest.raises(ValueError):
        rulebook.validate(tagged(copy.deepcopy(v1), "script.no-cta", mood=["dark"]))


def test_kind_of_falls_back_to_what_reelgen_makes_today():
    assert rulebook.kind_of(None, None, None) == STORY
    assert rulebook.kind_of("list", "animation", "english") == LIST_EN
    assert rulebook.kind_of("podcast", "radio", "french") == STORY


def test_a_story_config_carries_its_kind_and_the_prompt_follows_it(book_dir):
    d = rulebook.draft()
    rulebook.save_draft(tagged(d, "script.no-cta", format=["story"]))
    rulebook.publish("no-cta only for stories")
    cfg = rulebook.for_kind(config.load_config(), LIST_EN)
    assert cfg["reel_kind"] == LIST_EN
    llm = object.__new__(LLM)
    llm.cfg = cfg
    assert "**No CTA.**" not in llm.render_prompt("s0_script", _vars("s0_script"))
    llm.cfg = rulebook.for_kind(cfg, STORY)
    assert "**No CTA.**" in llm.render_prompt("s0_script", _vars("s0_script"))


def test_the_command_line_uses_the_config_kind():
    cfg = config.load_config()
    assert cfg["reel_kind"] == {k: v for k, v in STORY.items() if k not in ("genre", "writer", "goal")}   # config.yaml names no genre or writer
