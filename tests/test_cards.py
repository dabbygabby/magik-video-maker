"""Reels hook / CTA cards: script punch-up -> plan cards -> composer markup."""
from reelgen import composer
from reelgen.scriptgen import apply_hooks
from reelgen.stages.s5_plan import plan_cards, plan_hud


def _ln(t):
    return {"speaker": "narrator", "hinglish": t, "devanagari": "क", "delivery": "", "picture": ""}


def test_apply_hooks_splices_opening_and_appends_cta():
    script = {"parts": [{"part": 1, "hook": "old", "scenes": [
        {"id": "a", "lines": [_ln("one"), _ln("two"), _ln("three")], "sfx": [{"line": 0, "sound": "x"}, {"line": 2, "sound": "y"}]},
        {"id": "b", "lines": [_ln("four")], "sfx": []}]}]}
    hooks = {"parts": [{"part": 1, "replace_first": 2, "opening": [_ln("new")], "hook_text": "BIG HOOK",
                        "cta": _ln("follow karo"), "cta_text": "FOLLOW → PART 2", "why": ""}]}
    p = apply_hooks(script, hooks)["parts"][0]
    assert [ln["hinglish"] for ln in p["scenes"][0]["lines"]] == ["new", "three"]
    assert p["scenes"][0]["sfx"] == [{"line": 0, "sound": "x"}, {"line": 1, "sound": "y"}]
    assert p["scenes"][-1]["lines"][-1]["hinglish"] == "follow karo"
    assert (p["hook"], p["hook_text"], p["cta_text"]) == ("new", "BIG HOOK", "FOLLOW → PART 2")
    assert script["parts"][0]["scenes"][0]["lines"][0]["hinglish"] == "one"      # the input is not changed


def test_plan_cards_time_hook_and_cta():
    lines = [{"start": 0.3, "end": 1.4}, {"start": 1.6, "end": 5.0}, {"start": 48.0, "end": 51.0}]
    cards = plan_cards({"hook_text": "H", "cta_text": "C"}, lines, 52.0)
    assert cards == [{"kind": "hook", "text": "H", "start": 0.0, "end": 2.0},
                     {"kind": "cta", "text": "C", "start": 48.0, "end": 52.0, "icon": "+"}]
    assert plan_cards({}, lines, 52.0) == []
    for kind, icon in (("send", "➤"), ("question", "?"), ("vote", "✓")):
        assert plan_cards({"cta_text": "C", "cta_kind": kind}, lines, 52.0)[-1]["icon"] == icon


def test_cards_icon_rendered():
    html = composer._cards_html({"cards": [{"kind": "cta", "text": "C", "icon": "?"}]})
    assert "<i>?</i>" in html


def test_cards_markup_is_escaped():
    html = composer._cards_html({"cards": [{"kind": "cta", "text": "A <b>", "start": 1, "end": 2}]})
    assert 'id="card-cta"' in html and "A &lt;b&gt;" in html and "<i>+</i>" in html


def test_plan_hud():
    part = {"hud": {"label": "loot", "total": 2},
            "scenes": [{"id": "a", "lines": [{"beat": "hook"}, {"beat": "item"}, {"beat": "item"}, {"beat": "cta"}]}]}
    lines = [{"scene": "a", "i": i, "start": t, "end": t + 1.0, "hinglish": "x"} for i, t in enumerate((0, 4, 8, 12))]
    cards = [{"kind": "hook", "start": 0.0, "end": 2.5}, {"kind": "cta", "start": 12.0, "end": 14.0}]
    assert plan_hud({}, lines, cards, 14.0) is None
    assert plan_hud({"hud": {"label": "x", "total": 0}}, lines, cards, 14.0) is None
    assert plan_hud(part, lines, cards, 14.0) == {"label": "LOOT", "total": 2, "ticks": [4.0, 8.0], "start": 2.5, "end": 12.0}
    assert plan_hud(part, lines, [], 14.0)["start"] == 0.0 and plan_hud(part, lines, [], 14.0)["end"] == 14.0


# ------------------------------------------------------------------ outro ("Follow for Part N")
def _mid_cta_part(**kw):
    return dict({"cta_text": "C", "scenes": [{"id": "a", "lines": [{"beat": "cta"}, {"beat": ""}]}]}, **kw)


def test_plan_cards_outro_replaces_silent_cta():
    lines = [{"start": 0.3, "end": 1.4}, {"start": 1.6, "end": 20.0}]
    cards = plan_cards({"outro_text": "Follow for Part 2"}, lines, 22.0)
    assert cards == [{"kind": "outro", "text": "Follow for Part 2", "start": 20.15, "end": 22.0}]
    assert [c["kind"] for c in plan_cards(_mid_cta_part(), lines, 22.0)] == ["cta"]
    assert [c["kind"] for c in plan_cards(_mid_cta_part(outro_text="X"), lines, 22.0)] == ["outro"]


def test_plan_cards_spoken_cta_ends_at_outro():
    lines = [{"start": 0.3, "end": 1.4}, {"start": 10.0, "end": 12.0, "scene": "a", "i": 1}]
    part = {"cta_text": "C", "outro_text": "O", "scenes": [{"id": "a", "lines": [{"beat": ""}, {"beat": "cta"}]}]}
    cards = plan_cards(part, lines, 14.0)
    assert [(c["kind"], c["start"], c["end"]) for c in cards] == [("cta", 10.0, 12.15), ("outro", 12.15, 14.0)]


def test_series_part_outro_and_counter(tmp_path, monkeypatch):
    from reelgen.job import Job
    from reelgen.stages import series_part
    monkeypatch.setattr(series_part, "WORK", tmp_path)
    monkeypatch.setattr("reelgen.job.WORK", tmp_path)

    def mk(n_parts):
        parts = [{"part": i, "hook": "h", "hud": {"label": "LOOT"}, "scenes": [{"id": "s", "lines": []}]}
                 for i in range(1, n_parts + 1)]
        (tmp_path / "st").mkdir(exist_ok=True)
        (tmp_path / "st" / "script.json").write_text(__import__("json").dumps({"title": "T", "parts": parts}))

    def run(part, cfg):
        job = Job(id=f"j{part}", extra={"story": "st", "part": part})
        job.dir.mkdir(parents=True, exist_ok=True)
        series_part.run(job, cfg)
        return job.read_json("part.json")

    mk(1)
    assert run(1, {"outro_seconds": 2})["outro_text"] == "Follow for Part 2"
    assert "outro_text" not in run(1, {"outro_seconds": 0})
    assert "outro_text" not in run(1, {})
    assert "hud" not in run(1, {"show_counter": False}) and "hud" in run(1, {})
    mk(3)
    assert run(2, {"outro_seconds": 2})["outro_text"] == "Follow for Part 3"
    assert "outro_text" not in run(3, {"outro_seconds": 2})


def test_outro_html_and_cards_skip():
    plan = {"cards": [{"kind": "outro", "text": "Follow <3", "start": 1, "end": 2}]}
    assert composer._cards_html(plan) == ""
    h = composer._outro_html(plan)
    assert 'id="card-outro" class="card outro"' in h and "Follow &lt;3" in h
    assert composer._outro_html({"cards": []}) == ""


_TL = [{"start": 0.3, "end": 1.4, "scene": "a", "i": 0}, {"start": 1.6, "end": 5.0, "scene": "a", "i": 1},
       {"start": 6.0, "end": 8.0, "scene": "a", "i": 2}]


def _tp(kind, **extra):
    vote = {"question": "Kya sahi?", "yes": "HAAN", "no": "NAHI"}
    return {"template": "t1", "hook_text": "", "cta_text": "x", "cta_kind": "send", "twist": {"text": "T", "scene": "a", "line": 1},
            "outro_text": "Follow", "scenes": [{"id": "a", "lines": [{"beat": ""}, {"beat": ""}, {"beat": "cta" if kind == "spoken_vote" else ""}]}],
            "ask": {"kind": kind, "text": "Bhejo dost ko" if kind == "send_text_after" else "", "vote": vote if "vote" in kind else None}} | extra


def test_template_cards_per_ask_kind():
    c = plan_cards(_tp("send_text_after"), _TL, 12.0)
    assert c == [{"kind": "send_after", "text": "Bhejo dost ko", "start": 8.15, "end": 12.0}]
    c = plan_cards(_tp("text_vote", hook_text="H"), _TL, 12.0)
    assert [x["kind"] for x in c] == ["hook", "vote"] and c[1]["start"] == 8.15 and c[1]["end"] == 12.0
    assert (c[1]["yes"], c[1]["no"], c[1]["comment"]) == ("HAAN", "NAHI", "COMMENT KARO")
    c = plan_cards(_tp("spoken_vote", language="english"), _TL, 12.0)
    assert c == [{"kind": "vote", "question": "Kya sahi?", "yes": "HAAN", "no": "NAHI", "comment": "COMMENT YOUR ANSWER",
                  "start": 6.0, "end": 12.0}]
    assert plan_cards(_tp("none"), _TL, 12.0) == []
    assert plan_cards(_tp("send_text_after"), _TL, 8.5)[0]["start"] == 7.5      # at least 1 s remains


def test_new_cards_markup():
    html = composer._cards_html({"cards": [
        {"kind": "send_after", "text": "A <b>", "start": 1, "end": 2},
        {"kind": "vote", "question": "Q?", "yes": "Y", "no": "N", "comment": "COMMENT KARO", "start": 1, "end": 2}]})
    assert 'id="card-send_after"' in html and "A &lt;b&gt;" in html
    assert 'class="vh vy">Y<' in html and 'class="vh vn">N<' in html and "COMMENT KARO" in html
