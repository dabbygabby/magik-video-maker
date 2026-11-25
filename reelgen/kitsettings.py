"""Defaults of the caption look and the motion timing: the rulebook's `caption_*` and `motion_*` settings (rules
animation.caption-style and animation.motion-timing) override them; these are today's values.

Python reads them with `get(cfg, key)`. The ones assets/kit/kit.js plays are sent to the page by
`kit_overrides(cfg)` (only the keys whose value differs from the default, so a default composition is unchanged);
`KIT_DEFAULTS` here must equal the `DEF` table at the top of kit.js (a test checks it)."""
from __future__ import annotations

# --- captions: how words are grouped (captions.group_captions) and how the caption band looks (composer CSS)
CAPTION_BOX_H = 600     # the #captions box (composer CSS); each caption is centred in it, top at caption_band_y
CAP_HEIGHT = 0.7        # capital-letter height as a share of the font size (what the reel study measures)

CAPTION_DEFAULTS: dict = {
    "caption_max_words": 4, "caption_max_chars": 16, "caption_pause": 0.15, "caption_hold": 0.25,
    "caption_min_dur": 0.35, "caption_comma_min_words": 2,
    "caption_font_size": 72, "caption_card_font_size": 68, "caption_band_y": 814, "caption_width": 500,
    "caption_line_height": 1.12, "caption_stroke_px": 4, "caption_shadow_opacity": 0.8,
    "caption_scrim_opacity": 0.64,
}

# --- what kit.js plays (captions and motion); same names and values as kit.js `DEF`
KIT_DEFAULTS: dict = {
    "caption_rise_dur": 0.2, "caption_stagger_max": 0.06, "caption_entrance_window": 0.35, "caption_pill_dur": 0.18,
    "caption_pop_start_scale": 0.9, "caption_pop_dur": 0.12, "caption_fade_out": 0.1,
    "motion_cam_ease": "power2.inOut", "motion_cont_move": 0.5, "motion_push_amount": 0.08,
    "motion_pan_min_zoom": 1.1, "motion_pan_travel": 0.8, "motion_drift_lo": 1.04, "motion_drift_hi": 1.06,
    "motion_drift_x": 14, "motion_drift_y": 6, "motion_static_drift": 0.01,
    "motion_prop_ease": "back.out(1.4)", "motion_prop_slide_dur": 0.5, "motion_prop_pop_dur": 0.4,
    "motion_prop_slide_px": 120, "motion_prop_pop_from": 0.6, "motion_prop_fade_dur": 0.3,
    "motion_breath_amp": 1.012, "motion_breath_period": 1.6, "motion_blink_dur": 0.06, "motion_blink_closed": 0.1,
    "motion_whip_blur_px": 22, "motion_zoom_through_scale": 1.7, "motion_zoom_in_from": 1.15,
    "motion_flash_in": 0.05, "motion_flash_out": 0.1,
    "motion_crash_amount": 0.35, "motion_crash_dur": 0.22, "motion_crash_overshoot": 0.03, "motion_crash_settle": 0.3,
    "motion_crash_kick_px": 10, "motion_whip_cam_dur": 0.3, "motion_whip_travel": 0.9, "motion_whip_smear_px": 48,
    "motion_shake_px": 7, "motion_shake_rot": 0.6, "motion_shake_hz": 5,
    "motion_orbit_deg": 30, "motion_orbit_px": 150, "motion_orbit_zoom": 1.12,
}

# --- motion read by Python: blinks (composer.blink_times) and transition lengths (composer.shot_groups)
MOTION_DEFAULTS: dict = {
    "motion_blink_first_min": 0.8, "motion_blink_first_spread": 2.2,
    "motion_blink_gap_min": 2.0, "motion_blink_gap_spread": 3.0,
    "motion_dissolve_dur": 0.6, "motion_whip_dur": 0.35, "motion_zoom_through_dur": 0.5,
    "motion_flash_dur": 0.15, "motion_dip_dur": 0.6,
}

ALL_DEFAULTS: dict = {**CAPTION_DEFAULTS, **KIT_DEFAULTS, **MOTION_DEFAULTS}


def get(cfg: dict | None, key: str):
    """The setting from the config (the rulebook's), else today's value."""
    return (cfg or {}).get(key, ALL_DEFAULTS[key])


def kit_overrides(cfg: dict | None) -> dict:
    """The kit.js settings whose value differs from the default (what the composer puts on the page)."""
    cfg = cfg or {}
    return {k: cfg[k] for k, d in KIT_DEFAULTS.items() if k in cfg and cfg[k] != d}
