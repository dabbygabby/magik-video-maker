"""Five hooks per part in the studio: writing (punch_up), choosing the main one, editing one."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from reelgen import scriptgen
from reelgen.llm import LLM
from reelgen.studio import server, stories, story_hooks
from reelgen.studio.schemas import HookOpeningLine, HookVariantEdit
from tests.test_hooks import _five, _ln
from tests.test_hooks import _script as _bare_script
from tests.test_studio_stories import BIBLE, env, new_story  # noqa: F401  (fixture re-used)

def _script():
    script = {"title": "T", "logline": "l", **_bare_script()}
    script["parts"][0].update(cliffhanger="c", send_to="x", send_reason="funny")
    for sc in script["parts"][0]["scenes"]:
        sc.update(transition_in="cut", ambience="a")
    return script


CFG = {"model_compose": "m"}


@pytest.fixture()
def story(env):  # noqa: F811
    s = new_story()
    raw = stories.load_raw(s.id)
    folder = stories.story_dir(s.id)
    stories.write_json(stories.abs_path(raw["bible"]), BIBLE)
    stories.write_json(folder / "script_before_hooks.json", _script())
    hooks = _five(main=1)
    for h in hooks["parts"]:
        h["claude_main"] = 1
    scriptgen.write_hooks(folder, _script(), hooks, [], {})
    for name in stories.STEPS[1:]:
        raw["steps"][name]["status"] = "approved"
    stories.save_raw(raw)
    return s.id


def _hooks_file(story_id):
    return json.loads((stories.story_dir(story_id) / "hooks.json").read_text())


def test_punch_up_writes_five_and_copies_the_main(env, monkeypatch):  # noqa: F811
    work = env / "work"
    (work / "st").mkdir()
    (work / "st" / "script.json").write_text(json.dumps(_script()))
    (work / "bible.json").write_text(json.dumps(BIBLE))
    monkeypatch.setattr(LLM, "ask", lambda self, name, variables, **kw: _five(main=3, **{"surprise": {"hook_text": "LOGIN KA JHATKA"}}))
    scriptgen.punch_up("st", work / "bible.json", CFG)
    hooks = _hooks_file("st")["parts"][0]
    assert len(hooks["variants"]) == 5 and hooks["main"] == 3 and hooks["claude_main"] == 3
    assert hooks["hook_text"] == "LOGIN KA JHATKA" == hooks["variants"][3]["hook_text"]
    script = json.loads((work / "st" / "script.json").read_text())
    assert script["parts"][0]["hook_text"] == "LOGIN KA JHATKA" and script["parts"][0]["cta_text"] == "BHEJO US DOST KO"


def test_view_lists_five_with_claudes_pick(story):
    part = story_hooks.hooks_view(story).parts[0]
    assert part.main == 1 and part.claude_main == 1
    assert [v.angle for v in part.variants] == ["pain", "number", "question", "surprise", "claim"]
    assert part.variants[0].opening[0].hinglish.startswith("PDF padhne")


def test_set_main_reapplies_and_marks_later_steps_stale(story):
    # make variant 2 different, then choose it
    h = _hooks_file(story)
    h["parts"][0]["variants"][2]["hook_text"] = "LOGIN KYUN MAANGA?!"
    stories.write_json(stories.story_dir(story) / "hooks.json", h)
    view = story_hooks.set_main(story, 1, 2)
    assert view.parts[0].main == 2 and view.parts[0].claude_main == 1
    top = _hooks_file(story)["parts"][0]
    assert top["main"] == 2 and top["hook_text"] == "LOGIN KYUN MAANGA?!"
    script = json.loads((stories.story_dir(story) / "script.json").read_text())
    assert script["parts"][0]["hook_text"] == "LOGIN KYUN MAANGA?!"
    steps = stories.load_raw(story)["steps"]
    assert steps["hooks"]["status"] == "approved"
    assert all(steps[n]["status"] == "stale" for n in stories.STEPS[stories.STEPS.index("hooks") + 1:] if n in steps and n != "outline")
    with pytest.raises(ValueError):
        story_hooks.set_main(story, 1, 5)
    with pytest.raises(KeyError):
        story_hooks.set_main(story, 9, 0)


def test_edit_variant_validates_and_saves(story):
    bad = HookVariantEdit(hook_text="LOGIN KYUN")   # a card needs 3-7 words (a must rule)
    with pytest.raises(ValueError, match=r"hook_text must be 3-7 words"):
        story_hooks.edit_variant(story, 1, 3, bad)
    assert _hooks_file(story)["parts"][0]["variants"][3]["hook_text"] == "PDF KE LIYE LOGIN?!"   # nothing saved
    story_hooks.edit_variant(story, 1, 3, HookVariantEdit(hook_text="BAHUT SAARE APPS FREE"))   # a should rule: advice only
    assert story_hooks.hooks_view(story).parts[0].variants[3].advice   # not the main: saved only
    top = _hooks_file(story)["parts"][0]
    assert top["variants"][3]["hook_text"] == "BAHUT SAARE APPS FREE" and top["hook_text"] == "PDF KE LIYE LOGIN?!"
    assert stories.load_raw(story)["steps"]["voices"]["status"] == "approved"
    # the main one: top-level fields follow, later steps go stale
    story_hooks.edit_variant(story, 1, 1, HookVariantEdit(opening=[HookOpeningLine(hinglish="Login maanga PDF ke liye yaar")]))
    top = _hooks_file(story)["parts"][0]
    assert top["opening"][0]["hinglish"] == "Login maanga PDF ke liye yaar" == top["variants"][1]["opening"][0]["hinglish"]
    assert top["opening"][0]["devanagari"]                                  # kept from the old line
    assert stories.load_raw(story)["steps"]["voices"]["status"] == "stale"


def test_old_hooks_json_still_shows_one_hook(story):
    old = {"parts": [{"part": 1, "replace_first": 1, "opening": [_ln("PDF padhne ke liye login maanga yaar")],
                      "hook_text": "PDF KE LIYE LOGIN?!", "cta": _ln("Ye video us dost ko bhejo jo roz yehi jhelta hai"),
                      "cta_kind": "send", "cta_text": "BHEJO US DOST KO", "why": "w"}]}
    stories.write_json(stories.story_dir(story) / "hooks.json", old)
    view = story_hooks.hooks_view(story)
    assert len(view.parts[0].variants) == 1 and view.parts[0].main == 0
    story_hooks.set_main(story, 1, 0)   # nothing to change, nothing breaks


def test_routes(story):
    c = TestClient(server.app)
    assert len(c.get(f"/api/stories/{story}/hooks").json()["parts"][0]["variants"]) == 5
    r = c.put(f"/api/stories/{story}/hooks/1/main", json={"index": 4})
    assert r.status_code == 200 and r.json()["parts"][0]["main"] == 4
    r = c.put(f"/api/stories/{story}/hooks/1/variants/0", json={"hook_text": "LOGIN KYUN"})
    assert r.status_code == 400 and "3-7 words" in r.json()["detail"]
