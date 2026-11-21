"""The studio's redo-with-a-note: the note, and the previous version when there is one, are appended to the prompt."""
from __future__ import annotations

import json

import pytest

from reelgen import llm as llm_mod
from reelgen.llm import LLM


@pytest.fixture()
def fake_llm(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(llm_mod, "load_env", lambda: None)
    monkeypatch.setattr(llm_mod, "backends", lambda cfg: ["api"])
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    sent: list[str] = []

    def call(self, model, effort, schema, max_tokens, system, content, rec):
        sent.append(content[-1]["text"])
        return {"text": json.dumps({"ok": True}), "served_by": "fake", "stop_reason": "end_turn", "usage": {},
                "request_id": None}

    monkeypatch.setattr(LLM, "_call", call)
    monkeypatch.setattr(LLM, "render_prompt", lambda self, name, v: "BASE")
    return LLM({"model_default": "m"}, tmp_path), sent


def test_note_alone(fake_llm):
    llm, sent = fake_llm
    llm.ask("x", {}, schema={"type": "object"}, note="  make it shorter ")
    assert sent[0].startswith("BASE") and "make it shorter" in sent[0] and "## The previous version" not in sent[0]


def test_note_with_previous_version(fake_llm):
    llm, sent = fake_llm
    llm.ask("x", {}, schema={"type": "object"}, note="rename Ravi", previous={"name": "Ravi", "city": "लखनऊ"})
    text = sent[0]
    assert "## The previous version" in text and '"city": "लखनऊ"' in text and "rename Ravi" in text
    assert text.index("## The previous version") < text.index("rename Ravi")


def test_previous_ignored_without_note(fake_llm):
    llm, sent = fake_llm
    llm.ask("x", {}, schema={"type": "object"}, previous={"a": 1})
    assert sent[0] == "BASE"
