"""Defaults of the caption look, the motion timing and the motion grammar: the rulebook's `caption_*` and `motion_*`
settings (rules animation.caption-style, animation.motion-timing and animation.motion-grammar) override them.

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

# --- the motion grammar every character move follows (rule animation.motion-grammar, decision 0037): anticipation,
# follow-through, squash and stretch that keeps volume, arcs, impacts. Kept apart from the table above so other
# kit settings can be added there without touching these; kit.js keeps the same numbers in its `GRAMMAR` table.
GRAMMAR_DEFAULTS: dict = {
    "motion_anticipation": 0.15,      # share of a move the counter-move before it takes
    "motion_anticipation_dur": 0.13,  # s the counter-move lasts (3-6 frames)
    "motion_lag": 0.033,              # s each joint further down a limb starts later (shoulder 1, elbow and head 2, wrist 3)
    "motion_overshoot": 0.15,         # how much more each joint down a limb overshoots than the one before
    "motion_follow": 0.35,            # share of a body move the head trails by, then overshoots
    "motion_lean": 3,                 # degrees a body leans back before setting off, and past the stop when it arrives
    "motion_stop_slide": 0.02,        # share of a walk or step the actor slides past the end before settling
    "motion_settle": 0.35,            # s a stop or a landing takes to settle
    "motion_squash": 0.08,            # impact squash (flinch, landing, a pose change), area kept
    "motion_contact_squash": 0.03,    # squash when a walking foot lands
    "motion_turn_dip": 0.03,          # how far a turning drawing dips (squash) mid-swap
    "motion_face_squash": 0.05,       # the face squashes, then stretches, on surprise
    "motion_stretch": 0.06,           # stretch along a fast move
    "motion_fast_px": 900,            # px a second (at scale 1) above which a move is fast enough to stretch
    "motion_arc": 0.08,               # lift of a step's path, as a share of its length
    "motion_look_arc": 0.2,           # curve of an eye look, as a share of its travel
    "motion_eye_lead": 0.08,          # s the eyes move before the head on a tilt or a turn
    "motion_impact_ease": "expo.out", # an impact: full speed at contact, slow out
}
KIT_DEFAULTS.update(GRAMMAR_DEFAULTS)

# --- acting choices (rule animation.acting-choices, decision 0038): each move's `speed` and `size` from the
# storyboard, an accent on big moves, poses on twos per look. kit.js keeps the same numbers in its `ACTING` table.
ACTING_DEFAULTS: dict = {
    "acting_speed_snap": 0.35,   # a snap arrives in this share of a normal move's time (about 0.1 s); it lets go
    "acting_speed_quick": 0.6,   # ... in the square root of it, and its wind-up and settle scale the same way
    "acting_speed_slow": 2.6,    # a slow move: about 0.7 s in
    "acting_size_small": 0.6,    # how far a move goes, times its normal amount (a listener's small reaction)
    "acting_size_big": 1.5,
    "acting_size_huge": 2.0,
    "acting_size_max": 2.2,      # no move goes further than this many times its normal amount (with the push and the dial)
    "acting_push": 0.2,          # a snap's extreme goes this much further, a quick one half as much
    "acting_accent_big": 2,      # frames a big move holds its extreme before it settles into the pose
    "acting_accent_huge": 4,
    "acting_dial": 1.0,          # the look's cartoony dial's share of every size (with_dial sets it; not a rule)
    "motion_steps": 1,           # poses step every this many frames: 1 on ones, 2 on twos (a look says), 3 on threes
    "walk_mood_amount": 1.0,     # how strongly a walk's mood changes it (0 a plain walk)
}
KIT_DEFAULTS.update(ACTING_DEFAULTS)

# --- drawings (rules animation.drag-layer and animation.anti-twinning, decision 0040): floppy parts swing as damped
# springs, idle is never a mirror image. kit.js keeps the same numbers in its `DRAWING` table.
DRAWING_DEFAULTS: dict = {
    "drag_freq": 2.0,         # Hz a floppy part of data-drag 0.5 swings at (a floppier one slower, a stiffer one faster)
    "drag_damping": 0.45,     # damping ratio: how fast a swing dies down (1 = it never swings back past)
    "drag_gain": 1.0,         # how strongly the pivot's motion drives it (1 = as physics would, more = cartoon)
    "drag_max": 35,           # degrees a part may swing either way (it eases into this limit)
    "drag_turn": 260,         # px a second of sideways kick a turn gives a part (it swings out the other way)
    "drag_fps": 15,           # how often a second the kit samples each pivot's path (the spring steps 8 times as often)
    "idle_twin": 0.65,        # the right arm's idle sway, as a share of the left's (idle is never mirrored)
    "idle_twin_phase": 0.4,   # s the right arm's idle sway starts after the left's
}
KIT_DEFAULTS.update(DRAWING_DEFAULTS)

# --- smears and fidgets (rules animation.smears and animation.fidgets, decision 0042): on a frame where a hand, a
# drawn arm, a held prop or the whole character moves faster than a threshold the kit draws half-transparent copies
# of it along its path; an idle character's small fidgets (reelgen/fidgets.py plans them, its numbers are there).
# kit.js keeps the same numbers in its `SMEAR` and `FIDGET` tables.
SMEAR_DEFAULTS: dict = {
    "smear_limb": 8,             # how fast a hand, a drawn arm or what it holds must move (its own move, the body's left out) to
                                 # smear, in the character's heights a second (on the stage, the camera left out): a snap
                                 # gesture peaks at 9-15, a normal one at 4-7, a fist pump's big swing at 10
    "smear_body": 1.4,           # how fast a whole character must move to smear, in its heights a second: a walk is 0.7, a
                                 # dash 1.5-2, a flinch 1.5 (snapped 2.8)
    "smear_full": 1.6,           # a smear fades in from its threshold and is at full strength at this many times it
    "smear_len": 0.067,          # s of the path behind the part the smear covers (2 frames)
    "smear_opacity": 0.45,       # how opaque a full-strength smear's newest copy is
    "smear_copies": 3,           # copies a smear is drawn with, spread along the path
    "smear_stretch_max": 3,      # the most a copy is stretched along the motion
    "smear_style": "stretch",    # stretch: the copies stretched into one streak; multiples: spaced copies (the look may say)
    "smear_turn": 1.8,           # how fast (heights a second) a character's turn counts on the frame it swaps drawings (0: never)
    "smear_scan": 0.45,          # the kit scans every other frame and measures frame by frame only where a part reaches this share of its threshold
}
KIT_DEFAULTS.update(SMEAR_DEFAULTS)
FIDGET_KIT_DEFAULTS: dict = {
    "fidget_shift_deg": 2.5,     # degrees a drawn character leans when its weight shifts (before its small size and the dial)
}
KIT_DEFAULTS.update(FIDGET_KIT_DEFAULTS)

# The per-look cartoony dial (0 grounded storybook ... 1 rubbery cartoon; reelgen/look_motion.py sets it per look).
# It scales the amounts of the grammar; 0.5 plays them as written. Python only: the page gets the scaled numbers.
DIAL_KEY = "motion_cartoon"
DIAL_SCALED = ("motion_anticipation", "motion_overshoot", "motion_follow", "motion_lean", "motion_stop_slide",
               "motion_squash", "motion_contact_squash", "motion_turn_dip", "motion_face_squash", "motion_stretch",
               "motion_arc", "motion_look_arc")
DIAL_FACTOR = ((0.0, 0.4), (0.5, 1.0), (1.0, 1.8))   # dial -> multiplier, straight lines between


def dial_factor(dial: float) -> float:
    d = max(0.0, min(1.0, float(dial)))
    for (a, fa), (b, fb) in zip(DIAL_FACTOR, DIAL_FACTOR[1:]):
        if d <= b:
            return fa + (fb - fa) * (d - a) / (b - a)
    return DIAL_FACTOR[-1][1]


def with_dial(cfg: dict | None) -> dict:
    """The config with the grammar amounts scaled by the look's cartoony dial (unchanged at the default 0.5). The dial
    also scales how far every acting move goes (decision 0038), by the square root of its factor: `acting_dial`; how
    floppy hair and cloth are (decision 0040): a rubbery look's parts swing further (drag_gain by the factor,
    drag_max by its root), slower and longer (drag_freq and drag_damping divided by its root), a storybook look's
    the other way; and how readily things smear (decision 0042): the speed thresholds divided by the factor, the
    opacity and length times its root, the stretch limit's excess times the factor."""
    cfg = dict(cfg or {})
    f = dial_factor(get(cfg, DIAL_KEY))
    if abs(f - 1.0) < 1e-9:
        return cfg
    for k in DIAL_SCALED:
        cfg[k] = round(float(get(cfg, k)) * f, 4)
    cfg["acting_dial"] = round(float(get(cfg, "acting_dial")) * f ** 0.5, 4)
    cfg["drag_gain"] = round(float(get(cfg, "drag_gain")) * f, 4)
    cfg["drag_max"] = round(float(get(cfg, "drag_max")) * f ** 0.5, 3)
    cfg["drag_freq"] = round(float(get(cfg, "drag_freq")) / f ** 0.5, 4)
    cfg["drag_damping"] = round(min(1.0, float(get(cfg, "drag_damping")) / f ** 0.5), 4)
    # smears (decision 0042): a rubbery look smears sooner, longer and stronger, a storybook one barely
    for k in ("smear_limb", "smear_body"):
        cfg[k] = round(float(get(cfg, k)) / f, 3)
    cfg["smear_opacity"] = round(min(0.9, float(get(cfg, "smear_opacity")) * f ** 0.5), 4)
    cfg["smear_len"] = round(float(get(cfg, "smear_len")) * f ** 0.5, 4)
    cfg["smear_stretch_max"] = round(1 + (float(get(cfg, "smear_stretch_max")) - 1) * f, 3)
    return cfg


def anticipation(cfg: dict | None) -> dict:
    """What rig.track needs for the anticipation keys of rigged gestures (already scaled by the dial)."""
    cfg = with_dial(cfg)
    return {"share": float(get(cfg, "motion_anticipation")), "dur": float(get(cfg, "motion_anticipation_dur"))}


# --- motion read by Python: blinks (composer.blink_times) and transition lengths (composer.shot_groups)
MOTION_DEFAULTS: dict = {
    "motion_blink_first_min": 0.8, "motion_blink_first_spread": 2.2,
    "motion_blink_gap_min": 2.0, "motion_blink_gap_spread": 3.0,
    "motion_dissolve_dur": 0.6, "motion_whip_dur": 0.35, "motion_zoom_through_dur": 0.5,
    "motion_flash_dur": 0.15, "motion_dip_dur": 0.6,
    "motion_cartoon": 0.5,
}

# --- the relaxed stance and the twin offsets rigged characters get (decision 0040), read by reelgen/rig.py through
# the composer; Python only (the page gets them as pose numbers and pose-track keys)
from reelgen.rig import STANCE_DEFAULTS, TWIN_DEFAULTS  # noqa: E402

ALL_DEFAULTS: dict = {**CAPTION_DEFAULTS, **KIT_DEFAULTS, **MOTION_DEFAULTS, **STANCE_DEFAULTS, **TWIN_DEFAULTS}


def get(cfg: dict | None, key: str):
    """The setting from the config (the rulebook's), else today's value."""
    return (cfg or {}).get(key, ALL_DEFAULTS[key])


def kit_overrides(cfg: dict | None) -> dict:
    """The kit.js settings whose value differs from the default (what the composer puts on the page)."""
    cfg = cfg or {}
    return {k: cfg[k] for k, d in KIT_DEFAULTS.items() if k in cfg and cfg[k] != d}
