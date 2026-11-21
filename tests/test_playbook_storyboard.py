"""The playbook's picture lessons in the storyboard step: what the planner is given, how a planned part is measured
against the picture numbers, and the planner's prompt and plan carrying them (no network, no Claude)."""
from __future__ import annotations

import json

from reelgen import playbook
from reelgen.llm import LLM


def row(median, low, high, n=38):
    return {"median": median, "low": low, "high": high, "min": low, "max": high, "n": n}


def pub(**over):
    items = [
        {"id": "E74", "kind": "proven", "aspect": "", "applies_to": "list", "text": "Never say item numbers aloud."},
        {"id": "P01", "kind": "pattern", "aspect": "hook", "applies_to": "all", "text": "Speak on the first frame."},
        {"id": "P08", "kind": "pattern", "aspect": "visuals", "applies_to": "all", "text": "Change the picture often.",
         "target": "no still stretch over 3 s"},
        {"id": "P14", "kind": "pattern", "aspect": "visuals", "applies_to": "all", "text": "Keep a face on screen."},
        {"id": "N04", "kind": "number", "text": "Words a second", "unit": "", "all": row(3.4, 3.1, 3.7),
         "by_language": {"hinglish": row(2.6, 2.4, 2.9, 3)}},
        {"id": "N07", "kind": "number", "text": "Big picture changes per 10 s", "unit": "", "all": row(3.55, 1.79, 4.67),
         "by_language": {"hinglish": row(1.54, 0.74, 3.53, 3)}},
        {"id": "N08", "kind": "number", "text": "Longest stretch with no visible change", "unit": "s",
         "all": row(1.0, 0.0, 3.0), "by_language": {}},
        {"id": "N09", "kind": "number", "text": "Seconds with a face on screen", "unit": "%", "all": row(0.97, 0.67, 1.0),
         "by_language": {}},
        {"id": "E09", "kind": "confirmed", "aspect": "", "applies_to": "all", "text": "Something new every 2-4 s."},
    ]
    return {"version": 3, "published_at": "2026-11-21T18:00:00+05:30", "source": {"reels": 38}, "items": items, **over}


def shot(sid, start, end, *, chars=True, transition="cut", framing="medium", props=(), actions=(), acting=()):
    c = {"id": "a", "acting": [{"t": t, "do": d, "dur": 0.5} for t, d in acting],
         "actions": [{"t": t, "kind": "walk_to"} for t in actions]}
    return {"id": sid, "start": start, "end": end, "transition_in": transition, "framing": framing,
            "characters": [c] if chars else [], "props": [{"id": "p", "enter_t": t} for t in props]}


# ------------------------------------------------------------------------------------------ what the planner gets

def test_storyboard_prompt_keeps_the_picture_lessons_only():
    text, version = playbook.prompt_text("hinglish", "storyboard", pub=pub())
    assert version == 3
    assert "What winning reels show" in text and "take from these only what concerns the picture" in text
    for kept in ("Change the picture often.", "Keep a face on screen.", "Something new every 2-4 s.",
                 "Never say item numbers aloud.", "Big picture changes per 10 s", "Seconds with a face on screen"):
        assert kept in text
    for dropped in ("Speak on the first frame.", "Words a second"):
        assert dropped not in text


def test_storyboard_numbers_come_from_all_reels_not_the_language():
    text, _ = playbook.prompt_text("hinglish", "storyboard", pub=pub())
    assert "1.79 to 4.67" in text and "38 reels" in text and "0.74" not in text
    script, _ = playbook.prompt_text("hinglish", "script", pub=pub())   # the script step keeps the language rows
    assert "0.74 to 3.53" in script


def test_nothing_published_tells_the_planner_so():
    text, version = playbook.prompt_text(step="storyboard", pub={"version": 1, "items": []})
    assert version is None and "No playbook is published" in text


# ------------------------------------------------------------------------------------------ measuring the picture

def frames(folder, shades):
    """One PNG per second, each a flat grey of the given shade (0-255)."""
    from PIL import Image
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i, g in enumerate(shades):
        f = folder / f"frame-{i:02d}-at-{i}s.png"
        Image.new("L", (90, 160), g).save(f)
        out.append(f)
    return out


def test_faces_come_from_the_plan():
    plan = {"duration": 10.0, "shots": [shot("s1", 0.0, 4.0, chars=False), shot("s2", 4.0, 10.0)]}
    assert playbook.faces(plan) == {"face_share": 0.6, "face_in_first_3s": False}
    plan["shots"][0]["characters"] = [{"id": "a"}]
    assert playbook.faces(plan) == {"face_share": 1.0, "face_in_first_3s": True}


def test_frame_changes_measure_exactly_like_the_reel_study(tmp_path):
    import sys
    sys.path.insert(0, str(playbook.SOURCE))
    import anatomy
    fs = frames(tmp_path, [10, 10, 10, 10, 200, 202, 60, 60, 61, 140])
    mine = playbook.frame_changes(fs)
    theirs = anatomy.picture_changes(dict(enumerate(fs)))
    assert (playbook.CHANGE, playbook.STILL) == (anatomy.CHANGE, anatomy.STILL)
    for k in ("seconds", "big_changes", "changes_per_10s", "longest_still_s"):
        assert mine[k] == theirs[k]
    assert mine == {"seconds": 10, "big_changes": 3, "changes_per_10s": 3.0, "longest_still_s": 3}


def test_picture_checks_need_a_measure_for_picture_changes():
    plan = {"duration": 10.0, "shots": [shot("s1", 0, 5, chars=False), shot("s2", 5, 10)]}
    checks = {c["id"]: c for c in playbook.picture_checks(plan, pub())}
    assert set(checks) == {"playbook-N09", "playbook-P14"}           # faces only: the plan cannot see the motion
    assert checks["playbook-N09"]["status"] == "warn" and "50%" in checks["playbook-N09"]["detail"]
    assert checks["playbook-P14"]["status"] == "warn"
    measured = {"seconds": 10, "big_changes": 1, "changes_per_10s": 1.0, "longest_still_s": 4}
    checks = {c["id"]: c for c in playbook.picture_checks(plan, pub(), measured=measured)}
    assert checks["playbook-N07"]["status"] == "warn" and "measured on the animation" in checks["playbook-N07"]["detail"]
    assert checks["playbook-N08"]["status"] == "warn" and "longest still stretch 4 s" in checks["playbook-N08"]["detail"]
    ok = {"seconds": 10, "big_changes": 3, "changes_per_10s": 3.0, "longest_still_s": 1}
    assert {c["id"]: c["status"] for c in playbook.picture_checks(plan, pub(), measured=ok)}["playbook-N08"] == "pass"
    assert all("Advice" in c["why"] for c in checks.values())


def test_picture_checks_need_a_plan_and_a_playbook():
    assert playbook.picture_checks({"duration": 10.0, "shots": []}, pub()) == []
    assert playbook.picture_checks({"duration": 10.0, "shots": [shot("s1", 0, 10)]}, {"version": 1, "items": []}) == []


# ------------------------------------------------------------------------------------------ the planner's prompt

def test_the_planner_prompt_carries_the_published_picture_lessons(tmp_path, monkeypatch):
    monkeypatch.setattr(playbook, "PUBLISHED", tmp_path)
    (tmp_path / "v3.json").write_text(json.dumps(pub()), encoding="utf-8")
    text = LLM.render_prompt(object.__new__(LLM), "s5_plan_script",
                             {k: "x" for k in ("part", "story", "style", "characters", "props", "sets", "scenes",
                                               "actions", "ground_hint", "caption_groups", "setting_ids", "scene_ids")}
                             | {"playbook": playbook.prompt_text(step="storyboard")[0]})
    assert "What winning reels show (playbook v3" in text and "Change the picture often." in text
    assert text.rstrip().endswith("Return only the JSON object.")
