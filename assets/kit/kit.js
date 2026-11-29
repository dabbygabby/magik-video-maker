/* ReelGen compose kit: deterministic motion for the S6 composition shell.
 * Plain browser JS, no modules. Defines window.kit.build(tl, REEL, SHOTS).
 * Everything lives on the GSAP timeline `tl` at absolute clip seconds. No clock, no unseeded randomness.
 */
(function () {
  "use strict";
  var W = 1080, H = 1920;
  // Rulebook settings (rules animation.caption-style, animation.motion-timing): the composer puts the ones that
  // differ from these defaults on REEL.settings; DEF must equal reelgen/kitsettings.py KIT_DEFAULTS.
  var DEF = {
    caption_rise_dur: 0.2, caption_stagger_max: 0.06, caption_entrance_window: 0.35, caption_pill_dur: 0.18,
    caption_pop_start_scale: 0.9, caption_pop_dur: 0.12, caption_fade_out: 0.1,
    motion_cam_ease: "power2.inOut", motion_cont_move: 0.5, motion_push_amount: 0.08,
    motion_pan_min_zoom: 1.1, motion_pan_travel: 0.8, motion_drift_lo: 1.04, motion_drift_hi: 1.06,
    motion_drift_x: 14, motion_drift_y: 6, motion_static_drift: 0.01,
    motion_prop_ease: "back.out(1.4)", motion_prop_slide_dur: 0.5, motion_prop_pop_dur: 0.4,
    motion_prop_slide_px: 120, motion_prop_pop_from: 0.6, motion_prop_fade_dur: 0.3,
    motion_breath_amp: 1.012, motion_breath_period: 1.6, motion_blink_dur: 0.06, motion_blink_closed: 0.1,
    motion_whip_blur_px: 22, motion_zoom_through_scale: 1.7, motion_zoom_in_from: 1.15,
    motion_flash_in: 0.05, motion_flash_out: 0.1,
    motion_crash_amount: 0.35, motion_crash_dur: 0.22, motion_crash_overshoot: 0.03, motion_crash_settle: 0.3,
    motion_crash_kick_px: 10, motion_whip_cam_dur: 0.3, motion_whip_travel: 0.9, motion_whip_smear_px: 48,
    motion_shake_px: 7, motion_shake_rot: 0.6, motion_shake_hz: 5,
    motion_orbit_deg: 30, motion_orbit_px: 150, motion_orbit_zoom: 1.12
  };
  // The motion grammar (decision 0037, rule animation.motion-grammar): must equal reelgen/kitsettings.py
  // GRAMMAR_DEFAULTS. The page gets these already scaled by the look's cartoony dial when it isn't the default.
  var GRAMMAR = {
    motion_anticipation: 0.15, motion_anticipation_dur: 0.13, motion_lag: 0.033, motion_overshoot: 0.15,
    motion_follow: 0.35, motion_lean: 3, motion_stop_slide: 0.02, motion_settle: 0.35, motion_squash: 0.08,
    motion_contact_squash: 0.03, motion_turn_dip: 0.03, motion_face_squash: 0.05, motion_stretch: 0.06,
    motion_fast_px: 900, motion_arc: 0.08, motion_look_arc: 0.2, motion_eye_lead: 0.08, motion_impact_ease: "expo.out"
  };
  for (var gk in GRAMMAR) DEF[gk] = GRAMMAR[gk];
  // Acting choices (decision 0038, rule animation.acting-choices): must equal reelgen/kitsettings.py ACTING_DEFAULTS.
  var ACTING = {
    acting_speed_snap: 0.35, acting_speed_quick: 0.6, acting_speed_slow: 2.6, acting_size_small: 0.6,
    acting_size_big: 1.5, acting_size_huge: 2.0, acting_size_max: 2.2, acting_push: 0.2, acting_accent_big: 2,
    acting_accent_huge: 4, acting_dial: 1.0, motion_steps: 1, walk_mood_amount: 1.0
  };
  for (var ak in ACTING) DEF[ak] = ACTING[ak];
  // Drawings (decision 0040, rules animation.drag-layer and animation.anti-twinning): must equal reelgen/kitsettings.py
  // DRAWING_DEFAULTS. The page gets the drag numbers already scaled by the look's cartoony dial when it isn't the default.
  var DRAWING = {
    drag_freq: 2.0, drag_damping: 0.45, drag_gain: 1.0, drag_max: 35, drag_turn: 260, drag_fps: 15,
    idle_twin: 0.65, idle_twin_phase: 0.4
  };
  for (var dk in DRAWING) DEF[dk] = DRAWING[dk];
  // Smears and fidgets (decision 0042, rules animation.smears and animation.fidgets): must equal reelgen/kitsettings.py
  // SMEAR_DEFAULTS and FIDGET_KIT_DEFAULTS. The page gets the smear numbers already scaled by the look's cartoony dial.
  var SMEAR = {
    smear_limb: 8, smear_body: 1.4, smear_full: 1.6, smear_len: 0.067, smear_opacity: 0.45, smear_copies: 3,
    smear_stretch_max: 3, smear_style: "stretch", smear_turn: 1.8, smear_scan: 0.45
  };
  for (var smk in SMEAR) DEF[smk] = SMEAR[smk];
  var FIDGET = { fidget_shift_deg: 2.5 };
  for (var fk in FIDGET) DEF[fk] = FIDGET[fk];
  var SET = {};
  function S(k) { return SET.hasOwnProperty(k) ? SET[k] : DEF[k]; }

  function hash(str) {
    var h = 2166136261 >>> 0;
    for (var i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619) >>> 0;
    }
    return h >>> 0;
  }

  function mulberry32(a) {
    a = a >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function num(v, d) { return typeof v === "number" && isFinite(v) ? v : d; }
  function $(id) { return document.getElementById(id); }

  // A part's pivot [x, y] in the viewBox of the pose the character has in this shot. REEL.pivots is
  // {shotId: {charId: {part: [x, y]}}}; the old shape {charId: {part: [x, y]}} is still read.
  function pivotOf(REEL, sid, cid, p) {
    var P = REEL.pivots || {};
    var a = (P[sid] && P[sid][cid]) || P[cid];
    return a && a[p];
  }
  function r3(v) { return Math.round(v * 1000) / 1000; }

  // ------------------------------------------------------------------ camera
  // The a -> b state of one shot's camera move (plan.camera), plus its focus point.
  function camState(shot) {
    var c = shot.camera || {};
    var type = c.type || "static";
    var dur = shot.end - shot.start;
    var from = num(c.from, 1), to = num(c.to, from);
    var fx = num(c.focus_x, 0.5), fy = num(c.focus_y, 0.5);
    var origin = (fx * 100) + "% " + (fy * 100) + "%";
    var a = { scale: from, x: 0, y: 0 }, b = { scale: to, x: 0, y: 0 };
    var lo = Math.min(from, to), hi = Math.max(from, to);
    var s, amt;
    if (type === "push_in") {
      if (hi - lo < 0.01) hi = lo + S("motion_push_amount");
      a.scale = lo; b.scale = hi;
    } else if (type === "pull_out") {
      if (hi - lo < 0.01) hi = lo + S("motion_push_amount");
      a.scale = hi; b.scale = lo;
    } else if (type === "pan_left" || type === "pan_right") {
      s = Math.max(hi, S("motion_pan_min_zoom"));
      amt = (s - 1) * W / 2 * S("motion_pan_travel");
      origin = "50% 50%"; fx = fy = 0.5;
      a.scale = b.scale = s;
      a.x = type === "pan_left" ? -amt : amt;
      b.x = -a.x;
    } else if (type === "tilt_up" || type === "tilt_down") {
      s = Math.max(hi, S("motion_pan_min_zoom"));
      amt = (s - 1) * H / 2 * S("motion_pan_travel");
      origin = "50% 50%"; fx = fy = 0.5;
      a.scale = b.scale = s;
      a.y = type === "tilt_up" ? -amt : amt;
      b.y = -a.y;
    } else if (type === "crash_zoom") {
      lo = from; hi = to;
      if (hi - lo < 0.1) hi = lo + S("motion_crash_amount");
      a.scale = lo; b.scale = hi;
    } else if (type === "orbit_left" || type === "orbit_right") {
      a.scale = Math.max(from, S("motion_orbit_zoom")); b.scale = Math.max(to, S("motion_orbit_zoom"));
    } else if (type === "drift" || type === "whip_pan") {
      if (hi - lo < 0.01) { lo = S("motion_drift_lo"); hi = S("motion_drift_hi"); }
      a.scale = lo; b.scale = hi;
      a.x = -S("motion_drift_x"); b.x = S("motion_drift_x"); a.y = S("motion_drift_y"); b.y = -S("motion_drift_y");
    } else { // static: a 1% drift so no frame is ever frozen
      a.scale = from; b.scale = from * (1 + S("motion_static_drift"));
      a.x = -4; b.x = 4;
    }
    return { a: a, b: b, origin: origin, fx: fx, fy: fy, dur: dur, type: type };
  }

  function ext(o, extra) {
    var r = {}, k;
    for (k in o) r[k] = o[k];
    for (k in extra) r[k] = extra[k];
    return r;
  }

  // Directional motion blur on a camera / slide element: the shared SVG smear filter when the page has it
  // (REEL.smear), else today's CSS blur(). smearBump rises to the peak and falls back; smearOut starts at the peak.
  // A tween that has to show at clip time 0 renders at once; every other one waits (immediateRender false).
  var REELREF = null;
  function smearTw(tl, el, t, dur, fromPx, toPx, ease) {
    var imm = t < 0.01 ? {} : { immediateRender: false };
    if (REELREF && REELREF.smear) {
      var sd = $("whip-smear-blur");
      if (sd) tl.fromTo(sd, { attr: { stdDeviation: fromPx + " 0" } }, ext({ attr: { stdDeviation: toPx + " 0" }, duration: dur, ease: ease }, imm), t);
    } else {
      tl.fromTo(el, { filter: "blur(" + fromPx + "px)" }, ext({ filter: "blur(" + toPx + "px)", duration: dur, ease: ease }, imm), t);
    }
  }
  function smearBump(tl, el, t, dur) {
    if (!el) return;
    var px = (REELREF && REELREF.smear) ? S("motion_whip_smear_px") : S("motion_whip_blur_px");
    t = r3(t); dur = r3(dur);
    if (REELREF && REELREF.smear) tl.set(el, { filter: "url(#whip-smear)" }, t);
    smearTw(tl, el, t, r3(dur / 2), 0, px, "power2.in");
    smearTw(tl, el, r3(t + dur / 2), r3(dur / 2), px, 0, "power2.out");
    if (REELREF && REELREF.smear) tl.set(el, { filter: "none" }, r3(t + dur));
  }
  function smearOut(tl, el, t, dur) {
    if (!el) return;
    var px = (REELREF && REELREF.smear) ? S("motion_whip_smear_px") : S("motion_whip_blur_px");
    t = r3(t); dur = r3(dur);
    if (REELREF && REELREF.smear) tl.set(el, { filter: "url(#whip-smear)" }, t);
    smearTw(tl, el, t, dur, px, 0, "power2.out");
    if (REELREF && REELREF.smear) tl.set(el, { filter: "none" }, r3(t + dur));
  }

  // crash_zoom: punch to hi * (1 + overshoot) with expo.out, settle to hi, then a slow 1% creep to the end.
  // mk(scale) is the camera state at a scale (about the focus); `from` the state the punch starts from.
  function crashSeq(tl, cam, t0, dur, from, mk, hi, imm) {
    var cd = S("motion_crash_dur"), sd = S("motion_crash_settle");
    if (cd + sd > dur) { var f = dur / (cd + sd); cd *= f; sd *= f; }
    cd = r3(cd); sd = r3(sd);
    var rest = r3(dur - cd - sd);
    var p = mk(r3(hi * (1 + S("motion_crash_overshoot")))), h = mk(hi), e = mk(r3(hi * 1.01));
    tl.fromTo(cam, from, ext(p, imm ? { duration: cd, ease: "expo.out" } : { duration: cd, ease: "expo.out", immediateRender: false }), t0);
    tl.fromTo(cam, ext(p, {}), ext(h, { duration: sd, ease: "power2.out", immediateRender: false }), r3(t0 + cd));
    if (rest >= 0.05) {
      tl.fromTo(cam, ext(h, {}), ext(e, { duration: rest, ease: "sine.out", immediateRender: false }), r3(t0 + cd + sd));
      return e;
    }
    return h;
  }

  // whip_pan landing: the camera arrives from the side with a smear, then drifts for the rest of the shot.
  // a / b are the shot's drift states (in whatever coordinates the caller uses); fx decides the side.
  function whipIn(tl, cam, shot, fx, a, b, origin) {
    var dur = shot.end - shot.start, wd = Math.min(S("motion_whip_cam_dur"), dur);
    var travel = Math.max(0, Math.min(W * S("motion_whip_travel"), (a.scale * 1296 - 1080) / 2 - 8));
    var dir = fx >= 0.5 ? 1 : -1;
    // lands on the shot's own opening framing (a.x carries the focus offset when the caller uses centred states)
    tl.fromTo(cam, { scale: a.scale, x: r3(a.x + dir * travel), y: a.y, transformOrigin: origin },
      { scale: a.scale, x: a.x, y: a.y, transformOrigin: origin, duration: r3(wd), ease: "expo.out" }, shot.start);
    var rest = r3(dur - wd);
    if (rest > 0.05) {
      tl.fromTo(cam, { scale: a.scale, x: a.x, y: a.y, transformOrigin: origin },
        { scale: b.scale, x: b.x, y: b.y, transformOrigin: origin, duration: rest, ease: S("motion_cam_ease"), immediateRender: false }, r3(shot.start + wd));
    }
    smearOut(tl, cam, shot.start, wd);
  }

  function camera(tl, shot) {
    var cam = $(shot.id + "-cam");
    if (!cam) return;
    var st = camState(shot), a = st.a, b = st.b;
    if (st.type === "crash_zoom") {
      crashSeq(tl, cam, shot.start, st.dur, ext(a, { transformOrigin: st.origin }),
        function (sc) { return { scale: sc, x: 0, y: 0, transformOrigin: st.origin }; }, b.scale, true);
      return;
    }
    if (st.type === "whip_pan") { whipIn(tl, cam, shot, st.fx, a, b, st.origin); return; }
    a.transformOrigin = st.origin; b.transformOrigin = st.origin;
    b.duration = st.dur; b.ease = S("motion_cam_ease");
    tl.fromTo(cam, a, b, shot.start);
  }

  // Scale about the focus point == scale about the centre plus a translate (linear in the scale), so shots with
  // different focus points can share one camera element and be tweened into each other.
  function centred(st) {
    function conv(p) {
      return { scale: p.scale, x: r3(p.x + (1 - p.scale) * (st.fx * W - W / 2)), y: r3(p.y + (1 - p.scale) * (st.fy * H - H / 2)) };
    }
    return { a: conv(st.a), b: conv(st.b) };
  }
  function centredAt(st, scale) {
    return { scale: scale, x: r3((1 - scale) * (st.fx * W - W / 2)), y: r3((1 - scale) * (st.fy * H - H / 2)) };
  }
  function withTo(o, extra) {
    var r = { transformOrigin: "50% 50%" }, k;
    for (k in o) r[k] = o[k];
    for (k in extra) r[k] = extra[k];
    return r;
  }

  // One camera for a host shot and the `continuous` shots merged into it: the host's own move, then at each
  // boundary an eased 0.5 s move to the next shot's framing, then that shot's own drift for the rest.
  function cameraGroup(tl, host, members) {
    var cam = $(host + "-cam");
    if (!cam) return;
    var prev = null;
    members.forEach(function (shot, i) {
      var raw = camState(shot), st = centred(raw), dur = shot.end - shot.start;
      var mkC = function (sc) { return withTo(centredAt(raw, sc), {}); };
      if (i === 0) {
        if (raw.type === "crash_zoom") {
          prev = crashSeq(tl, cam, shot.start, dur, withTo(st.a, {}), mkC, raw.b.scale, true);
          return;
        }
        if (raw.type === "whip_pan") {
          whipIn(tl, cam, shot, raw.fx, ext(st.a, {}), ext(st.b, {}), "50% 50%");
          prev = st.b;
          return;
        }
        tl.fromTo(cam, withTo(st.a, {}), withTo(st.b, { duration: dur, ease: S("motion_cam_ease") }), shot.start);
        prev = st.b;
        return;
      }
      var has = !!shot.camera;
      if (has && raw.type === "crash_zoom") {
        prev = crashSeq(tl, cam, shot.start, dur, withTo(prev, {}), mkC, raw.b.scale, false);
        return;
      }
      var target = has ? st.a : prev;
      var end = has ? st.b : { scale: r3(prev.scale * 1.01), x: r3(prev.x + 6), y: prev.y };
      var whip = has && raw.type === "whip_pan";
      var move = Math.min(whip ? S("motion_whip_cam_dur") : S("motion_cont_move"), dur), rest = dur - move;
      tl.fromTo(cam, withTo(prev, {}), withTo(target, { duration: move, ease: whip ? "expo.inOut" : S("motion_cam_ease"), immediateRender: false }), shot.start);
      if (whip) smearBump(tl, cam, shot.start, move);
      if (rest > 0.05) {
        tl.fromTo(cam, withTo(target, {}), withTo(end, { duration: r3(rest), ease: S("motion_cam_ease"), immediateRender: false }), r3(shot.start + move));
        prev = end;
      } else {
        prev = target;
      }
    });
  }

  // ------------------------------------------------------------------ transitions
  // Legacy (plans without transition_in): the outgoing shot's transition_out, no overlap.
  function legacyTransitions(tl, shots, REEL) {
    shots.forEach(function (shot, i) {
      var next = shots[i + 1];
      if (next && (next.transition_in || (REEL.hosts && REEL.hosts[next.id]))) return;
      var tr = shot.transition_out || "cut";
      var sid = domOf(REEL, shot.id);
      if (tr === "fade") {
        var cur = $(sid + "-in");
        if (cur) tl.fromTo(cur, { opacity: 1 }, { opacity: 0, duration: 0.3, ease: "none", immediateRender: false }, r3(shot.end - 0.3));
        var nin = next && $(next.id + "-in");
        if (nin) tl.fromTo(nin, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: "none", immediateRender: false }, next.start);
      } else if (tr === "dip_to_black") {
        tl.fromTo("#dip", { opacity: 0 }, { opacity: 1, duration: 0.25, ease: "power1.in", immediateRender: false }, r3(shot.end - 0.25));
        if (next) tl.fromTo("#dip", { opacity: 1 }, { opacity: 0, duration: 0.25, ease: "power1.out", immediateRender: false }, next.start);
      }
    });
  }

  // v2: transitions with real overlap. The incoming shot B starts at T; the outgoing shot A's clip was extended
  // by the overlap, so both are on screen during [T, T + dur]. B is later in the DOM, so it paints on top.
  function overlapTransitions(tl, REEL, membersOf) {
    var BLUR = "blur(" + S("motion_whip_blur_px") + "px)", NOBLUR = "blur(0px)";
    Object.keys(REEL.trans || {}).forEach(function (hid) {
      var tr = REEL.trans[hid], T = tr.t, d = tr.dur, type = tr.type;
      var A = $(tr.from + "-in"), B = $(hid + "-in");
      var last = (membersOf[tr.from] || [])[(membersOf[tr.from] || []).length - 1] || {};
      if (type === "cross_dissolve") {
        if (B) tl.fromTo(B, { opacity: 0 }, { opacity: 1, duration: d, ease: "none", immediateRender: false }, T);
      } else if (type === "whip_pan") {
        // Both slide the same way with the same ease, so they stay glued; blur peaks mid-way (a motion-blur smear).
        if (REEL.smear) {
          if (A) tl.fromTo(A, { x: 0 }, { x: -W, duration: d, ease: "power2.inOut", immediateRender: false }, T);
          if (B) tl.fromTo(B, { x: W }, { x: 0, duration: d, ease: "power2.inOut", immediateRender: false }, T);
          // one shared smear filter: both slides blur together (they move glued), a symmetric bump
          smearBump(tl, A, T, d);
          smearBump(tl, B, T, d);
        } else {
          if (A) tl.fromTo(A, { x: 0, filter: NOBLUR }, { x: -W, filter: BLUR, duration: d, ease: "power2.inOut", immediateRender: false }, T);
          if (B) tl.fromTo(B, { x: W, filter: BLUR }, { x: 0, filter: NOBLUR, duration: d, ease: "power2.inOut", immediateRender: false }, T);
        }
      } else if (type === "zoom_through") {
        var c = last.camera || {};
        var org = (num(c.focus_x, 0.5) * 100) + "% " + (num(c.focus_y, 0.5) * 100) + "%";
        if (A) tl.fromTo(A, { scale: 1, transformOrigin: org }, { scale: S("motion_zoom_through_scale"), transformOrigin: org, duration: d, ease: "power2.in", immediateRender: false }, T);
        if (B) {
          tl.fromTo(B, { scale: S("motion_zoom_in_from"), transformOrigin: "50% 50%" }, { scale: 1, transformOrigin: "50% 50%", duration: d, ease: "power2.out", immediateRender: false }, T);
          tl.fromTo(B, { opacity: 0 }, { opacity: 1, duration: r3(d * 0.7), ease: "power1.in", immediateRender: false }, T);
        }
      } else if (type === "flash") {
        tl.fromTo("#flash", { opacity: 0 }, { opacity: 1, duration: S("motion_flash_in"), ease: "power1.in", immediateRender: false }, r3(T - S("motion_flash_in")));
        tl.fromTo("#flash", { opacity: 1 }, { opacity: 0, duration: S("motion_flash_out"), ease: "power1.out", immediateRender: false }, T);
      } else if (type === "dip_to_black") {
        var h = r3(d / 2);
        tl.fromTo("#dip", { opacity: 0 }, { opacity: 1, duration: h, ease: "power1.in", immediateRender: false }, r3(T - h));
        tl.fromTo("#dip", { opacity: 1 }, { opacity: 0, duration: h, ease: "power1.out", immediateRender: false }, T);
      }
      // cut, match_cut: nothing to animate (match_cut: the plan keeps the matched object at the same x, y, scale)
    });
  }

  // ------------------------------------------------------------------ actors, variants, props
  function domOf(REEL, sid) { return (REEL.hosts && REEL.hosts[sid]) || sid; }
  function actorInfo(REEL, host, cid) {
    return (REEL.actors && REEL.actors[host] && REEL.actors[host][cid]) || null;
  }
  // Which drawing (view / facing / pose) the actor shows at time t: the last swap event at or before t.
  function variantIdx(info, t) {
    var idx = 0;
    if (info) (info.events || []).forEach(function (e) { if (e.t <= t + 1e-6) idx = e.to; });
    return idx;
  }
  function prefixOf(host, cid, info, idx) {
    return info && info.variants[idx] ? info.variants[idx].id : host + "-" + cid;
  }
  function allPrefixes(host, cid, info) {
    return info ? info.variants.map(function (v) { return v.id; }) : [host + "-" + cid];
  }
  function propPrefix(host, inst, idx) { return host + "-prop-" + inst + (idx ? "-v" + idx : ""); }
  function merge(a, b) {
    var o = {}, k;
    for (k in a) o[k] = a[k];
    for (k in b) o[k] = b[k];
    return o;
  }
  function stateActions(a) { var n = a["do"] || a.kind || a.action || a.type; return n === "turn" || n === "pose_to"; }
  // The box of a mouth from its absolute path / ellipse coordinates (a hidden drawing has no rendered box).
  function boxFromShapes(g) {
    var xs = [], ys = [];
    Array.prototype.forEach.call(g.querySelectorAll("path, ellipse, circle, line"), function (el) {
      if (el.tagName === "path") {
        var d = el.getAttribute("d") || "";
        if (/[a-df-z]/.test(d.replace(/e-?\d/g, ""))) return;      // relative commands: can't read it simply
        var n = (d.match(/-?\d*\.?\d+/g) || []).map(Number);
        for (var i = 0; i + 1 < n.length; i += 2) { xs.push(n[i]); ys.push(n[i + 1]); }
      } else {
        var cx = +(el.getAttribute("cx") || el.getAttribute("x1") || 0), cy = +(el.getAttribute("cy") || el.getAttribute("y1") || 0);
        var rx = +(el.getAttribute("rx") || el.getAttribute("r") || 0), ry = +(el.getAttribute("ry") || el.getAttribute("r") || 0);
        xs.push(cx - rx, cx + rx); ys.push(cy - ry, cy + ry);
      }
    });
    if (!xs.length) return null;
    var x0 = Math.min.apply(null, xs), y0 = Math.min.apply(null, ys);
    return { x: x0, y: y0, width: Math.max.apply(null, xs) - x0, height: Math.max.apply(null, ys) - y0 };
  }
  // A small open "o" (fear) where the resting mouth is, made once per drawing, hidden until a `scared` shows it.
  function gaspOf(pre, closed, open) {
    var id = pre + "-mouth-gasp", g = $(id);
    if (g) return g;
    var bb = null;
    try { bb = closed.getBBox(); } catch (e) { bb = null; }
    if (!bb || !bb.width) bb = boxFromShapes(closed);
    if (!bb || !bb.width || !closed.parentNode) return null;
    var w = Math.min(bb.width, 60), fill = "#2a0f0a", stroke = "#2a1810";
    var f = open && open.querySelector("[fill]:not([fill='none'])");
    if (f) fill = f.getAttribute("fill");
    var s = closed.querySelector("[stroke]");
    if (s) stroke = s.getAttribute("stroke");
    g = document.createElementNS("http://www.w3.org/2000/svg", "ellipse");
    g.setAttribute("id", id);
    g.setAttribute("cx", r3(bb.x + bb.width / 2));
    g.setAttribute("cy", r3(bb.y + bb.height / 2 + w * 0.08));
    g.setAttribute("rx", r3(w * 0.2));
    g.setAttribute("ry", r3(w * 0.28));
    g.setAttribute("fill", fill);
    g.setAttribute("stroke", stroke);
    g.setAttribute("stroke-width", r3(Math.max(1.5, w * 0.07)));
    g.setAttribute("opacity", "0");
    if (closed.getAttribute("transform")) g.setAttribute("transform", closed.getAttribute("transform"));
    closed.parentNode.insertBefore(g, closed.nextSibling);
    return g;
  }
  function actionsOf(ch) {
    return (ch.actions || []).concat(ch.acting || []).map(function (a) {
      return a["do"] ? a : merge(a, { "do": a.kind || a.action || a.type });
    });
  }

  // ------------------------------------------------------------------ motion grammar (decision 0037)
  // Every character move prepares, leads, trails and settles, in every reel, without the storyboard asking:
  // - anticipation: a small move the other way first (pulse's g.antic, windUp before walks and steps, the eyes
  //   moving before the head);
  // - follow-through: a move arrives past its pose and settles (back.out), the head trails a body move, a stop goes
  //   on a little (the lean, the slide) and settles, a new drawing settles after a swap;
  // - squash and stretch that keeps the area (squashOf: sx * sy = 1): impacts, landings, walk contacts, the face on
  //   surprise, a stretch along fast moves;
  // - arcs: steps lift mid-way, eye looks curve, a turn dips;
  // - impacts hit at full speed and slow out (motion_impact_ease). Nothing a character does moves on a straight
  //   "none"/linear ease except a shiver.
  // The amounts are the rulebook's motion_* settings, scaled per look by its cartoony dial (reelgen/kitsettings.py).
  function r4(v) { return Math.round(v * 10000) / 10000; }
  // squash q (+ shorter and wider, - taller and thinner) as scales that keep the area: scaleX * scaleY = 1
  function squashOf(q) { var sy = 1 - q; return { scaleX: r4(1 / sy), scaleY: r4(sy) }; }
  // a stretch q along a move (dx, dy): longer along it, thinner across it (q < 0: pressed together along it)
  function stretchAlong(q, dx, dy) {
    var v = squashOf(-q);
    return Math.abs(dx) > Math.abs(dy) ? { scaleX: v.scaleY, scaleY: v.scaleX } : v;
  }
  // how far a move goes past its pose and comes back, as GSAP's back c (overshoot 0.15 -> back.out(1.2), about 5 %)
  function overC(mult) { return r3(8 * S("motion_overshoot") * (mult == null ? 1 : mult)); }
  function arrive() { return "back.out(" + overC() + ")"; }
  function release() { return "back.inOut(" + overC(0.5) + ")"; }
  // is a move of `px` in `dur` s fast enough to stretch along? (peak: its ease's top speed over the average)
  function isFast(px, dur, sc, peak) { return dur > 0 && Math.abs(px) / dur * (peak || 2) > S("motion_fast_px") * (sc || 1); }
  // the ground point of an actor's box (its first drawing's), for transforms of the whole actor
  function actorOrigin(info) { return (info && info.variants && info.variants[0] && info.variants[0].origin) || "50% 100%"; }
  // a walk or a step winds up: for motion_anticipation_dur before it the body leans back (away from where it goes)
  // and sinks (a squash, area kept), then lets go over the start of the move
  function windUp(tl, actor, ao, dir, t, dip, floor) {
    var aD = S("motion_anticipation_dur"), t0 = Math.max(num(floor, 0), t - aD), d = r3(t - t0);
    if (!actor || d < 1 / 30) return;
    var rest = { rotation: 0, scaleX: 1, scaleY: 1 };
    var wound = merge({ rotation: r3(-dir * S("motion_lean")) }, dip ? squashOf(S("motion_contact_squash")) : { scaleX: 1, scaleY: 1 });
    tl.fromTo(actor, rest, merge(wound, { transformOrigin: ao, duration: d, ease: "sine.inOut", immediateRender: false }), r3(t0));
    tl.fromTo(actor, wound, merge(rest, { transformOrigin: ao, duration: r3(Math.max(aD, 0.2)), ease: "sine.inOut", immediateRender: false }), r3(t));
  }
  // follow-through at a stop: the body goes on, leans past the way it went, and settles (within `room` s)
  function stopLean(tl, actor, ao, dir, tEnd, room) {
    var L = S("motion_lean");
    if (!actor || !dir || !(L > 0)) return;
    var d1 = 0.12, d2 = r3(Math.max(0.1, Math.min(S("motion_settle"), num(room, 9) - d1))), past = { rotation: r3(dir * L) };
    tl.fromTo(actor, { rotation: 0 }, merge(past, { transformOrigin: ao, duration: d1, ease: "power2.out", immediateRender: false }), r3(tEnd - 0.04));
    tl.fromTo(actor, past, { rotation: 0, transformOrigin: ao, duration: d2, ease: arrive(), immediateRender: false }, r3(tEnd - 0.04 + d1));
  }
  // an impact on el: squash q (area kept) at full speed, hold, then recover past rest into a little stretch and
  // settle; `drop` px down with it (relative, so it stacks on where a walk left the actor)
  function impact(tl, el, q, t, inD, hold, outD, origin, drop) {
    if (!el || !(q > 0)) return;
    var one = { scaleX: 1, scaleY: 1 }, sq = squashOf(q), o = origin || {}, back = r3(t + inD + hold);
    tl.fromTo(el, one, merge(merge(sq, o), { duration: inD, ease: S("motion_impact_ease"), immediateRender: false }), r3(t));
    tl.fromTo(el, sq, merge(merge(one, o), { duration: outD, ease: arrive(), immediateRender: false }), back);
    if (drop) {
      tl.to(el, { y: "+=" + r3(drop), duration: inD, ease: S("motion_impact_ease") }, r3(t));
      tl.to(el, { y: "-=" + r3(drop), duration: outD, ease: arrive() }, back);
    }
  }
  // out and back on a curve (a half sine), relative or absolute: an arc's lift, an eye look's curve
  function bump(tl, el, prop, amt, t, d) {
    if (!el || !amt || !(d > 0)) return;
    var a = {}, b = {};
    a[prop] = 0; b[prop] = r3(amt);
    tl.fromTo(el, a, merge(b, { duration: r3(d / 2), ease: "sine.out", immediateRender: false }), r3(t));
    tl.fromTo(el, b, merge(a, { duration: r3(d / 2), ease: "sine.in", immediateRender: false }), r3(t + d / 2));
  }
  // ------------------------------------------------------------------ acting choices (decision 0038)
  // Every acting move has a `speed` (snap, quick, normal, slow) and a `size` (small, normal, big, huge), settled by
  // the storyboard (reelgen/acting.py: the planner's choice, else the default from the script's beats):
  // - speed: the move arrives in `fin` of its normal time, lets go in `fout` (the square root: a release is softer
  //   than the hit), and its wind-up and settle take `fw` (the same root; a snap still winds up for two frames);
  // - size: it goes `m` times as far (snaps and quick moves push a little further, the look's dial scales it, never
  //   past acting_size_max), and each part is clamped on top (LIM) so a face never breaks;
  // - accent: a big or huge move hits past its pose, holds that extreme acc s (2-4 frames), then settles into it.
  var SPEED_OK = { snap: 1, quick: 1, normal: 1, slow: 1 }, SIZE_OK = { small: 1, normal: 1, big: 1, huge: 1 };
  function moveOf(o) {
    var sp = o && SPEED_OK[o.speed] ? o.speed : "normal", sz = o && SIZE_OK[o.size] ? o.size : "normal";
    var f = sp === "normal" ? 1 : S("acting_speed_" + sp), r = Math.sqrt(f), push = S("acting_push");
    var m = sz === "normal" ? 1 : S("acting_size_" + sz);
    m *= 1 + (sp === "snap" ? push : sp === "quick" ? push / 2 : 0);
    m = Math.max(0.2, Math.min(S("acting_size_max"), m * S("acting_dial")));
    var acc = sz === "big" || sz === "huge" ? S("acting_accent_" + sz) / 30 : 0;
    return { speed: sp, size: sz, fin: r4(f), fout: r4(r), fw: r4(r), m: r4(m), acc: r4(acc) };
  }
  // the most each part may move (from rest) whatever the size, so a face never breaks
  var LIM = {
    brows_y: 24, furrow_y: 14, furrow_sx: 0.2, eyes_scale: 0.5, narrow_sy: 0.7, look_x: 12, look_y: 10, tilt: 18,
    lean: 12, nod: 18, shake: 14, squash: 0.2, drop: 20, shiver: 6, arm: 120, step: 2.2, scared_eyes: 0.45,
    scared_brows: 22, scared_rot: 22, face_squash: 0.12
  };
  // v scaled by the move's size, within +-lim
  function sized(v, m, lim) { var x = v * m; return r3(lim == null ? x : Math.max(-lim, Math.min(lim, x))); }
  // a peak `m` times as far from rest as written, each property within its limit (lims: {prop: max offset})
  function sizedPeak(rest, peak, m, lims) {
    var out = {};
    for (var k in peak) {
      if (typeof peak[k] !== "number") { out[k] = peak[k]; continue; }
      var r0 = num(rest[k], 0), d = (peak[k] - r0) * m, l = lims && lims[k];
      if (l != null) d = Math.max(-l, Math.min(l, d));
      out[k] = r3(r0 + d);
    }
    return out;
  }

  // holds (decision 0038): [[from, to]] of a character's `hold` moves over a shot group
  function holdsOf(members, cid) {
    var out = [];
    members.forEach(function (m) {
      (m.characters || []).forEach(function (c) {
        if (c.id !== cid) return;
        actionsOf(c).forEach(function (a) {
          if (a["do"] === "hold" && typeof a.t === "number") out.push([a.t, r3(a.t + num(a.dur, 0.8))]);
        });
      });
    });
    return out.sort(function (a, b) { return a[0] - b[0]; });
  }
  // the stretches of [a, b] outside the holds where an idle cycle (breathing, sway) of half-period `per` runs, as
  // {t, repeat}; with holds each stretch plays whole cycles, so it is back at rest when a hold begins. Without holds
  // this is the one stretch the kit always played (at least `need` half-periods long).
  function idleSpans(a, b, hs, per, need) {
    if (!hs || !hs.length) {
      return b - a >= per * need ? [{ t: a, repeat: Math.max(0, Math.floor((b - a) / per) - 1) }] : [];
    }
    var out = [], from = a;
    hs.concat([[b, b]]).forEach(function (h, i, all) {
      var to = Math.min(h[0], b), n = Math.floor((to - from) / per + 1e-6), last = i === all.length - 1;
      if (!last) n -= n % 2;                     // back at rest when the hold begins
      if (to - from >= per * need && n >= (last ? 1 : 2)) out.push({ t: r3(from), repeat: n - 1 });
      from = Math.max(from, h[1]);
    });
    return out;
  }

  // ------------------------------------------------------------------ on twos (decision 0038)
  // A look may animate its characters on twos (motion_steps 2: a new pose every other frame, about 15 fps) or threes
  // while the camera, the captions and the props stay smooth. Character tweens go on their own paused GSAP timeline
  // (stepTl), at the same absolute times; one clock tween on the main timeline (the rigs' pattern) seeks it to the
  // last grid point at or before the main playhead, and rigs draw the grid point's pose. Every tween keeps its order,
  // eases and relative values (a blink's reopen, a step's settle); every frame is a pure function of the time.
  var STEP_Q = 0;                 // seconds between poses (0: on ones)
  function onGrid(t) { return STEP_Q > 0 ? Math.floor(t / STEP_Q + 1e-4) * STEP_Q : t; }
  function stepTl(tl, steps, D) {
    var G = (typeof gsap !== "undefined" && gsap) || (typeof window !== "undefined" && window.gsap) || null;
    if (!(steps > 1) || !G || !G.timeline) {
      if (steps > 1) warnOnce("twos", "on twos needs gsap.timeline: characters stay on ones");
      return tl;
    }
    var q = steps / 30, child = G.timeline({ paused: true });
    var sync = function () { child.time(Math.floor(tl.time() / q + 1e-4) * q); };
    var clock = { p: 0 };
    tl.fromTo(clock, { p: 0 }, { p: 1, duration: Math.max(0.01, num(D, 1)), ease: "none", immediateRender: false,
      onStart: sync, onUpdate: sync }, 0);
    child.stepped = true;
    return child;
  }

  // ------------------------------------------------------------------ the drag layer (decision 0040, principle 4)
  // Pose to pose plans the body; floppy parts (hair, a dupatta, a strap, a tail: a drawing's <g data-drag data-pivot>
  // groups, reelgen/svgkit.py) move straight ahead on top of it. Each is a damped spring on its angle round its pivot,
  // driven by how the pivot moves on the stage (the actor's walk and steps, the head, the rig's bones, a lean) and by how
  // the frame it hangs in turns: when the body stops the tip goes on, swings back past and settles. The spring is run
  // once, when the page is built (every motion is on the timeline by then), and stored frame by frame, so a frame is a
  // pure function of the time like everything else.
  // dragSim: the spring itself. sm {t0, h, px, py, qx, qy}: the pivot (p) and the part's resting tip (q) on the stage,
  // sampled every h s from t0; kicks [{t, vx, vy}]: sudden pivot velocities (a turn); o {freq, damping, gain, max, sub}.
  // Returns {t0, dt, a}: the part's angle (degrees, + clockwise on screen) every dt s.
  function dragSim(sm, kicks, o) {
    var n = sm.px.length, sub = Math.max(1, Math.round(num(o.sub, 8))), h = sm.h, dt = h / sub, out = [0];
    if (n < 2 || !(h > 0)) return { t0: sm.t0, dt: dt, a: out };
    var w = 2 * Math.PI * Math.max(0.05, o.freq), z = Math.max(0, o.damping), G = num(o.gain, 1), M = Math.max(1, num(o.max, 35));
    var psi = [], L = [], i, s;
    for (i = 0; i < n; i++) {
      var dx = sm.qx[i] - sm.px[i], dy = sm.qy[i] - sm.py[i], a = Math.atan2(dy, dx);
      if (i) { var d = a - psi[i - 1]; d = d - 2 * Math.PI * Math.round(d / (2 * Math.PI)); a = psi[i - 1] + d; }
      psi.push(a); L.push(Math.max(1, Math.sqrt(dx * dx + dy * dy)));
    }
    function d2(arr, j) { return j <= 0 || j >= n - 1 ? 0 : (arr[j + 1] - 2 * arr[j] + arr[j - 1]) / (h * h); }
    var ax = [], ay = [], al = [];
    for (i = 0; i < n; i++) { ax.push(d2(sm.px, i)); ay.push(d2(sm.py, i)); al.push(d2(psi, i)); }
    var ks = (kicks || []).slice().sort(function (p, q) { return p.t - q.t; }), k = 0, th = 0, om = 0;
    while (k < ks.length && ks[k].t < sm.t0) k++;
    for (i = 0; i < n - 1; i++) {
      for (s = 0; s < sub; s++) {
        var f = (s + 0.5) / sub, t = sm.t0 + (i + f) * h;
        var Ps = psi[i] + (psi[i + 1] - psi[i]) * f, Ll = L[i] + (L[i + 1] - L[i]) * f;
        var ph = Ps + th, nx = -Math.sin(ph), ny = Math.cos(ph);
        // a sudden change of the pivot's speed: the tip keeps going, so the part turns against it
        while (k < ks.length && ks[k].t <= t) { om -= G * (num(ks[k].vx, 0) * nx + num(ks[k].vy, 0) * ny) / Ll; k++; }
        var Ax = ax[i] + (ax[i + 1] - ax[i]) * f, Ay = ay[i] + (ay[i + 1] - ay[i]) * f, Al = al[i] + (al[i + 1] - al[i]) * f;
        var acc = -w * w * th - 2 * z * w * om + G * (-Al - (Ax * nx + Ay * ny) / Ll);
        om += acc * dt; th += om * dt;
        out.push(r3(M * Math.tanh(th * 180 / Math.PI / M)));    // never past drag_max, softly
      }
    }
    return { t0: sm.t0, dt: dt, a: out };
  }
  // a floppier part (data-drag 1) swings slower than drag_freq, a stiffer one (0.05) faster
  function dragFreq(d) { return S("drag_freq") * Math.pow(2, (0.5 - Math.max(0.05, Math.min(1, d))) * 1.2); }
  function dragAt(sim, t) {
    var x = (t - sim.t0) / sim.dt, i = Math.floor(x), a = sim.a;
    if (!(i >= 0)) return 0;
    if (i >= a.length - 1) return a[a.length - 1] || 0;
    return a[i] + (a[i + 1] - a[i]) * (x - i);
  }
  // 2D affine [a b c d e f] (SVG matrix order)
  function mmul(m, q) {
    return [m[0] * q[0] + m[2] * q[1], m[1] * q[0] + m[3] * q[1], m[0] * q[2] + m[2] * q[3], m[1] * q[2] + m[3] * q[3],
      m[0] * q[4] + m[2] * q[5] + m[4], m[1] * q[4] + m[3] * q[5] + m[5]];
  }
  function mpt(m, x, y) { return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]; }
  function isSvg(n) { return n && n.namespaceURI === SVGNS; }
  // drawing units inside `el` -> the actor's top <svg> user units: the transform attributes on the way up (GSAP and the
  // rig write them as attributes; read without layout), and the viewport of any nested <svg> (a held prop's)
  function svgChain(el) {
    var m = [1, 0, 0, 1, 0, 0], n = el;
    while (n && isSvg(n)) {
      var up = n.parentNode;
      if ((n.tagName || "").toLowerCase() === "svg") {
        if (!isSvg(up)) return { m: m, svg: n };
        var vb = (n.getAttribute("viewBox") || "").split(/[\s,]+/).map(Number), x = +n.getAttribute("x") || 0, y = +n.getAttribute("y") || 0;
        var sx = vb.length === 4 && vb[2] > 0 ? (parseFloat(n.getAttribute("width")) || vb[2]) / vb[2] : 1;
        var sy = vb.length === 4 && vb[3] > 0 ? (parseFloat(n.getAttribute("height")) || vb[3]) / vb[3] : 1;
        m = mmul([sx, 0, 0, sy, x - sx * (vb[0] || 0), y - sy * (vb[1] || 0)], m);
      } else {
        var tr = n.transform && n.transform.baseVal && n.transform.baseVal.numberOfItems ? n.transform.baseVal.consolidate() : null;
        if (tr) m = mmul([tr.matrix.a, tr.matrix.b, tr.matrix.c, tr.matrix.d, tr.matrix.e, tr.matrix.f], m);
      }
      n = up;
    }
    return null;
  }
  function pxOf(v) { var x = parseFloat(v); return isFinite(x) ? x : 0; }
  function originOf(s) { var p = String(s || "").split(/\s+/); return [pxOf(p[0]), pxOf(p[1])]; }
  // an HTML box's GSAP transform (translate, rotate, scale round its origin) as a matrix in its parent's px
  function boxM(G, el, origin, left, top) {
    var gx = function (k, d) { var v = parseFloat(G.getProperty(el, k)); return isFinite(v) ? v : d; };
    var r = gx("rotation", 0) * Math.PI / 180, sx = gx("scaleX", 1), sy = gx("scaleY", 1), c = Math.cos(r), s = Math.sin(r);
    var o = origin, tx = gx("x", 0), ty = gx("y", 0);
    // p -> left/top + o + (x, y) + R S (p - o)
    var a = c * sx, b = s * sx, cc = -s * sy, d = c * sy;
    return [a, b, cc, d, left + o[0] + tx - (a * o[0] + cc * o[1]), top + o[1] + ty - (b * o[0] + d * o[1])];
  }
  // where the drawing's units of one variant land on the stage (the camera left out): the actor's own svg scale, the
  // mirror of a drawing facing left, the variant's box and squash, the actor's place, walk, lean and squash
  function actorChain(G, actor, info, vi, inside) {
    var v = info.variants[vi], sc = num(info.scale, 1), m = [sc, 0, 0, sc, 0, 0];
    if (v.facing === "left") { var gx = originOf(v.origin)[0]; m = mmul([-1, 0, 0, 1, 2 * gx, 0], m); }
    var box = info.variants.length > 1 ? $(v.id + "-var") : null;
    if (box) m = mmul(boxM(G, box, originOf(v.origin), pxOf(box.style.left), pxOf(box.style.top)), m);
    if (inside) return m;           // in the actor's own box (its walk, lean and squash left out: the smear layer's limbs)
    return mmul(boxM(G, actor, originOf(actorOrigin(info)), pxOf(actor.style.left), pxOf(actor.style.top)), m);
  }
  function dragParts(G, REEL, host) {
    var A = (REEL.actors && REEL.actors[host]) || {}, parts = [];
    Object.keys(A).forEach(function (cid) {
      var info = A[cid], actor = $(host + "-" + cid);
      if (!info || !actor || !actor.querySelectorAll) return;
      info.variants.forEach(function (v, vi) {
        var box = info.variants.length > 1 ? $(v.id + "-var") : actor, found = box && box.querySelectorAll ? box.querySelectorAll("[data-drag]") : [];
        for (var i = 0; i < found.length; i++) {
          var el = found[i];
          if (el.getAttribute("data-drag-on")) continue;
          var pv = String(el.getAttribute("data-pivot") || "").split(/[\s,]+/).map(Number), bb = null;
          try { bb = el.getBBox(); } catch (e) { bb = null; }
          if (pv.length !== 2 || !isFinite(pv[0]) || !isFinite(pv[1])) {
            warnOnce("drag-pivot-" + el.id, "kit drag: " + el.id + " has no data-pivot; it stays still");
            continue;
          }
          // its resting tip: the middle of what it draws (hanging straight down when that can't be measured)
          var tip = bb && bb.width + bb.height > 2 ? [bb.x + bb.width / 2, bb.y + bb.height / 2] : [pv[0], pv[1] + 40];
          if (Math.abs(tip[0] - pv[0]) + Math.abs(tip[1] - pv[1]) < 4) tip = [pv[0], pv[1] + 40];
          var swing = document.createElementNS(SVGNS, "g");
          while (el.firstChild) swing.appendChild(el.firstChild);
          el.appendChild(swing);
          el.setAttribute("data-drag-on", "1");
          parts.push({ el: el, swing: swing, actor: actor, info: info, cid: cid, vi: vi, pivot: pv, tip: tip,
            drag: Math.max(0.05, Math.min(1, parseFloat(el.getAttribute("data-drag")) || 0.5)), last: null });
        }
      });
    });
    return parts;
  }
  // returns {host: draw(t)} (the smear layer redraws the swings while it samples the timeline)
  function dragLayer(tl, ctl, REEL, membersOf, rigDraws, SM) {
    var G = (typeof gsap !== "undefined" && gsap) || (typeof window !== "undefined" && window.gsap) || null, draws = {};
    if (!G || !G.getProperty || typeof document === "undefined" || !document.createElementNS) return draws;
    var hosts = [];
    Object.keys(membersOf).forEach(function (host) {
      var ms = membersOf[host], parts = dragParts(G, REEL, host);
      if (parts.length) hosts.push({ host: host, parts: parts, a: ms[0].start, b: ms[ms.length - 1].end });
    });
    if (!hosts.length) return draws;
    hosts.sort(function (p, q) { return p.a - q.a; });
    var h = 1 / Math.max(5, num(S("drag_fps"), 15)), cur = tl.time();
    function seek(host, t) {
      tl.time(t, true);
      if (ctl !== tl && ctl.time) ctl.time(onGrid(t), true);
      (rigDraws[host] || []).forEach(function (d) { d(t); });
    }
    try {
      hosts.forEach(function (H) {
        var n = Math.max(2, Math.ceil((H.b - H.a) / h) + 1);
        H.parts.forEach(function (p) { p.sm = { t0: H.a, h: h, px: [], py: [], qx: [], qy: [] }; p.sign = 0; });
        for (var i = 0; i < n; i++) {
          var t = H.a + i * h;
          seek(H.host, onGrid(Math.min(t, H.b)));
          H.parts.forEach(function (p) {
            var c = svgChain(p.el), m = c ? mmul(actorChain(G, p.actor, p.info, p.vi), c.m) : null;
            if (!m) { p.sm = null; return; }
            if (!p.sign) p.sign = m[0] * m[3] - m[1] * m[2] < 0 ? -1 : 1;     // a mirrored drawing turns the other way
            if (!p.sm) return;
            var P = mpt(m, p.pivot[0], p.pivot[1]), Q = mpt(m, p.tip[0], p.tip[1]);
            p.sm.px.push(P[0]); p.sm.py.push(P[1]); p.sm.qx.push(Q[0]); p.sm.qy.push(Q[1]);
          });
          if (SM && SM.hosts[H.host]) SM.scanAt(SM.hosts[H.host], onGrid(Math.min(t, H.b)));   // the smear layer's scan, free
        }
        if (SM && SM.hosts[H.host]) SM.hosts[H.host].scanned = true;
      });
    } finally {
      seek(hosts[0].host, cur);
      hosts.forEach(function (H) { (rigDraws[H.host] || []).forEach(function (d) { d(cur); }); });
    }
    hosts.forEach(function (H) {
      H.parts.forEach(function (p) {
        if (!p.sm) return;
        // a turn (not the camera going round) kicks the part out the other way, as the body swings under it
        var kicks = [];
        (p.info.events || []).forEach(function (ev) {
          if (ev.kind === "pose_to" || ev.by === "camera") return;
          var dA = viewDeg(p.info.variants[ev.to]) - viewDeg(p.info.variants[ev.from]);
          if (Math.abs(dA) > 1) kicks.push({ t: ev.t, vx: r3((dA > 0 ? 1 : -1) * S("drag_turn") * Math.min(1.5, Math.abs(dA) / 90)), vy: 0 });
        });
        p.sim = dragSim(p.sm, kicks, { freq: dragFreq(p.drag), damping: S("drag_damping"), gain: S("drag_gain"), max: S("drag_max") });
      });
      var parts = H.parts.filter(function (p) { return p.sim; });
      if (!parts.length) return;
      var clock = { p: 0 }, drawAt = function (t0) {
        var t = onGrid(t0);
        parts.forEach(function (p) {
          var tr = "rotate(" + r3(p.sign * dragAt(p.sim, t)) + " " + p.pivot[0] + " " + p.pivot[1] + ")";
          if (tr !== p.last) { p.last = tr; p.swing.setAttribute("transform", tr); }
        });
      }, draw = function () { drawAt(tl.time()); };
      draws[H.host] = drawAt;
      tl.fromTo(clock, { p: 0 }, { p: 1, duration: Math.max(0.01, H.b - H.a), ease: "none", immediateRender: false,
        onStart: draw, onUpdate: draw }, H.a);
    });
    return draws;
  }

  // ------------------------------------------------------------------ smears (decision 0042, principle 7)
  // On a frame where a part moves faster than the eye can follow, the kit draws a smear behind it: half-transparent
  // copies of the part along the path it just came, stretched into one streak ("stretch") or spaced apart
  // ("multiples"), as the look says (smear_style). Parts: each hand of a rig (with what it holds), each drawn arm (with
  // what it holds), and the whole character (a dash, a flinch, a jolt, a fast turn). Like the drag layer the speeds are
  // measured once, when the page is built: the timeline is sought frame by frame round every planned move, each part's
  // place on the stage (the camera left out) is read from the transform attributes, and on every frame above the
  // threshold a copy of the part as it is drawn on that frame is kept with the placement
  // of each smear copy worked out. Playing back only shows those copies, so a frame is a pure function of the time. The
  // thresholds are speeds in the character's own heights a second (smear_limb for a limb's own move, the body's walk
  // left out; smear_body for the whole character). A smear fades in from its threshold to full strength at smear_full
  // times it; a still frame never smears. The whip
  // transition's camera smear is separate (smearBump) and stays as it is.
  // decompose an affine matrix about the local point q: where q lands, the angle, the two scales and the shear
  function mdec(m, q) {
    var P = mpt(m, q[0], q[1]), sx = Math.sqrt(m[0] * m[0] + m[1] * m[1]), th = Math.atan2(m[1], m[0]);
    var c = Math.cos(th), s = Math.sin(th);
    return { P: P, th: th, sx: sx, sy: sx > 1e-9 ? (m[0] * m[3] - m[1] * m[2]) / sx : 0, k: c * m[2] + s * m[3] };
  }
  function mcomp(d, q) {
    var c = Math.cos(d.th), s = Math.sin(d.th), a = c * d.sx, b = s * d.sx, cc = c * d.k - s * d.sy, dd = s * d.k + c * d.sy;
    return [a, b, cc, dd, d.P[0] - (a * q[0] + cc * q[1]), d.P[1] - (b * q[0] + dd * q[1])];
  }
  // between two placements of a part (al 0: the earlier, 1: now), turning the short way round
  function mbetween(m0, m1, q, al) {
    var a = mdec(m0, q), b = mdec(m1, q), dth = b.th - a.th;
    dth -= 2 * Math.PI * Math.round(dth / (2 * Math.PI));
    var L = function (x, y) { return x + (y - x) * al; };
    return mcomp({ P: [L(a.P[0], b.P[0]), L(a.P[1], b.P[1])], th: a.th + dth * al, sx: L(a.sx, b.sx), sy: L(a.sy, b.sy),
      k: L(a.k, b.k) }, q);
  }
  // stretch by k along the unit vector (ux, uy) about the point o
  function mstretch(o, ux, uy, k) {
    var nx = -uy, ny = ux, a = k * ux * ux + nx * nx, b = k * ux * uy + nx * ny, d = k * uy * uy + ny * ny;
    return [a, b, b, d, o[0] - (a * o[0] + b * o[1]), o[1] - (b * o[0] + d * o[1])];
  }
  function mstr4(m) { return "matrix(" + m.map(function (v) { return r4(v); }).join(" ") + ")"; }
  function ownM(el) {
    var tr = el.transform && el.transform.baseVal && el.transform.baseVal.numberOfItems ? el.transform.baseVal.consolidate() : null;
    return tr ? [tr.matrix.a, tr.matrix.b, tr.matrix.c, tr.matrix.d, tr.matrix.e, tr.matrix.f] : [1, 0, 0, 1, 0, 0];
  }
  // how strong a smear is at speed v (px/s) against threshold thr: 0 up to it, 1 from smear_full times it
  function smearStrength(v, thr, full) {
    if (!(thr > 0) || !(v > thr)) return 0;
    return Math.min(1, (v / thr - 1) / Math.max(0.05, num(full, 2) - 1));
  }
  // the placements (matrices in the part's parent frame) and opacities of a smear's copies, from where the part was
  // (m0) to where it is (m1). q: the local point the placements turn about; ref: a local point of the part; box
  // [x0, y0, x1, y1]: the part's local extent; d: its path in the parent frame (or a turn's push); s: the strength.
  // "multiples": smear_copies copies spaced along the path, the newest the strongest. "stretch": each copy is stretched
  // back along the path from its leading edge, so together they make one streak behind the part; a part that turns
  // round a pivot (o.pivot: a drawn arm) isn't stretched (its far end goes round an arc, not along the chord), it gets
  // twice as many fainter copies instead, which blend into a fan.
  function smearCopies(m0, m1, q, ref, box, d, s, o) {
    var C = Math.max(1, Math.round(num(o.copies, 3))), out = [], len = Math.sqrt(d[0] * d[0] + d[1] * d[1]);
    if (!(s > 0) || len < 0.5) return out;
    var ux = d[0] / len, uy = d[1] / len, stretch = o.style !== "multiples", n = stretch && o.pivot ? 2 * C : C;
    for (var j = 1; j <= n; j++) {
      var al = stretch ? 1 - (j - 0.5) / n : 1 - j / n, m = mbetween(m0, m1, q, al);
      if (o.push) m = mmul([1, 0, 0, 1, -o.push[0] * (1 - al), -o.push[1] * (1 - al)], m);   // a turn: no path of its own
      if (stretch && !o.pivot) {
        var hi = -Infinity, lo = Infinity;
        [[box[0], box[1]], [box[2], box[1]], [box[0], box[3]], [box[2], box[3]]].forEach(function (c) {
          var p = mpt(m, c[0], c[1]), x = p[0] * ux + p[1] * uy;
          lo = Math.min(lo, x); hi = Math.max(hi, x);
        });
        var k = Math.min(Math.max(1, num(o.max, 3)), 1 + len / n / Math.max(4, hi - lo)), c0 = mpt(m, ref[0], ref[1]);
        var f = hi - (c0[0] * ux + c0[1] * uy);                   // the leading edge stays, the rest stretches back
        m = mmul(mstretch([c0[0] + f * ux, c0[1] + f * uy], ux, uy, k), m);
      }
      var op = o.opacity * s * (1 - (j - 1) / (n + (stretch ? 1 : 0))) * (stretch ? (o.pivot ? 0.55 : 0.75) : 1);
      out.push({ m: m, op: r3(op) });
    }
    return out;
  }
  // every part of a shot group that may smear: {kind: "svg" | "body", el, actor, info, vi, thr, q, ref, box}
  function smearParts(REEL, host) {
    var A = (REEL.actors && REEL.actors[host]) || {}, out = [];
    Object.keys(A).forEach(function (cid) {
      var info = A[cid], actor = $(host + "-" + cid);
      if (!info || !actor) return;
      // thresholds are in the character's heights a second (its box's height on the stage), so a small figure far back
      // and a close-up smear alike
      var o0 = originOf(actorOrigin(info)), w = pxOf(actor.style.width), h = pxOf(actor.style.height);
      if (!(w > 0 && h > 0)) return;
      out.push({ kind: "body", el: actor, actor: actor, info: info, cid: cid, thr: S("smear_body") * h, q: o0, box: [0, 0, w, h] });
      info.variants.forEach(function (v, vi) {
        (v.rig ? ["hand-l", "hand-r"] : ["arm-l", "arm-r"]).forEach(function (pn) {
          var el = $(v.id + "-" + pn), bb = null;
          if (!el || !isSvg(el)) return;
          try { bb = el.getBBox(); } catch (e) { bb = null; }
          if (!bb || !(bb.width + bb.height > 2)) return;
          // a rig's hand is placed at its wrist (and mirrored when the palm turns): follow the wrist; a drawn arm turns
          // round its shoulder: follow its far end
          var c = [bb.x + bb.width / 2, bb.y + bb.height / 2], pv = !v.rig && v.pivots && v.pivots[pn], ref = [0, 0], q = [0, 0];
          if (pv) { q = [pv[0], pv[1]]; ref = [pv[0] + 2 * (c[0] - pv[0]), pv[1] + 2 * (c[1] - pv[1])]; }
          else if (!v.rig) { q = c; ref = c; }
          out.push({ kind: "svg", el: el, actor: actor, info: info, cid: cid, vi: vi, thr: S("smear_limb") * h, q: q, ref: ref, pivoted: !!pv,
            box: [bb.x, bb.y, bb.x + bb.width, bb.y + bb.height], name: v.id + "-" + pn });
        });
      });
    });
    return out;
  }
  // [[a, b]] the stretches of a shot group round every planned move that can be fast: arm gestures, reaches, walks,
  // steps, flinches, jolts (face moves, looks, holds, freezes and fidgets never are)
  var SMEAR_MOVES = { walk_to: 1, reach: 1, flinch: 1, scared: 1, shiver: 1, step_back: 1, step_forward: 1, lean_in: 1,
    arm_raise_l: 1, arm_raise_r: 1, point_l: 1, point_r: 1 };
  function smearWindows(members, a, b, gestures) {
    var ws = [];
    members.forEach(function (m) {
      (m.characters || []).forEach(function (c) {
        actionsOf(c).forEach(function (x) {
          var t = num(x.t, NaN), d = num(x.dur, 0.8), n = x["do"];
          if (!isFinite(t) || x.fidget || !(SMEAR_MOVES[n] || (gestures && gestures.indexOf(n) >= 0))) return;
          ws.push([t - 0.3, t + d + (n === "walk_to" ? 0.6 : 1.2)]);
        });
      });
    });
    return mergeSpans(ws, a, b);
  }
  function mergeSpans(ws, a, b) {
    ws = ws.map(function (w) { return [Math.max(a, w[0]), Math.min(b, w[1])]; }).filter(function (w) { return w[1] >= w[0]; })
      .sort(function (p, q) { return p[0] - q[0]; });
    var out = [];
    ws.forEach(function (w) { if (out.length && w[0] <= out[out.length - 1][1] + 1e-9) out[out.length - 1][1] = Math.max(out[out.length - 1][1], w[1]); else out.push(w); });
    return out;
  }
  function stripClone(n) {
    if (n.removeAttribute) { n.removeAttribute("id"); n.removeAttribute("data-drag"); }
    var gone = n.querySelectorAll ? n.querySelectorAll("[data-smear]") : [];
    for (var i = gone.length - 1; i >= 0; i--) gone[i].parentNode.removeChild(gone[i]);
    var ids = n.querySelectorAll ? n.querySelectorAll("[id]") : [];
    for (var j = 0; j < ids.length; j++) ids[j].removeAttribute("id");
    return n;
  }
  // what the smear layer measures, set up before the drag layer so the drag layer's own samples (15 a second over every
  // group with floppy parts) can scan the same groups: {hosts, list, read, speedOf, scanAt, step, back}; null: nothing
  function smearPlan(REEL, membersOf) {
    var G = (typeof gsap !== "undefined" && gsap) || (typeof window !== "undefined" && window.gsap) || null;
    if (!G || !G.getProperty || typeof document === "undefined" || !document.createElementNS) return null;
    var step = STEP_Q > 0 ? STEP_Q : 1 / 30, back = Math.max(1, Math.round(num(S("smear_len"), 0.067) / step));
    var scan = num(S("smear_scan"), 0.45), hosts = {}, list = [];
    Object.keys(membersOf).forEach(function (host) {
      var ms = membersOf[host], a = ms[0].start, b = ms[ms.length - 1].end, parts = smearParts(REEL, host);
      if (!parts.length) return;
      hosts[host] = { host: host, parts: parts, ws: smearWindows(ms, a, b, REEL.gestures), a: a, b: b, spans: [], last: {}, scanned: false };
      list.push(hosts[host]);
    });
    if (!list.length) return null;
    // where a part is at the frame the timeline was just sought to (null: not on screen)
    function read(p, t) {
      var vi = variantIdx(p.info, t);
      if (!(num(parseFloat(G.getProperty(p.actor, "opacity")), 1) > 0.05) || (p.kind !== "body" && vi !== p.vi)) return null;
      var m, P;
      if (p.kind === "body") {
        m = boxM(G, p.el, p.q, pxOf(p.el.style.left), pxOf(p.el.style.top));
        var v = p.info.variants[vi], cm = actorChain(G, p.actor, p.info, vi);
        var hp = (v.pivots && v.pivots.head) || [300, 200], gp = originOf(v.origin), sc = num(p.info.scale, 1) || 1;
        P = [mpt(cm, hp[0], hp[1]), mpt(cm, gp[0] / sc, gp[1] / sc)];
      } else {
        var ch = svgChain(p.el);
        if (!ch) return null;
        m = ownM(p.el);
        // a limb's own speed, in the actor's box: the body moving fast is the body's smear, not the arm's
        P = [mpt(mmul(actorChain(G, p.actor, p.info, p.vi, true), ch.m), p.ref[0], p.ref[1])];
      }
      return { m: m, P: P, det: m[0] * m[3] - m[1] * m[2], vi: vi };
    }
    // px a second between two readings dt s apart; a swap to another drawing (kneeling down, a turn) is not a move
    function speedOf(a, b, dt) {
      if (!a || !b || a.vi !== b.vi || !(dt > 0)) return 0;
      var v = 0;
      for (var j = 0; j < b.P.length; j++) v = Math.max(v, Math.sqrt(Math.pow(b.P[j][0] - a.P[j][0], 2) + Math.pow(b.P[j][1] - a.P[j][1], 2)) / dt);
      return v;
    }
    // a scan sample at time t (the timeline sought there): where a part comes near its threshold (smear_scan of it)
    // between two samples, every frame of that stretch is measured later
    function scanAt(H, t) {
      H.parts.forEach(function (p, i) {
        var rec = read(p, t), prev = H.last[i];
        if (prev && rec && speedOf(prev.rec, rec, t - prev.t) >= scan * p.thr) H.spans.push([prev.t - (back + 1) * step, t + step]);
        H.last[i] = rec ? { t: t, rec: rec } : null;
      });
    }
    return { G: G, hosts: hosts, list: list, read: read, speedOf: speedOf, scanAt: scanAt, step: step, back: back };
  }
  function smearLayer(tl, ctl, REEL, rigDraws, dragDraws, SM) {
    var stats = [];
    if (!SM) return stats;
    var G = SM.G, step = SM.step, back = SM.back, read = SM.read, speedOf = SM.speedOf, hosts = SM.list;
    var o = { copies: S("smear_copies"), style: S("smear_style"), opacity: num(S("smear_opacity"), 0.45), max: S("smear_stretch_max") };
    var full = S("smear_full"), cur = tl.time();
    function seek(host, t) {
      tl.time(t, true);
      if (ctl !== tl && ctl.time) ctl.time(onGrid(t), true);
      (rigDraws[host] || []).forEach(function (d) { d(t); });
      if (dragDraws[host]) dragDraws[host](t);
    }
    // the grid frames a character's turns swap drawings on: a turn (not the camera going round) pushes its body's smear
    // sideways there
    function turnFrames(p) {
      var out = {}, turn = num(S("smear_turn"), 0) * p.box[3], info = p.info;
      if (!(turn > 0)) return out;
      (info.events || []).forEach(function (ev) {
        if (ev.kind === "pose_to" || ev.by === "camera") return;
        var dA = viewDeg(info.variants[ev.to]) - viewDeg(info.variants[ev.from]);
        if (Math.abs(dA) > 1) out[Math.round((ev.t + 0.06) / step)] = [r3((dA > 0 ? 1 : -1) * turn * step * Math.min(1.5, Math.abs(dA) / 90)), 0];
      });
      return out;
    }
    try {
      hosts.forEach(function (H) {
        var spans = H.spans;
        H.parts.forEach(function (p) {
          p.s = {}; p.frames = {}; p.speed = {}; p.turns = p.kind === "body" ? turnFrames(p) : {};
          Object.keys(p.turns).forEach(function (k) { spans.push([(+k - back - 1) * step, (+k + 1) * step]); });
        });
        // a group the drag layer didn't scan: every other frame round each move that can be fast
        if (!H.scanned) H.ws.forEach(function (w) {
          H.last = {};
          for (var k = Math.ceil(w[0] / step) - 2; k <= Math.floor(w[1] / step) + 2; k += 2) {
            var t = k * step;
            if (t < H.a - 1e-6 || t > H.b + 1e-6) continue;
            seek(H.host, onGrid(t));
            SM.scanAt(H, t);
          }
        });
        mergeSpans(spans, H.a, H.b).forEach(function (w) {
          for (var k = Math.ceil(w[0] / step - 1e-6); k <= Math.floor(w[1] / step + 1e-6); k++) {
            var t = k * step;
            seek(H.host, onGrid(t));
            H.parts.forEach(function (p) {
              var rec = read(p, t);
              p.s[k] = rec;
              if (!rec) return;
              var push = p.turns[k] || null, v2 = speedOf(p.s[k - 1], rec, step), j;
              if (push) v2 = Math.max(v2, Math.abs(push[0]) / step);
              var s = smearStrength(v2, p.thr, full);
              if (v2 > 1) p.speed[k] = r3(v2);
              if (!(s > 0)) return;
              var from = null, m = rec.m;
              for (j = back; j >= 1 && !from; j--) if (p.s[k - j] && p.s[k - j].vi === rec.vi) from = p.s[k - j];
              if (!from && !push) return;
              from = from || rec;
              // across a mirror flip the in-between placements can't turn: the copies are the drawing as it is now,
              // shifted back along the path instead
              var flat = from.det * rec.det <= 0;
              // the path the smear follows: the reference point's (the head or the ground, whichever moved more)
              var refL, d;
              if (p.kind === "body") {
                var dh = [rec.P[0][0] - from.P[0][0], rec.P[0][1] - from.P[0][1]], dg = [rec.P[1][0] - from.P[1][0], rec.P[1][1] - from.P[1][1]];
                d = dh[0] * dh[0] + dh[1] * dh[1] >= dg[0] * dg[0] + dg[1] * dg[1] ? dh : dg;
                refL = d === dh ? [p.q[0], 0] : p.q;
                if (push) d = [d[0] + push[0] * back, d[1]];
              } else {
                var a0 = mpt(from.m, p.ref[0], p.ref[1]), a1 = mpt(m, p.ref[0], p.ref[1]);
                d = [a1[0] - a0[0], a1[1] - a0[1]];
                refL = p.ref;
              }
              var copies = smearCopies(flat ? m : from.m, m, p.q, refL, p.box, d, s,
                ext(o, ext(push ? { push: [push[0] * back, 0] } : flat ? { push: d } : {}, { pivot: !!p.pivoted })));
              if (!copies.length) return;
              p.frames[k] = { clone: stripClone(p.el.cloneNode(true)), copies: copies, s: r3(s) };
            });
          }
        });
      });
    } finally {
      seek(hosts[0].host, cur);
      hosts.forEach(function (H) {
        (rigDraws[H.host] || []).forEach(function (d) { d(cur); });
        if (dragDraws[H.host]) dragDraws[H.host](cur);
      });
    }
    hosts.forEach(function (H) {
      var parts = H.parts.filter(function (p) { return Object.keys(p.frames).length; });
      H.parts.forEach(function (p) {
        stats.push({ host: H.host, cid: p.cid, part: p.kind === "body" ? "body" : p.name, thr: r3(p.thr), speed: p.speed,
          frames: Object.keys(p.frames).map(Number).sort(function (x, y) { return x - y; }) });
      });
      if (!parts.length) return;
      parts.forEach(function (p) {
        var box = p.kind === "body" ? document.createElement("div") : document.createElementNS(SVGNS, "g");
        box.setAttribute("data-smear", "1");
        if (p.kind === "body") box.setAttribute("style", "position:absolute;left:0;top:0;width:0;height:0;overflow:visible;display:none;pointer-events:none");
        else box.setAttribute("display", "none");
        p.el.parentNode.insertBefore(box, p.el);
        p.box2 = box; p.shown = null;
      });
      var clock = { p: 0 }, draw = function () {
        var k = Math.round(onGrid(tl.time()) / step);
        parts.forEach(function (p) {
          var f = p.frames[k];
          if (!f) {
            if (p.shown !== -1) {
              if (p.kind === "body") p.box2.style.display = "none"; else p.box2.setAttribute("display", "none");
              p.shown = -1;
            }
            return;
          }
          if (p.shown === k) return;
          while (p.box2.firstChild) p.box2.removeChild(p.box2.firstChild);
          f.copies.forEach(function (c) {
            var n = f.clone.cloneNode(true);
            if (p.kind === "body") {
              var L = pxOf(p.el.style.left), T = pxOf(p.el.style.top), mm = mmul([1, 0, 0, 1, -L, -T], c.m);
              n.style.transformOrigin = "0px 0px";
              n.style.transform = "matrix(" + mm.map(function (v) { return r4(v); }).join(",") + ")";
              n.style.opacity = String(c.op);
            } else {
              n.setAttribute("transform", mstr4(c.m));
              n.setAttribute("opacity", String(c.op));
            }
            p.box2.appendChild(n);
          });
          if (p.kind === "body") p.box2.style.display = "block"; else p.box2.setAttribute("display", "inline");
          p.shown = k;
        });
      };
      tl.fromTo(clock, { p: 0 }, { p: 1, duration: Math.max(0.01, H.b - H.a), ease: "none", immediateRender: false,
        onStart: draw, onUpdate: draw }, H.a);
    });
    return stats;
  }

  // which way a drawing faces round the place, in degrees (+ the viewer's right): for "which way does a turn go"
  var VIEW_DEG = { front: 0, three_quarter: 45, side: 90, back: 180 };
  function viewDeg(v) { var d = VIEW_DEG[(v && v.view) || "front"]; return (d == null ? 0 : d) * ((v && v.facing) === "left" ? -1 : 1); }

  // ------------------------------------------------------------------ acting
  function makeAct(tl, shot, REEL, rand) {
    var host = domOf(REEL, shot.id);
    function charOf(cid) {
      var cs = shot.characters || [];
      for (var i = 0; i < cs.length; i++) if (cs[i].id === cid) return cs[i];
      return {};
    }
    function info(cid) { return actorInfo(REEL, host, cid); }
    function part(cid, p, t) {
      var inf = info(cid);
      return $(prefixOf(host, cid, inf, variantIdx(inf, num(t, shot.start))) + "-" + p);
    }
    function pivot(cid, p, t) {
      var inf = info(cid), v = inf && inf.variants[variantIdx(inf, num(t, shot.start))];
      var pv = (v && v.pivots && v.pivots[p]) || pivotOf(REEL, shot.id, cid, p);
      return pv ? pv[0] + " " + pv[1] : "300 450";
    }
    // fromTo rest -> peak, hold, then peak -> rest. Explicit rest values keep seeks exact. The motion grammar:
    // g.antic (a share of motion_anticipation) first goes that far the other way, motion_anticipation_dur before t
    // so the move still lands at t; the move arrives past its peak and settles, the release goes a little past rest
    // too; g.inEase / g.outEase replace those eases (an impact: the impact ease in).
    // Acting choices (decision 0038): the move's speed (MV, set by act) scales inD, outD and the wind-up; a big or
    // huge move's accent hits past the peak, holds that extreme MV.acc s and settles into the peak (the caller
    // passes the peak already sized).
    var MV = moveOf(null);
    function pulse(el, rest, peak, t, dur, origin, inD, outD, g) {
      if (!el) return;
      inD = r3((inD || 0.25) * MV.fin); outD = r3((outD || 0.35) * MV.fout); g = g || {};
      var o = origin || {}, from = rest, a = num(g.antic, 0) * S("motion_anticipation");
      var aD = S("motion_anticipation_dur") > 0 ? Math.max(2 / 30, S("motion_anticipation_dur") * MV.fw) : 0;
      if (a > 0 && aD > 0) {
        var t0 = Math.max(shot.start, t - aD), d0 = r3(t - t0);
        if (d0 >= 1 / 30) {
          from = counter(rest, peak, a);
          tl.fromTo(el, rest, merge(merge(from, o), { duration: d0, ease: "sine.inOut", immediateRender: false }), r3(t0));
        }
      }
      var held = peak, acc = g.noAccent ? 0 : MV.acc;
      if (acc > 0) {
        var ext = sizedPeak(rest, counter(rest, peak, -(1 + S("motion_overshoot"))), 1, g.lim);   // within the part's limit
        var st = r3(Math.min(S("motion_settle") * MV.fw * 0.6, dur - acc));
        tl.fromTo(el, from, merge(merge(ext, o), { duration: inD, ease: g.inEase || "power3.out", immediateRender: false }), t);
        if (st >= 1 / 30) tl.fromTo(el, ext, merge(merge(peak, o), { duration: st, ease: "sine.inOut", immediateRender: false }), r3(t + inD + acc));
        else held = ext;
      } else {
        // a slow move eases in as well as out (it doesn't jump off the mark), still a little past its pose
        tl.fromTo(el, from, merge(merge(peak, o), { duration: inD, ease: g.inEase || (MV.speed === "slow" ? release() : arrive()), immediateRender: false }), t);
      }
      tl.fromTo(el, held, merge(merge(rest, o), { duration: outD, ease: g.outEase || release(), immediateRender: false }), r3(t + inD + dur));
    }
    function counter(rest, peak, a) {           // `a` of the way from rest to peak, the other way
      var c = {};
      for (var k in peak) c[k] = typeof peak[k] === "number" ? r3(num(rest[k], 0) - a * (peak[k] - num(rest[k], 0))) : peak[k];
      return c;
    }
    var ANT = { antic: 1 }, IMP = { inEase: S("motion_impact_ease") };
    // follow-through: the head lags a body move of `ang` degrees (its own frame): it turns against it while the body
    // starts, goes past when the body stops, and settles; the same on the way back
    function trailHead(cid, t, inD, hold, outD, ang) {
      var el = part(cid, "head", t), k = S("motion_follow");
      if (!el || !(k > 0) || !ang) return;
      var o = { svgOrigin: pivot(cid, "head", t) }, lag = 2 * S("motion_lag");
      [[t, inD, ang], [t + inD + hold, outD, -ang]].forEach(function (m) {
        var t0 = m[0], d = m[1], back = r3(-k * m[2]), over = r3(0.6 * k * m[2]);
        tl.fromTo(el, { rotation: 0 }, merge({ rotation: back }, merge(o, { duration: r3(d * 0.5), ease: "sine.out", immediateRender: false })), r3(t0));
        tl.fromTo(el, { rotation: back }, merge({ rotation: over }, merge(o, { duration: r3(d * 0.5 + lag), ease: "sine.inOut", immediateRender: false })), r3(t0 + d * 0.5));
        tl.fromTo(el, { rotation: over }, merge({ rotation: 0 }, merge(o, { duration: S("motion_settle"), ease: arrive(), immediateRender: false })), r3(t0 + d + lag));
      });
    }
    // the eyes go where the head is about to go, motion_eye_lead before the head starts (its wind-up included)
    function eyesLead(cid, sdir, t, hold, dirF) {
      var el = part(cid, "eyes", t), lead = S("motion_eye_lead");
      if (!el || !(lead > 0)) return;
      var t0 = Math.max(shot.start, t - S("motion_anticipation_dur") - lead), x = r3(3 * sdir * dirF);
      tl.fromTo(el, { x: 0 }, { x: x, duration: r3(Math.max(1 / 30, Math.min(0.12, t - t0))), ease: "power2.out", immediateRender: false }, r3(t0));
      tl.fromTo(el, { x: x }, { x: 0, duration: 0.3, ease: "power2.inOut", immediateRender: false }, r3(t + 0.25 * MV.fin + hold));
    }
    // on surprise the face squashes, stretches as it pops, then settles (area kept); once per moment
    var faced = {};
    function faceSquash(cid, t) {
      var q = sized(S("motion_face_squash"), MV.m, LIM.face_squash), key = cid + "@" + r3(t), el = part(cid, "head", t);
      if (faced[key] || !el || !(q > 0)) return;
      faced[key] = true;
      var o = { svgOrigin: pivot(cid, "head", t) }, aD = S("motion_anticipation_dur");
      var t0 = Math.max(shot.start, t - aD), d0 = r3(Math.max(1 / 30, t - t0)), one = { scaleX: 1, scaleY: 1 };
      tl.fromTo(el, one, merge(merge(squashOf(q), o), { duration: d0, ease: "power2.in", immediateRender: false }), r3(t0));
      tl.fromTo(el, squashOf(q), merge(merge(squashOf(-q), o), { duration: 0.1, ease: "power2.out", immediateRender: false }), r3(t0 + d0));
      tl.fromTo(el, squashOf(-q), merge(merge(one, o), { duration: S("motion_settle"), ease: arrive(), immediateRender: false }), r3(t0 + d0 + 0.1));
    }
    // an eye look: the dart itself (no wind-up: eyes snap), on a slight curve out and back
    function look(el, prop, v, t, dur, curl) {
      if (!el) return;
      var rest = {}, peak = {};
      rest[prop] = 0; peak[prop] = v;
      pulse(el, rest, peak, t, dur, null, 0, 0, { noAccent: true });
      var c = S("motion_look_arc") * Math.abs(v), di = r3(0.25 * MV.fin), dd = r3(0.35 * MV.fout);
      bump(tl, el, prop === "x" ? "y" : "x", r3(c * curl), t, di);
      bump(tl, el, prop === "x" ? "y" : "x", r3(c * curl), r3(t + di + dur), dd);
    }
    // a step: wind up, go on a shallow arc (it lifts mid-way), slide a little past, settle; the head trails
    function step(cid, actor, dx, t, sc, info, dirF) {
      if (!actor || !dx) return;
      var D = r3(Math.max(0.15, 0.5 * MV.fin)), dir = dx > 0 ? 1 : -1, slide = S("motion_stop_slide") * Math.abs(dx), ao = actorOrigin(info);
      windUp(tl, actor, ao, dir, t, true, shot.start);
      tl.to(actor, { x: "+=" + r3(dx + dir * slide), duration: D, ease: "power2.inOut" }, t);
      if (slide > 0.05) tl.to(actor, { x: "+=" + r3(-dir * slide), duration: S("motion_settle"), ease: "power2.inOut" }, r3(t + D));
      var lift = S("motion_arc") * Math.abs(dx);
      if (lift > 0.05) {
        tl.to(actor, { y: "-=" + r3(lift), duration: r3(D / 2), ease: "sine.out" }, t);
        tl.to(actor, { y: "+=" + r3(lift), duration: r3(D / 2), ease: "sine.in" }, r3(t + D / 2));
      }
      stopLean(tl, actor, ao, dir, t + D, 9);
      trailHead(cid, t, D, 0, 0.3, r3(S("motion_lean") * dir * dirF));
    }
    function seq(el, prop, vals, t, step, from0) {
      if (!el) return;
      var prev = num(from0, 0);
      vals.forEach(function (v, i) {
        var from = {}, to = { duration: step, ease: "sine.inOut", immediateRender: false };
        from[prop] = prev; to[prop] = v;
        tl.fromTo(el, from, to, r3(t + i * step));
        prev = v;
      });
    }

    var act = function (cid, action, t, dur, opts) {
      if (REEL.gestures && REEL.gestures.indexOf(action) >= 0) return;   // rig gestures: pose keys, built by the composer
      dur = num(dur, 0.8);
      MV = moveOf(opts);                         // this move's speed, size and accent (decision 0038)
      var m = MV.m, sp = function (rest, peak, lims) { return sizedPeak(rest, peak, m, lims); };
      var AL = function (lims) { return { antic: 1, lim: lims }; };          // a wind-up, and the part's limits
      var ch = charOf(cid), inf = info(cid);
      var v = inf && inf.variants[variantIdx(inf, t)];
      var flipped = (v ? v.facing : ch.facing) === "left";
      var dirF = flipped ? -1 : 1;              // facing direction on screen
      var sc = num(ch.scale, 1);
      var actor = $(host + "-" + cid);
      var P = function (p) { return part(cid, p, t); };
      var svgO = function (p) { return { svgOrigin: pivot(cid, p, t) }; };
      // a drawn arm (no rig): winds up, swings past its pose and settles; a fast swing stretches it along its length
      var arm = function (p, ang) {
        var el = P(p), o = svgO(p);
        ang = sized(ang, m, LIM.arm);
        pulse(el, { rotation: 0 }, { rotation: ang }, t, dur, o, 0, 0, AL({ rotation: LIM.arm }));
        var st = S("motion_stretch");
        if (el && st > 0 && Math.abs(ang) / (0.25 * MV.fin) * 2 > 400) {
          tl.fromTo(el, { scaleX: 1, scaleY: 1 }, merge(squashOf(-st), merge(o, { duration: 0.12, ease: "power2.out", immediateRender: false })), t);
          tl.fromTo(el, squashOf(-st), merge({ scaleX: 1, scaleY: 1 }, merge(o, { duration: 0.2, ease: "power2.inOut", immediateRender: false })), r3(t + 0.12));
        }
      };
      var mid = { transformOrigin: "50% 50%" };
      var feet = { transformOrigin: actorOrigin(inf) };
      switch (action) {
        case "brows_raise":  pulse(P("brows"), { y: 0 }, sp({ y: 0 }, { y: -14 }, { y: LIM.brows_y }), t, dur, null, 0, 0, AL({ y: LIM.brows_y })); faceSquash(cid, t); break;
        case "brows_furrow": pulse(P("brows"), { y: 0, scaleX: 1 }, sp({ y: 0, scaleX: 1 }, { y: 8, scaleX: 0.9 }, { y: LIM.furrow_y, scaleX: LIM.furrow_sx }), t, dur, mid, 0, 0, AL({ y: LIM.furrow_y, scaleX: LIM.furrow_sx })); break;
        case "eyes_wide":    pulse(P("eyes"), { scale: 1 }, sp({ scale: 1 }, { scale: 1.28 }, { scale: LIM.eyes_scale }), t, dur, mid, 0, 0, AL({ scale: LIM.eyes_scale })); faceSquash(cid, t); break;
        case "eyes_narrow":  pulse(P("eyes"), { scaleY: 1 }, sp({ scaleY: 1 }, { scaleY: 0.55 }, { scaleY: LIM.narrow_sy }), t, dur, mid, 0, 0, AL({ scaleY: LIM.narrow_sy })); break;
        case "look_left":    look(P("eyes"), "x", sized(-7 * dirF, m, LIM.look_x), t, dur, 1); break;
        case "look_right":   look(P("eyes"), "x", sized(7 * dirF, m, LIM.look_x), t, dur, 1); break;
        case "look_up":      look(P("eyes"), "y", sized(-6, m, LIM.look_y), t, dur, dirF); break;
        case "look_down":    look(P("eyes"), "y", sized(6, m, LIM.look_y), t, dur, dirF); break;
        case "head_tilt_left":
          eyesLead(cid, -1, t, dur, dirF);
          pulse(P("head"), { rotation: 0 }, { rotation: sized(-8 * dirF, m, LIM.tilt) }, t, dur, svgO("head"), 0, 0, AL({ rotation: LIM.tilt }));
          break;
        case "head_tilt_right":
          eyesLead(cid, 1, t, dur, dirF);
          pulse(P("head"), { rotation: 0 }, { rotation: sized(8 * dirF, m, LIM.tilt) }, t, dur, svgO("head"), 0, 0, AL({ rotation: LIM.tilt }));
          break;
        case "nod": {        // the head lifts a little first, then nods
          var s = r3(Math.max(0.07, Math.max(0.12, dur / 4) * MV.fout)), hd = P("head"), ny = sized(9, m, LIM.nod);
          var up = r3(-ny * S("motion_anticipation")), aD = Math.max(2 / 30, S("motion_anticipation_dur") * MV.fw);
          var n0 = Math.max(shot.start, t - aD);
          if (hd && up && t - n0 >= 1 / 30) tl.fromTo(hd, { y: 0 }, { y: up, duration: r3(t - n0), ease: "sine.inOut", immediateRender: false }, r3(n0));
          else up = 0;
          seq(hd, "y", [ny, 0, ny, 0], t, s, up);
          break;
        }
        case "head_shake": {
          var s2 = r3(Math.max(0.06, Math.max(0.08, dur / 6) * MV.fout)), hx = sized(7, m, LIM.shake);
          seq(P("head"), "x", [-hx, hx, -hx, hx, -hx, 0], t, s2);
          break;
        }
        case "flinch": {     // an impact: the body squashes and drops at full speed, recovers slowly; the head after it
          impact(tl, actor, sized(S("motion_squash"), m, LIM.squash), t, r3(Math.max(2 / 30, 0.08 * MV.fin)), dur * 0.4,
            r3(0.4 * MV.fout), feet, sized(8 * sc, m, LIM.drop * sc));
          var fh = P("head"), fd = sized(4 * S("motion_follow") * 2, m), fl = r3(t + 2 * S("motion_lag"));
          if (fh && fd) {
            tl.fromTo(fh, { y: 0 }, { y: fd, duration: 0.1, ease: "power2.out", immediateRender: false }, fl);
            tl.fromTo(fh, { y: fd }, { y: 0, duration: S("motion_settle"), ease: arrive(), immediateRender: false }, r3(fl + 0.1));
          }
          break;
        }
        case "shiver": {
          if (!actor) break;
          var n = Math.max(2, Math.min(40, Math.floor(dur / 0.04)));
          var sum = 0, amp = sized(3 * sc, m, LIM.shiver * sc);
          for (var i = 0; i < n; i++) {
            var d = (rand() - 0.5) * 2 * amp;
            if (i === n - 1) d = -sum;
            sum += d;
            tl.to(actor, { x: "+=" + r3(d), duration: 0.04, ease: "none" }, r3(t + i * 0.04));
          }
          break;
        }
        // a rigged actor's arms come from its pose track (the composer turned these into pose keys)
        case "arm_raise_l": if (!(v && v.rig)) arm("arm-l", 70); break;
        case "arm_raise_r": if (!(v && v.rig)) arm("arm-r", -70); break;
        case "point_l":     if (!(v && v.rig)) arm("arm-l", 85); break;
        case "point_r":     if (!(v && v.rig)) arm("arm-r", -85); break;
        case "lean_in": {
          var ln = sized(5, m, LIM.lean);
          pulse(actor, { rotation: 0 }, { rotation: r3(ln * dirF) }, t, dur, feet, 0, 0, AL({ rotation: LIM.lean }));
          trailHead(cid, t, r3(0.25 * MV.fin), dur, r3(0.35 * MV.fout), ln);
          break;
        }
        case "step_back":    step(cid, actor, -sized(40, Math.min(m, LIM.step)) * sc * dirF, t, sc, inf, dirF); break;
        case "step_forward": step(cid, actor, sized(40, Math.min(m, LIM.step)) * sc * dirF, t, sc, inf, dirF); break;
        case "scared": {
          // a held fear face: eyes wide, brows up with their inner ends lifted (the mouth is in the mouths pass); it
          // hits at full speed, and the body jolts (an impact)
          pulse(P("eyes"), { scale: 1 }, sp({ scale: 1 }, { scale: 1.22 }, { scale: LIM.scared_eyes }), t, dur, mid, 0.15, 0.4, IMP);
          impact(tl, actor, sized(S("motion_squash") * 0.5, m, LIM.squash), t, r3(Math.max(2 / 30, 0.06 * MV.fin)), 0.05, r3(0.3 * MV.fout), feet, 0);
          var br = P("brows"), brot = sized(12, m, LIM.scared_rot);
          pulse(br, { y: 0 }, { y: sized(-10, m, LIM.scared_brows) }, t, dur, null, 0.15, 0.4, IMP);
          var kids = br ? Array.prototype.slice.call(br.children) : [];
          if (kids.length === 2) {
            try { kids.sort(function (a, b) { return a.getBBox().x - b.getBBox().x; }); } catch (e) { /* unrendered: keep order */ }
            pulse(kids[0], { rotation: 0 }, { rotation: -brot }, t, dur, mid, 0.15, 0.4, IMP);
            pulse(kids[1], { rotation: 0 }, { rotation: brot }, t, dur, mid, 0.15, 0.4, IMP);
          }
          break;
        }
        case "shift_weight": {
          // a fidget (decision 0042): the weight goes onto the other leg, so the body leans a little to one side round
          // its feet, stays there for the beat and comes back; slow, small and never accented
          var sw = sized(S("fidget_shift_deg"), m, LIM.lean) * (opts && opts.side === "l" ? -1 : 1);
          pulse(actor, { rotation: 0 }, { rotation: r3(sw) }, t, dur, feet, num(opts && opts["in"], 0), num(opts && opts.out, 0),
            { noAccent: true, inEase: "sine.inOut", outEase: "sine.inOut" });
          break;
        }
        case "freeze": break; // handled at build time: idle breathing stops at t
        case "hold": break;   // handled at build time: breathing, sway and blinks pause; the composer holds the moves
        case "walk_to": case "turn": case "pose_to": case "gesture": case "reach": break; // handled at build time (kit v2 actions)
        default:
          console.error("shot " + shot.id + ": unknown acting action '" + action + "'");
      }
    };
    act.part = part;
    act.pivot = pivot;
    return act;
  }

  // Rigged actors: mount each rigged variant's hose rig into its <g id="<variant id>-rigmount"> and draw it from the
  // actor's pose track. GSAP only carries the clock (one dummy tween, the beams' pattern); the picture is a pure
  // function of the time, so seeks in any order give the same frame. Returns after pushing draw(t) functions to `draws`.
  function mountRigs(tl, REEL, host, cid, info, groupStart, groupEnd, draws) {
    var HoseLib = (typeof window !== "undefined" && window.Hose) || (typeof Hose !== "undefined" ? Hose : null);
    info.variants.forEach(function (v, vi) {
      if (!v.rig) return;
      // each drawing has its own rig: the front's under the character id, a turned view's under "<id>/<view>"
      var key = v.rig_key || cid, why = null, mountEl = $(v.id + "-rigmount");
      if (!mountEl) why = "no element " + v.id + "-rigmount";
      else if (!HoseLib) why = "Hose runtime is not loaded";
      else if (!(REEL.rigs && REEL.rigs[key])) why = "no REEL.rigs entry " + key;
      if (why) { console.error("rig for " + cid + " could not be mounted: " + why); return; }
      try {
        // "rest" is the stance of THIS drawing (standing, sitting...); gestures are layered on it (from: "rest")
        var base = (REEL.rig_poses && REEL.rig_poses[key]) || {}, table = {}, bk;
        for (bk in base) table[bk] = base[bk];
        table.rest = base[v.pose] || {};
        var rig = HoseLib.create(REEL.rigs[key], table);
        // follow-through in the rig (decision 0037): joints down a limb start later and overshoot more
        rig.motion = { lag: S("motion_lag"), overshoot: S("motion_overshoot"), stretch: S("motion_stretch") };
        var REST = [{ t: groupStart, pose: "rest" }];
        var track = info.track && info.track.length ? info.track : REST;
        var ov = {}, heldMap = {}, bad = false;
        (v.held || []).forEach(function (h) {
          ov["held_" + h.hand] = h.inst; ov["hand_" + h.hand] = "hold"; heldMap[h.inst] = h.markup;
        });
        var poseAt = function (t) {
          var P;
          try { P = rig.at(track, t); }
          catch (e) {
            if (!bad) { bad = true; console.error("rig " + cid + " pose track: " + (e && e.message ? e.message : e)); }
            P = rig.at(REST, t);
          }
          for (var k in ov) P[k] = ov[k];
          // a walk in this drawing that the rig plays (walkTo registered it): legs, bob and arm swing
          (info.walks || []).forEach(function (w) { if (w.vi === vi) P = rig.walk(P, w, t); });
          return P;
        };
        rig.set(poseAt(groupStart));
        rig.mount(mountEl, { prefix: v.id + "-", held: heldMap, bodyId: "body" });
        var draw = function (t) { rig.set(poseAt(onGrid(t))); };       // on twos: the grid point's pose (0038)
        draws.push(draw);
        var dummy = { p: 0 }, redraw = function () { draw(tl.time()); };
        tl.fromTo(dummy, { p: 0 }, { p: 1, duration: Math.max(0.01, groupEnd - groupStart), ease: "none", immediateRender: false, onStart: redraw, onUpdate: redraw }, groupStart);
      } catch (e) {
        console.error("rig for " + cid + " could not be mounted: " + (e && e.message ? e.message : e));
      }
    });
  }

  // walk_to {x, y, t, dur}: translate the actor's ground point to (x, y) (plan fractions), eased at both ends, with
  // a walk cycle on the drawing the actor shows while it walks (decision 0032). reelgen/walks.py turns a walker to its
  // side view for a walk across the frame: there the legs swing forward and back round the hips and the arms the other
  // way round the shoulders, which reads as walking; a front or back view (walking towards or away from the camera)
  // swings less, so it does not waddle. The number of steps follows the distance (a stride of about 0.8 leg lengths),
  // so the feet do not skate; the body bobs once a step.
  var STEP = 0.5, LEG = 18, BOB = 6;
  var SWING = { side: 24, three_quarter: 16, front: 8, back: 8 }, ARM = { side: 18, three_quarter: 12, front: 4, back: 4 };
  var STRIDE = 0.8, STEP_MIN = 0.28, STEP_MAX = 0.6;
  // A drawing with a rig made from a profile (decision 0033) walks with that rig instead: hose.js plants each foot
  // where it lands, bends the knees, bobs the body and swings the arms; the actor moves on the walk's own speed curve
  // (Hose.walkEase) so the planted feet stay put on the ground.
  var WALK_SETTLE = 0.12;
  // The motion grammar of a walk (decision 0037): it winds up first (windUp: the body leans back and sinks, in
  // whatever drawing it stands in before its turn), and at the stop the body leans past and settles (stopLean). A
  // drawn walk also slides a little past its end and back, squashes when each foot lands and, when it is fast (a
  // dash), stretches along the way it goes; the side rig does its own contacts, forearm lag and nod (Rig.walk).
  // `room`: seconds from this walk's end to the next walk; `gap`: from the last walk's end to this one. Walks in a row
  // with less than WALK_GO between them go on without stopping: no lean past the stop, no wind-up for the next.
  var WALK_GO = 0.3;
  // A walk with an attitude (decision 0038): a walk's `mood` scales a drawn walk's leg and arm swing, its stride
  // (more, shorter steps read as quicker) and its bob, leans the body the way it goes (degrees, only walking across),
  // drops or lifts the head (px) and, for a scared walk, glances round (eye darts) as it goes. walk_mood_amount
  // scales it all (0: a plain walk). A side rig walks its mood itself (hose.js MOODS: fists, hunch, tiptoe crouch...).
  var WALK_MOODS = {
    angry:  { legs: 1.15, arms: 1.7, bob: 0.8, stride: 0.85, lean: 6, head: 4 },
    scared: { legs: 0.6, arms: 0.35, bob: 0.5, stride: 0.55, lean: 3, head: 5, glance: 2 },
    tired:  { legs: 0.7, arms: 0.4, bob: 0.6, stride: 1.15, lean: 4, head: 10 },
    happy:  { legs: 1.1, arms: 1.5, bob: 2.2, stride: 0.9, lean: -1, head: -3 },
    sneaky: { legs: 1.3, arms: 0.5, bob: 1.6, stride: 0.75, lean: 8, head: 3 }
  };
  var MOOD_MULT = { legs: 1, arms: 1, bob: 1, stride: 1 };
  function walkMood(mood) {
    var m = WALK_MOODS[mood], k = Math.max(0, num(S("walk_mood_amount"), 1)), out = { legs: 1, arms: 1, bob: 1, stride: 1, lean: 0, head: 0, glance: 0 };
    if (!m) return null;
    for (var n in m) out[n] = n === "glance" ? (k > 0 ? m[n] : 0) : MOOD_MULT[n] ? 1 + (m[n] - 1) * k : r3(m[n] * k);
    out.name = mood;
    return out;
  }
  // a scared walk looks round as it goes: the eyes dart one way, then the other
  function glances(tl, eyes, t, dur, n, dirF) {
    if (!eyes || !(n > 0)) return;
    for (var i = 1; i <= n; i++) {
      var t0 = r3(t + dur * i / (n + 1) - 0.1), x = r3((i % 2 ? -6 : 6) * (dirF || 1));
      tl.fromTo(eyes, { x: 0 }, { x: x, duration: 0.08, ease: "power2.out", immediateRender: false }, t0);
      tl.fromTo(eyes, { x: x }, { x: 0, duration: 0.14, ease: "power2.inOut", immediateRender: false }, r3(t0 + 0.3));
    }
  }
  // the posture of a mood over a drawn walk: the body leans the way it goes, the head drops or lifts
  function moodPosture(tl, v, pre, mood, dir, t, dur) {
    var body = $(pre + "-body"), head = $(pre + "-head"), bp = v && v.pivots && v.pivots.body;
    var inD = r3(Math.min(0.3, dur / 3)), back = r3(t + dur - Math.min(0.15, dur / 4));
    if (body && bp && dir && mood.lean) {
      var lr = r3(mood.lean * dir), o = bp[0] + " " + bp[1];
      tl.fromTo(body, { rotation: 0 }, { rotation: lr, svgOrigin: o, duration: inD, ease: "sine.out", immediateRender: false }, r3(t));
      tl.fromTo(body, { rotation: lr }, { rotation: 0, svgOrigin: o, duration: 0.3, ease: arrive(), immediateRender: false }, back);
    }
    if (head && mood.head) {
      tl.fromTo(head, { y: 0 }, { y: mood.head, duration: inD, ease: "sine.out", immediateRender: false }, r3(t));
      tl.fromTo(head, { y: mood.head }, { y: 0, duration: 0.3, ease: arrive(), immediateRender: false }, back);
    }
  }
  function walkTo(tl, REEL, host, cid, a, state, room, floor, gap) {
    var actor = $(host + "-" + cid);
    if (!actor) return;
    var inf = actorInfo(REEL, host, cid);
    var s0 = inf ? inf.start : [0.5, 0.8];
    var t = num(a.t, 0), dur = Math.max(0.2, num(a.dur, 1.5));
    var nx = r3((num(a.x, s0[0] + state.x / W) - s0[0]) * W), ny = r3((num(a.y, s0[1] + state.y / H) - s0[1]) * H);
    var x0 = state.x, y0 = state.y;
    var dist = Math.sqrt((nx - x0) * (nx - x0) + (ny - y0) * (ny - y0));
    var vi = variantIdx(inf, t + 0.02);                    // the drawing it walks in (a walk's own turn is at t)
    var v = inf && inf.variants[vi];
    var HoseLib = (typeof window !== "undefined" && window.Hose) || (typeof Hose !== "undefined" ? Hose : null);
    var rigJ = v && v.rig && REEL.rigs && REEL.rigs[v.rig_key || cid];
    var sc0 = num(inf && inf.scale, 1), across = Math.abs(nx - x0) / sc0;
    var dir = Math.abs(nx - x0) >= 1 ? (nx > x0 ? 1 : -1) : 0, ao = actorOrigin(inf);
    room = num(room, 9);
    var wind = num(gap, 9) >= WALK_GO, stops = room >= WALK_GO;
    var mood = walkMood(a.mood), pre = prefixOf(host, cid, inf, vi);
    // decision 0041: a walk into the distance (or towards us) scales the walker about its feet, with the walk's own ease;
    // a walker that has the wrapper and a walk without a depth_scale is back at its own size (staging dropped a ratio of 1)
    var dz = $(host + "-" + cid + "-dz"), dzTo = typeof a.depth_scale === "number" ? a.depth_scale : 1;
    function depthZoom(ease) {
      if (!dz || dzTo === num(state.dz, 1)) return;
      tl.fromTo(dz, { scale: num(state.dz, 1) }, { scale: dzTo, duration: dur, ease: ease, immediateRender: false }, t);
      state.dz = dzTo;
    }
    if (mood) glances(tl, $(pre + "-eyes"), t, dur, mood.glance, (v && v.facing) === "left" ? -1 : 1);
    if (HoseLib && HoseLib.walkSteps && rigJ && rigJ.view === "side" && !rigJ.legless && across > 1) {
      // a walk the side rig starts in its own drawing (walks in a row) winds up in the rig (weight onto the back foot);
      // one that turns to it first winds up in the drawing it stands in before the turn (the whole actor)
      var rigWinds = wind && variantIdx(inf, t - 0.02) === vi;
      if (wind && !rigWinds) windUp(tl, actor, ao, dir, t, true, floor);
      tl.fromTo(actor, { x: x0, y: y0 }, { x: nx, y: ny, duration: dur, ease: HoseLib.walkEase, immediateRender: false }, t);
      depthZoom(HoseLib.walkEase);
      state.x = nx; state.y = ny;
      inf.walks = inf.walks || [];
      var wmood = mood ? mood.name : null, wamt = S("walk_mood_amount");
      inf.walks.push({ t: t, dur: dur, dist: across, steps: HoseLib.walkSteps(rigJ, across, dur, wmood, wamt), settle: WALK_SETTLE, vi: vi,
        antic: rigWinds ? S("motion_anticipation_dur") : 0, lean_back: S("motion_lean"), dip: r3(0.2 * S("motion_anticipation")),
        contact: S("motion_contact_squash"), lag: S("motion_lag"), follow: 0, follow_head: r3(1.5 * S("motion_lean")),
        follow_dur: stops ? S("motion_settle") : 0, mood: wmood, amount: wamt });
      if (stops) stopLean(tl, actor, ao, dir, t + dur, room);
      return;
    }
    var fast = isFast(dist, dur, sc0, 2) && S("motion_stretch") > 0;
    if (wind) windUp(tl, actor, ao, dir, t, !fast, floor);   // a dash stretches from its first frame: no sink to come out of
    var slide = dir && room >= S("motion_settle") ? Math.min(S("motion_stop_slide") * Math.abs(nx - x0), 0.02 * W) : 0;
    tl.fromTo(actor, { x: x0, y: y0 }, { x: r3(nx + dir * slide), y: ny, duration: dur, ease: "power1.inOut", immediateRender: false }, t);
    depthZoom("power1.inOut");
    if (slide > 0.5) tl.fromTo(actor, { x: r3(nx + dir * slide) }, { x: nx, duration: S("motion_settle"), ease: "power2.inOut", immediateRender: false }, r3(t + dur));
    state.x = nx; state.y = ny;
    if (stops) stopLean(tl, actor, ao, dir, t + dur, room);
    if (fast) {          // a dash: longer along the way it goes, while it is fastest (mid-way), area kept
      var stv = stretchAlong(S("motion_stretch"), nx - x0, ny - y0);
      tl.fromTo(actor, { scaleX: 1, scaleY: 1 }, merge(stv, { transformOrigin: ao, duration: r3(dur / 2), ease: "sine.inOut", immediateRender: false }), r3(t));
      tl.fromTo(actor, stv, { scaleX: 1, scaleY: 1, transformOrigin: ao, duration: r3(dur / 2), ease: "sine.inOut", immediateRender: false }, r3(t + dur / 2));
    }

    var view = (v && v.view) || "front";
    var legAmp = SWING[view] || LEG, armAmp = ARM[view] || 0;
    if (mood) {
      legAmp = r3(legAmp * mood.legs); armAmp = r3(armAmp * mood.arms);
      moodPosture(tl, v, pre, mood, view === "side" || view === "three_quarter" ? dir : 0, t, dur);
    }
    var limb = function (name, sign) {
      var pv = v && v.pivots && v.pivots[name];
      return { el: $(pre + "-" + name), sign: sign, o: pv ? pv[0] + " " + pv[1] : null };
    };
    var legs = [limb("leg-l", 1), limb("leg-r", -1)];
    var arms = armAmp ? [limb("arm-l", -1), limb("arm-r", 1)] : [];   // each arm swings against its own leg
    var hip = v && v.pivots && (v.pivots["leg-l"] || v.pivots["leg-r"]);
    var legLen = hip ? Math.max(120, 880 - hip[1]) : 300, sc = num(inf && inf.scale, 1);
    var steps = Math.max(1, Math.round(dist / Math.max(30, STRIDE * (mood ? mood.stride : 1) * legLen * sc)));
    steps = Math.min(Math.max(steps, Math.ceil(dur / STEP_MAX)), Math.max(1, Math.floor(dur / STEP_MIN)));
    if (!dist) steps = Math.max(1, Math.round(dur / STEP));
    var body = $(pre + "-body"), bob = r3(BOB * S("motion_arc") / 0.08 * (mood ? mood.bob : 1)), cq = S("motion_contact_squash");
    var sd = dur / steps;
    // each foot that lands squashes the walker a little (fast in, slow out; the arrival too); a dash only lands
    for (var c = fast ? steps : 1; c <= steps && cq > 0; c++) {
      var tc = r3(t + c * sd), sqc = squashOf(cq);
      tl.fromTo(actor, { scaleX: 1, scaleY: 1 }, merge(sqc, { transformOrigin: ao, duration: 0.04, ease: S("motion_impact_ease"), immediateRender: false }), tc);
      tl.fromTo(actor, sqc, { scaleX: 1, scaleY: 1, transformOrigin: ao, duration: c === steps ? 0.08 : 0.12, ease: "sine.out", immediateRender: false }, r3(tc + 0.04));
    }
    function swing(parts, amp, i, t0, last) {
      parts.forEach(function (lg) {
        if (!lg.el || !lg.o) return;
        var ang = last ? 0 : (i % 2 === 0 ? amp : -amp) * lg.sign;
        var prev = i === 0 ? 0 : (((i - 1) % 2 === 0 ? amp : -amp) * lg.sign);
        tl.fromTo(lg.el, { rotation: prev, svgOrigin: lg.o }, { rotation: ang, svgOrigin: lg.o, duration: r3(sd), ease: "sine.inOut", immediateRender: false }, t0);
      });
    }
    for (var i = 0; i < steps; i++) {
      var t0 = r3(t + i * sd), last = i === steps - 1;
      swing(legs, legAmp, i, t0, last);
      swing(arms, armAmp, i, t0, last);
      if (body && bob) {      // each step is an arc: up and down again
        tl.fromTo(body, { y: 0 }, { y: -bob, duration: r3(sd / 2), ease: "sine.out", immediateRender: false }, t0);
        tl.fromTo(body, { y: -bob }, { y: 0, duration: r3(sd / 2), ease: "sine.in", immediateRender: false }, r3(t0 + sd / 2));
      }
    }
  }

  // turn / pose_to: the composer pre-rendered every drawing the actor uses as sibling .var elements; swap them
  // with a short squash (0.12 s for a turn, 0.16 s for a pose change). The motion grammar (decision 0037): the
  // squash keeps the area, so a turn dips (motion_turn_dip) and a pose change lands (motion_squash, hitting at full
  // speed); the new drawing comes out of it past rest and settles, and before a turn the eyes look the way it turns.
  function swapVariants(tl, info, floor) {
    (info.events || []).forEach(function (ev) {
      var vf = info.variants[ev.from], vt = info.variants[ev.to];
      var ef = $(vf.id + "-var"), et = $(vt.id + "-var");
      if (!ef || !et) return;
      // squash the old drawing, swap on one frame, unsquash the new one: a cross-fade showed both drawings
      // half-transparent at once (a ghosted double) for a few frames
      var pose = ev.kind === "pose_to", h = (pose ? 0.16 : 0.12) / 2;
      var sq = squashOf(pose ? S("motion_squash") : S("motion_turn_dip")), one = { scaleX: 1, scaleY: 1 };
      tl.fromTo(ef, merge(one, { transformOrigin: vf.origin }),
        merge({ transformOrigin: vf.origin, duration: h, ease: pose ? "power2.in" : "power1.in", immediateRender: false }, sq), ev.t);
      tl.set(ef, { opacity: 0 }, r3(ev.t + h));
      tl.set(et, { opacity: 1 }, r3(ev.t + h));
      tl.fromTo(et, merge({ transformOrigin: vt.origin }, sq),
        merge(one, { transformOrigin: vt.origin, duration: r3(h + S("motion_settle") * (pose ? 1 : 0.6)), ease: arrive(), immediateRender: false }), r3(ev.t + h));
      var dA = viewDeg(vt) - viewDeg(vf), eyes = $(vf.id + "-eyes"), lead = S("motion_eye_lead");
      // (not when the camera goes round in an orbit: the character isn't turning, so its eyes stay)
      if (!pose && ev.by !== "camera" && eyes && lead > 0 && Math.abs(dA) > 1 && vf.view !== "back" && vt.view !== "back") {
        var lx = r3(4 * (dA > 0 ? 1 : -1) * (vf.facing === "left" ? -1 : 1)), e0 = Math.max(num(floor, 0), ev.t - lead);
        if (ev.t + h - e0 >= 1 / 30) {
          tl.fromTo(eyes, { x: 0 }, { x: lx, duration: r3(ev.t + h - e0), ease: "power2.out", immediateRender: false }, r3(e0));
          tl.set(eyes, { x: 0 }, r3(ev.t + h + 0.02));       // hidden by then: looking ahead again when it next shows
        }
      }
    });
  }

  // The motion grammar of a prop arriving (decision 0037): a slide is fast at its start, so it stretches along the
  // way it goes and, when it stops, squashes against it; a pop lands with a squash. Area kept, settling past rest.
  function propLands(tl, el, motion, t) {
    var st = S("motion_stretch"), q = r3(0.6 * S("motion_squash")), ground = "50% 100%";
    if (motion === "slide_in") {
      var d = S("motion_prop_slide_dur"), s1 = stretchAlong(st, 1, 0), s2 = stretchAlong(-q, 1, 0);
      if (!isFast(S("motion_prop_slide_px"), d, 1, 4)) s1 = { scaleX: 1, scaleY: 1 };
      tl.fromTo(el, { scaleX: 1, scaleY: 1 }, merge(s1, { transformOrigin: ground, duration: r3(d * 0.3), ease: "power2.out", immediateRender: false }), t);
      tl.fromTo(el, s1, merge(s2, { transformOrigin: ground, duration: r3(d * 0.4), ease: "power2.in", immediateRender: false }), r3(t + d * 0.3));
      tl.fromTo(el, s2, { scaleX: 1, scaleY: 1, transformOrigin: ground, duration: S("motion_settle"), ease: arrive(), immediateRender: false }, r3(t + d * 0.7));
    } else if (motion === "pop") {
      // after the pop's own scale tween, so the two never drive the scale at once
      impact(tl, el, q, r3(t + S("motion_prop_pop_dur")), 0.05, 0, S("motion_settle"), { transformOrigin: ground }, 0);
    }
  }

  // Library props appear at enter_t (when later than the group start) with their motion.
  function propEnters(tl, REEL, host, hostStart) {
    var P = (REEL.props && REEL.props[host]) || {};
    Object.keys(P).forEach(function (inst) {
      var p = P[inst], t = p.enter_t;
      if (!(t > hostStart + 0.05)) return;
      var els = [];
      if (p.held_by) {
        var inf = actorInfo(REEL, host, p.held_by), n = inf ? inf.variants.length : 1;
        for (var i = 0; i < n; i++) els.push($(propPrefix(host, inst, i)));
      } else {
        els.push($(propPrefix(host, inst, 0)));
      }
      els.forEach(function (el) {
        if (!el) return;
        var from = { opacity: 0 }, to = { opacity: 1, duration: S("motion_prop_fade_dur"), ease: "power1.out", immediateRender: false };
        if (!p.held_by) {
          if (p.motion === "slide_in") { from.x = S("motion_prop_slide_px"); to.x = 0; to.ease = S("motion_prop_ease"); to.duration = S("motion_prop_slide_dur"); }
          else if (p.motion === "pop") { from.scale = S("motion_prop_pop_from"); to.scale = 1; from.transformOrigin = to.transformOrigin = "50% 100%"; to.ease = S("motion_prop_ease"); to.duration = S("motion_prop_pop_dur"); }
        }
        tl.fromTo(el, from, to, t);
        if (!p.held_by) propLands(tl, el, p.motion, t);
      });
    });
    // a free-standing prop that a later continuous shot puts somewhere else glides there (one object, not a copy)
    Object.keys(P).forEach(function (inst) {
      var p = P[inst], el = p.held_by ? null : $(propPrefix(host, inst, 0)), px = 0, py = 0;
      if (!el || !p.moves || !p.moves.length) return;
      p.moves.forEach(function (m) {
        tl.fromTo(el, { x: px, y: py }, { x: m.dx, y: m.dy, duration: num(m.dur, 0.8), ease: m.ease || "power2.inOut", immediateRender: false }, m.t);
        px = m.dx; py = m.dy;
      });
    });
  }

  // ------------------------------------------------------------------ handheld shake, crash kick, orbit, prop swaps
  // Shake: seeded jitter on the group's {host}-shake wrapper (only groups in REEL.shakers have one). A crash_zoom
  // with no shake of its own gets a short kick when it lands.
  function shakeShot(tl, REEL, host, shot) {
    var el = $(host + "-shake");
    if (!el) return;
    var c = shot.camera || {}, amt = Math.max(0, Math.min(1, num(c.shake, 0)));
    var rnd = mulberry32(hash(shot.id + "/shake"));
    if (amt > 0) {
      var amp = amt * S("motion_shake_px"), rot = amt * S("motion_shake_rot"), dt = 1 / S("motion_shake_hz");
      var prev = { x: 0, y: 0, rotation: 0 }, t = shot.start, k;
      for (k = 1; shot.start + k * dt < shot.end - 0.001; k++) {
        var tgt = { x: r3(amp * (2 * rnd() - 1)), y: r3(0.7 * amp * (2 * rnd() - 1)), rotation: r3(rot * (2 * rnd() - 1)) };
        tl.fromTo(el, ext(prev, { transformOrigin: "50% 50%" }), ext(tgt, { transformOrigin: "50% 50%", duration: r3(dt), ease: "sine.inOut", immediateRender: false }), r3(shot.start + (k - 1) * dt));
        prev = tgt; t = shot.start + k * dt;
      }
      t = r3(t);
      tl.fromTo(el, ext(prev, { transformOrigin: "50% 50%" }), { x: 0, y: 0, rotation: 0, transformOrigin: "50% 50%", duration: r3(shot.end - t), ease: "sine.inOut", immediateRender: false }, t);
    } else if (c.type === "crash_zoom") {
      var kick = S("motion_crash_kick_px");
      if (!(kick > 0)) return;
      var sx = rnd() < 0.5 ? -1 : 1, sy = rnd() < 0.5 ? -1 : 1;
      var cd = S("motion_crash_dur"), sd = S("motion_crash_settle"), dur = shot.end - shot.start;
      if (cd + sd > dur) cd *= dur / (cd + sd);
      var land = shot.start + cd, f = [1, -0.6, 0.3, 0], px = 0, py = 0;
      for (var i = 0; i < f.length; i++) {
        var nx = r3(kick * sx * f[i]), ny = r3(kick * 0.5 * sy * f[i]);
        tl.fromTo(el, { x: px, y: py }, { x: nx, y: ny, duration: 0.05, ease: "power1.out", immediateRender: false }, r3(land + i * 0.05));
        px = nx; py = ny;
      }
    }
  }

  // Orbit: the subject stays, the set's layers slide with parallax; with a second drawing of the place the set
  // crossfades to it over the middle of the move. Characters swap drawings through Python's `turn` actions.
  var ORBIT_LAYERS = [["bg-sky", 1], ["bg-far", 1], ["bg-mid", 0.6], ["fr-fg-left", -1.4], ["fr-fg-right", -1.4]];
  function isOrbit(m) { var c = m.camera || {}; return /^orbit_/.test(c.type || "") && !!m.orbit; }
  function orbitShot(tl, REEL, host, shot) {
    var o = shot.orbit, st = camState(shot), d = shot.end - shot.start;
    if (!(d > 0)) return;
    var deg = num(o.deg, S("motion_orbit_deg")), dir = o.dir < 0 ? -1 : 1;
    var px = S("motion_orbit_px") * deg / 45;
    px = r3(Math.min(px, 100 + (Math.min(st.a.scale, st.b.scale) - 1) * 540));
    var two = (REEL.set2 || []).indexOf(host) >= 0, ease = S("motion_cam_ease");
    ORBIT_LAYERS.forEach(function (L) {
      var el = $(host + "-" + L[0]), el2 = two && $(host + "-" + L[0].replace(/^(bg|fr)-/, function (m, g) { return g + "2-"; }));
      var dx = r3(dir * px * L[1]);
      if (el) tl.fromTo(el, { x: 0 }, { x: dx, duration: r3(d), ease: ease, immediateRender: false }, shot.start);
      if (el2) tl.fromTo(el2, { x: -dx }, { x: 0, duration: r3(d), ease: ease, immediateRender: false }, shot.start);
    });
    if (two) {
      var t0 = r3(shot.start + 0.3 * d), dd = r3(0.4 * d);
      [[host + "-set2", 0, 1], [host + "-fgset2", 0, 1], [host + "-fgset", 1, 0]].forEach(function (f) {
        var el = $(f[0]);
        if (el) tl.fromTo(el, { opacity: f[1] }, { opacity: f[2], duration: dd, ease: "power1.inOut", immediateRender: false }, t0);
      });
    }
  }

  // free props whose drawing changes while the camera orbits: squash, swap on one frame, unsquash (as a turn)
  function propSwaps(tl, REEL, host) {
    var P = (REEL.props && REEL.props[host]) || {};
    Object.keys(P).forEach(function (inst) {
      var p = P[inst], pre = propPrefix(host, inst, 0), h = 0.06, org = "50% 100%";
      (p.swaps || []).forEach(function (sw) {
        var ef = $(pre + "-ov" + sw.from), et = $(pre + "-ov" + sw.to);
        if (!ef || !et) return;
        tl.fromTo(ef, { scaleX: 1, transformOrigin: org }, { scaleX: 0.86, transformOrigin: org, duration: h, ease: "power1.in", immediateRender: false }, sw.t);
        tl.set(ef, { opacity: 0 }, r3(sw.t + h));
        tl.set(et, { opacity: 1 }, r3(sw.t + h));
        tl.fromTo(et, { scaleX: 0.86, transformOrigin: org }, { scaleX: 1, transformOrigin: org, duration: h, ease: "power1.out", immediateRender: false }, r3(sw.t + h));
      });
    });
  }

  // ------------------------------------------------------------------ kit light: aimed beams and darken
  var SVGNS = "http://www.w3.org/2000/svg";
  var warned = {};
  function warnOnce(key, msg) {
    if (warned[key]) return;
    warned[key] = true;
    try { console.warn(msg); } catch (e) { /* ignore */ }
  }
  function svgEl(name, attrs) {
    var el = document.createElementNS(SVGNS, name);
    for (var a in attrs) el.setAttribute(a, attrs[a]);
    return el;
  }
  function lightSvg(fx) {
    var svg = svgEl("svg", { "class": "kit-light", viewBox: "0 0 1080 1920", width: "1080", height: "1920" });
    svg.style.cssText = "position:absolute;left:0;top:0;overflow:visible;pointer-events:none;opacity:0;mix-blend-mode:screen";
    fx.appendChild(svg);
    return svg;
  }
  // Centre of an element in the host's cam-local frame coordinates (current rects, no seeking).
  function camCentre(el, probe) {
    var mr = el.getBoundingClientRect(), pr = probe.getBoundingClientRect();
    var sc = pr.width / 100 || 1;
    return { x: (mr.left + mr.width / 2 - pr.left) / sc, y: (mr.top + mr.height / 2 - pr.top) / sc };
  }
  function headCentre(REEL, host, cid, t, probe) {
    var info = actorInfo(REEL, host, cid);
    var el = $(prefixOf(host, cid, info, variantIdx(info, t)) + "-head");
    return el && probe ? camCentre(el, probe) : null;
  }
  function stop(off, color, op) { return svgEl("stop", { offset: off, "stop-color": color, "stop-opacity": op }); }

  function kitBeams(tl, REEL, host, hostEl) {
    var P = (REEL.props && REEL.props[host]) || {};
    Object.keys(P).forEach(function (inst) {
      var p = P[inst];
      if (!(p.held_by && p.aim && p.beam)) return;
      var fx = hostEl.querySelector(".fx"), probe = $(host + "-probe");
      if (!fx || !probe) return;
      var uid = "kl-" + host + "-" + inst;
      var svg = lightSvg(fx);
      var defs = svgEl("defs", {});
      var lg = svgEl("linearGradient", { id: uid + "-g", gradientUnits: "userSpaceOnUse", x1: 0, y1: 0, x2: 0, y2: 1 });
      lg.appendChild(stop(0, "#e8f3f8", 0.55)); lg.appendChild(stop(0.55, "#9cc3d3", 0.22)); lg.appendChild(stop(1, "#9cc3d3", 0));
      var rg = svgEl("radialGradient", { id: uid + "-o" });
      rg.appendChild(stop(0, "#ffffff", 0.95)); rg.appendChild(stop(1, "#ffffff", 0));
      var pg = svgEl("radialGradient", { id: uid + "-p" });
      pg.appendChild(stop(0, "#e8f3f8", 0.8)); pg.appendChild(stop(1, "#9cc3d3", 0));
      defs.appendChild(lg); defs.appendChild(rg); defs.appendChild(pg);
      svg.appendChild(defs);
      var cone = svgEl("polygon", { points: "0,0 0,0 0,0 0,0", fill: "url(#" + uid + "-g)" });
      var glow = svgEl("circle", { r: 16, cx: 0, cy: 0, fill: "url(#" + uid + "-o)" });
      var pool = svgEl("ellipse", { rx: 0, ry: 0, cx: 0, cy: 0, fill: "url(#" + uid + "-p)", opacity: 0.35 });
      svg.appendChild(cone); svg.appendChild(glow); svg.appendChild(pool);

      var holder = actorInfo(REEL, host, p.held_by);
      var t0 = Math.max(num(p.enter_t, 0), num(p.start, 0)), end = num(p.end, t0 + 0.1);
      if (!(end > t0)) return;
      var dummy = { p: 0 };
      function draw() {
        var t = tl.time();
        var m = $(propPrefix(host, inst, variantIdx(holder, t)) + "-anchor-beam");
        var o = m && probe ? camCentre(m, probe) : null;
        var h = headCentre(REEL, host, p.aim, t, probe);
        if (!o || !h) {
          svg.style.visibility = "hidden";
          warnOnce("beam-" + uid, "kit beam " + inst + ": missing beam anchor or head of " + p.aim);
          return;
        }
        svg.style.visibility = "visible";
        var dx = h.x - o.x, dy = h.y - o.y, dist = Math.sqrt(dx * dx + dy * dy) || 1;
        var ux = dx / dist, uy = dy / dist, nx = -uy, ny = ux;
        var hw = Math.max(40, Math.min(140, 0.16 * dist));
        var hwF = 3 + (hw - 3) * 1.12, fx2 = o.x + dx * 1.12, fy2 = o.y + dy * 1.12;
        cone.setAttribute("points", r3(o.x + nx * 3) + "," + r3(o.y + ny * 3) + " " + r3(fx2 + nx * hwF) + "," + r3(fy2 + ny * hwF) + " " +
          r3(fx2 - nx * hwF) + "," + r3(fy2 - ny * hwF) + " " + r3(o.x - nx * 3) + "," + r3(o.y - ny * 3));
        lg.setAttribute("x1", r3(o.x)); lg.setAttribute("y1", r3(o.y)); lg.setAttribute("x2", r3(h.x)); lg.setAttribute("y2", r3(h.y));
        glow.setAttribute("cx", r3(o.x)); glow.setAttribute("cy", r3(o.y));
        pool.setAttribute("cx", r3(h.x)); pool.setAttribute("cy", r3(h.y));
        pool.setAttribute("rx", r3(0.9 * hw)); pool.setAttribute("ry", r3(0.35 * hw));
      }
      tl.fromTo(svg, { opacity: 0 }, { opacity: 1, duration: 0.2, ease: "none", immediateRender: false }, t0);
      tl.set(svg, { opacity: 0 }, end);
      tl.fromTo(dummy, { p: 0 }, { p: 1, duration: end - t0, ease: "none", immediateRender: false, onStart: draw, onUpdate: draw }, t0);
    });
  }

  function kitDarken(tl, REEL, host, members, hostEl) {
    if (!members.some(function (m) { return (m.fx || []).indexOf("darken") >= 0; })) return;
    var fx = hostEl.querySelector(".fx"), probe = $(host + "-probe");
    if (!fx) return;
    var uid = "kd-" + host;
    var svg = svgEl("svg", { "class": "kit-darken", viewBox: "0 0 1080 1920", width: "1080", height: "1920" });
    svg.style.cssText = "position:absolute;left:0;top:0;overflow:visible;pointer-events:none;opacity:0";
    var defs = svgEl("defs", {});
    var rg = svgEl("radialGradient", { id: uid + "-g", gradientUnits: "userSpaceOnUse", cx: 540, cy: 820, r: 620 });
    rg.appendChild(stop(0, "rgb(8,5,3)", 0)); rg.appendChild(stop(0.45, "rgb(8,5,3)", 0.18)); rg.appendChild(stop(1, "rgb(8,5,3)", 0.62));
    defs.appendChild(rg); svg.appendChild(defs);
    svg.appendChild(svgEl("rect", { x: -162, y: -288, width: 1404, height: 2496, fill: "url(#" + uid + "-g)" }));
    fx.insertBefore(svg, fx.firstChild);

    function centre() {
      var t = tl.time(), cur = null;
      members.forEach(function (m) { if (t >= m.start - 1e-6 && t < m.end - 1e-6) cur = m; });
      var sx = 0, sy = 0, n = 0;
      if (cur && probe) (cur.characters || []).forEach(function (c) {
        var h = headCentre(REEL, host, c.id, t, probe);
        if (h) { sx += h.x; sy += h.y; n++; }
      });
      var cx = n ? sx / n : 540, cy = n ? sy / n : 820;
      rg.setAttribute("cx", r3(cx)); rg.setAttribute("cy", r3(cy));
    }
    // runs of consecutive darken shots
    var i = 0;
    while (i < members.length) {
      if ((members[i].fx || []).indexOf("darken") < 0) { i++; continue; }
      var j = i;
      while (j + 1 < members.length && (members[j + 1].fx || []).indexOf("darken") >= 0) j++;
      var a = members[i].start, b = members[j].end, outs = j + 1 < members.length;
      tl.fromTo(svg, { opacity: 0 }, { opacity: 1, duration: 0.4, ease: "power1.out", immediateRender: false }, a);
      if (outs) tl.to(svg, { opacity: 0, duration: 0.3, ease: "power1.in", immediateRender: false }, b);
      var dummy = { p: 0 };
      tl.fromTo(dummy, { p: 0 }, { p: 1, duration: b - a + (outs ? 0.3 : 0), ease: "none", immediateRender: false, onStart: centre, onUpdate: centre }, a);
      i = j + 1;
    }
  }

  // ------------------------------------------------------------------ build
  // GSAP reads svgOrigin / transformOrigin with .split() when a tween starts, so a null / undefined / "" origin
  // (e.g. a k.pivot() that found nothing) throws at init, and that error carries no shot and stops the whole clip
  // (seen on 1-rupee-p1 shot p1s1_d). The timeline handed to creative shot code drops such keys from the tween vars
  // (from- and to-vars of to/from/fromTo/set); valid values pass through untouched. GSAP inits tweens lazily, so
  // forcing init here to attribute errors would change what later tweens record as start values: we don't.
  var ORIGIN_KEYS = ["svgOrigin", "transformOrigin"];
  function cleanVars(v) {
    if (!v || typeof v !== "object") return v;
    ORIGIN_KEYS.forEach(function (key) {
      if (Object.prototype.hasOwnProperty.call(v, key) && (v[key] == null || v[key] === "")) {
        try { console.warn("kit: dropped " + key + ": " + (v[key] === "" ? "''" : v[key])); } catch (e) { /* ignore */ }
        delete v[key];
      }
    });
    return v;
  }
  function safeTl(tl) {
    var wrapped = {
      to: 2, from: 2, set: 2, fromTo: 3   // method -> number of leading args (target + vars...)
    };
    var proxy = new Proxy(tl, {
      get: function (target, prop) {
        var val = target[prop];
        if (typeof val !== "function") return val;
        if (Object.prototype.hasOwnProperty.call(wrapped, prop)) {
          return function () {
            var args = Array.prototype.slice.call(arguments);
            for (var i = 1; i < wrapped[prop] && i < args.length; i++) cleanVars(args[i]);
            var r = val.apply(target, args);
            return r === target ? proxy : r;
          };
        }
        return function () {
          var r = val.apply(target, arguments);
          return r === target ? proxy : r;
        };
      }
    });
    return proxy;
  }

  // A variant reuses a shot written for the main video's timeline: its code runs in the main's time coordinates and this
  // proxy adds the shift d to every numeric position parameter (string positions and labels pass through).
  var POS_ARG = { to: 2, from: 2, set: 2, call: 2, fromTo: 3, add: 1, addLabel: 1, addPause: 0 };
  function shiftTl(tl, d) {
    var proxy = new Proxy(tl, {
      get: function (target, prop) {
        var val = target[prop];
        if (typeof val !== "function") return val;
        return function () {
          var args = Array.prototype.slice.call(arguments);
          if (Object.prototype.hasOwnProperty.call(POS_ARG, prop) && typeof args[POS_ARG[prop]] === "number")
            args[POS_ARG[prop]] = args[POS_ARG[prop]] + d;
          var r = val.apply(target, args);
          return r === target ? proxy : r;
        };
      }
    });
    return proxy;
  }

  function build(tl, REEL, SHOTS) {
    SHOTS = SHOTS || {};
    SET = REEL.settings || {};
    REELREF = REEL;
    var plan = REEL.plan, D = plan.duration, shots = plan.shots || [];
    // on twos (decision 0038): characters step every motion_steps frames, the camera stays on ones
    var steps = Math.max(1, Math.round(num(S("motion_steps"), 1)));
    var ctl = steps > 1 ? stepTl(tl, steps, D) : tl;
    STEP_Q = ctl.stepped ? steps / 30 : 0;
    var byId = {}, membersOf = {};
    shots.forEach(function (shot) {
      byId[shot.id] = shot;
      var h = domOf(REEL, shot.id);
      (membersOf[h] = membersOf[h] || []).push(shot);
    });

    shots.forEach(function (shot) {
      if (domOf(REEL, shot.id) !== shot.id) return;       // continuous shots share their host's camera
      if (membersOf[shot.id].length > 1) cameraGroup(tl, shot.id, membersOf[shot.id]);
      else camera(tl, shot);
    });
    legacyTransitions(tl, shots, REEL);
    overlapTransitions(tl, REEL, membersOf);
    // handheld shake / crash kick on the group's shake wrapper; orbit layers
    shots.forEach(function (shot) {
      var h = domOf(REEL, shot.id);
      if ((REEL.shakers || []).indexOf(h) >= 0) shakeShot(tl, REEL, h, shot);
      if (isOrbit(shot)) orbitShot(tl, REEL, h, shot);
    });

    // depth: the painted set's layers drift at different speeds over a DOM group (far slow one way, foreground
    // faster the other), so every camera move reads with parallax and no background is ever static
    var DRIFT = { "bg-sky": -10, "bg-far": -16, "bg-mid": -6, "fr-fg-left": 26, "fr-fg-right": 26 };
    shots.forEach(function (shot) {
      var host = domOf(REEL, shot.id);
      if (host !== shot.id) return;
      var ms = membersOf[host], a = ms[0].start, b = ms[ms.length - 1].end, dir = (hash(host) % 2) ? 1 : -1;
      if (ms.some(isOrbit)) return;           // the orbit slides these layers itself
      Object.keys(DRIFT).forEach(function (layer) {
        var el = $(host + "-" + layer);
        if (!el) return;
        var d = DRIFT[layer] * dir;
        tl.fromTo(el, { x: -d }, { x: d, duration: r3(b - a), ease: "sine.inOut", immediateRender: false }, a);
      });
    });

    // living set props: groups the set painter marked with data-motion (spin, sway, bob, blink, pulse, flicker,
    // drift, rise; optional data-pivot, data-amp, data-period) move for the whole DOM group. The motion runs on an
    // inner <g> wrapping the group's children, so a transform the painter put on the group itself is never overwritten.
    shots.forEach(function (shot) {
      var host = domOf(REEL, shot.id), root = $(host);
      if (host !== shot.id || !root) return;
      var ms = membersOf[host], a = ms[0].start, span = ms[ms.length - 1].end - a;
      if (span <= 0.2) return;
      var live = root.querySelectorAll(".set [data-motion], .fg-set [data-motion]");
      for (var li = 0; li < live.length; li++) {
        var el = live[li], kind = el.getAttribute("data-motion");
        var amp = parseFloat(el.getAttribute("data-amp")), per = parseFloat(el.getAttribute("data-period"));
        var pv = el.getAttribute("data-pivot");
        var g = document.createElementNS("http://www.w3.org/2000/svg", "g");
        while (el.firstChild) g.appendChild(el.firstChild);
        el.appendChild(g);
        var rnd = mulberry32(hash(host + "/live/" + li)), ph = r3(rnd() * 0.8);
        var o = pv ? { svgOrigin: pv } : { transformOrigin: "50% 50%" };
        var withO = function (x) { var r = {}, k; for (k in o) r[k] = o[k]; for (k in x) r[k] = x[k]; return r; };
        var reps;
        if (kind === "spin") {
          per = per > 0 ? per : 4; var dir = amp < 0 ? -1 : 1;
          tl.fromTo(g, withO({ rotation: 0 }), withO({ rotation: r3(dir * 360 * span / per), duration: r3(span), ease: "none", immediateRender: false }), a);
        } else if (kind === "sway" || kind === "bob" || kind === "pulse") {
          per = per > 0 ? per : (kind === "sway" ? 2.6 : kind === "bob" ? 2.2 : 1.6);
          reps = Math.max(1, Math.floor((span - ph) / (per / 2)));
          var lo, hi;
          if (kind === "sway") { amp = amp || 4; lo = { rotation: -amp }; hi = { rotation: amp }; }
          else if (kind === "bob") { amp = amp || 10; lo = { y: -amp / 2 }; hi = { y: amp / 2 }; }
          else { amp = amp || 0.07; lo = { scale: 1 }; hi = { scale: 1 + amp }; }
          hi.duration = r3(per / 2); hi.yoyo = true; hi.repeat = reps - 1; hi.ease = "sine.inOut"; hi.immediateRender = false;
          tl.fromTo(g, withO(lo), withO(hi), r3(a + ph));
        } else if (kind === "blink") {
          per = per > 0 ? per : 1.4;
          reps = Math.max(1, Math.floor((span - ph) / (per / 2)));
          tl.fromTo(g, { opacity: 1 }, { opacity: 0.15, duration: r3(per / 2), ease: "steps(1)", yoyo: true, repeat: reps - 1, immediateRender: false }, r3(a + ph));
        } else if (kind === "flicker") {
          var stepT = 0.12, n = Math.min(240, Math.floor(span / stepT));
          for (var fi = 0; fi < n; fi++) tl.set(g, { opacity: r3(0.6 + 0.4 * rnd()) }, r3(a + fi * stepT));
        } else if (kind === "drift") {
          amp = amp || 120;
          tl.fromTo(g, { x: r3(-amp / 2) }, { x: r3(amp / 2), duration: r3(span), ease: "none", immediateRender: false }, a);
        } else if (kind === "rise") {
          per = per > 0 ? per : 2; amp = amp || 60;
          reps = Math.max(1, Math.floor((span - ph) / per));
          tl.fromTo(g, { y: 0, opacity: 0.9 }, { y: -amp, opacity: 0, duration: r3(per), ease: "power1.out", repeat: reps - 1, immediateRender: false }, r3(a + ph));
        }
      }
    });

    var acts = {}, rands = {}, seen = {}, walks = {}, rigDraws = {}, holds = {};
    shots.forEach(function (shot) {
      var host = domOf(REEL, shot.id), isHost = host === shot.id;
      var rand = mulberry32(hash(shot.id));
      rands[shot.id] = rand;
      var act = makeAct(ctl, shot, REEL, rand);
      acts[shot.id] = act;
      var groupEnd = membersOf[host][membersOf[host].length - 1].end;
      (shot.characters || []).forEach(function (ch) {
        var cid = ch.id, key = host + "/" + cid, info = actorInfo(REEL, host, cid);
        var prefixes = allPrefixes(host, cid, info);
        var actions = actionsOf(ch);
        var first = !seen[key];
        seen[key] = true;

        if (first) {
          // an actor that only joins at a continuous shot fades in at that shot's start
          if (!isHost) {
            var actorEl = $(host + "-" + cid);
            if (actorEl) tl.fromTo(actorEl, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: "power1.out" }, shot.start);
          }
          if (info) {
            if (info.variants.some(function (v) { return v.rig; })) {
              rigDraws[host] = rigDraws[host] || [];
              mountRigs(tl, REEL, host, cid, info, membersOf[host][0].start, groupEnd, rigDraws[host]);
            }
            swapVariants(ctl, info, membersOf[host][0].start);
          }

          // breathing, stopped by a freeze action (of any shot of the group) and paused by holds (decision 0038)
          var limit = groupEnd;
          membersOf[host].forEach(function (m) {
            (m.characters || []).forEach(function (c2) {
              if (c2.id !== cid) return;
              actionsOf(c2).forEach(function (a) {
                if (a["do"] === "freeze" && a.t < limit) limit = Math.max(shot.start, a.t);
              });
            });
          });
          holds[key] = holdsOf(membersOf[host], cid);
          var pv = pivotOf(REEL, shot.id, cid, "body");
          var bodyO = pv ? pv[0] + " " + pv[1] : "300 880";
          prefixes.forEach(function (pre, vi) {
            var body = $(pre + "-body");
            var vpv = info && info.variants[vi].pivots && info.variants[vi].pivots.body;
            if (!body) return;
            idleSpans(shot.start, limit, holds[key], S("motion_breath_period"), 1).forEach(function (sg) {
              tl.fromTo(body, { scaleY: 1 }, {
                scaleY: S("motion_breath_amp"), svgOrigin: vpv ? vpv[0] + " " + vpv[1] : bodyO, duration: S("motion_breath_period"), ease: "sine.inOut", yoyo: true,
                repeat: sg.repeat, immediateRender: false
              }, sg.t);
            });
          });
        }

        // idle life (bang cartoon-stage rig idle): the head sways ~±1.5° over ~2.3 s about the neck and the arms
        // ~±1.2° over ~1.9 s about the shoulders, offset per character; skipped for a part the plan acts with
        if (first) {
          var acted = {};
          membersOf[host].forEach(function (m) {
            (m.characters || []).forEach(function (c2) {
              if (c2.id !== cid) return;
              (c2.acting || []).concat(actionsOf(c2)).forEach(function (a) {
                var kd = String(a["do"] || a.kind || "");
                if (/head|nod|lean|step|flinch/.test(kd)) acted.head = true;   // the head trails these (decision 0037)
                if (/arm|point|wave/.test(kd)) acted.arms = true;
              });
            });
            (m.props || []).forEach(function (pp) { if (pp.held_by === cid) acted.arms = true; });
          });
          var ph = (hash(cid) % 7) / 10;
          prefixes.forEach(function (pre, vi) {
            var pvs = (info && info.variants[vi] && info.variants[vi].pivots) || {};
            var parts = [];
            if (!acted.head) parts.push(["head", 1.5, 2.3]);
            // the two arms never sway as a mirror image (decision 0040): the right one less, and later
            if (!acted.arms) parts.push(["arm-l", 1.2, 1.9], ["arm-r", r3(-1.2 * S("idle_twin")), 2.1, S("idle_twin_phase")]);
            parts.forEach(function (pt) {
              var el = $(pre + "-" + pt[0]), pv = pvs[pt[0]] || pivotOf(REEL, shot.id, cid, pt[0]);
              if (!el || !pv) return;
              var o = pv[0] + " " + pv[1];
              idleSpans(shot.start, groupEnd, holds[key], pt[2], 1.5).forEach(function (sg, si) {
                tl.fromTo(el, { rotation: 0, svgOrigin: o }, {
                  rotation: pt[1], svgOrigin: o, duration: pt[2], ease: "sine.inOut", yoyo: true, repeat: Math.max(1, sg.repeat), immediateRender: false
                }, r3(sg.t + (si === 0 ? ph + num(pt[3], 0) : 0)));
              });
            });
          });
        }

        // blinks (every drawing of the actor; only the visible one shows)
        var bl = ((REEL.blinks && REEL.blinks[shot.id] && REEL.blinks[shot.id][cid]) || []).filter(function (t) {
          return !(holds[key] || []).some(function (h) { return t >= h[0] - 0.12 && t < h[1]; });   // a hold doesn't blink
        });
        prefixes.forEach(function (pre) {
          ["eye-l", "eye-r"].forEach(function (side) {
            var el = $(pre + "-" + side);
            if (!el) return;
            bl.forEach(function (t) {
              ctl.fromTo(el, { scaleY: 1 }, { scaleY: S("motion_blink_closed"), transformOrigin: "50% 50%", duration: S("motion_blink_dur"), ease: "power1.in", immediateRender: false }, t);
              ctl.to(el, { scaleY: 1, duration: S("motion_blink_dur"), ease: "power1.out" }, r3(t + S("motion_blink_dur")));
            });
          });
        });

        // mouths (closed unless the plan says this character is being quoted)
        var names = ["mouth-closed", "mouth-half", "mouth-open"];
        var mk = (REEL.mouths && REEL.mouths[shot.id] && REEL.mouths[shot.id][cid]) || [[shot.start, 0]];
        prefixes.forEach(function (pre) {
          var els = names.map(function (n) { return $(pre + "-" + n); });
          mk.forEach(function (key2) {
            els.forEach(function (el, i) {
              if (el) ctl.set(el, { opacity: i === key2[1] ? 1 : 0 }, key2[0]);
            });
          });
          // a scared character who isn't speaking in this shot loses the resting smile: a small open "o" the kit
          // draws itself (a drawing's open mouth is often a laugh shape, flat on top and round below)
          // ... and a scared character who is talking talks with that "o", opening with the voice (a drawn talking
          // mouth is often a laugh)
          if (!els[0]) return;
          var scares = actions.filter(function (a) { return a["do"] === "scared"; });
          var gasp = scares.length ? gaspOf(pre, els[0], els[2]) : null;
          if (!gasp) return;
          var org = gasp.getAttribute("cx") + " " + gasp.getAttribute("cy"), SY = [0.35, 0.7, 1];
          var talking = mk.length > 1;
          var stateAt = function (t) { var s = 0; mk.forEach(function (k2) { if (k2[0] <= t) s = k2[1]; }); return s; };
          var hide = function (t) { els.forEach(function (el) { if (el) tl.set(el, { opacity: 0 }, t); }); };
          scares.forEach(function (a) {
            var t0 = num(a.t, shot.start), t1 = Math.min(r3(t0 + num(a.dur, 0.8) + 0.15), shot.end);
            hide(t0);
            tl.set(gasp, { opacity: 1 }, t0);
            if (talking) {
              tl.set(gasp, { scaleX: 1, scaleY: SY[stateAt(t0)] || 1, svgOrigin: org }, t0);
              mk.forEach(function (k2) {
                if (k2[0] <= t0 || k2[0] >= t1) return;
                hide(k2[0]);
                tl.set(gasp, { scaleX: 1, scaleY: SY[k2[1]] || 1, svgOrigin: org }, k2[0]);
              });
            } else {
              tl.fromTo(gasp, { scale: 0.4 }, { scale: 1, svgOrigin: org, duration: 0.15, ease: "power2.out", immediateRender: false }, t0);
            }
            tl.set(gasp, { opacity: 0 }, t1);
            tl.set(els[talking ? stateAt(t1) : 0] || els[0], { opacity: 1 }, t1);
          });
        });

        // walking
        var ws = walks[key] = walks[key] || { x: 0, y: 0 };
        var wl = actions.filter(function (a) { return a["do"] === "walk_to"; }).sort(function (a, b) { return a.t - b.t; });
        wl.forEach(function (a, wi) {
            var end = function (w) { return num(w.t, 0) + num(w.dur, 1.5); };
            var room = wl[wi + 1] ? num(wl[wi + 1].t, 0) - end(a) : groupEnd - end(a);
            var gap = wi > 0 ? num(a.t, 0) - end(wl[wi - 1]) : 9;
            try { walkTo(ctl, REEL, host, cid, a, ws, room, membersOf[host][0].start, gap); }
            catch (e) { console.error("shot " + shot.id + " walk_to: " + e.message); }
          });

        // plan acting
        actions.forEach(function (a) {
          if (stateActions(a) || a["do"] === "walk_to") return;
          try { act(cid, a["do"], a.t, a.dur, a); }
          catch (e) { console.error("shot " + shot.id + " acting " + a["do"] + ": " + e.message); }
        });
      });
    });

    // kit light: darken (bottom of .fx), then beams (top)
    Object.keys(membersOf).forEach(function (host) {
      var hostEl = $(host);
      if (!hostEl) return;
      try { kitDarken(tl, REEL, host, membersOf[host], hostEl); kitBeams(tl, REEL, host, hostEl); }
      catch (e) { console.warn("kit light " + host + ": " + e.message); }
    });
    // library props entering
    Object.keys(membersOf).forEach(function (host) { propEnters(tl, REEL, host, byId[host].start); propSwaps(tl, REEL, host); });
    // creative wrappers of continuous shots appear when their shot starts
    shots.forEach(function (shot) {
      if (domOf(REEL, shot.id) === shot.id) return;
      [shot.id, shot.id + "-fgw", shot.id + "-fxw"].forEach(function (id) {
        var el = $(id);
        if (el) tl.fromTo(el, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: "power1.out" }, shot.start);
      });
    });

    // dust drift
    var rnd = mulberry32(1337);
    var motes = document.querySelectorAll("#dust i");
    for (var m = 0; m < motes.length; m++) {
      var dx = (rnd() - 0.5) * 140, dy = -(80 + rnd() * 220);
      tl.to(motes[m], { x: r3(dx), y: r3(dy), duration: D, ease: "none" }, 0);
    }

    // captions
    (plan.captions || []).forEach(function (c) {
      var slot = $(c.id), sp = $(c.id + "-t");
      if (!slot || !sp) return;
      tl.set(slot, { visibility: "visible" }, c.start);
      // bang-motion kinetic words: each word rises (yPercent 60 -> 0, scaleY 1.3 -> 1) on a short stagger, then the
      // punch word's pill sweeps in behind it; chunks are short, so the whole entrance fits in ~0.35 s
      var ws = sp.querySelectorAll(".w"), n = ws.length || 1, dur = c.end - c.start;
      var st = Math.min(S("caption_stagger_max"), Math.max(0, (Math.min(S("caption_entrance_window"), dur * 0.4) - S("caption_rise_dur")) / n));
      if (ws.length) {
        tl.fromTo(sp, { opacity: 1 }, { opacity: 1, duration: 0.01, immediateRender: false }, c.start);
        tl.fromTo(ws, { opacity: 0, yPercent: 60, scaleY: 1.3 }, {
          opacity: 1, yPercent: 0, scaleY: 1, duration: S("caption_rise_dur"), ease: "power3.out", stagger: st, immediateRender: false
        }, c.start);
        var pills = sp.querySelectorAll(".em > i");
        if (pills.length) {
          tl.fromTo(pills, { scaleX: 0 }, { scaleX: 1, duration: S("caption_pill_dur"), ease: "power3.out", immediateRender: false },
                    r3(Math.min(c.start + S("caption_rise_dur") + st * n, c.end - 0.15)));
        }
      } else {
        tl.fromTo(sp, { opacity: 0, scale: S("caption_pop_start_scale") }, { opacity: 1, scale: 1, duration: S("caption_pop_dur"), ease: "back.out(1.6)", immediateRender: false }, c.start);
      }
      tl.to(sp, { opacity: 0, duration: S("caption_fade_out"), ease: "power2.in" }, r3(c.end - S("caption_fade_out")));
      tl.set(slot, { visibility: "hidden" }, c.end);
    });

    // Reels cards: the hook card is on screen from frame 0 (it is the cover frame) and settles; the CTA pops in and
    // pulses until the end. The part label steps aside while a card shows.
    var label = $("label");
    (plan.cards || []).forEach(function (c) {
      var el = $("card-" + c.kind), inner = el && el.firstElementChild;
      if (!el || !inner) return;
      var a = num(c.start, 0), b = Math.min(num(c.end, D), D);
      if (c.kind === "hook" && el.classList && el.classList.contains("meme")) {
        // the meme premise: a flat white band at the top, on screen from frame 0 to the end (styles.HOOK_STYLES)
        tl.set(el, { opacity: 1 }, 0);
        if (label) tl.set(label, { opacity: 0 }, 0);
      } else if (c.kind === "hook") {
        tl.set(el, { opacity: 1 }, 0);
        tl.fromTo(inner, { scale: 1.08, rotation: -3 }, { scale: 1, rotation: -2, duration: 0.45, ease: "back.out(1.7)" }, 0);
        if (label) tl.set(label, { opacity: 0 }, 0);   // the hook card titles the reel; the label would compete with the graphics up top
        tl.to(el, { opacity: 0, y: -30, duration: 0.25, ease: "power2.in" }, r3(b - 0.25));
      } else if (c.kind === "twist") {
        // the twist card pops in, holds, and is gone by its end (no pulse)
        var tOut = r3(Math.max(a + 0.4, b - 0.25));
        tl.fromTo(el, { opacity: 0, y: 40 }, { opacity: 1, y: 0, duration: 0.3, ease: "back.out(1.6)", immediateRender: false }, a);
        tl.fromTo(inner, { scale: 0.7 }, { scale: 1, duration: 0.3, ease: "back.out(1.6)", immediateRender: false }, a);
        tl.to(el, { opacity: 0, y: -30, duration: Math.max(0.05, r3(b - tOut)), ease: "power2.in" }, tOut);
        tl.set(el, { opacity: 0 }, b);
      } else if (c.kind === "send_after") {
        // the small ask over the held last frame: a light scrim and the text fade in together, then stay to the end
        tl.fromTo(el, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: "power2.out", immediateRender: false }, a);
        tl.fromTo(inner, { y: 18 }, { y: 0, duration: 0.3, ease: "power2.out", immediateRender: false }, a);
        if (label) tl.set(label, { opacity: 0 }, a);
      } else if (c.kind === "vote") {
        // the split vote card: question, then the two halves 0.1 s apart; it carries the words, so captions step aside
        var vq = inner.querySelector(".vq"), vh = inner.querySelectorAll(".vh"), vc = inner.querySelector(".vc");
        tl.fromTo(el, { opacity: 0 }, { opacity: 1, duration: 0.2, ease: "power2.out", immediateRender: false }, a);
        tl.fromTo(vq, { opacity: 0, scale: 0.8 }, { opacity: 1, scale: 1, duration: 0.35, ease: "back.out(1.4)", immediateRender: false }, a);
        tl.fromTo(vh, { opacity: 0, scale: 0.7 }, { opacity: 1, scale: 1, duration: 0.35, ease: "back.out(1.4)", stagger: 0.1, immediateRender: false }, r3(a + 0.1));
        if (vc) tl.fromTo(vc, { opacity: 0 }, { opacity: 0.85, duration: 0.3, ease: "power2.out", immediateRender: false }, r3(a + 0.35));
        var capsEl = $("captions");
        if (capsEl) tl.set(capsEl, { opacity: 0 }, a);
        if (label) tl.set(label, { opacity: 0 }, a);
      } else if (c.kind === "outro") {
        tl.set(el, { opacity: 1 }, a);
        tl.fromTo(inner, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.45, ease: "power2.out", immediateRender: false }, r3(a + 0.35));
        if (label) tl.set(label, { opacity: 0 }, a);
      } else {
        tl.fromTo(el, { opacity: 0, y: 40 }, { opacity: 1, y: 0, duration: 0.35, ease: "back.out(1.6)", immediateRender: false }, a);
        tl.fromTo(inner, { scale: 0.7 }, { scale: 1, duration: 0.35, ease: "back.out(1.6)", immediateRender: false }, a);
        var beats = Math.max(0, Math.floor((b - a - 0.6) / 0.9));
        if (beats > 0) tl.to(inner, { scale: 1.07, duration: 0.45, ease: "sine.inOut", yoyo: true, repeat: beats * 2 - 1 }, r3(a + 0.45));
        if (label) tl.to(label, { opacity: 0, duration: 0.2 }, a);
      }
    });

    // HUD counter: digit 0 from hud.start, each tick swaps the digit and pops the number; seekable (set / fromTo).
    if (plan.hud && $("hud")) {
      var hud = plan.hud, hel = $("hud"), hn = hel.querySelector(".n"), digs = hel.querySelectorAll(".n b");
      var h0 = num(hud.start, 0), h1 = Math.min(num(hud.end, D), D);
      tl.set(digs, { opacity: 0 }, 0);
      tl.set(digs[0], { opacity: 1 }, h0);
      tl.fromTo(hel, { opacity: 0, y: -30 }, { opacity: 1, y: 0, duration: 0.3, ease: "back.out(1.6)", immediateRender: false }, h0);
      (hud.ticks || []).forEach(function (t, i) {
        var k = i + 1;
        if (!digs[k]) return;
        tl.set(digs[k - 1], { opacity: 0 }, t);
        tl.set(digs[k], { opacity: 1 }, t);
        tl.fromTo(hn, { scale: 1 }, { scale: 1.25, duration: 0.17, ease: "power2.out", immediateRender: false }, t);
        tl.to(hn, { scale: 1, duration: 0.18, ease: "power2.in" }, r3(t + 0.17));
      });
      tl.to(hel, { opacity: 0, y: -30, duration: 0.25, ease: "power2.in" }, r3(Math.max(h0, h1 - 0.25)));
    }

    // creative layer
    var shotErrors = [];
    shots.forEach(function (shot) {
      var fn = SHOTS[shot.id];
      if (typeof fn !== "function") return;
      var sid = shot.id, host = domOf(REEL, sid), root = $(host);
      var act = acts[sid];
      var d = num(REEL.shift && REEL.shift[sid], 0);   // variant: this shot's code is the main's, written d seconds earlier
      var k = {
        id: sid, host: host, start: r3(shot.start - d), end: r3(shot.end - d), dur: r3(shot.end - shot.start),
        el: function (sel) { return root.querySelector(sel); },
        all: function (sel) { return root.querySelectorAll(sel); },
        cam: $(host + "-cam"),
        // the layer fixed to the screen (outside the camera): cards, labels and stickers moved here keep their size
        // and place whatever the camera does; coordinates are frame px
        screen: $(host + "-screen"),
        toScreen: function (sel) {
          var els = root.querySelectorAll(sel), sc = $(host + "-screen");
          for (var i = 0; sc && i < els.length; i++) sc.appendChild(els[i]);
          return els;
        },
        set: root.querySelector(".set"),
        props: root.querySelector(".props"),
        fg: root.querySelector(".fg"),
        fx: root.querySelector(".fx"),
        actor: function (cid) { return $(host + "-" + cid); },
        // a library prop instance (its wrapper div, or the <g> inside the holder's arm)
        prop: function (inst) { return $(propPrefix(host, inst, 0)); },
        // a character group, or a named group of a library prop (k.part("cow", "tail")); t picks the visible drawing
        part: function (cid, p, t) {
          return act.part(cid, p, t == null ? t : t + d) || $(propPrefix(host, cid, 0) + "-" + p);
        },
        pivot: function (cid, p, t) {
          var pp = REEL.props && REEL.props[host] && REEL.props[host][cid];
          if (pp && pp.pivots && pp.pivots[p]) return pp.pivots[p][0] + " " + pp.pivots[p][1];
          return act.pivot(cid, p, t == null ? t : t + d);
        },
        anchor: function (inst, name, t) {
          t = t == null ? shot.start : t + d;
          var pp = REEL.props && REEL.props[host] && REEL.props[host][inst];
          var inf = pp && pp.held_by ? actorInfo(REEL, host, pp.held_by) : null;
          var marker = $(propPrefix(host, inst, variantIdx(inf, t)) + "-anchor-" + name);
          var probe = $(host + "-probe");
          if (!marker || !probe) return null;
          var cur = tl.time(), draws = rigDraws[host] || [];
          tl.time(t, true);
          draws.forEach(function (d) { d(t); });
          var mr = marker.getBoundingClientRect(), pr = probe.getBoundingClientRect();
          tl.time(cur, true);
          draws.forEach(function (d) { d(cur); });
          var sc = pr.width / 100 || 1;
          return { x: r3((mr.left + mr.width / 2 - pr.left) / sc), y: r3((mr.top + mr.height / 2 - pr.top) / sc) };
        },
        act: act,
        rand: rands[sid],
        W: W, H: H,
        palette: REEL.palette
      };
      var stl = d ? shiftTl(tl, d) : tl;
      k.m = window.kitMotion ? window.kitMotion(stl, k) : {};
      try { fn(d ? shiftTl(safeTl(tl), d) : safeTl(tl), k); }
      catch (e) {
        var msg = "shot " + sid + ": " + (e && e.message ? e.message : e);
        console.error(msg);
        shotErrors.push(msg);
      }
    });
    // floppy parts (decision 0040): last, once everything that moves a character is on the timeline
    // smears (decision 0042) are measured after the drag layer, so every copy shows the part as it is drawn on its
    // frame; the drag layer's samples double as the smear layer's first scan
    var dragDraws = {}, SM = null;
    window.kit.smears = [];
    if (REEL.smears) {
      try { SM = smearPlan(REEL, membersOf); }
      catch (e) { console.error("kit smear: " + (e && e.message ? e.message : e)); }
    }
    try { dragDraws = dragLayer(tl, ctl, REEL, membersOf, rigDraws, SM) || {}; }
    catch (e) { console.error("kit drag: " + (e && e.message ? e.message : e)); }
    if (SM) {
      try { window.kit.smears = smearLayer(tl, ctl, REEL, rigDraws, dragDraws, SM); }
      catch (e) { console.error("kit smear: " + (e && e.message ? e.message : e)); }
    }
    // Rethrow once every shot is built (a bad shot must not hide the others' errors). The "shot <id>: " prefix is what
    // s6_compose._error_parts uses to re-ask only that shot; a bare GSAP error has no shot in it and re-asks them all.
    if (shotErrors.length) throw new Error(shotErrors.join(" | "));
  }

  window.kit = { build: build, shiftTl: shiftTl, dragSim: dragSim, smearStrength: smearStrength, smearCopies: smearCopies, smears: [] };
})();
