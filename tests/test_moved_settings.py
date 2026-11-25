"""Caption, sound-mix and motion numbers moved out of code into the rulebook (rules animation.caption-style,
sound.mix-levels, animation.motion-timing): today's values change nothing, a changed setting changes the output."""
import json
import re

from reelgen import captions, composer, kitsettings as ks, rulebook, sound
from reelgen.config import ROOT, load_config
from reelgen.job import Job

FIX = ROOT / "tests/fixtures"
PLAN = json.loads((FIX / "plan_sample.json").read_text())
CREATIVE = json.loads((FIX / "creative_sample.json").read_text())


def _html(tmp_path, cfg):
    job = Job.load("lucknow-p1")
    out = composer.assemble(job, cfg, PLAN, job.read_json("bible.json"), CREATIVE, tmp_path)
    return (out / "index.html").read_text()


def test_default_cfg_gives_the_same_page_as_before_the_move(tmp_path):
    assert _html(tmp_path, load_config()) == (FIX / "index_baseline.html").read_text()


def test_published_default_values_change_nothing(tmp_path):
    cfg = {**load_config(), **ks.ALL_DEFAULTS, **sound.MIX_DEFAULTS}
    assert _html(tmp_path, cfg) == (FIX / "index_baseline.html").read_text()


def test_kit_js_defaults_equal_python_defaults():
    js = (ROOT / "assets/kit/kit.js").read_text()
    got = {}
    # the motion grammar (0037), acting choices (0038), drawings (0040), smears and fidgets (0042), merged into DEF
    for table in ("DEF", "GRAMMAR", "ACTING", "DRAWING", "SMEAR", "FIDGET"):
        body = re.search(r"var " + table + r" = \{(.*?)\};", js, re.S).group(1)
        got.update({k: json.loads(v) for k, v in re.findall(r"(\w+):\s*([^,\s][^,]*?)(?:,|\s*$)", body.replace("\n", " "))})
    assert got == ks.KIT_DEFAULTS


def test_every_default_has_a_rulebook_setting():
    keys = {s["key"] for r in rulebook.draft()["rules"] for s in r["settings"]}
    want = {k for k in {**ks.ALL_DEFAULTS, **sound.MIX_DEFAULTS} if k.split("_")[0] in ("caption", "mix", "motion")}
    assert want <= keys, sorted(want - keys)


def test_caption_chunk_size_setting():
    words = [{"w": w, "start": i * 0.1, "end": i * 0.1 + 0.08} for i, w in enumerate("a b c d e f g h".split())]
    assert [len(g["words"]) for g in captions.group_captions(words, **captions.group_kwargs({}))] == [4, 4]
    assert [len(g["words"]) for g in captions.group_captions(words, **captions.group_kwargs({"caption_max_words": 2}))] == [2] * 4


def test_caption_look_and_pop_in_settings(tmp_path):
    h = _html(tmp_path, {**load_config(), "caption_font_size": 90, "caption_band_y": 900, "caption_stroke_px": 6,
                          "caption_rise_dur": 0.3, "caption_pop_start_scale": 0.7})
    assert "font-size:90px; line-height:1.12" in h and "top:900px; width:1080px" in h and "-6px -6px 0 #120a06" in h
    assert '"settings": {' in h or '"settings":{' in h
    reel = json.loads(re.search(r"window\.REEL = (\{.*?\});</script>", h, re.S).group(1).replace("<\\/", "</"))
    assert reel["settings"] == {"caption_rise_dur": 0.3, "caption_pop_start_scale": 0.7}


def test_motion_settings_reach_the_page_and_blinks(tmp_path):
    h = _html(tmp_path, {**load_config(), "motion_breath_period": 2.4, "motion_prop_slide_dur": 0.9})
    reel = json.loads(re.search(r"window\.REEL = (\{.*?\});</script>", h, re.S).group(1).replace("<\\/", "</"))
    assert reel["settings"] == {"motion_breath_period": 2.4, "motion_prop_slide_dur": 0.9}
    a = composer.blink_times("s1", "x", 0.0, 30.0)
    b = composer.blink_times("s1", "x", 0.0, 30.0, {"motion_blink_gap_min": 5.0, "motion_blink_gap_spread": 1.0})
    assert len(b) < len(a) and all(4.99 <= y - x <= 6.01 for x, y in zip(b, b[1:]))


def test_transition_length_setting():
    plan = {"shots": [{"id": "a", "start": 0, "end": 2}, {"id": "b", "start": 2, "end": 4, "transition_in": "whip_pan"}]}
    assert composer.shot_groups(plan)[1]["dur"] == 0.35
    g = composer.shot_groups(plan, {"motion_whip_dur": 0.5})[1]
    assert (g["dur"], g["overlap"]) == (0.5, 0.5)


def test_music_level_and_ducking_in_the_mix_plan():
    assert sound.mixv({}, "mix_music_db") == sound.MUSIC_DB == -24.0
    assert sound.mixv({"mix_music_db": -30}, "mix_music_db") == -30
    assert sound.mixv({"mix_duck_db": 8}, "mix_duck_db") == 8
    base = sound.build_mix(48000, "v.wav", [], [{"file": "s.wav", "start": 1, "dur": 5, "applied_db": -8}], [(0, 1)])[1]
    short = sound.build_mix(48000, "v.wav", [], [{"file": "s.wav", "start": 1, "dur": 5, "applied_db": -8}], [(0, 1)],
                            sfx_max=2.0, sfx_tail_fade=0.5)[1]
    assert "atrim=0:5.000" in base and "atrim=0:2.000" in short and "d=0.5" in short
    assert sound.applied_gain(-24.0, -30.0, None, voice_lufs=-14.0) == -14.0 - 24.0 + 30.0


def test_assemble_shifts_only_when_given(tmp_path):
    from reelgen.config import load_config
    cfg, job = load_config(), Job.load("lucknow-p1")
    bible = job.read_json("bible.json")
    plain = composer.assemble(job, cfg, PLAN, bible, CREATIVE, tmp_path / "a")
    none = composer.assemble(job, cfg, PLAN, bible, CREATIVE, tmp_path / "b", shifts={"s1": 0.0})
    assert (plain / "index.html").read_text() == (none / "index.html").read_text() == (FIX / "index_baseline.html").read_text()
    sid = PLAN["shots"][1]["id"]
    out = composer.assemble(job, cfg, PLAN, bible, CREATIVE, tmp_path / "c", shifts={sid: 1.25, "x": 0})
    html = (out / "index.html").read_text()
    assert f'"shift":{{"{sid}":1.25}}' in html and "x" not in html.split('"shift":')[1].split("}")[0]
