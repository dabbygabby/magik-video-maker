"""The studio's Rules API (decision 0022): edit the draft, add, retire and restore rules, discard, publish, and show a
step's prompt filled with the draft (no network, no Claude)."""
from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from reelgen import rulebook
from reelgen.studio import server


@pytest.fixture()
def client(tmp_path, monkeypatch):
    folder = tmp_path / "rulebook"
    folder.mkdir()
    for f in rulebook.FOLDER.glob("v*.json"):
        shutil.copy(f, folder / f.name)
    monkeypatch.setattr(rulebook, "FOLDER", folder)
    return TestClient(server.app)


def rule(view: dict, rid: str) -> dict:
    return next(r for r in view["rules"] if r["id"] == rid)


def body(r: dict) -> dict:
    return {k: v for k, v in r.items() if k not in ("steps", "state")}


def test_view_lists_every_rule_with_its_steps(client):
    v = client.get("/api/rules").json()
    latest = rulebook.version()
    assert v["published_version"] == latest and v["draft_version"] == latest and v["changed"] == []
    assert len(v["rules"]) == len(rulebook.current()["rules"])
    assert rule(v, "script.word-budget")["steps"] == ["script"] and rule(v, "script.word-budget")["state"] == ""
    assert v["steps"] == list(rulebook.STEPS) and v["versions"][0]["version"] == latest
    assert v["sections"]["s0_script.structure"]["step"] == "script"


def _prompt(data: dict, name: str) -> str:
    """One prompt of a step by name (the script step now holds the classic writer's and the writers' room's)."""
    return next(x["text"] for x in data["prompts"] if x["name"] == name)


def test_editing_a_rule_changes_the_draft_and_its_prompt(client):
    r = body(rule(client.get("/api/rules").json(), "script.proof-early"))
    r["placements"][0]["text"] = "- **Proof at once.** No waiting."
    r["settings"][0]["value"] = 8
    v = client.put("/api/rules/script.proof-early", json=r).json()
    assert v["changed"] == ["script.proof-early"] and rule(v, "script.proof-early")["state"] == "edited"
    text = _prompt(client.get("/api/rules/prompt/script").json(), "s0_script")
    assert "Proof at once." in text and "{{transcript}}" in text            # variables stay for the step to fill
    assert rulebook.settings(rulebook.current())["proof_by_words"] == 20      # not published yet (v6: 20)
    assert client.put("/api/rules/script.no-cta", json=r).status_code == 400  # the id can't change
    r["placements"][0]["section"] = "nowhere"
    assert client.put("/api/rules/script.proof-early", json=r).status_code == 400


def test_adding_retiring_and_restoring(client):
    new = {"id": "script.say-the-number", "title": "Say the number", "source": "creator", "evidence": "",
           "kinds": {}, "status": "active", "settings": [], "check": None, "history": [],
           "placements": [{"section": "s0_script.structure", "order": 1000, "text": "- Say the number."}]}
    v = client.post("/api/rules", json=new).json()
    assert rule(v, "script.say-the-number")["state"] == "new"
    assert client.post("/api/rules", json=new).status_code == 409
    v = client.delete("/api/rules/script.say-the-number").json()               # only in the draft: removed
    assert not any(r["id"] == "script.say-the-number" for r in v["rules"])
    v = client.delete("/api/rules/script.no-cta").json()                       # published: retired
    assert rule(v, "script.no-cta")["state"] == "retired" and "**No CTA.**" not in \
        client.get("/api/rules/prompt/script").json()["prompts"][0]["text"]
    v = client.post("/api/rules/script.no-cta/restore").json()
    assert rule(v, "script.no-cta")["state"] == "" and v["changed"] == []
    assert client.delete("/api/rules/script.nope").status_code == 404


def test_publish_and_discard(client):
    assert client.post("/api/rules/publish", json={"note": ""}).status_code == 400   # nothing changed
    r = body(rule(client.get("/api/rules").json(), "voices.pace-and-pauses"))
    r["settings"][0]["value"] = 1.2
    client.put("/api/rules/voices.pace-and-pauses", json=r)
    nxt = rulebook.version() + 1
    v = client.post("/api/rules/publish", json={"note": "a bit faster"}).json()
    assert v["published_version"] == nxt and v["changed"] == [] and v["versions"][0]["note"] == "a bit faster"
    hist = rule(v, "voices.pace-and-pauses")["history"]
    assert hist[-1]["version"] == nxt and hist[-1]["change"] == "Edited: a bit faster"
    assert rulebook.settings(rulebook.current())["voice_tempo"] == 1.2

    r["settings"][0]["value"] = 1.5
    client.put("/api/rules/voices.pace-and-pauses", json=r)
    v = client.post("/api/rules/discard").json()
    assert v["changed"] == [] and rule(v, "voices.pace-and-pauses")["settings"][0]["value"] == 1.2


def test_a_step_without_prompts_and_an_unknown_step(client):
    assert client.get("/api/rules/prompt/voices").json() == {"step": "voices", "prompts": []}
    assert client.get("/api/rules/prompt/nope").status_code == 404


def test_tagging_a_rule_and_showing_the_prompt_for_a_kind(client):
    r = body(rule(client.get("/api/rules").json(), "script.no-cta"))
    r["kinds"] = {"format": ["story"]}
    v = client.put("/api/rules/script.no-cta", json=r).json()
    assert rule(v, "script.no-cta")["kinds"] == {"format": ["story"]} and v["kind_values"]["format"][0] == "list"
    as_list = _prompt(client.get("/api/rules/prompt/script", params={"format": "list"}).json(), "s0_script")
    as_story = _prompt(client.get("/api/rules/prompt/script", params={"format": "story"}).json(), "s0_script")
    assert "**No CTA.**" not in as_list and "**No CTA.**" in as_story
    assert client.get("/api/rules/prompt/script", params={"format": "podcast"}).status_code == 400
    r["kinds"] = {"format": ["podcast"]}
    assert client.put("/api/rules/script.no-cta", json=r).status_code == 400
