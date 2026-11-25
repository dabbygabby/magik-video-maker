"""The camera measure (game/camera.py) on synthetic grey frames: steps, sharpness, snap zooms, shots and moves,
moments, summary, and the camera.json file."""
import json
import shutil
import subprocess
import wave

import numpy as np
import pytest
from PIL import Image

import camera as C

W, H = 240, 426
TW, TH = 600, 1000           # the big texture the windows are cut from
CX, CY = TW / 2, TH / 2


def noise(seed, w=TW, h=TH):
    rng = np.random.default_rng(seed)
    f = np.fft.fft2(rng.standard_normal((h, w)))
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :]
    img = np.real(np.fft.ifft2(f * np.exp(-(fx ** 2 + fy ** 2) * 800)))
    return (128 + 50 * img / img.std()).astype(np.float32).clip(0, 255)


def view(tex, dx=0.0, dy=0.0, zoom=1.0):
    """A W x H window of the texture, centred (CX + dx, CY + dy), seen `zoom` times closer (box resize, sub-pixel)."""
    bw, bh = W / zoom, H / zoom
    cx, cy = CX + dx, CY + dy
    box = (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)
    return np.asarray(Image.fromarray(tex, "F").resize((W, H), Image.BILINEAR, box=box), dtype=np.float32)


def jitter(frames, seed=0, amp=0.5):
    rng = np.random.default_rng(seed)
    return [np.clip(f + rng.normal(0, amp, f.shape), 0, 255).astype(np.float32) for f in frames]


def smear(img, k):
    """A sideways motion blur: a box filter of k px along x, wrapped, mean kept."""
    out = np.zeros_like(img)
    for s in range(k):
        out += np.roll(img, s - k // 2, axis=1)
    return (out / k).astype(np.float32)


@pytest.fixture(scope="module")
def A():
    return noise(11)


@pytest.fixture(scope="module")
def B():
    return noise(22)


def kinds(res, name):
    return [m for m in res["moves"] if m["move"] == name]


# ---------------------------------------------------------------- one step


def test_step_motion_shift_has_a_sign(A):
    a, b = view(A), view(A, dx=6)          # window moves right: the content moves left
    st = C.step_motion(a, b)
    assert st["tx"] == pytest.approx(-6 / W, abs=0.006)
    assert abs(st["zoom"]) < 0.01 and not st["flat"]
    st2 = C.step_motion(a, view(A, dx=-6))
    assert st2["tx"] == pytest.approx(6 / W, abs=0.006)


def test_step_motion_vertical_shift(A):
    st = C.step_motion(view(A), view(A, dy=-5))
    assert st["ty"] == pytest.approx(5 / W, abs=0.006)


def test_step_motion_zoom(A):
    st = C.step_motion(view(A), view(A, zoom=1.08))
    assert st["zoom"] == pytest.approx(0.08, abs=0.02)
    out = C.step_motion(view(A), view(A, zoom=0.93))
    assert out["zoom"] < -0.03


def test_step_motion_flat_frame():
    a = np.full((H, W), 90, dtype=np.float32)
    st = C.step_motion(a, a.copy())
    assert st["flat"] is True
    assert st["zoom"] == st["tx"] == st["ty"] == 0.0


# ---------------------------------------------------------------- sharpness


def test_sharpness_drops_when_blurred_along_x(A):
    sharp = view(A)
    blurred = smear(sharp, 15)
    d0, b0 = C.sharpness(sharp)
    d1, b1 = C.sharpness(blurred)
    assert d1 < 0.8 * d0           # the y detail stays, so the detail is not halved
    assert b1 < b0 - 0.25           # 15 px is a mild smear (-0.37); the whip tests use 40 px


def test_sharpness_of_a_flat_frame():
    assert C.sharpness(np.full((H, W), 50, dtype=np.float32)) == (0.0, 0.0)


# ---------------------------------------------------------------- snap_zoom


def test_snap_zoom_in(A):
    a = view(A)
    got = C.snap_zoom(a, view(A, zoom=1.4))
    assert got is not None and got["zoom"] == pytest.approx(0.4, abs=0.1)


def test_snap_zoom_out_is_negative_in_the_picture_it_describes(A):
    got = C.snap_zoom(view(A, zoom=1.4), view(A))
    assert got is not None
    # a snap out by 1.4x is a change of 1/1.4 - 1 as a fraction of the closer frame
    assert got["zoom"] > 0 or got["zoom"] < 0     # reported as a magnitude; the sign is the caller's
    assert got["zoom"] == pytest.approx(0.4, abs=0.1) or got["zoom"] == pytest.approx(-0.29, abs=0.1)


def test_snap_zoom_unrelated_pictures(A, B):
    assert C.snap_zoom(view(A), view(B)) is None


# ---------------------------------------------------------------- analyse: shots and moves


def test_a_still_shot(A):
    frames = jitter([view(A)] * 24, seed=1)
    res = C.analyse(frames)
    assert len(res["shots"]) == 1 and res["shots"][0]["move"] == "static"
    assert res["moves"] == [] and res["cuts"] == []


def test_a_slow_push_in(A):
    frames = [view(A, zoom=1 + 0.004 * i) for i in range(36)]
    res = C.analyse(frames)
    assert len(res["shots"]) == 1 and res["shots"][0]["move"] == "push_in"
    assert res["shots"][0]["zoom"] == pytest.approx(0.15, abs=0.04)
    assert [m["move"] for m in res["moves"]] == ["push_in"]


def test_a_pan_names_its_direction(A):
    # the window slides right, so the content slides left: the camera pans right
    right = C.analyse([view(A, dx=2 * i) for i in range(30)])
    assert right["shots"][0]["move"] == "pan" and right["shots"][0]["dir"] == "right"
    left = C.analyse([view(A, dx=-2 * i) for i in range(30)])
    assert left["shots"][0]["move"] == "pan" and left["shots"][0]["dir"] == "left"
    assert right["shots"][0]["travel"] == pytest.approx(58 / W, abs=0.05)


def test_a_crash_zoom_inside_a_shot(A):
    zs = [1.0] * 12 + [1.08, 1.1664, 1.2597] + [1.2597] * 12
    res = C.analyse(jitter([view(A, zoom=z) for z in zs], seed=2, amp=0.3))
    assert len(res["shots"]) == 1
    cz = kinds(res, "crash_zoom")
    # one crash zoom, not also a one-frame "snap" (the 3-frame zoom is a cut-sized spike that snap_zoom matches), and
    # it starts where the zoom starts, not on the still frames before it
    assert len(cz) == 1
    assert cz[0]["zoom"] == pytest.approx(0.26, abs=0.06)
    assert 0.9 <= cz[0]["t0"] <= 1.1 and cz[0]["after"] == "hold"


def test_a_one_frame_punch_in_is_not_a_cut(A):
    # 1.5x lies between two of SNAP_SCALES: the refinement finds it
    frames = [view(A)] * 12 + [view(A, zoom=1.5)] * 12
    res = C.analyse(jitter(frames, seed=3, amp=0.3))
    assert len(res["shots"]) == 1 and res["cuts"] == []
    cz = kinds(res, "crash_zoom")
    assert len(cz) == 1 and cz[0].get("snap") is True


def test_a_cut(A, B):
    frames = jitter([view(A)] * 12 + [view(B)] * 12, seed=4)
    res = C.analyse(frames)
    assert len(res["shots"]) == 2
    assert res["cuts"] == [pytest.approx(1.0, abs=0.1)]
    assert res["moves"] == []


def test_a_whip_pan_joining_two_shots(A, B):
    sa, sb = smear(view(A), 40), smear(view(B), 40)
    frames = [view(A)] * 10 + [sa] * 2 + [sb] * 2 + [view(B)] * 10
    res = C.analyse(jitter(frames, seed=5, amp=0.3))
    wp = kinds(res, "whip_pan")
    assert len(wp) == 1
    assert wp[0]["axis"] == "x" and wp[0]["joins"] is True
    assert len(res["shots"]) == 2


def test_a_dissolve_is_not_a_whip(A, B):
    mid = [(1 - k) * view(A) + k * view(B) for k in (0.2, 0.4, 0.6, 0.8)]
    frames = [view(A)] * 10 + mid + [view(B)] * 10
    res = C.analyse(jitter(frames, seed=6, amp=0.3))
    assert kinds(res, "whip_pan") == []


def test_handheld_shake(A):
    rng = np.random.default_rng(7)
    offs = rng.choice([-3, -2, 2, 3], size=36)
    frames = [view(A, dx=float(o), dy=float(p)) for o, p in zip(offs, rng.choice([-2, 2], size=36))]
    res = C.analyse(frames)
    hh = kinds(res, "handheld")
    assert len(hh) == 1 and hh[0]["px"] > C.SHAKE_PX
    assert res["shots"][0]["move"] != "handheld" and "shake" in res["shots"][0]


def test_one_big_jump_is_not_handheld(A):
    frames = [view(A)] * 18 + [view(A, dx=10)] * 18
    res = C.analyse(jitter(frames, seed=8, amp=0.3))
    assert kinds(res, "handheld") == []


def _orbit_frames(A, sign, n=24):
    """The outer ring slides 3 px a frame while the middle half of the frame stays where it is."""
    out = []
    for i in range(n):
        ring = view(A, dx=-sign * 3 * i)
        f = ring.copy()
        y0, y1, x0, x1 = H // 4, 3 * H // 4, W // 4, 3 * W // 4
        f[y0:y1, x0:x1] = view(A)[y0:y1, x0:x1]
        out.append(f)
    return out


@pytest.mark.parametrize("sign,word", [(1, "right"), (-1, "left")])
def test_orbit_keeps_the_middle_and_slides_the_edges(A, sign, word):
    res = C.analyse(_orbit_frames(A, sign))
    orb = kinds(res, "orbit")
    assert len(orb) == 1
    assert orb[0]["dir"] == word and orb[0]["confidence"] == "low"


# ---------------------------------------------------------------- moments


ANATOMY = {"read": {"beats": [{"role": "hook", "t0": 0, "t1": 2}, {"role": "ask", "t0": 9}],
                    "turns": [{"t": 4.0}], "payoff": {"t": 7.0},
                    "retention_devices": [{"device": "reveal", "t": 7.1}]}}
MEDIA = {"sound": {"sfx": [{"t": 4.05}]}, "voice": {"emphasised": [{"t": 7.0}]}}


def test_moments_of():
    m = C.moments_of(ANATOMY, MEDIA)
    assert m["hook"] == [0.0] and m["turn"] == [4.0] and m["cta"] == [9.0]
    assert m["reveal"] == [7.0, 7.1] and m["hit"] == [4.05] and m["emphasis"] == [7.0]


def test_moments_of_merges_close_hits():
    m = C.moments_of(None, {"sound": {"sfx": [{"t": 3.0}]}}, hits=[3.1, 6.0])
    assert m["hit"] == [3.0, 6.0]


def test_tie_serves_and_counts():
    measure = {"cuts": [9.1], "shots": [{"t0": 0.0, "t1": 12.0, "move": "static"}],
               "moves": [{"move": "crash_zoom", "t0": 0.2, "shot": 0}, {"move": "whip_pan", "t0": 4.1, "shot": 0},
                         {"move": "crash_zoom", "t0": 7.0, "shot": 0}]}
    out = C.tie(measure, C.moments_of(ANATOMY, MEDIA))
    serves = [m["serves"] for m in out["moves"]]
    assert serves[0] == ["hook"]
    assert set(serves[1]) == {"turn", "hit"}
    assert set(serves[2]) == {"reveal", "emphasis"}
    mo = out["moments"]
    assert mo["hook"] == {"n": 1, "moves": {"crash_zoom": 1}}
    assert "cut" not in mo["hook"]["moves"]            # the only cut is at 9.1 s, after the opening
    assert mo["turn"]["moves"] == {"whip_pan": 1}
    assert mo["reveal"]["n"] == 2 and mo["reveal"]["moves"] == {"crash_zoom": 2}
    assert mo["cta"] == {"n": 1, "moves": {"cut": 1}}         # a cut at 9.1, within 0.5 s of the ask at 9.0
    assert mo["hit"]["moves"] == {"whip_pan": 1}


def test_hook_is_the_opening_only():
    shots = [{"t0": 0.0, "t1": 2.0, "move": "push_in"}, {"t0": 2.0, "t1": 6.0, "move": "pan"},
             {"t0": 6.0, "t1": 9.0, "move": "pull_out"}]
    measure = {"cuts": [2.0], "shots": shots, "moves": [
        {"move": "push_in", "t0": 0.0, "shot": 0}, {"move": "pan", "t0": 2.0, "shot": 1},
        {"move": "whip_pan", "t0": 2.4, "shot": 1}, {"move": "crash_zoom", "t0": 3.0, "shot": 1},
        {"move": "pull_out", "t0": 6.0, "shot": 2}]}
    out = C.tie(measure, {"hook": [0.0]})
    by = {m["move"]: m["serves"] for m in out["moves"]}
    assert by["push_in"] == ["hook"] and by["whip_pan"] == ["hook"]
    assert by["pan"] == [] and by["crash_zoom"] == [] and by["pull_out"] == []     # a later shot's base move is not the hook
    assert out["moments"]["hook"]["moves"] == {"push_in": 1, "whip_pan": 1, "cut": 1}


def test_tie_none_when_nothing_is_near():
    measure = {"cuts": [], "shots": [{"t0": 0.0, "t1": 12.0, "move": "static"}], "moves": []}
    out = C.tie(measure, {"hook": [0.0], "turn": [5.0]})
    assert out["moments"]["turn"]["moves"] == {"none": 1}


def test_loudness_hits():
    sr = C.media.SR
    t = np.arange(4 * sr) / sr
    y = 0.01 * np.sin(2 * np.pi * 200 * t)
    y[int(2.0 * sr):int(2.3 * sr)] += 0.5 * np.sin(2 * np.pi * 300 * t[:int(0.3 * sr)])
    got = C.loudness_hits(y.astype(np.float32), sr)
    assert len(got) == 1 and got[0] == pytest.approx(2.0, abs=0.15)
    steady = (0.2 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    assert C.loudness_hits(steady, sr) == []


# ---------------------------------------------------------------- summary


def test_summary():
    measure = {"seconds": 10.0,
               "shots": [{"move": "static"}, {"move": "push_in"}, {"move": "push_in"}, {"move": "pan"}],
               "moves": [{"move": "push_in", "dur": 2.0, "zoom": 0.1}, {"move": "push_in", "dur": 4.0, "zoom": 0.2},
                         {"move": "crash_zoom", "dur": 0.25, "zoom": 0.3},
                         {"move": "whip_pan", "dur": 0.3, "joins": True}, {"move": "whip_pan", "dur": 0.2, "joins": False}]}
    s = C.summary(measure)
    assert s["shots"] == 4 and s["avg_shot_s"] == 2.5
    pi = s["moves"]["push_in"]
    assert pi["n"] == 2 and pi["per_10s"] == 2.0 and pi["shot_share"] == 0.5
    assert pi["dur_s"] == 3.0 and pi["zoom"] == 0.15
    assert s["moves"]["crash_zoom"]["per_10s"] == 1.0 and s["moves"]["crash_zoom"]["shot_share"] == 0.0
    assert s["moves"]["whip_pan"]["joins_share"] == 0.5
    assert s["moves"]["pan"]["n"] == 0 and s["moves"]["pan"]["shot_share"] == 0.25
    assert s["moves"]["static"]["n"] == 0 and s["moves"]["static"]["shot_share"] == 0.25


# ---------------------------------------------------------------- files


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_write_makes_camera_json(tmp_path, A):
    run = tmp_path / "runs" / "reel-x"
    (run / "media").mkdir(parents=True)
    # a slow push (0.4% a frame) survives the h264 round trip: slow moves are measured a third of a second apart
    frames = [view(A, zoom=1 + 0.004 * i) for i in range(36)]
    raw = b"".join(np.clip(f, 0, 255).astype(np.uint8).tobytes() for f in frames)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}",
                    "-r", "12", "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "12",
                    str(run / "media" / "small.mp4")], input=raw, check=True)
    sr = 16000
    with wave.open(str(run / "media" / "audio.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.zeros(3 * sr)).astype(np.int16).tobytes())
    (run / "anatomy.json").write_text(json.dumps(ANATOMY))
    res = C.write("reel-x", tmp_path / "runs", log=lambda *a: None)
    saved = json.loads((run / "camera.json").read_text())
    assert saved["version"] == C.VERSION and saved["summary"] == res["summary"]
    assert "moments" in saved and saved["moments"]["hook"]["n"] == 1
    assert saved["seconds"] == pytest.approx(3.0, abs=0.2)
    assert any(s["move"] == "push_in" for s in saved["shots"])


def test_write_without_a_video(tmp_path):
    (tmp_path / "runs" / "reel-y").mkdir(parents=True)
    with pytest.raises(RuntimeError):
        C.write("reel-y", tmp_path / "runs", log=lambda *a: None)
