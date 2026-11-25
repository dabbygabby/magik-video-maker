from reelgen.studio import story_storyboard as sb

BIBLE = {"characters": [{"id": "a", "name": "Aarav"}, {"id": "b", "name": "Bina"}], "settings": [], "props": {}}


def _shot(**extra):
    shot = {"id": "s1", "start": 0.0, "end": 3.0, "setting": "x", "angle": "front", "camera": {"type": "static"},
            "characters": [{"id": "a", "x": 0.3, "y": 0.8}, {"id": "b", "x": 0.7, "y": 0.8}], "props": []}
    shot.update(extra)
    return shot


def _view(shot, lines, monkeypatch):
    monkeypatch.setattr(sb, "_file", lambda *a, **k: "/x.svg")
    return sb._shot_view("job", shot, BIBLE, lines)


def _flags(v):
    return {a.id: a.subject for a in v.actors}


def test_explicit_subject(monkeypatch):
    v = _view(_shot(subject="b"), [], monkeypatch)
    assert v.subject == "b" and _flags(v) == {"a": False, "b": True}


def test_derived_subject(monkeypatch):
    lines = [{"start": 0, "end": 3, "speaker": "a", "hinglish": "hi"}]
    shot = _shot(characters=[{"id": "a", "x": 0.3, "y": 0.8, "speaking": True}, {"id": "b", "x": 0.7, "y": 0.8}])
    v = _view(shot, lines, monkeypatch)
    assert v.subject == "a" and _flags(v)["a"] and not _flags(v)["b"]


def test_none_marks_nobody(monkeypatch):
    v = _view(_shot(subject=None), [], monkeypatch)
    assert v.subject is None and not any(_flags(v).values())
