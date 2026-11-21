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
