"""A story's own rule numbers (story.json `settings`) override the rulebook's for that story only."""
from reelgen.studio import stories


def test_own_settings_take_known_numbers_only():
    cfg = {"caption_font_size": 72, "shot_max": 4.0, "caption_script": "roman", "show_counter": False}
    raw = {"settings": {"caption_font_size": 116, "shot_max": 3, "caption_script": "devanagari", "show_counter": True,
                        "made_up": 5}}
    out = stories.own_settings(cfg, raw)
    assert out["caption_font_size"] == 116 and out["shot_max"] == 3
    assert out["caption_script"] == "roman" and out["show_counter"] is False and "made_up" not in out
    assert out["own_settings"] == {"caption_font_size": 116, "shot_max": 3}


def test_no_settings_changes_nothing():
    cfg = {"caption_font_size": 72}
    assert stories.own_settings(cfg, {}) is cfg
    assert stories.own_settings(cfg, {"settings": {"made_up": 1}}) is cfg


def test_a_story_can_switch_the_analysts_off_for_itself():
    cfg = {"analysts_on": True, "show_counter": False}
    out = stories.own_settings(cfg, {"settings": {"analysts_on": False, "show_counter": True}})
    assert out["analysts_on"] is False and out["show_counter"] is False
    assert out["own_settings"] == {"analysts_on": False}
