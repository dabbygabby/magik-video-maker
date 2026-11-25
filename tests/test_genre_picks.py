"""Genre-aware picks (voice_examples.pick, camera_playbook.pick_reels, sound_profile.study_reels / kind_profile):
without a genre (or with too few reels of it) they match the old logic exactly; with enough, the genre leads."""
import json

import pytest

from reelgen import camera_playbook as cp
from reelgen import sound_profile as sp
from reelgen import voice_examples as ve

# id: (format, production, language, views, genre in anatomy, genre in the audit list)
SPEC = {
    "r1": ("story", "animation", "hin", 100, "horror", None),
    "r2": ("story", "animation", "hin", 900, "tech", None),
    "r3": ("story", "animation", "eng", 5000, "horror", None),
    "r4": ("story", "talking_head", "hin", 7000, None, "horror"),      # horror only in genres.json
    "r5": ("list", "animation", "hin", 300, "tech", None),
    "r6": ("story", "animation", "hin", 400, "comedy", None),          # the only comedy reel
    "r7": ("story", "talking_head", "eng", 60, None, None),
    "r8": ("story", "animation", "hin", 2000, "tech", None),
}
KINDS = [
    {"format": "story", "production": "animation", "language": "hinglish"},
    {"format": "story", "language": "english"},
    {"format": "list", "production": "animation"},
    {"production": "talking_head"},
    {},
]
CAM = {"seconds": 10.0, "shots": [{"move": "push_in"}], "moves": [{"move": "push_in", "dur": 1.0, "zoom": 0.1}],
       "moments": {}}
SD = {"version": 1, "duration_s": 30.0}


def _w(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def study(tmp_path):
    runs = tmp_path / "runs"
    words = [{"w": f"w{i}." if i % 5 == 4 else f"w{i}", "start": i * 0.3} for i in range(60)]
    audit = []
    for rid, (fmt, prod, lang, views, g, ag) in SPEC.items():
        an = {"format": fmt, "production": prod, "measured": {"language": lang, "duration_s": 30}}
        if g:
            an["genre"] = g
        _w(runs / rid / "anatomy.json", an)
        _w(runs / rid / "vault" / "reel.json", {"creator": "c", "views": views, "breakdown": str(tmp_path / "none")})
        _w(runs / rid / "vault" / "pieces.json", {"pieces": [{"words": words}]})
        _w(runs / rid / "camera.json", CAM)
        _w(runs / rid / "sound_design.json", SD)
        if ag:
            audit.append({"reel": rid, "genre": ag})
    _w(runs / "genres.json", {"reels": audit})
    ve.load_reels.cache_clear()
    yield runs, tmp_path / "jobs"
    ve.load_reels.cache_clear()


# ---- reference copies of the logic before genres existed

def _old_pick(kind, n, runs, min_words=40):
    kind = kind or {}
    lang = ve.LANG.get(kind.get("language") or "", kind.get("language"))
    reels = [r for r in ve.load_reels(runs) if len(r["tokens"]) >= min_words]
    reels.sort(key=lambda r: (
        bool(kind.get("format")) and r["format"] == kind["format"],
        bool(lang) and r["language"] == lang,
        bool(kind.get("production")) and r["production"] == kind["production"],
        r["views"],
    ), reverse=True)
    return reels[:n]


def _old_pick_reels(kind, runs, n=cp.PICK):
    kind = kind or {}
    reels = cp.study_reels(runs)
    prod, fmt = kind.get("production"), kind.get("format")
    both = [r for r in reels if prod and fmt and r["production"] == prod and r["format"] == fmt]
    same = [r for r in reels if prod and r["production"] == prod]
    for rows, how in ((both, f"{fmt} reels made as {prod}"), (same, f"reels made as {prod}")):
        if len(rows) >= cp.MIN_REELS:
            rows = sorted(rows, key=lambda r: -r["views"])[:n]
            return rows, how
    return [], ""


def _old_sound(kind, n, runs):
    rows = []
    for d in sorted(runs.iterdir()):
        an = sp.read_json(d / "anatomy.json")
        if not isinstance(an, dict) or an.get("format") != kind["format"]:
            continue
        vault = sp.read_json(d / "vault" / "reel.json") or {}
        rows.append({"id": d.name, "creator": vault.get("creator"), "views": vault.get("views") or 0,
                     "url": vault.get("url"), "format": an.get("format"), "production": an.get("production"),
                     "measure": SD, "audio": None,
                     "_lang": sp._lang_ok((an.get("measured") or {}).get("language"), kind.get("language"))})
    rows.sort(key=lambda r: (r["production"] == kind.get("production"), r["_lang"], r["views"]), reverse=True)
    for r in rows:
        r.pop("_lang")
    return rows[:max(0, n)]


def _old_label(kind, got):
    return f"the reel study's {len(got)} best {kind['format']} reel{'s' if len(got) != 1 else ''}"


def _variants(kind):
    yield dict(kind)
    yield {**kind, "genre": None}
    yield {**kind, "genre": ""}
    yield {**kind, "genre": "comedy"}       # one reel only: fewer than GENRE_MIN / MIN_REELS
    yield {**kind, "genre": "nonesuch"}


@pytest.mark.parametrize("kind", KINDS)
def test_no_genre_matches_old(study, kind):
    runs, jobs = study
    for k in _variants(kind):
        assert ve.pick(k, 5, runs=runs) == _old_pick(k, 5, runs)
        rows, how = cp.pick_reels(k, runs)
        orows, ohow = _old_pick_reels(k, runs)
        assert [r["id"] for r in rows] == [r["id"] for r in orows] and how == ohow and rows == orows
        if k.get("format"):
            assert sp.study_reels(k, 8, runs, jobs) == _old_sound(k, 8, runs)
            prof = sp.kind_profile(k, 3, runs, jobs)
            assert prof["source"]["label"] == _old_label(k, prof["reels"])


def test_voice_genre_leads(study):
    runs, _ = study
    kind = {"format": "story", "production": "animation", "language": "hinglish", "genre": "horror"}
    ids = [r["id"] for r in ve.pick(kind, 8, runs=runs)]
    assert set(ids[:3]) == {"r1", "r3", "r4"} and ids[0] == "r1"     # horror first; best match (animation, hindi) on top
    assert {r["id"] for r in ve.pick(kind, 3, runs=runs)} == {"r1", "r3", "r4"}


def test_audit_fallback(study):
    runs, _ = study
    got = {r["id"]: r["genre"] for r in ve.load_reels(runs)}
    assert got["r4"] == "horror" and got["r7"] == "" and got["r1"] == "horror"
    assert ve.study_genres(runs) == {"r4": "horror"}
    assert ve.study_genres(runs / "nope") == {}
    (runs / "genres.json").write_text("{bad")
    assert ve.study_genres(runs) == {}


def test_camera_genre_tiers(study):
    runs, _ = study
    # tech animation: r2, r5 (list), r8 -> 2 story ones, 3 in all: the second tier
    rows, how = cp.pick_reels({"production": "animation", "format": "story", "genre": "tech"}, runs)
    assert how == "tech reels made as animation" and [r["id"] for r in rows] == ["r8", "r2", "r5"]
    rows, how = cp.pick_reels({"production": "talking_head", "format": "story", "genre": "horror"}, runs)
    assert (rows, how) == ([], "")                       # only 2 talking heads: too few, as today
    rows, how = cp.pick_reels({"production": "animation", "format": "story", "genre": "horror"}, runs)
    assert how == "story reels made as animation"        # two horror animation reels: too few


def test_camera_genre_first_tier(tmp_path):
    runs = tmp_path / "runs"
    for i in range(4):
        _w(runs / f"x{i}" / "anatomy.json", {"format": "story", "production": "animation", "genre": "horror"})
        _w(runs / f"x{i}" / "camera.json", CAM)
        _w(runs / f"x{i}" / "vault" / "reel.json", {"views": i})
    _w(runs / "y" / "anatomy.json", {"format": "story", "production": "animation", "genre": "tech"})
    _w(runs / "y" / "camera.json", CAM)
    _w(runs / "y" / "vault" / "reel.json", {"views": 99})
    rows, how = cp.pick_reels({"production": "animation", "format": "story", "genre": "horror"}, runs)
    assert how == "horror story reels made as animation" and [r["id"] for r in rows] == ["x3", "x2", "x1", "x0"]


def test_sound_genre_leads_and_labels(study):
    runs, jobs = study
    kind = {"format": "story", "production": "animation", "language": "hinglish", "genre": "horror"}
    got = sp.study_reels(kind, 3, runs, jobs)
    assert [r["id"] for r in got] == ["r1", "r3", "r4"] and all("_genre" not in r for r in got)
    assert set(got[0]) == set(_old_sound(kind, 1, runs)[0])
    prof = sp.kind_profile(kind, 3, runs, jobs)
    assert prof["source"]["label"] == "the reel study's 3 best horror story reels"
    prof = sp.kind_profile(kind, 4, runs, jobs)           # a fourth reel that is not horror: today's label
    assert prof["source"]["label"] == "the reel study's 4 best story reels"


def test_the_study_and_the_rulebook_share_one_genre_list():
    """The reel study tags reels with the same base genres a story's kind uses (ADR 0043, 0044)."""
    import ast

    from reelgen import rulebook
    from reelgen.config import ROOT

    tree = ast.parse((ROOT / "examples" / "reel-study" / "game" / "genres.py").read_text(encoding="utf-8"))
    found = next(ast.literal_eval(n.value) for n in tree.body
                 if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "GENRES" for t in n.targets))
    assert found == list(rulebook.GENRES)
