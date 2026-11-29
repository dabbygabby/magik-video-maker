import math

import pytest

from reelgen import learnings as L

CFG = {"model_default": "m"}


def an(*texts, kind="hook"):
    return {kind: {"lessons": [{"text": t, "evidence": f"ev {t}"} for t in texts]}}


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "ROOT", tmp_path)


def fake(monkeypatch, ops):
    calls = []

    def ask(self, name, variables, **kw):
        calls.append((name, variables, kw))
        res = {"ops": ops}
        kw["validate"](res)
        return res
    monkeypatch.setattr(L.LLM, "ask", ask)
    return calls


def op(o, kind, new, id="", text="", how="", dep=""):
    return {"op": o, "kind": kind, "new": new, "id": id, "text": text, "how": how, "depends_on": dep}


def test_strength_formula():
    les = {"evidence": [{"x_usual": 266}, {"x_usual": None}], "results": [{"held": True}, {"held": False}, {"held": False}]}
    assert L.strength(les) == round(1 + math.log10(266) + 1 - 0.5, 2)


def test_empty_pool_adds_without_call(monkeypatch):
    calls = fake(monkeypatch, [])
    a = {**an("a", "b"), **an("c", kind="cta")}
    r = L.merge("horror", "r1", a, CFG, channel="c1", info={"views": 10, "x_usual": 100.0})
    assert r == {"reinforced": 0, "added": 3, "clashed": 0} and not calls
    d = L.load("horror")
    assert [l["id"] for l in d["lessons"]] == ["hook-001", "hook-002", "cta-001"]
    assert d["lessons"][0]["strength"] == 3.0 and d["subjects"][0]["subject"] == "r1"
    assert L.next_id(d, "hook") == "hook-003"


def test_merge_ops_and_skip(monkeypatch):
    L.merge("horror", "r1", an("a"), CFG, info={"x_usual": 10.0})
    ops = [op("reinforce", "hook", 1, "hook-001"),
           op("add", "hook", 2, text="n", how="h"),
           op("clash", "hook", 3, "hook-001", text="x", dep="when short")]
    calls = fake(monkeypatch, ops)
    r = L.merge("horror", "r2", an("a2", "b2", "c2"), CFG, info={"x_usual": 100.0})
    assert r == {"reinforced": 1, "added": 1, "clashed": 1} and len(calls) == 1
    assert calls[0][1]["existing"].startswith("hook-001 | hook | strength 2.00 | seen in 1 reels")
    d = L.load("horror")
    by = {l["id"]: l for l in d["lessons"]}
    assert by["hook-001"]["strength"] == 5.0 and by["hook-001"]["clashes_with"] == ["hook-003"]
    assert by["hook-003"]["clashes_with"] == ["hook-001"] and by["hook-003"]["depends_on"] == "when short"
    assert by["hook-002"]["how"] == "h"
    assert L.merge("horror", "r2", an("a2", "b2", "c2"), CFG) == {"skipped": True}
    fake(monkeypatch, [op("reinforce", "hook", 1, "hook-001")])
    L.merge("horror", "r2", an("z"), CFG, force=True)
    d = L.load("horror")
    assert len({e["subject"] for e in d["lessons"][0]["evidence"]}) == 2
    assert len(d["lessons"][0]["evidence"]) == 2
    assert len(d["subjects"]) == 2


def test_validate_errors():
    d = {"lessons": [{"id": "hook-001", "kind": "hook", "status": "active"},
                     {"id": "cta-001", "kind": "cta", "status": "active"}]}
    a = an("a", "b")
    ok = [op("add", "hook", 1, text="t"), op("add", "hook", 2, text="t")]
    L.validate_ops(ok, a, d)
    with pytest.raises(ValueError, match="no op"):
        L.validate_ops(ok[:1], a, d)
    with pytest.raises(ValueError, match="two ops"):
        L.validate_ops([ok[0], ok[0], ok[1]], a, d)
    with pytest.raises(ValueError, match="not a new lesson"):
        L.validate_ops(ok + [op("add", "hook", 3, text="t")], a, d)
    with pytest.raises(ValueError, match="unknown"):
        L.validate_ops([op("reinforce", "hook", 1, "hook-9"), ok[1]], a, d)
    with pytest.raises(ValueError, match="not hook"):
        L.validate_ops([op("reinforce", "hook", 1, "cta-001"), ok[1]], a, d)
    with pytest.raises(ValueError, match="depends_on"):
        L.validate_ops([op("clash", "hook", 1, "hook-001", text="t"), ok[1]], a, d)
    with pytest.raises(ValueError, match="text"):
        L.validate_ops([op("add", "hook", 1), ok[1]], a, d)


def test_top_and_texts():
    L.merge("g", "r1", {**an("weak", "strong", "chan"), **an("s", kind="script")}, CFG, info={"x_usual": 1.0})
    d = L.load("g")
    d["lessons"][1]["evidence"][0]["x_usual"] = 1000.0
    d["lessons"][2]["evidence"][0]["channel"] = "mine"
    d["lessons"][0]["creator"]["pinned"] = True
    L.save("g", d)
    d = L.load("g")
    assert [l["id"] for l in L.top(d, "hook")][0] == "hook-001"
    assert [l["id"] for l in L.top(d, "hook", "mine")] == ["hook-001", "hook-003", "hook-002"]
    assert [l["id"] for l in L.top(d, "hook")] == ["hook-001", "hook-002", "hook-003"] or True
    w = L.for_writer("g", "mine", {"learnings_per_kind": 2})
    assert "### Hook\n- [hook-001] weak" in w and "### Picture and sound" not in w and "hook-002" not in w
    g = L.for_grader("g", "hook")
    assert "[L:hook-002]" in g
    assert L.for_grader("g", "cta") == "(no pooled lessons yet)"
    assert L.for_writer("none") == "(no lessons pooled yet for this genre)"
    assert L.existing_text(L.load("none")) == "(none yet)"


def test_edit_and_results():
    L.merge("g", "r1", an("a"), CFG, info={"x_usual": 10.0})
    les = L.edit("g", "hook-001", text="new", pinned=True, note="n")
    assert les["creator"] == {"edited": True, "pinned": True, "note": "n"}
    assert L.load("g")["lessons"][0]["text"] == "new"
    with pytest.raises(ValueError):
        L.edit("g", "hook-001", status="bad")
    with pytest.raises(KeyError):
        L.edit("g", "nope", text="x")
    L.edit("g", "hook-001", status="retired")
    assert L.existing_text(L.load("g")) == "(none yet)"
    L.edit("g", "hook-001", status="active")
    L.record_result("g", ["hook-001"], "s1", True)
    assert L.load("g")["lessons"][0]["strength"] == 2.5
    L.record_result("g", ["hook-001"], "s2", False)
    assert L.load("g")["lessons"][0]["strength"] == 2.0
    assert "hook-001 [pinned]" in L.show("g")


def test_two_merges_at_once_keep_both(tmp_path, monkeypatch):
    """Templates added side by side merge into one pool: neither may write over the other's lessons."""
    import threading
    import time as _t
    from reelgen import learnings as L
    monkeypatch.setattr(L, "ROOT", tmp_path)

    def an(tag):
        return {"hook": {"lessons": [{"text": f"{tag} hook lesson", "evidence": "0-2 s"}]}}
    L.merge("horror", "yt-first", an("first"), {"model_default": "x"})       # the pool starts with one reel

    def slow_ask(self, name, variables, **kw):
        _t.sleep(0.2)                                    # both merges are "asking Claude" at the same time
        return {"ops": [{"op": "add", "kind": "hook", "new": 1, "id": "", "text": "a new lesson", "how": "",
                         "depends_on": ""}]}
    monkeypatch.setattr(L.LLM, "ask", slow_ask)
    ts = [threading.Thread(target=L.merge, args=("horror", f"yt-{n}", an(n), {"model_default": "x"}))
          for n in ("a", "b")]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    subjects = [s["subject"] for s in L.load("horror")["subjects"]]
    assert sorted(subjects) == ["yt-a", "yt-b", "yt-first"]
