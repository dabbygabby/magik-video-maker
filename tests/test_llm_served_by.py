"""The logged model is the one that wrote the most, not the first key the CLI listed (a haiku helper came first)."""
from __future__ import annotations

from reelgen.llm import main_model


def test_most_output_tokens_wins():
    mu = {"haiku": {"outputTokens": 12}, "opus": {"outputTokens": 900}}
    assert main_model(mu, "req") == "opus"


def test_snake_case_keys():
    mu = {"haiku": {"output_tokens": 5}, "opus": {"output_tokens": 50}}
    assert main_model(mu, "req") == "opus"


def test_falls_back_to_requested():
    assert main_model({}, "req") == "req"
    assert main_model(None, "req") == "req"
    assert main_model({"a": {"inputTokens": 3}, "b": "x"}, "req") == "req"
    assert main_model({"a": {"outputTokens": 0}}, "req") == "req"
