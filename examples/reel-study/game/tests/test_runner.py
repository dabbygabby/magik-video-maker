import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import claude_call  # noqa: E402
import jev_judge  # noqa: E402
import runner as R  # noqa: E402

P0 = ["zeta0a", "zeta0b"]      # words of piece 0 (0-3 s): only the hook round may not see them... and only it saw them
P1 = ["omega1a", "omega1b"]    # words of piece 1 (3 s to the end): round 1 predicts them


# ---------------------------------------------------------------- fixtures

@pytest.fixture
def env(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg is not installed")
    (tmp_path / "input").mkdir()
    video = tmp_path / "input" / "upload-1.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x112:d=5.2",
                    "-f", "lavfi", "-i", "anullsrc", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(video)], check=True)
    rulebook = tmp_path / "rulebook.json"
    rulebook.write_text(json.dumps({"version": 1, "entries": [
        {"id": f"E0{i}", "statement": f"Belief number {i}."} for i in (1, 2, 3)]}))

    def fake_breakdown(vid, out_dir):
        bd = Path(out_dir) / "slug"
        (bd / "frames").mkdir(parents=True)
        from PIL import Image
        Image.new("RGB", (16, 28), (120, 120, 120)).save(bd / "tiny.jpg")
        frames = []
        for t in range(6):
            shutil.copyfile(bd / "tiny.jpg", bd / "frames" / f"frame_{t:03d}s.jpg")
            frames.append({"t": t, "file": f"frames/frame_{t:03d}s.jpg"})
        (bd / "frames" / "index.json").write_text(json.dumps(frames))
        import wave
        with wave.open(str(bd / "audio.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\x00\x01" * 16000)
        words = [{"w": P0[0], "start": 0.5, "end": 0.9}, {"w": P0[1], "start": 1.5, "end": 1.9},
                 {"w": P1[0], "start": 3.5, "end": 3.9}, {"w": P1[1], "start": 4.5, "end": 4.9}]
        (bd / "transcript.json").write_text(json.dumps({"source": "upload-1.mp4", "duration": 5.2,
                                                        "words": words}))
        return bd

    monkeypatch.setattr(R, "ROOT", tmp_path)
    monkeypatch.setattr(R, "run_breakdown", fake_breakdown)
    monkeypatch.setattr(R.db, "sync", lambda *a, **k: {})
    return {"root": tmp_path, "video": video, "jobs": tmp_path / "jobs", "runs": tmp_path / "runs",
            "rulebook": rulebook}


class FakeJev:
    def __init__(self, fail_first=False):
        self.calls = 0
        self.fail_first = fail_first
        self.failed = False

    def __call__(self, round_dir, hook, ended, out_dir):
        if self.fail_first and not self.failed:
            self.failed = True
            raise jev_judge.JevError("boom")
        self.calls += 1
        out_dir = Path(out_dir)
        item = {"job": 2.0, "shape": 2.0, "picture": 2.0, "topic": 2.0}
        v1 = {"actual": {"job": "list_item", "summary": "s"}, "both_missed": [], "only_A_got": [], "only_B_got": []}
        for letter in ("A", "B"):
            g = json.loads((out_dir / f"guess_{letter}.json").read_text())
            v1[letter] = [{**item, "ends_right": c["ends"] == ended, "note": "Jev"} for c in g["candidates"]]
        (out_dir / "verdict_1.json").write_text(json.dumps(v1))
        claims = json.loads((out_dir / "claims.json").read_text()).get("claims", [])
        out = []
        for i, c in enumerate(claims):
            if i == 0:
                pt, po, pi = {"yes": 0.95, "no": 0.05, "cannot_tell": 0.0}, 0.9, 0.05
            else:
                pt, po, pi = {"yes": 0.55, "no": 0.40, "cannot_tell": 0.05}, 0.9, 0.05
            out.append({"id": c["id"], "inverted": False, "came_true": "yes", "twin_had_it": True,
                        "why": "Jev says so", "p_true": pt, "p_other": po, "p_inverted": pi})
        (out_dir / "verdict_2.json").write_text(json.dumps({"claims": out}))
        return {"round_dir": str(round_dir), "usage_tokens": 1000, "model": "jev-test", "requests": 2}


class Fake:
    def __init__(self):
        self.calls = []        # (schema, prompt text)

    def __call__(self, blocks, schema):
        text = "\n\n".join(b["text"] for b in blocks if b["type"] == "text")
        self.calls.append((schema, text))
        props = schema["properties"]
        if "candidates" in props:
            rules = props["rules_used"]
            used = []
            if rules["maxItems"] != 0:
                enum = rules["items"]["properties"]["id"]["enum"]
                used = [{"id": enum[i], "claim": f"claim text {i}", "follows": True} for i in (0, 1)]
            data = {"candidates": [{"confidence": 100, "said": "something said", "job": "hook", "job_note": "n",
                                    "shown": "a face", "on_screen_text": "", "change": "none", "ends": False}],
                    "reasoning": "because", "rules_used": used, "files_opened": ["seen.md"]}
        elif "subject" in props:
            data = {"subject": "a thing", "format": "talk", "length_seconds": 5.2, "on_screen": "a person",
                    "delivers": ["one", "two"], "ending": "it stops"}
        elif "A" in props:
            raise AssertionError("Opus must not score rounds any more")
        elif "claims" in props:
            ids = props["claims"]["items"]["properties"]["id"]["enum"]
            data = {"claims": [{"id": i, "inverted": False, "came_true": "no", "twin_had_it": False, "why": "w"}
                               for i in ids]}
        elif "proposals" in props:
            data = {"proposals": [{"statement": "After the opening a number appears.", "applies_to": "all",
                                   "source": "round 1"}]}
        else:
            raise AssertionError("unknown schema")
        return {"data": data, "seconds": 0.1, "model": "fake", "cost_usd": 0.01, "usage": None}

    def prompts(self, marker):
        return [t for _, t in self.calls if marker in t]


def play(env, monkeypatch, fake, job_id=None, jev=None):
    monkeypatch.setattr(R, "CALL", fake)
    monkeypatch.setattr(R, "JEV", jev or FakeJev())
    if job_id is None:
        job_id = R.new_job(env["video"], "my reel.mp4", {"creator": "C", "views": 1000, "format": "list"},
                           jobs=env["jobs"])["id"]
    return job_id


def run(env, job_id):
    return R.run_job(job_id, jobs=env["jobs"], runs=env["runs"], rulebook=env["rulebook"])


# ---------------------------------------------------------------- tests

def test_estimate():
    assert R.estimate(45.0)["rounds"] == 14 and R.estimate(45.0)["calls"] == 48
    assert R.estimate(45.0)["jev_requests"] == 30
    assert R.estimate(17.39)["rounds"] == 5 and R.estimate(17.39)["calls"] == 21
    assert R.estimate(18.4)["rounds"] == 5


def test_full_run(env, monkeypatch):
    fake = Fake()
    job_id = play(env, monkeypatch, fake)
    created = json.loads((env["jobs"] / job_id / "job.json").read_text())
    assert created["status"] == "ready" and created["video"]["file"] == "input/upload-1.mp4"
    assert abs(created["video"]["duration"] - 5.2) < 0.3
    job = run(env, job_id)
    assert job["status"] == "done" and job["pid"] is None and job["error"] is None
    assert [s["status"] for s in job["stages"]] == ["done"] * 13
    assert [s["key"] for s in job["stages"]][-7:] == ["judges", "anatomy", "media", "advice", "score", "propose", "research"]
    assert all(s["done"] == s["total"] for s in job["stages"])
    assert len(job["rounds"]) == 2 and job["rounds"][0]["hook"]
    assert all(r["judge"] == "done" and r["book"] == "done" and r["twin"] == "done" for r in job["rounds"])
    assert all(r["book_total"] == 8.0 and r["twin_total"] == 8.0 and r["lead"] == 0.0 for r in job["rounds"])
    assert job["rounds"][1]["actual_said"] == " ".join(P1)
    assert job["jev_requests"] > 0 and job["jev_tokens"] > 0 and job["jev_cost_usd"] > 0
    for r in job["rounds"]:
        v2 = json.loads((env["runs"] / job["reel"] / "rounds" / f"round_{r['round']}" / "judge"
                         / "verdict_2.json").read_text())
        assert v2["rechecked"] is True and len(v2["claims"]) == 2
        assert v2["claims"][0]["judged_by"] == "jev" and v2["claims"][1]["judged_by"] == "opus"
        assert v2["rechecked_ids"] == [v2["claims"][1]["id"]]
        assert v2["claims"][1]["why"].startswith("Opus (Jev was unsure: Jev says so): ")
        claims = json.loads((env["runs"] / job["reel"] / "rounds" / f"round_{r['round']}" / "judge"
                             / "claims.json").read_text())["claims"]
        sure_text = claims[0]["claim"]
        rechecks = [t for t in fake.prompts("## The claims\n") if claims[1]["claim"] in t]
        assert rechecks and not any(sure_text in t for t in rechecks)
    rechecks = fake.prompts("## The claims\n")
    assert len(rechecks) == 2
    assert all(t.count('"id"') == 1 for t in rechecks)
    proposer = fake.prompts("## The rounds\n")
    assert len(proposer) == 1 and "Really said:" in proposer[0] and "### The opening" in proposer[0]
    assert job["calls_made"] == len(fake.calls)
    assert abs(job["cost_usd"] - 0.01 * len(fake.calls)) < 1e-9
    assert len(list((env["jobs"] / job_id / "calls").glob("*.json"))) == len(fake.calls)
    assert job["result"]["new_entries"] and job["result"]["lead"] == 0.0
    # the saved job.json is the one returned
    assert json.loads((env["jobs"] / job_id / "job.json").read_text())["status"] == "done"

    book = json.loads(env["rulebook"].read_text())
    assert any(r["id"] == job["reel"] for r in book["reels"])
    born = [e for e in book["entries"] if e.get("born_from") == job["reel"]]
    assert len(born) == 1 and born[0]["id"] == job["result"]["new_entries"][0]["id"]
    assert (env["root"] / "RULEBOOK.md").exists()

    run_dir = env["runs"] / job["reel"]
    assert os.access(run_dir / "vault", os.R_OK | os.X_OK) and sorted((run_dir / "vault").iterdir())
    assert not json.loads((run_dir / "seal.json").read_text())["sealed"]
    for t in (run_dir / "tables").iterdir():
        meta = json.loads((t / "table.json").read_text())
        if meta["guesser"] != "briefer":
            assert (t / "guess.json").exists() and (t / "audit.json").exists()

    # fair play: what each prompt may and may not contain
    r1 = fake.prompts("## What you have seen")
    assert len(r1) == 2 and all(P1[0] not in t and P1[1] not in t and P0[0] in t for t in r1)
    hooks = fake.prompts("## The notes\n")
    assert len(hooks) == 2
    briefer = fake.prompts("## The words after the opening")
    assert len(briefer) == 1 and P1[0] in briefer[0]
    for t in hooks + briefer:
        assert P0[0] not in t and P0[1] not in t
    # the rulebook goes to the book guesser only; BOOK ONLY paragraphs follow it
    assert sum("## The rulebook" in t for t in r1 + hooks) == 2
    assert not any("BOOK ONLY" in t or "ROUND ONLY" in t or "HOOK ONLY" in t for _, t in fake.calls)


def test_resume_after_failure(env, monkeypatch):
    fake = Fake()
    job_id = play(env, monkeypatch, fake, jev=FakeJev(fail_first=True))
    with pytest.raises(jev_judge.JevError):
        run(env, job_id)
    job = json.loads((env["jobs"] / job_id / "job.json").read_text())
    assert job["status"] == "failed" and job["error"] and job["pid"] is None
    assert not json.loads((env["runs"] / job["reel"] / "seal.json").read_text())["sealed"]
    assert sorted((env["runs"] / job["reel"] / "vault").iterdir())

    fake2 = Fake()
    monkeypatch.setattr(R, "CALL", fake2)
    monkeypatch.setattr(R, "JEV", FakeJev())
    job = run(env, job_id)
    assert job["status"] == "done"
    assert not fake2.prompts("## What you have seen") and not fake2.prompts("## The notes\n")
    assert not fake2.prompts("## The words after the opening")
    assert [s["status"] for s in job["stages"]] == ["done"] * 13
    assert [s["key"] for s in job["stages"]][-7:] == ["judges", "anatomy", "media", "advice", "score", "propose", "research"]


def test_cancel(env, monkeypatch):
    fake = Fake()
    job_id = play(env, monkeypatch, fake)
    (env["jobs"] / job_id / "cancel").write_text("")
    job = run(env, job_id)
    assert job["status"] == "cancelled" and job["pid"] is None
    assert fake.calls == []
    run_dir = env["runs"] / job["reel"]
    assert not json.loads((run_dir / "seal.json").read_text())["sealed"]
    assert sorted((run_dir / "vault").iterdir())
    assert job["stages"][0]["status"] == "done" and job["stages"][1]["status"] == "done"


def test_proposals_that_quote_their_reel_are_turned_away():
    transcript = R._words_of("Those are the doubts that kill a business, and you found them for free.")
    quoting = {"statement": "After 'Those are the doubts that kill a business', the creator names the price.",
               "applies_to": "all", "source": "round 9"}
    clean = {"statement": "Right after the demo's payoff line, the creator says who [the product] is for.",
             "applies_to": "all", "source": "round 9"}
    named = {"statement": "Like @maker_jo, the creator ends on a question.", "applies_to": "all", "source": "r"}
    assert R.quoted_runs(quoting["statement"], transcript) == [
        "are the doubts that kill", "doubts that kill a business", "the doubts that kill a"]
    assert R.quoted_runs("Every item comes with its own example card.", R._words_of("each with its own job")) == []
    assert R.quoted_runs("Each beat says what went wrong and it can be fixed later.",
                         R._words_of("You did this and it can be fixed today")) == []
    assert R.quoted_runs(clean["statement"], transcript) == []
    probs = R._proposal_problems({"proposals": [quoting, clean, named]}, 3, transcript, "@Maker_Jo")
    assert len(probs) == 2 and "proposal 1 quotes this reel" in probs[0] and "proposal 3 names" in probs[1]
    assert R._proposal_problems({"proposals": [clean]}, 3, transcript, "maker_jo") == []


def test_cleanup_after_a_done_reel(env, monkeypatch):
    """A finished reel keeps its transcript, guesses, verdicts and the judges' (shrunk) screenshots; the video copy,
    the audio, the full-size screenshots and the guessers' copies are deleted. A hand-placed video is never touched."""
    keep = env["root"] / "input" / "Video-mine.mp4"
    keep.write_bytes(b"the creator's own file")
    fake = Fake()
    job_id = play(env, monkeypatch, fake)
    job = run(env, job_id)
    assert job["status"] == "done" and job["cleaned"]["freed_mb"] >= 0 and not job["cleaned"]["dry_run"]
    assert not env["video"].exists() and keep.exists()
    folder = Path(json.loads((env["jobs"] / job_id / "breakdown.json").read_text())["folder"])
    assert not (folder / "audio.wav").exists() and not list((folder / "frames").glob("*.jpg"))
    assert (folder / "transcript.json").exists() and (folder / "frames" / "index.json").exists()
    run_dir = env["runs"] / job["reel"]
    assert not list((run_dir / "tables").glob("*/shot_*.jpg"))
    assert not list((run_dir / "rounds").glob("round_*/judge/shot_*.jpg"))
    assert list((run_dir / "rounds").glob("round_*/judge/actual_*.jpg"))
    assert list((run_dir / "rounds").glob("round_*/judge/verdict_1.json"))
    assert any("Freed" in line["text"] for line in job["log"])
    other = R.new_link_job("https://www.instagram.com/reel/Xyz/", "Xyz", env["jobs"])
    with pytest.raises(RuntimeError):   # never on a reel that is not done
        R.cleanup_job(other["id"], env["jobs"], env["runs"])


def test_anatomy_and_research_stages(env, monkeypatch):
    made, asked = [], []

    def fake_anatomy(reel, runs, log=None):
        made.append((reel, Path(runs)))
        return {"read": {"format": "list", "production": "talking_head", "beats": [1, 2, 3],
                         "hook": {"type": "bold_claim"}, "ending": {"type": "ask"}}}

    def fake_research(log, runs, rulebook):
        asked.append(Path(rulebook))
        log("Research pass 1 done")
        return {"n": 1}
    monkeypatch.setattr(R, "ANATOMY", fake_anatomy)
    monkeypatch.setattr(R, "RESEARCH", fake_research)
    job_id = play(env, monkeypatch, Fake())
    job = run(env, job_id)
    assert job["status"] == "done" and made == [(job["reel"], env["runs"])] and asked == [env["rulebook"]]
    assert job["anatomy"] is True and job["research_pass"] == 1
    texts = [e["text"] for e in job["log"]]
    assert any(t.startswith("Anatomy: list, talking_head, 3 beats, hook bold_claim, ending ask") for t in texts)
    assert "Research pass 1 done" in texts


def test_a_failed_anatomy_never_fails_the_reel(env, monkeypatch):
    def broken(reel, runs, log=None):
        raise RuntimeError("no screenshots left")

    def broken_research(log, runs, rulebook):
        raise ValueError("bad answer")
    monkeypatch.setattr(R, "ANATOMY", broken)
    monkeypatch.setattr(R, "RESEARCH", broken_research)
    job = run(env, play(env, monkeypatch, Fake()))
    assert job["status"] == "done" and [s["status"] for s in job["stages"]][-2:] == ["done", "done"]
    texts = [e["text"] for e in job["log"]]
    assert any("anatomy skipped: RuntimeError: no screenshots left" in t for t in texts)
    assert any("research pass skipped: ValueError: bad answer" in t for t in texts)


def test_no_hypotheses_from_one_reel_when_switched_off(env, monkeypatch):
    book = json.loads(env["rulebook"].read_text())
    book["thresholds"] = {"max_new_per_reel": 0}
    env["rulebook"].write_text(json.dumps(book))
    fake = Fake()
    job = run(env, play(env, monkeypatch, fake))
    assert job["status"] == "done" and not fake.prompts("## The rounds\n")
    assert any("new ones come from the research passes" in e["text"] for e in job["log"])
    after = json.loads(env["rulebook"].read_text())
    assert not [e for e in after["entries"] if e.get("born_from") == job["reel"]]



def test_the_anatomy_names_the_format(env, monkeypatch):
    def fake_anatomy(reel, runs, log=None):
        return {"format": "skit", "read": {"format": "skit", "production": "animation", "beats": [],
                                          "hook": {"type": "question"}, "ending": {"type": "punchline"}}}
    monkeypatch.setattr(R, "ANATOMY", fake_anatomy)
    fake = Fake()
    job_id = play(env, monkeypatch, fake)
    d = json.loads((env["jobs"] / job_id / "job.json").read_text())
    d["meta"].update(format="auto")                       # a link job: nobody picked a format
    (env["jobs"] / job_id / "job.json").write_text(json.dumps(d))
    job = run(env, job_id)
    assert job["meta"]["format"] == "skit" and job["meta"]["format_source"] == "anatomy"
    assert json.loads(env["rulebook"].read_text())["reels"][-1]["format"] == "skit"
    assert any(e["text"].startswith("Format: skit (from the anatomy") for e in job["log"])
    # a format the creator picked by hand stays
    assert R.anatomy_format({"format": "list"}, "skit") is None
    assert R.anatomy_format({"format": "list", "format_source": "notes"}, "skit") == "skit"
    assert R.anatomy_format({"format": "auto"}, "other") is None
