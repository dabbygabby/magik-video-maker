import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402
import scriptwriter as sw  # noqa: E402

MATERIAL = "Five tiny habits that saved me money this year, told as notes."
DEV = "यह एक लाइन है"


def entry(eid, rank="rule", status="active"):
    return {"id": eid, "statement": f"statement of {eid}", "applies_to": "all", "rank": rank, "status": status,
            "source": "s", "born_from": None, "added": "2026-11-20", "note": "", "tally": {}, "reels": [],
            "win_creators": [], "log": [], "history": []}


@pytest.fixture
def world(tmp_path, monkeypatch):
    rb = tmp_path / "rulebook.json"
    rb.write_text(json.dumps({"version": 7, "updated": "2026-11-20", "reels": [], "entries": [
        entry("E01", "rule"), entry("E02", "hypothesis"), entry("E03", "core_rule"),
        entry("E04", "rule", "retired")]}), encoding="utf-8")
    scripts = tmp_path / "scripts"
    monkeypatch.setattr(sw, "SCRIPTS", scripts)
    monkeypatch.setattr(db, "DB", tmp_path / "g.db")
    monkeypatch.setattr(db, "SCRIPTS", scripts)
    monkeypatch.setattr(db, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(db, "RULEBOOK", rb)
    return {"rb": rb, "scripts": scripts, "tmp": tmp_path}


def make_script(language="english", bad_roman=False, gap=False, bad_cite=None, with_rule=None):
    beats = []
    for i in range(4):
        t0, t1 = i * 7.5, (i + 1) * 7.5
        if gap and i >= 2:
            t0 += 10
            t1 += 10
        said = " ".join(["word"] * 18)
        roman = said
        if language == "hindi":
            said = " ".join([DEV.split()[0]] * 18)
            roman = said if False else "ek line hai " * 4
            if bad_roman and i == 1:
                roman = ""
        beats.append({"t0": t0, "t1": t1, "job": "hook" if i == 0 else "story", "said": said, "said_roman": roman,
                      "on_screen": "x", "picture": "p", "camera": "same", "sound": "", "delivery": "d", "note": "n",
                      "rules": [bad_cite or with_rule] if (bad_cite or with_rule) else []})
    followed = [{"id": with_rule, "how": "used"}] if with_rule else []
    return {"title": "Five habits", "logline": "l", "cover_text": "c", "beats": beats, "rules_followed": followed,
            "rules_not_followed": [], "director_notes": "dn"}


class Fake:
    def __init__(self, **kw):
        self.kw = kw
        self.prompts = []
        self.with_calls = 0

    def __call__(self, blocks, schema):
        text = "\n".join(b["text"] for b in blocks)
        self.prompts.append(text)
        enum = schema["properties"]["beats"]["items"]["properties"]["rules"]["items"].get("enum")
        lang = "hindi" if "Language: hindi" in text else "english"
        if enum:
            self.with_calls += 1
            first = self.with_calls == 1
            s = make_script(lang, bad_roman=self.kw.get("bad_roman", False),
                            gap=self.kw.get("gap_first") and first,
                            bad_cite="E99" if self.kw.get("gap_first") and first else None,
                            with_rule=None if self.kw.get("gap_first") and first else enum[0])
        else:
            s = make_script(lang, bad_roman=self.kw.get("bad_roman", False))
        return {"data": s, "seconds": 1.0, "model": "fake", "cost_usd": 0.1, "usage": {}}


def setup_script(world, **extra):
    fields = {"material": MATERIAL, "language": "english", "seconds": 30, **extra}
    return sw.new_script(fields, world["scripts"])["id"]


def test_new_script_validation(world):
    for bad in ({"material": "short"}, {"language": "french"}, {"seconds": 5}, {"seconds": 500}):
        f = {"material": MATERIAL, "language": "english", "seconds": 30, **bad}
        with pytest.raises(ValueError):
            sw.new_script(f, world["scripts"])
    sid = setup_script(world)
    folder = world["scripts"] / sid
    req = json.loads((folder / "request.json").read_text())
    assert req["title"] == "" and req["format"] == "auto" and req["production"] == "any"
    v1 = json.loads((folder / "v1.json").read_text())
    assert v1["status"] == "writing" and v1["version"] == 1


def test_write_version(world, monkeypatch):
    fake = Fake()
    monkeypatch.setattr(sw, "CALL", fake)
    sid = setup_script(world)
    v = sw.write_version(sid, 1, world["scripts"], world["rb"])
    assert v["status"] == "done" and v["pid"] is None
    assert v["with_rules"] and v["without_rules"]
    assert v["metrics"]["with_rules"]["problems"] == [] and v["metrics"]["without_rules"]["problems"] == []
    assert v["rulebook_version"] == 7 and v["rulebook_active"] == 3
    assert sorted(v["rulebook_rules"]) == ["E01", "E03"]
    with_p = next(p for p in fake.prompts if "## The playbook" in p)
    without_p = next(p for p in fake.prompts if "## The playbook" not in p)
    assert "E01" not in without_p and "E03" not in without_p
    marker = "The message holds a playbook"
    assert marker in with_p and marker not in without_p
    assert "## 1. Proven rules" in with_p and "**E01**" in with_p and "**E03**" in with_p
    assert "## 3. Being tested" in with_p and "**E02**" in with_p and "**E04**" not in with_p
    assert v["playbook_version"] == 0 and v["playbook_reels"] == 0 and v["checks"]["with_rules"] is None
    assert json.loads((world["scripts"] / sid / "request.json").read_text())["title"] == "Five habits"
    calls = world["scripts"] / sid / "calls"
    assert (calls / "v1-with.json").is_file() and (calls / "v1-without.json").is_file()


def test_retry_sends_problems(world, monkeypatch):
    fake = Fake(gap_first=True)
    monkeypatch.setattr(sw, "CALL", fake)
    sid = setup_script(world)
    v = sw.write_version(sid, 1, world["scripts"], world["rb"])
    retry = [p for p in fake.prompts if "Your last script had these problems" in p]
    assert len(retry) == 1 and "E99" in retry[0] and "gap" in retry[0]
    assert v["metrics"]["with_rules"]["problems"] == []
    assert v["with_rules"]["beats"][0]["rules"][0] in ("E01", "E02", "E03")


def test_hindi_missing_roman(world, monkeypatch):
    monkeypatch.setattr(sw, "CALL", Fake(bad_roman=True))
    sid = setup_script(world, language="hindi")
    v = sw.write_version(sid, 1, world["scripts"], world["rb"])
    assert v["status"] == "done"
    probs = v["metrics"]["with_rules"]["problems"]
    assert any("said_roman" in p for p in probs)


def test_versions(world, monkeypatch):
    monkeypatch.setattr(sw, "CALL", Fake())
    sid = setup_script(world)
    v1p = world["scripts"] / sid / "v1.json"
    v1 = json.loads(v1p.read_text())
    v1["pid"] = os.getpid()
    v1p.write_text(json.dumps(v1))
    with pytest.raises(RuntimeError, match="still writing"):
        sw.new_version(sid, None, world["scripts"])
    v1["status"], v1["pid"] = "done", None
    v1p.write_text(json.dumps(v1))
    r = sw.new_version(sid, {"seconds": 45}, world["scripts"])
    assert r == {"id": sid, "version": 2}
    assert json.loads((world["scripts"] / sid / "request.json").read_text())["seconds"] == 45
    s = sw.load_script(sid, world["scripts"])
    assert [x["version"] for x in s["versions"]] == [1, 2]
    assert s["versions"][1]["request"]["seconds"] == 45
    v2p = world["scripts"] / sid / "v2.json"
    v2 = json.loads(v2p.read_text())
    v2["pid"] = 999999
    v2p.write_text(json.dumps(v2))
    s = sw.load_script(sid, world["scripts"])
    assert s["versions"][1]["status"] == "failed"
    assert "stopped unexpectedly" in s["versions"][1]["error"]


def test_db(world, monkeypatch):
    monkeypatch.setattr(sw, "CALL", Fake())
    sid = setup_script(world)
    sw.write_version(sid, 1, world["scripts"], world["rb"])
    res = db.build(world["rb"], world["tmp"] / "runs", world["tmp"] / "g.db")
    assert res["scripts"] == 1
    con = db.connect(world["tmp"] / "g.db")
    lst = db.scripts(con)
    assert lst == sw.list_scripts(world["scripts"])
    assert lst[0]["id"] == sid and lst[0]["latest"]["status"] == "done"
    s = db.script(con, sid)
    assert s["versions"][0]["with_rules"]["title"] == "Five habits"
    assert s["versions"][0]["metrics"]["with_rules"]["words"] == 72
    assert db.script(con, "script-20000101-000000") is None


# ------------------------------------------------------------------ the playbook half is sent back when it misses numbers

def test_number_retry(world, monkeypatch):
    from test_playbook import fake_anatomy
    runs = world["tmp"] / "pruns"
    spread = {"words_per_second": [3.0, 3.3, 3.5, 3.6], "beat_length_s": [4, 5, 7.5, 8],
              "payoff_position": [0.7, 0.75, 0.85, 0.9], "first_proof_s": [6, 8, 9, 10], "turns_per_min": [3, 4, 5, 6]}
    for i in range(1, 5):
        a = fake_anatomy(f"reel-00{i}")
        a["measured"]["language"] = "eng"
        a["measured"]["words_per_second"] = spread["words_per_second"][i - 1]
        for k in ("beat_length_s", "payoff_position", "first_proof_s", "turns_per_min"):
            a["derived"][k] = spread[k][i - 1]
        (runs / a["reel"]).mkdir(parents=True)
        (runs / a["reel"] / "anatomy.json").write_text(json.dumps(a))

    def scripted(turns, proof_at, words=25):
        s = make_script()
        for i, b in enumerate(s["beats"]):
            b["job"] = "hook" if i == 0 else ("turn" if i <= turns else "story")
            b["said"] = " ".join(["word"] * words)
        s["beats"][proof_at]["job"] = "proof"
        s["beats"][-1]["job"] = "payoff"
        return s

    class Writer:
        def __init__(self, rewrite):
            self.rewrite, self.prompts = rewrite, []

        def __call__(self, blocks, schema):
            text = "\n".join(b["text"] for b in blocks)
            self.prompts.append(text)
            with_book = bool(schema["properties"]["beats"]["items"]["properties"]["rules"]["items"].get("enum"))
            if "misses these numbers" in text:
                s = self.rewrite
            else:                                    # proof at 15 s, no turns: misses N03 and N06
                s = scripted(turns=0, proof_at=2, words=19 if "Language: hinglish" in text else 25)
            return {"data": s, "seconds": 1.0, "model": "fake", "cost_usd": 0.1, "usage": {}}

    better = make_script()                                 # six 5-second beats: proof at 5 s, two turns
    better["beats"] = [{**better["beats"][0], "t0": i * 5.0, "t1": (i + 1) * 5.0, "job": job,
                        "said": " ".join(["word"] * 17)}
                       for i, job in enumerate(["hook", "proof", "turn", "story", "turn", "payoff"])]
    fake = Writer(better)
    monkeypatch.setattr(sw, "CALL", fake)
    sid = setup_script(world)
    v = sw.write_version(sid, 1, world["scripts"], world["rb"], world["tmp"] / "pb.json", runs)
    rt = v["checks"]["retry"]
    assert rt["missed_before"] == ["N03", "N06"] and rt["kept"] == "rewrite" and rt["missed_after"] == []
    assert [c["ok"] for c in v["checks"]["with_rules"]] and all(c["ok"] for c in v["checks"]["with_rules"])
    assert v["with_rules"]["beats"][1]["job"] == "proof"
    sent_back = [p for p in fake.prompts if "misses these numbers" in p]
    assert len(sent_back) == 1 and "## The playbook" in sent_back[0] and "Your script:\n{" in sent_back[0]
    assert "N03 First proof of the hook's claim at: your script has 15 s" in sent_back[0]
    assert not any(c["ok"] for c in v["checks"]["without_rules"] if c["id"] in ("N03", "N06"))
    assert v["checks"]["pace_note"] == "pace measured on 4 english reels"

    # a rewrite that misses as many is not kept; Hinglish gets no pace check
    fake2 = Writer(scripted(turns=0, proof_at=3, words=19))
    monkeypatch.setattr(sw, "CALL", fake2)
    sid2 = setup_script(world, language="hinglish")
    v2 = sw.write_version(sid2, 1, world["scripts"], world["rb"], world["tmp"] / "pb.json", runs)
    assert v2["checks"]["retry"]["kept"] == "first" and v2["with_rules"]["beats"][2]["job"] == "proof"
    assert "N04" not in [c["id"] for c in v2["checks"]["with_rules"]]
    assert v2["checks"]["pace_note"].startswith("pace not checked: only 0 hinglish reels")
    with_prompt = next(p for p in fake2.prompts if "## The playbook" in p)
    assert "not a target for hinglish" in with_prompt
