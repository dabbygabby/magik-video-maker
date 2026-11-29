"""The meme hook style (styles.HOOK_STYLES): a look can open on its premise as a full-width white caption."""
from reelgen import composer, styles


def test_meme_hook_card_gets_its_class_and_other_cards_do_not():
    plan = {"cards": [{"kind": "hook", "text": "POV: day one back", "start": 0, "end": 3},
                      {"kind": "twist", "text": "plot twist", "start": 5, "end": 7}]}
    html = composer._cards_html(plan, "meme")
    assert 'class="card hook meme"' in html and 'class="card twist"' in html
    assert 'class="card hook"' in composer._cards_html(plan)          # the default stays the pill


def test_every_built_in_look_defaults_to_the_pill():
    assert set(styles.HOOK_STYLES) == {"pill", "meme"}
    for name in styles.RENDER:
        assert styles.RENDER[name]["hook_style"] == "pill"


def test_a_look_can_ask_for_the_meme(tmp_path, monkeypatch):
    look = tmp_path / "mylook"; look.mkdir()
    (look / "render.json").write_text('{"hook_style": "meme"}')
    monkeypatch.setattr(styles, "LIB_LOOKS", tmp_path)
    assert styles.look_tokens("mylook")["hook_style"] == "meme"
