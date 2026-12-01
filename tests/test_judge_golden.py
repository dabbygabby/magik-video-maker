"""The judge must ask exactly what the 1 Dec 2026 judge asked. Its clips are other people's words, so they are not in git:
these run only on a machine that has the imported judge, and (for the prompts) its original logs."""
import json
import os
import re
from pathlib import Path

import pytest

from reelgen.judge import core, engine, store

JID = "founder-talks"
here = pytest.mark.skipif(not (store.LOCAL / JID / "texts.json").is_file(), reason="the founders' clips are not here")
LOGS = Path(os.environ.get("JUDGE_GOLDEN_LOGS", "/nonexistent"))
IMPORTED = re.compile(r"^(screen_6|confirm_7|second_8)\d{4}$")


def _runs():
    return [r for r in map(store.read, store.run_files(JID)) if IMPORTED.match(r["run"])]


@here
def test_calibration_and_bar_come_out_the_same():
    cal = engine.calibration(JID)["models"]["claude-opus-5-5"]["report"]
    assert (cal["holdout"], cal["unrecognised"]) == (0.741, 0.785)
    assert cal["top"]["n"] == 6 and round(cal["top"]["auc"], 2) == 0.25
    assert engine.bar(JID)["lines"] == {"claude-opus-5-5": 68, "claude-sonnet-5-5": 62}


@here
def test_every_imported_run_is_whole():
    assert sum(len(x) for r in _runs() for x in r["answers"].values()) == 420
    got = {(r["run"], x["name"]): (x["mean"], x["passed"]) for r in _runs() for x in engine.result(JID, r)["rows"]}
    assert got["confirm_70404", "WITNESS_F"] == (74.5, True)
    assert got["confirm_70303", "CEO7"] == (69.9, True)
    assert got["confirm_70101", "KEYMAN_F"] == (64.4, False)


@here
@pytest.mark.skipif(not LOGS.is_dir(), reason="set JUDGE_GOLDEN_LOGS to the original judge10/llm folder")
def test_every_prompt_is_rebuilt_byte_for_byte():
    from reelgen.config import ROOT
    items, spec, n = store.items(JID), store.load(JID), 0
    tmpl = (ROOT / "prompts" / "judge_clips.md").read_text(encoding="utf-8")
    for r in _runs():
        for nm, text in r["words"].items():
            for j in range(r["n"]):
                f = sorted((LOGS / f"o_{nm}_{r['seed']}_{j}").glob("*.json"))[0]
                d = json.loads(f.read_text(encoding="utf-8"))
                batch, pos = core.jury(items, text, r["seed"], nm, j, legacy=True)
                ours = tmpl
                for k, v in core.variables(spec, batch).items():
                    ours = ours.replace("{{" + k + "}}", v)
                assert ours == d["prompt"], (nm, r["seed"], j)
                assert core.schema() == d["schema"]
                res = json.loads(d["response_text"])["clips"]
                me = next(x for x in res if x["id"] == f"K{pos + 1}")
                assert me["hit"] == r["answers"][nm][j]["hit"]
                n += 1
    assert n == 420
