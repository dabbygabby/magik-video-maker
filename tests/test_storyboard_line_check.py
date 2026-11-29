"""The storyboard's per-line picture check, read from the part's line_check.json (no network)."""
from __future__ import annotations

import json

from test_studio_stories import env  # noqa: F401 - fixture
from test_studio_storyboard import story  # noqa: F401 - fixture

from reelgen.studio import story_storyboard as sb

CHECK = {"made_at": "2026-11-30T10:00:00", "video": "x.mp4",
         "lines": [{"i": 0, "scene": "p1s1", "line": 0, "text": "one", "verdict": "yes", "shows": "a", "missing": "", "fix": "none"},
                   {"i": 1, "scene": "p1s1", "line": 1, "text": "two", "verdict": "no", "shows": "a shed",
                    "missing": "the cow", "fix": "plan"}],
         "summary": {"yes": 1, "partly": 0, "no": 1, "key_no": 1}}


def test_check_present(story):  # noqa: F811
    (story.pdir / "line_check.json").write_text(json.dumps(CHECK))
    part = sb.storyboard_view(story.id).parts[0]
    a, b = part.shots
    assert a.lines[0].check.verdict == "yes"
    c = b.lines[0].check
    assert (c.verdict, c.shows, c.missing, c.fix) == ("no", "a shed", "the cow", "plan")
    assert (part.line_check.yes, part.line_check.no, part.line_check.key_no) == (1, 1, 1)
    assert part.line_check.made_at == "2026-11-30T10:00:00"


def test_check_absent(story):  # noqa: F811
    part = sb.storyboard_view(story.id).parts[0]
    assert part.line_check is None and all(ln.check is None for s in part.shots for ln in s.lines)


def test_check_malformed(story):  # noqa: F811
    for bad in ("{not json", "[1, 2]", json.dumps({"lines": "x"})):
        (story.pdir / "line_check.json").write_text(bad)
        part = sb.storyboard_view(story.id).parts[0]
        assert part.line_check is None and all(ln.check is None for s in part.shots for ln in s.lines)
