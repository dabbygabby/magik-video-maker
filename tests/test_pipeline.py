import shutil
import types

import pytest

from reelgen.job import WORK, Job, StageError
from reelgen.pipeline import run_pipeline


@pytest.fixture
def job():
    d = WORK / "pytest-pipeline"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    yield Job(id="pytest-pipeline")
    shutil.rmtree(d, ignore_errors=True)


def make_mods(counts, skip_write=None):
    mods = {}
    for name in ("select", "audio", "words"):
        def run(job, cfg, name=name):
            counts[name] = counts.get(name, 0) + 1
            if name != skip_write:
                job.path(f"{name}.json").write_text("{}")
        mods[name] = types.SimpleNamespace(NAME=name, OUTPUTS=[f"{name}.json"], run=run)
    return mods


def statuses(res):
    return {n: s for n, s, _ in res}


def test_run_skip_and_from_stage(job):
    counts = {}
    mods = make_mods(counts)
    assert set(statuses(run_pipeline(job, {}, modules=mods)).values()) == {"ran"}
    assert set(statuses(run_pipeline(job, {}, modules=mods)).values()) == {"skipped"}
    r = statuses(run_pipeline(job, {}, from_stage="audio", modules=mods))
    assert r == {"select": "skipped", "audio": "ran", "words": "ran"}
    assert counts == {"select": 1, "audio": 2, "words": 2}


def test_missing_output_forces_downstream(job):
    counts = {}
    mods = make_mods(counts)
    run_pipeline(job, {}, modules=mods)
    job.path("select.json").unlink()
    r = statuses(run_pipeline(job, {}, modules=mods))
    assert set(r.values()) == {"ran"}


def test_stage_writes_nothing(job):
    with pytest.raises(StageError, match="didn't write"):
        run_pipeline(job, {}, modules=make_mods({}, skip_write="select"))


def test_bad_from_stage(job):
    mods = make_mods({})
    with pytest.raises(StageError, match="valid stages"):
        run_pipeline(job, {}, from_stage="nope", modules=mods)
    with pytest.raises(StageError, match="isn't built yet"):
        run_pipeline(job, {}, from_stage="bible", modules=mods)
