"""Keep tests hermetic: the real .env's Claude token and REELGEN_LLM_MODE must not leak into them."""
import os

import pytest


@pytest.fixture(autouse=True)
def _no_real_claude_session(monkeypatch):
    import reelgen.llm as llm_mod
    monkeypatch.delenv("REELGEN_LLM_MODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setattr(llm_mod, "_dotenv_token", lambda: os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or None)


@pytest.fixture(autouse=True)
def _no_automatic_rule_proposals(monkeypatch):
    """GET /api/rules starts a proposals run after a reel-study research pass; never from a test."""
    from reelgen.studio import proposals
    monkeypatch.setattr(proposals, "AUTO", False)


@pytest.fixture(autouse=True)
def _no_real_study_sound(monkeypatch, tmp_path_factory):
    """The reel study's measured sound (examples/reel-study/runs/*/sound_design.json) would give every test story a
    reference to match (decision 0036); tests that want one build their own."""
    from reelgen import sound_profile
    empty = tmp_path_factory.mktemp("no-study")
    monkeypatch.setattr(sound_profile, "STUDY_RUNS", empty / "runs")
    monkeypatch.setattr(sound_profile, "STUDY_JOBS", empty / "jobs")


@pytest.fixture(autouse=True)
def _own_sound_cache(monkeypatch, tmp_path_factory):
    """Freesound answers and files are cached once per machine; a test must never read or fill the real cache."""
    monkeypatch.setenv("REELGEN_SOUND_CACHE", str(tmp_path_factory.mktemp("sound-cache")))
