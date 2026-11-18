/* ReelGen compose kit: deterministic motion for the S6 composition shell.
 * Plain browser JS, no modules. Defines window.kit.build(tl, REEL, SHOTS).
 * Everything lives on the GSAP timeline `tl` at absolute clip seconds. No clock, no unseeded randomness.
 */
(function () {
  "use strict";
  var W = 1080, H = 1920;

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
  function r3(v) { return Math.round(v * 1000) / 1000; }

  // ------------------------------------------------------------------ camera
  function camera(tl, shot) {
    var cam = $(shot.id + "-cam");
    if (!cam) return;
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
      if (hi - lo < 0.01) hi = lo + 0.08;
      a.scale = lo; b.scale = hi;
    } else if (type === "pull_out") {
      if (hi - lo < 0.01) hi = lo + 0.08;
      a.scale = hi; b.scale = lo;
    } else if (type === "pan_left" || type === "pan_right") {
      s = Math.max(hi, 1.1);
      amt = (s - 1) * W / 2 * 0.8;
      origin = "50% 50%";
      a.scale = b.scale = s;
      a.x = type === "pan_left" ? -amt : amt;
      b.x = -a.x;
    } else if (type === "tilt_up" || type === "tilt_down") {
      s = Math.max(hi, 1.1);
      amt = (s - 1) * H / 2 * 0.8;
      origin = "50% 50%";
      a.scale = b.scale = s;
      a.y = type === "tilt_up" ? -amt : amt;
      b.y = -a.y;
    } else if (type === "drift") {
      if (hi - lo < 0.01) { lo = 1.04; hi = 1.06; }
      a.scale = lo; b.scale = hi;
      a.x = -14; b.x = 14; a.y = 6; b.y = -6;
    } else { // static: a 1% drift so no frame is ever frozen
      a.scale = from; b.scale = from * 1.01;
      a.x = -4; b.x = 4;
    }
    a.transformOrigin = origin; b.transformOrigin = origin;
    b.duration = dur; b.ease = "power2.inOut";
    tl.fromTo(cam, a, b, shot.start);
  }

  // ------------------------------------------------------------------ transitions
  function transitions(tl, shots) {
    shots.forEach(function (shot, i) {
      var tr = shot.transition_out || "cut";
      var next = shots[i + 1];
      if (tr === "fade") {
        var cur = $(shot.id + "-in");
        if (cur) tl.fromTo(cur, { opacity: 1 }, { opacity: 0, duration: 0.3, ease: "none", immediateRender: false }, r3(shot.end - 0.3));
        var nin = next && $(next.id + "-in");
        if (nin) tl.fromTo(nin, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: "none", immediateRender: false }, next.start);
      } else if (tr === "dip_to_black") {
        tl.fromTo("#dip", { opacity: 0 }, { opacity: 1, duration: 0.25, ease: "power1.in", immediateRender: false }, r3(shot.end - 0.25));
        if (next) tl.fromTo("#dip", { opacity: 1 }, { opacity: 0, duration: 0.25, ease: "power1.out", immediateRender: false }, next.start);
      }
    });
  }

  // ------------------------------------------------------------------ acting
  function makeAct(tl, shot, REEL, rand) {
    function charOf(cid) {
      var cs = shot.characters || [];
      for (var i = 0; i < cs.length; i++) if (cs[i].id === cid) return cs[i];
      return {};
    }
    function part(cid, p) { return $(shot.id + "-" + cid + "-" + p); }
    function pivot(cid, p) {
      var pv = REEL.pivots && REEL.pivots[cid] && REEL.pivots[cid][p];
      return pv ? pv[0] + " " + pv[1] : "300 450";
    }
    function merge(a, b) {
      var o = {}, k;
      for (k in a) o[k] = a[k];
      for (k in b) o[k] = b[k];
      return o;
    }
    // fromTo rest -> peak, hold, then peak -> rest. Explicit rest values keep seeks exact.
    function pulse(el, rest, peak, t, dur, origin, inD, outD) {
      if (!el) return;
      inD = inD || 0.25; outD = outD || 0.35;
      var o = origin || {};
      tl.fromTo(el, rest, merge(merge(peak, o), { duration: inD, ease: "power2.out", immediateRender: false }), t);
      tl.fromTo(el, peak, merge(merge(rest, o), { duration: outD, ease: "power2.inOut", immediateRender: false }), r3(t + inD + dur));
    }
    function seq(el, prop, vals, t, step) {
      if (!el) return;
      var prev = 0;
      vals.forEach(function (v, i) {
        var from = {}, to = { duration: step, ease: "sine.inOut", immediateRender: false };
        from[prop] = prev; to[prop] = v;
        tl.fromTo(el, from, to, r3(t + i * step));
        prev = v;
      });
    }

    return function act(cid, action, t, dur) {
      dur = num(dur, 0.8);
      var ch = charOf(cid);
      var flipped = ch.facing === "left";
      var dirF = flipped ? -1 : 1;              // facing direction on screen
      var sc = num(ch.scale, 1);
      var actor = $(shot.id + "-" + cid);
      var P = function (p) { return part(cid, p); };
      var svgO = function (p) { return { svgOrigin: pivot(cid, p) }; };
      var mid = { transformOrigin: "50% 50%" };
      var feet = { transformOrigin: "50% 100%" };
      switch (action) {
        case "brows_raise":  pulse(P("brows"), { y: 0 }, { y: -14 }, t, dur); break;
        case "brows_furrow": pulse(P("brows"), { y: 0, scaleX: 1 }, { y: 8, scaleX: 0.9 }, t, dur, mid); break;
        case "eyes_wide":    pulse(P("eyes"), { scale: 1 }, { scale: 1.28 }, t, dur, mid); break;
        case "eyes_narrow":  pulse(P("eyes"), { scaleY: 1 }, { scaleY: 0.55 }, t, dur, mid); break;
        case "look_left":    pulse(P("eyes"), { x: 0 }, { x: -7 * dirF }, t, dur); break;
        case "look_right":   pulse(P("eyes"), { x: 0 }, { x: 7 * dirF }, t, dur); break;
        case "look_up":      pulse(P("eyes"), { y: 0 }, { y: -6 }, t, dur); break;
        case "look_down":    pulse(P("eyes"), { y: 0 }, { y: 6 }, t, dur); break;
        case "head_tilt_left":  pulse(P("head"), { rotation: 0 }, { rotation: -8 * dirF }, t, dur, svgO("head")); break;
        case "head_tilt_right": pulse(P("head"), { rotation: 0 }, { rotation: 8 * dirF }, t, dur, svgO("head")); break;
        case "nod": {
          var s = Math.max(0.12, dur / 4);
          seq(P("head"), "y", [9, 0, 9, 0], t, s);
          break;
        }
        case "head_shake": {
          var s2 = Math.max(0.08, dur / 6);
          seq(P("head"), "x", [-7, 7, -7, 7, -7, 0], t, s2);
          break;
        }
        case "flinch":
          pulse(actor, { scale: 1, y: 0 }, { scale: 0.93, y: 8 * sc }, t, dur * 0.4, feet, 0.08, 0.4);
          break;
        case "shiver": {
          if (!actor) break;
          var n = Math.max(2, Math.min(40, Math.floor(dur / 0.04)));
          var sum = 0, amp = 3 * sc;
          for (var i = 0; i < n; i++) {
            var d = (rand() - 0.5) * 2 * amp;
            if (i === n - 1) d = -sum;
            sum += d;
            tl.to(actor, { x: "+=" + r3(d), duration: 0.04, ease: "none" }, r3(t + i * 0.04));
          }
          break;
        }
        case "arm_raise_l": pulse(P("arm-l"), { rotation: 0 }, { rotation: 70 }, t, dur, svgO("arm-l")); break;
        case "arm_raise_r": pulse(P("arm-r"), { rotation: 0 }, { rotation: -70 }, t, dur, svgO("arm-r")); break;
        case "point_l":     pulse(P("arm-l"), { rotation: 0 }, { rotation: 85 }, t, dur, svgO("arm-l")); break;
        case "point_r":     pulse(P("arm-r"), { rotation: 0 }, { rotation: -85 }, t, dur, svgO("arm-r")); break;
        case "lean_in":     pulse(actor, { rotation: 0 }, { rotation: 5 * dirF }, t, dur, feet); break;
        case "step_back":
          if (actor) tl.to(actor, { x: "+=" + r3(-40 * sc * dirF), duration: 0.5, ease: "power2.inOut" }, t);
          break;
        case "step_forward":
          if (actor) tl.to(actor, { x: "+=" + r3(40 * sc * dirF), duration: 0.5, ease: "power2.inOut" }, t);
          break;
        case "freeze": break; // handled at build time: idle breathing stops at t
        default:
          console.error("shot " + shot.id + ": unknown acting action '" + action + "'");
      }
    };
  }

  // ------------------------------------------------------------------ build
  function build(tl, REEL, SHOTS) {
    SHOTS = SHOTS || {};
    var plan = REEL.plan, D = plan.duration, shots = plan.shots || [];

    shots.forEach(function (shot) {
      camera(tl, shot);
    });
    transitions(tl, shots);

    var acts = {}, rands = {};
    shots.forEach(function (shot) {
      var rand = mulberry32(hash(shot.id));
      rands[shot.id] = rand;
      var act = makeAct(tl, shot, REEL, rand);
      acts[shot.id] = act;
      (shot.characters || []).forEach(function (ch) {
        var cid = ch.id, pre = shot.id + "-" + cid;
        var pv = REEL.pivots && REEL.pivots[cid] && REEL.pivots[cid].body;
        var bodyO = pv ? pv[0] + " " + pv[1] : "300 880";

        // breathing, stopped by a freeze action
        var limit = shot.end;
        (ch.acting || []).forEach(function (a) {
          if (a["do"] === "freeze" && a.t < limit) limit = Math.max(shot.start, a.t);
        });
        var body = $(pre + "-body");
        var span = limit - shot.start;
        if (body && span >= 1.6) {
          tl.fromTo(body, { scaleY: 1 }, {
            scaleY: 1.012, svgOrigin: bodyO, duration: 1.6, ease: "sine.inOut", yoyo: true,
            repeat: Math.max(0, Math.floor(span / 1.6) - 1), immediateRender: false
          }, shot.start);
        }

        // blinks
        var bl = (REEL.blinks && REEL.blinks[shot.id] && REEL.blinks[shot.id][cid]) || [];
        ["eye-l", "eye-r"].forEach(function (side) {
          var el = $(pre + "-" + side);
          if (!el) return;
          bl.forEach(function (t) {
            tl.fromTo(el, { scaleY: 1 }, { scaleY: 0.1, transformOrigin: "50% 50%", duration: 0.06, ease: "power1.in", immediateRender: false }, t);
            tl.to(el, { scaleY: 1, duration: 0.06, ease: "power1.out" }, r3(t + 0.06));
          });
        });

        // mouths (closed unless the plan says this character is being quoted)
        var names = ["mouth-closed", "mouth-half", "mouth-open"];
        var els = names.map(function (n) { return $(pre + "-" + n); });
        var mk = (REEL.mouths && REEL.mouths[shot.id] && REEL.mouths[shot.id][cid]) || [[shot.start, 0]];
        mk.forEach(function (key) {
          els.forEach(function (el, i) {
            if (el) tl.set(el, { opacity: i === key[1] ? 1 : 0 }, key[0]);
          });
        });

        // plan acting
        (ch.acting || []).forEach(function (a) {
          try { act(cid, a["do"], a.t, a.dur); }
          catch (e) { console.error("shot " + shot.id + " acting " + a["do"] + ": " + e.message); }
        });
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
      tl.fromTo(sp, { opacity: 0, scale: 0.9 }, { opacity: 1, scale: 1, duration: 0.12, ease: "back.out(1.6)", immediateRender: false }, c.start);
      tl.to(sp, { opacity: 0, duration: 0.1, ease: "power2.in" }, r3(c.end - 0.1));
      tl.set(slot, { visibility: "hidden" }, c.end);
    });

    // creative layer
    shots.forEach(function (shot) {
      var fn = SHOTS[shot.id];
      if (typeof fn !== "function") return;
      var sid = shot.id, root = $(sid);
      var k = {
        id: sid, start: shot.start, end: shot.end, dur: r3(shot.end - shot.start),
        el: function (sel) { return root.querySelector(sel); },
        all: function (sel) { return root.querySelectorAll(sel); },
        cam: $(sid + "-cam"),
        set: root.querySelector(".set"),
        props: root.querySelector(".props"),
        fg: root.querySelector(".fg"),
        actor: function (cid) { return $(sid + "-" + cid); },
        part: function (cid, p) { return $(sid + "-" + cid + "-" + p); },
        pivot: function (cid, p) {
          var pv = REEL.pivots && REEL.pivots[cid] && REEL.pivots[cid][p];
          return pv ? pv[0] + " " + pv[1] : "300 450";
        },
        act: acts[sid],
        rand: rands[sid],
        W: W, H: H,
        palette: REEL.palette
      };
      try { fn(tl, k); }
      catch (e) { console.error("shot " + sid + ": " + e.message); }
    });
  }

  window.kit = { build: build };
})();
