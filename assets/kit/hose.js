/*
 * hose.js: the kit's rubber-hose rig runtime (assets/kit; grown from the experiments/rig prototype). Plain JavaScript, no dependencies.
 * Deterministic: the picture is a pure function of the pose numbers (no clocks, no randomness, no state carried
 * from frame to frame), so frames can be drawn in any order. Runs in a browser (Hose.create(...).mount(el)) and
 * headless in Node (rig.svg() returns the picture as SVG text).
 *
 * A pose is a flat set of numbers. Angles are degrees; for every limb + means "away from the body's midline" on that
 * side, so a symmetric pose has the same numbers left and right ("l" is the viewer's left, like the kit's arm-l).
 *   body_x body_y      pelvis offset in drawing units (+y is down: sit, kneel, crouch)
 *   lean               pelvis and everything above turns around the hips (+ = top to the viewer's right)
 *   spine crunch       chest turns around the waist / sinks into the pelvis (slump)
 *   shrug              shoulders up (px);   head_tilt head_nod   head turn around the neck / head and face down (px)
 *   squash             + shorter and wider, - taller and thinner, around the ground point; the area stays the same
 *                      (y by 1 - squash, x by its inverse: squash and stretch keep volume, decision 0037)
 *   hip_w              1 = hips as drawn (seen from the front); about 0.35 when he walks sideways, so the two
 *                      legs start close together like a profile and the stride reads the same on both steps
 *   shoulder_l|r       0 = arm hangs straight down, 90 = straight out to the side, 180 = straight up
 *   elbow_l|r          0 = straight; + folds on in the same turning direction (out, up, then in over the head);
 *                      - folds across the body. A raised arm may only fold towards the head (see range()).
 *   wrist_l|r          hand against the forearm, same sign rule
 *   hip_l|r            0 = leg straight down, + = out to the side
 *   knee_l|r           0 = straight, + = knee points outward. One way only; facing left / right turns both knees that way.
 *   ankle_l|r          + = toes up
 *   foot_x|y_l|r       where a PLANTED foot stands, as an offset from where it stands in the drawing
 *   len_upper|fore|thigh|shin_l|r   1 = full length, less = that bone points at the viewer (foreshortening)
 *   splay_l|r          how much of a planted leg's fold shows as the knee going sideways (0 = none, 1 = frog squat)
 * plus words: hand_l|r (rest, open, fist, point, hold), held_l|r, layer_arm_l|r (back, mid, top),
 * layer_leg_l|r (back, front), facing (front, left, right), plant_l|r, foot_l|r (show, hide), palm_l|r (auto, in, out),
 * and reach_l|r: [x, y] or [anchor, dx, dy] = "this hand to that point" (solved into shoulder and elbow angles).
 *
 * A rig file made by reelgen/rig_convert.py may also carry (all optional; a rig without them draws as before):
 *   legless: true            arms-only rig: the lower body stays as drawn, lean bends at the waist instead of the hips
 *   arms|legs.<side>.runs    the limb's colours as measured stretches [{u0, u1, w0, w1, color}] (u: 0 root, 1 joint,
 *                            2 end) instead of sleeve / cuff / forearm; .stroke {color, width} = an outline;
 *                            .cap0 / .cap1 "butt" = a flat end where a round one would stick out of the drawing
 *   arms.<side>.layer        the layer that arm has when a pose does not say (an arm drawn behind the torso: "back")
 *   parts.defs / under / chest_over / pelvis_over / top   gradients and clips, things behind the body, things drawn
 *                            over the arms (a shawl, a strap), things in front of the head
 *   parts.hands.<side>       may hold only "rest": the other shapes then show the drawn hand
 *   reach_scale {anchor: [sx, sy]}   how a pose's offsets round that anchor stretch on this body (head size, chest width)
 *   anchors {name: [x, y, "pelvis" | "chest" | "head"]}   named points the rig places itself (e.g. hip_l: where a hand rests)
 *   parts.drag [{id, frame, layer, markup}]   floppy parts hung on the body (decision 0040: a dupatta, a strap, hair
 *                            down the back): each drawn whole in its frame ("chest" or "pelvis") at its layer ("under",
 *                            "torso", "over", "top"); the markup keeps the drawing's <g data-drag data-pivot> group, which
 *                            the kit swings. Floppy parts on the head stay in parts.head.
 * A pose track key may carry `twin` {side, lag, share} (decision 0040): that arm plays the move `lag` s later and
 * `share` short of the pose (not when its hand was sent to a spot), so a symmetric gesture is never a mirror image.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Hose = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var D2R = Math.PI / 180, R2D = 180 / Math.PI;
  var SIDES = ["l", "r"], SGN = { l: 1, r: -1 };
  var ARM_LAYERS = ["back", "mid", "top"], LEG_LAYERS = ["back", "front"];
  var SHAPES = ["rest", "open", "fist", "point", "hold"];

  function n2(v) { return Math.round(v * 100) / 100; }
  function n4(v) { return Math.round(v * 10000) / 10000; }
  function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function smooth(a, b, x) { var t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }
  function hyp(dx, dy) { return Math.sqrt(dx * dx + dy * dy); }
  function wrap(a) { a = (a + 180) % 360; if (a < 0) a += 360; return a - 180; }
  // a limb direction: 0 = straight down, + = clockwise on screen (the same angle SVG's rotate() uses)
  function dir(phi) { var a = phi * D2R; return [-Math.sin(a), Math.cos(a)]; }
  function phiOf(dx, dy) { return Math.atan2(-dx, dy) * R2D; }
  function along(p, phi, len) { var d = dir(phi); return [p[0] + d[0] * len, p[1] + d[1] * len]; }

  // 2D affine [a b c d e f], the same six numbers as SVG matrix()
  function mul(m, n) {
    return [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
      m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]];
  }
  function mT(x, y) { return [1, 0, 0, 1, x, y]; }
  function mR(deg, cx, cy) { var a = deg * D2R, c = Math.cos(a), s = Math.sin(a); return [c, s, -s, c, cx - c * cx + s * cy, cy - s * cx - c * cy]; }
  function mS(sx, sy, cx, cy) { return [sx, 0, 0, sy, cx - sx * cx, cy - sy * cy]; }
  function ap(m, p) { return [m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5]]; }
  function inv(m) {
    var det = m[0] * m[3] - m[1] * m[2];
    return [m[3] / det, -m[1] / det, -m[2] / det, m[0] / det, (m[2] * m[5] - m[3] * m[4]) / det, (m[1] * m[4] - m[0] * m[5]) / det];
  }
  function mstr(m) { return "matrix(" + n4(m[0]) + " " + n4(m[1]) + " " + n4(m[2]) + " " + n4(m[3]) + " " + n2(m[4]) + " " + n2(m[5]) + ")"; }

  // ------------------------------------------------------------------ channels and joint limits
  var BASE = {            // name: [default, min, max]
    body_x: [0, -900, 900], body_y: [0, -300, 320], lean: [0, -30, 30], spine: [0, -25, 25], crunch: [0, -6, 40],
    shrug: [0, -10, 18], head_tilt: [0, -28, 28], head_nod: [0, -14, 16], squash: [0, -0.25, 0.3], hip_w: [1, 0, 1.2]
  };
  var PER_SIDE = {
    shoulder: [0, -110, 190], elbow: [0, -150, 150], wrist: [0, -80, 80],      // -110: the upper arm lies across the chest
    hip: [0, -30, 85], knee: [0, 0, 150], ankle: [0, -50, 50],
    foot_x: [0, -400, 400], foot_y: [0, -300, 0],
    len_upper: [1, 0.15, 1.1], len_fore: [1, 0.15, 1.1], len_thigh: [1, 0.1, 1.1], len_shin: [1, 0.1, 1.1],
    stretch: [1, 1, 1.08], splay: [0.08, 0, 1]
  };
  var ANGLE = { lean: 1, spine: 1, head_tilt: 1, shoulder: 1, elbow: 1, wrist: 1, hip: 1, knee: 1, ankle: 1 };
  var WORDS = {
    hand_l: "rest", hand_r: "rest", held_l: "", held_r: "", layer_arm_l: "mid", layer_arm_r: "mid",
    layer_leg_l: "back", layer_leg_r: "back", facing: "front", plant_l: true, plant_r: true,
    foot_l: "show", foot_r: "show", palm_l: "auto", palm_r: "auto"
  };
  var META = { from: 1, note: 1, face: 1, "with": 1, group: 1, label: 1, view_x: 1, reach_l: 1, reach_r: 1, elbow_side_l: 1, elbow_side_r: 1 };
  var NUMS = Object.keys(BASE);
  ["shoulder", "elbow", "wrist", "hip", "knee", "ankle", "foot_x", "foot_y", "len_upper", "len_fore", "len_thigh", "len_shin", "stretch", "splay"]
    .forEach(function (b) { SIDES.forEach(function (k) { NUMS.push(b + "_" + k); }); });

  function split(ch) { var m = /^(.*)_([lr])$/.exec(ch); return m && PER_SIDE[m[1]] ? [m[1], m[2]] : [ch, null]; }

  // Allowed range of one channel in the context of the pose. This is where "a limb cannot break" lives.
  function range(P, ch) {
    var sp = split(ch), base = sp[0], side = sp[1], def = side ? PER_SIDE[base] : BASE[ch];
    if (!def) return null;
    var lo = def[1], hi = def[2];
    if (base === "elbow") {
      // A hanging arm can fold either way on a front view (across the belly, or out and up). Once the upper arm is
      // raised above the shoulder, folding "backwards" (away from the head) would be a broken elbow, so that side closes.
      var s = P["shoulder_" + side];
      lo = s <= 70 ? -150 : s >= 150 ? -5 : lerp(-150, -5, (s - 70) / 80);
    }
    if (base === "shoulder" && P.facing && P.facing !== "front") { lo = -190; hi = 190; }   // seen from the side an arm swings both ways
    if (base === "knee" || base === "hip") {
      if (P._free) { lo = base === "knee" ? -150 : -110; hi = base === "knee" ? 150 : 110; }
      else if (P.facing !== "front") {
        var fwd = (P.facing === "right") === (side === "r");       // is this leg's "outward" the way he is walking?
        if (base === "knee") { lo = fwd ? 0 : -150; hi = fwd ? 150 : 0; }
        else { lo = fwd ? -45 : -110; hi = fwd ? 110 : 45; }
      }
    }
    return [lo, hi];
  }

  function limit(P, report) {
    for (var i = 0; i < NUMS.length; i++) {
      var ch = NUMS[i], r = range(P, ch), v = P[ch];
      if (typeof v !== "number" || v !== v) { report.push({ joint: ch, asked: v, used: 0, why: "not a number" }); P[ch] = 0; continue; }
      if (v < r[0] - 1e-9 || v > r[1] + 1e-9) {
        P[ch] = clamp(v, r[0], r[1]);
        report.push({ joint: ch, asked: n2(v), used: n2(P[ch]), range: [n2(r[0]), n2(r[1])], why: "joint limit" });
      }
    }
    return P;
  }

  // ------------------------------------------------------------------ two-bone inverse kinematics
  // o: root joint, t: target, a/b: bone lengths, bend: +1 puts the middle joint on the screen-left of the line o->t
  // when t is below o, -1 on the right. Close to full reach (the last softFrac of the length) the limb straightens
  // softly and then stretches a little (up to maxStretch) instead of snapping straight; past that it points at the
  // target and reports the gap. softFrac 0 = exact (a standing leg must be dead straight).
  function ik2(o, t, a, b, bend, maxStretch, softFrac) {
    var dx = t[0] - o[0], dy = t[1] - o[1], d = hyp(dx, dy), full = a + b;
    var st = 1, reached = true, gap = 0, de = d;
    var soft = (softFrac || 0) * full, hard = full - soft;
    if (d > hard) {
      var ds = soft > 0 ? hard + soft * (1 - Math.exp(-(d - hard) / soft)) : full;
      st = d / ds;
      if (st > maxStretch) { st = maxStretch; reached = false; gap = d - ds * st; }
      de = ds;
    }
    var lo = Math.abs(a - b) + 0.5;
    if (de < lo) { gap = de - lo; de = lo; reached = false; }
    var th = d > 1e-6 ? phiOf(dx, dy) : 0;
    var alpha = Math.acos(clamp((a * a + de * de - b * b) / (2 * a * de), -1, 1)) * R2D;
    var f1 = th + bend * alpha;
    var J = along(o, f1, a * st), E = along(o, th, de * st);
    return { f1: f1, f2: phiOf(E[0] - J[0], E[1] - J[1]), J: J, E: E, stretch: st, reached: reached, gap: gap };
  }

  // ------------------------------------------------------------------ the hose: one smooth centreline, drawn as one path
  // Root -> joint -> end with the corner replaced by a curve. Each point carries u: 0 at the root, 1 at the joint, 2 at the end.
  function centreline(a, b, c, soft) {
    var l1 = hyp(b[0] - a[0], b[1] - a[1]), l2 = hyp(c[0] - b[0], c[1] - b[1]);
    if (l1 < 1 || l2 < 1) return [[a[0], a[1], 0], [b[0], b[1], 1], [c[0], c[1], 2]];
    var d = soft * Math.min(l1, l2);
    var A = [b[0] + (a[0] - b[0]) * d / l1, b[1] + (a[1] - b[1]) * d / l1];
    var B = [b[0] + (c[0] - b[0]) * d / l2, b[1] + (c[1] - b[1]) * d / l2];
    var u0 = 1 - d / l1, u1 = 1 + d / l2, pts = [[a[0], a[1], 0]];
    // total turn of the bend; sample it in equal steps of direction (at most 8 degrees), not of the curve parameter
    var turn = Math.abs(wrap(phiOf(c[0] - b[0], c[1] - b[1]) - phiOf(b[0] - a[0], b[1] - a[1]))) * D2R;
    var n = Math.max(6, Math.ceil(turn / (8 * D2R)));
    for (var i = 0; i <= n; i++) {
      var t = i / n;
      if (turn > 0.02) { var th = turn * i / n; t = Math.sin(th) / (Math.sin(th) + Math.sin(turn - th)); }
      var m = 1 - t;
      pts.push([m * m * A[0] + 2 * m * t * b[0] + t * t * B[0], m * m * A[1] + 2 * m * t * b[1] + t * t * B[1], lerp(u0, u1, t)]);
    }
    pts.push([c[0], c[1], 2]);
    return pts;
  }
  function pointAt(line, u) {
    for (var i = 0; i < line.length - 1; i++) {
      var p = line[i], q = line[i + 1];
      if (u <= q[2] || i === line.length - 2) {
        var t = q[2] === p[2] ? 0 : clamp((u - p[2]) / (q[2] - p[2]), 0, 1);
        return [lerp(p[0], q[0], t), lerp(p[1], q[1], t), u];
      }
    }
    return line[line.length - 1];
  }
  function part(line, ua, ub) {
    var out = [pointAt(line, ua)];
    for (var i = 0; i < line.length; i++) if (line[i][2] > ua + 1e-6 && line[i][2] < ub - 1e-6) out.push(line[i]);
    out.push(pointAt(line, ub));
    return out;
  }
  function segX(a, b, c, d) {
    var r0 = b[0] - a[0], r1 = b[1] - a[1], s0 = d[0] - c[0], s1 = d[1] - c[1], den = r0 * s1 - r1 * s0;
    if (Math.abs(den) < 1e-9) return null;
    var t = ((c[0] - a[0]) * s1 - (c[1] - a[1]) * s0) / den, u = ((c[0] - a[0]) * r1 - (c[1] - a[1]) * r0) / den;
    return t > 0 && t < 1 && u > 0 && u < 1 ? [a[0] + t * r0, a[1] + t * r1] : null;
  }
  // On the inside of a tight bend the edge of a thick limb doubles back over itself; cut that loop out so the
  // edge becomes the clean inner corner (otherwise the fill would get a hole there).
  function unloop(pts) {
    var out = pts.slice(), again = true, guard = 0;
    while (again && guard++ < 6) {
      again = false;
      search: for (var i = 0; i < out.length - 3; i++) {
        for (var j = out.length - 2; j > i + 1; j--) {
          var X = segX(out[i], out[i + 1], out[j], out[j + 1]);
          if (X) { out.splice(i + 1, j - i, X); again = true; break search; }
        }
      }
    }
    return out;
  }
  // A limb of changing width as ONE closed outline: down one edge, round the end, back up the other edge, round the
  // start. Round ends, no seams, and nothing can tear or gap at any bend.
  // A point may carry its own radius as a 4th number (measured limbs); cap0 / cap1 "butt" give a flat end.
  function hosePath(pts, width, cap0, cap1) {
    var n = pts.length, L = [], R = [], i;
    function rad(p) { return p[3] != null ? p[3] : width(p[2]) / 2; }
    for (i = 0; i < n; i++) {
      var a = pts[Math.max(0, i - 1)], b = pts[Math.min(n - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], len = hyp(dx, dy);
      if (len < 1e-6) { dx = 0; dy = 1; len = 1; }
      var nx = -dy / len, ny = dx / len, r = rad(pts[i]);
      L.push([pts[i][0] + nx * r, pts[i][1] + ny * r]); R.push([pts[i][0] - nx * r, pts[i][1] - ny * r]);
    }
    L = unloop(L); R = unloop(R);
    var r0 = n2(rad(pts[0])), rn = n2(rad(pts[n - 1])), d = "M" + n2(L[0][0]) + "," + n2(L[0][1]);
    for (i = 1; i < L.length; i++) d += "L" + n2(L[i][0]) + "," + n2(L[i][1]);
    d += (cap1 === "butt" ? "L" : "A" + rn + "," + rn + " 0 0,0 ") + n2(R[R.length - 1][0]) + "," + n2(R[R.length - 1][1]);
    for (i = R.length - 2; i >= 0; i--) d += "L" + n2(R[i][0]) + "," + n2(R[i][1]);
    return d + (cap0 === "butt" ? "L" : "A" + r0 + "," + r0 + " 0 0,0 ") + n2(L[0][0]) + "," + n2(L[0][1]) + "Z";
  }
  // A measured limb: its colours are stretches along the centreline, each with its own widths. One outline for the
  // whole limb (it carries the first colour and the outline stroke), then every later stretch painted inside it with
  // flat ends, so a sleeve ends in a straight hem and no stroke crosses the limb.
  function limbRuns(line, L, fat) {
    var runs = L.runs, sw = L.stroke ? L.stroke.width : 0, all = [], fills = [], i, j;
    // a stretch's width: a straight taper w0 -> w1, or the measured widths `ws` at equal steps along it (a puffed
    // sleeve end, a cuff that bulges)
    function wAt(run, f) {
      var ws = run.ws;
      if (!ws || ws.length < 2) return lerp(run.w0, run.w1, f);
      var x = f * (ws.length - 1), n = Math.min(ws.length - 2, Math.floor(x));
      return lerp(ws[n], ws[n + 1], x - n);
    }
    function pts(run, ub, inset) {
      var out = part(line, run.u0, ub), span = Math.max(run.u1 - run.u0, 1e-6);
      if (run.ws && run.ws.length > 2) {                       // the outline needs a point wherever a width is given
        var us = out.map(function (q) { return q[2]; });
        for (j = 1; j < run.ws.length - 1; j++) us.push(lerp(run.u0, run.u1, j / (run.ws.length - 1)));
        us.sort(function (a, b) { return a - b; });
        out = [];
        for (j = 0; j < us.length; j++) if (!j || us[j] - us[j - 1] > 1e-4) out.push(pointAt(line, us[j]));
      }
      for (j = 0; j < out.length; j++) {
        var f = clamp((out[j][2] - run.u0) / span, 0, 1), w = wAt(run, f) * (out[j][2] <= 1 ? fat : lerp(fat, 1, clamp(out[j][2] - 1, 0, 1)));
        out[j] = [out[j][0], out[j][1], out[j][2], Math.max(0.5, w / 2 - inset)];
      }
      return out;
    }
    for (i = 0; i < runs.length; i++) all = all.concat(pts(runs[i], runs[i].u1, 0));
    for (i = 1; i < runs.length; i++) {
      var last = i === runs.length - 1, lap = last ? 0 : 0.012;      // a hair under the next stretch: no seam between them
      fills.push(hosePath(pts(runs[i], Math.min(2, runs[i].u1 + lap), sw / 2), null, "butt", last ? (L.cap1 || "round") : "butt"));
    }
    return { base: hosePath(all, null, L.cap0 || "round", L.cap1 || "round"), fills: fills };
  }

  // ------------------------------------------------------------------ pose -> skeleton -> drawing instructions
  // A rig made from a profile drawing (rig.view "side", decision 0033) is drawn facing the viewer's right: both shoes
  // already point forward and both knees bend forward, whatever the pose says (facing left is the kit's mirror).
  function profile(rig) { return !!(rig && rig.view === "side"); }
  function flipOf(P, k, rig) {            // which way a shoe points: 1 = as drawn (outwards), -1 = mirrored
    if (P["_flip_" + k] != null) return P["_flip_" + k];
    if (P.facing === "front" || profile(rig)) return 1;
    return (P.facing === "right") === (k === "r") ? 1 : -1;
  }
  function bendOf(P, k, rig) {            // which way a planted leg's knee goes
    if (P["_bend_" + k] != null) return P["_bend_" + k];
    if (profile(rig)) return -1;
    return P.facing === "front" ? SGN[k] : (P.facing === "right" ? -1 : 1);
  }

  function solve(rig, P, report, bonesOnly) {
    var st = { report: report, arms: {}, legs: {}, pts: {} };
    var G = rig.ground, P0 = rig.pelvis, W0 = rig.waist, N0 = rig.neck, soft = rig.softness || { arm: 0.5, leg: 0.34 }, legless = !!rig.legless;   // {arm, leg}: how much of each bone the bend may round off
    var q = 1 - P.squash;
    var sqx = P0[0] + P.body_x;
    st.rootM = mS(1 / q, q, sqx, G[1]);
    // an arms-only rig has no hips to turn on: its lower body stays put and the lean bends at the waist
    var Mp = legless ? mT(P.body_x, P.body_y) : mul(mT(P.body_x, P.body_y), mR(P.lean, P0[0], P0[1]));
    var Mc = mul(mul(Mp, mT(0, P.crunch)), mR(legless ? P.spine + P.lean : P.spine, W0[0], W0[1]));
    var Mh = mul(mul(Mc, mT(0, P.head_nod + 0.3 * P.shrug)), mR(P.head_tilt, N0[0], N0[1]));
    var chestA = P.lean + P.spine;
    st.Mp = Mp; st.Mc = Mc; st.Mh = Mh; st.chestA = chestA;
    st.Ms = mul(Mp, mS(P.hip_w, 1, P0[0], P0[1]));          // the seat of the trousers narrows with the hips
    st.pts.pelvis = ap(Mp, P0); st.pts.chest = ap(Mc, [W0[0], (W0[1] + N0[1]) / 2]); st.pts.neck = ap(Mc, N0);
    var hd = rig.head || {};
    ["head", "head_top", "ear_l", "ear_r", "chin", "eyes", "eye_l", "eye_r"].forEach(function (n) { if (hd[n]) st.pts[n] = ap(Mh, hd[n]); });

    SIDES.forEach(function (k) {
      // ---- arm: forward kinematics from the three joint angles
      var A = rig.arms[k], s = SGN[k], str = P["stretch_" + k];
      var S = ap(Mc, [A.shoulder[0] + s * 0.25 * P.shrug, A.shoulder[1] - P.shrug]);
      var L1 = A.upper * P["len_upper_" + k] * str, L2 = A.fore * P["len_fore_" + k] * str;
      var f1 = chestA + s * P["shoulder_" + k], f2 = f1 + s * P["elbow_" + k], f3 = f2 + s * P["wrist_" + k];
      var E = along(S, f1, L1), Wr = along(E, f2, L2), palm = along(Wr, f3, A.palm);
      st.pts["shoulder_" + k] = S; st.pts["elbow_" + k] = E; st.pts["wrist_" + k] = Wr; st.pts["hand_" + k] = palm;
      var arm = { S: S, E: E, W: Wr, f1: f1, f2: f2, f3: f3, layer: P["layer_arm_" + k], shape: P["hand_" + k], held: P["held_" + k] };
      // which side the thumb is on: towards the body when the hand hangs, on top when the hand is held out
      var pm = P["palm_" + k], turn = pm === "in" ? 1 : pm === "out" ? -1 : 1 - 2 * smooth(0.26, 0.5, Math.sin(s * f3 * D2R));
      if (Math.abs(turn) < 0.4) turn = turn < 0 ? -0.4 : 0.4;
      arm.turn = turn;
      st.arms[k] = arm;

      if (legless) {                                        // the drawn lower body: only its named points
        var Ld = rig.legs[k], Hd = ap(Mp, Ld.hip), Ad = ap(Mp, Ld.ankle);
        st.pts["hip_" + k] = Hd; st.pts["knee_" + k] = [(Hd[0] + Ad[0]) / 2, (Hd[1] + Ad[1]) / 2]; st.pts["foot_" + k] = Ad;
        st.legs[k] = { H: Hd, A: Ad, planted: true, drawn: true, derived: { hip: 0, knee: 0, ankle: 0 } };
        return;
      }
      // ---- leg: planted feet are solved backwards from the floor, lifted legs go forward from the angles
      var Lg = rig.legs[k], H = ap(Mp, [P0[0] + (Lg.hip[0] - P0[0]) * P.hip_w, Lg.hip[1]]);
      var l1 = Lg.thigh * P["len_thigh_" + k], l2 = Lg.shin * P["len_shin_" + k];
      var flip = flipOf(P, k, rig), fs = flip < 0 ? -1 : 1, g1, g2, K, An, gf;
      var leg = { H: H, layer: P["layer_leg_" + k], hide: P["foot_" + k] === "hide", planted: !!P["plant_" + k] };
      if (P["plant_" + k]) {
        var Tg = [P0[0] + (Lg.ankle[0] - P0[0]) * P.hip_w + P["foot_x_" + k], Lg.ankle[1] + P["foot_y_" + k]];
        Tg[0] = sqx + (Tg[0] - sqx) * q;                       // squash widens the body: aim narrower so the foot stays put
        // Seen from the front, a knee that bends points at the viewer: the leg just gets shorter. So a planted leg
        // that has to fold takes it up mostly by foreshortening both bones; `splay` (0..1) is the share that shows as
        // knees going out sideways (1 = frog squat). Walking sideways the knee bend is fully visible.
        var room = hyp(Tg[0] - H[0], Tg[1] - H[1]) / (l1 + l2), splay = P.facing === "front" ? P["splay_" + k] : 1;
        var fore = room < 1 ? lerp(Math.max(room, 0.25), 1, splay) : 1;
        l1 *= fore; l2 *= fore; leg.fore = fore;
        var sol = ik2(H, Tg, l1, l2, bendOf(P, k, rig) >= 0 ? 1 : -1, 1.05, 0);
        g1 = sol.f1; g2 = sol.f2; K = sol.J; An = sol.E; gf = 0;
        if (!sol.reached) report.push({ joint: "foot_" + k, why: sol.gap > 0 ? "planted foot out of reach" : "planted foot too close to the hip", by: n2(sol.gap) });
        leg.stretch = sol.stretch;
        leg.derived = { hip: s * wrap(g1 - P.lean), knee: -s * wrap(g2 - g1), ankle: fs * s * wrap(-g2) };
        var kr = range(P, "knee_" + k);
        if (leg.derived.knee < kr[0] - 0.5 || leg.derived.knee > kr[1] + 0.5) report.push({ joint: "knee_" + k, asked: n2(leg.derived.knee), range: kr, why: "planted leg needs more knee bend than allowed" });
      } else {
        g1 = P.lean + s * P["hip_" + k]; g2 = g1 - s * P["knee_" + k];
        K = along(H, g1, l1); An = along(K, g2, l2); gf = g2 + fs * s * P["ankle_" + k];
        leg.derived = { hip: P["hip_" + k], knee: P["knee_" + k], ankle: P["ankle_" + k] };
      }
      leg.K = K; leg.A = An; leg.g1 = g1; leg.g2 = g2; leg.gf = gf;
      leg.flip = Math.abs(flip) < 0.3 ? (flip < 0 ? -0.3 : 0.3) : flip;
      st.pts["hip_" + k] = H; st.pts["knee_" + k] = K; st.pts["foot_" + k] = An;
      st.legs[k] = leg;
    });
    // a rig may place named points itself (where a hand rests on the hip of a long tunic is not the leg joint)
    if (rig.anchors) for (var an in rig.anchors) { var ad = rig.anchors[an]; st.pts[an] = ap(ad[2] === "chest" ? Mc : ad[2] === "head" ? Mh : Mp, [ad[0], ad[1]]); }
    if (bonesOnly) return st;

    SIDES.forEach(function (k) {
      var A = rig.arms[k], arm = st.arms[k], w = A.width;
      var line = centreline(arm.S, arm.E, arm.W, soft.arm);
      if (A.runs) { var ar = limbRuns(line, A, 1); arm.upper = ar.base; arm.fills = ar.fills; }
      else {
        arm.upper = hosePath(part(line, 0, A.sleeve_u), function (u) { return lerp(w[0], w[1], clamp(u, 0, 1)); });
        arm.fore = hosePath(part(line, A.fore_u, 2), function (u) { return lerp(w[2], w[3], clamp(u - 1, 0, 1)); });
        var c0 = pointAt(line, 0.96), c1 = pointAt(line, 1.04), c = pointAt(line, 1);
        arm.cuff = "translate(" + n2(c[0]) + " " + n2(c[1]) + ") rotate(" + n2(phiOf(c1[0] - c0[0], c1[1] - c0[1])) + ")";
      }
      arm.watchT = "translate(" + n2(arm.W[0]) + " " + n2(arm.W[1]) + ") rotate(" + n2(arm.f2) + ")";
      arm.handT = "translate(" + n2(arm.W[0]) + " " + n2(arm.W[1]) + ") rotate(" + n2(arm.f3) + ") scale(" + n2(arm.turn) + " 1)";

      if (legless) return;
      var Lg = rig.legs[k], leg = st.legs[k], lw = Lg.width, P_t = P["len_thigh_" + k] * (leg.fore || 1), P_s = P["len_shin_" + k] * (leg.fore || 1);
      var fat = 1 + 0.2 * (1 - Math.min(P_t, P_s));          // a limb that points at you looks thicker
      var ll = centreline(leg.H, leg.K, leg.A, soft.leg);
      if (Lg.runs) { var lr = limbRuns(ll, Lg, fat); leg.path = lr.base; leg.fills = lr.fills; }
      else leg.path = hosePath(ll, function (u) { return u <= 1 ? lerp(lw[0] * fat, lw[1] * fat, u) : lerp(lw[1] * fat, lw[2], u - 1); });
      leg.footT = "translate(" + n2(leg.A[0]) + " " + n2(leg.A[1]) + ") rotate(" + n2(leg.gf) + ") scale(" + n2(leg.flip) + " 1)";
      leg.capOp = n2(1 - smooth(0.5, 0.85, P_t));             // knee-cap highlight when the thigh points at the viewer
      var kc = along(leg.K, leg.g1, -6);
      leg.capT = "translate(" + n2(kc[0]) + " " + n2(kc[1]) + ")";
      leg.capR = [n2(lw[1] * fat * 0.42), n2(lw[1] * 0.17)];
    });
    if (legless) { st.shadow = { cx: n2(ap(st.rootM, [rig.shadow.cx + P.body_x, 0])[0]), rx: rig.shadow.rx }; return st; }
    var fl = st.legs.l.A, fr = st.legs.r.A, sh = rig.shadow, base = rig.legs.r.ankle[0] - rig.legs.l.ankle[0];
    var lift = Math.max(0, Math.min(rig.legs.l.ankle[1] - fl[1], rig.legs.r.ankle[1] - fr[1]));
    st.shadow = { cx: n2(ap(st.rootM, [(fl[0] + fr[0]) / 2, 0])[0]), rx: n2((sh.rx + 0.5 * Math.max(0, Math.abs(fr[0] - fl[0]) - base)) * clamp(1 - lift / 160, 0.55, 1)) };
    return st;
  }

  // ------------------------------------------------------------------ the rig object
  function Rig(rig, poses) {
    this.rig = rig; this.poses = poses || {}; this.prefix = ""; this.dom = null; this.report = []; this.held = {};
    var d = {};
    Object.keys(BASE).forEach(function (k) { d[k] = BASE[k][0]; });
    Object.keys(PER_SIDE).forEach(function (b) { SIDES.forEach(function (k) { d[b + "_" + k] = PER_SIDE[b][0]; }); });
    SIDES.forEach(function (k) {
      ["shoulder", "elbow", "wrist"].forEach(function (j) { d[j + "_" + k] = rig.arms[k].rest[j]; });
      ["hip", "knee", "ankle"].forEach(function (j) { d[j + "_" + k] = rig.legs[k].rest[j]; });
    });
    Object.keys(WORDS).forEach(function (k) { d[k] = WORDS[k]; });
    SIDES.forEach(function (k) { if (rig.arms[k].layer) d["layer_arm_" + k] = rig.arms[k].layer; });
    this.defaults = d;
    this.cur = this.full({});
    this.state = solve(rig, this.cur, this.report);
  }

  // A complete pose from a name or a sparse object: defaults (his drawn stance), then "from" parents, then its own numbers.
  // Any reach_l / reach_r is solved here, so what comes out is angles only.
  Rig.prototype.full = function (pose, _depth) {
    var src = typeof pose === "string" ? this.poses[pose] : pose, out = {}, k, self = this;
    if (!src) throw new Error("hose: unknown pose " + pose);
    if (src._full) { for (k in src) out[k] = src[k]; return out; }
    var parent = src.from ? this.full(src.from, (_depth || 0) + 1) : this.defaults;
    for (k in parent) out[k] = parent[k];
    for (k in src) if (!META[k] && k !== "_full") out[k] = src[k];
    out._full = true;
    SIDES.forEach(function (s) {
      var r = src["reach_" + s];
      if (r) { self._reach(out, s, r, src["elbow_side_" + s]); return; }
      // a pose that moves an arm the stance had sent somewhere (a relaxed stance's hand on the hip, decision 0040)
      // takes that arm over: the stance's reach, the lengths it shortened and its hand shape are let go
      if (out["_reach_" + s] && ARM_OWN.some(function (j) { return src[j + "_" + s] != null; })) {
        delete out["_reach_" + s]; delete out["_target_" + s];
        ARM_RESET.forEach(function (j) { if (src[j + s] == null) out[j + s] = self.defaults[j + s]; });
      }
    });
    return out;
  };
  var ARM_OWN = ["shoulder", "elbow", "wrist"];
  var ARM_RESET = ["len_upper_", "len_fore_", "stretch_", "hand_", "palm_", "layer_arm_"];
  // Solve one hand's reach into the pose's own arm angles: `r` = [x, y] or [anchor, dx, dy], on the body as posed.
  // The spec is kept on the pose (_reach_<side>) so a pose made bigger (amp) can send the hand there again.
  Rig.prototype._reach = function (out, s, r, side) {
    var st = solve(this.rig, limit(copy(out), []), [], true);
    // offsets round an anchor are written for the body they were tuned on; a rig may say how they stretch on its
    // own body (reach_scale: a bigger head, a wider chest)
    var sc = (typeof r[0] === "string" && this.rig.reach_scale && this.rig.reach_scale[r[0]]) || null;
    var t = typeof r[0] === "string" ? [st.pts[r[0]][0] + (r[1] || 0) * (sc ? sc[0] : 1), st.pts[r[0]][1] + (r[2] || 0) * (sc ? sc[1] : 1)] : [r[0], r[1]];
    var res = armIK(this.rig, out, st, s, t, side);
    out["shoulder_" + s] = res.shoulder; out["elbow_" + s] = res.elbow; out["stretch_" + s] = res.stretch;
    if (res.shorten < 1) { out["len_upper_" + s] *= res.shorten; out["len_fore_" + s] *= res.shorten; }
    out["_target_" + s] = t;
    out["_reach_" + s] = [r, side];
  };
  // For checking a rig: the joint limits a pose runs into, and how far each hand that was sent somewhere ends from it.
  Rig.prototype.verify = function (pose) {
    var P = this.full(pose), report = [], miss = {};
    limit(P, report);
    var st = solve(this.rig, P, report, true);
    SIDES.forEach(function (k) {
      var t = P["_target_" + k], h = st.pts["hand_" + k];
      if (t) miss[k] = n2(hyp(h[0] - t[0], h[1] - t[1]));
    });
    return { limits: report, miss: miss };
  };
  function copy(o) { var c = {}; for (var k in o) c[k] = o[k]; return c; }

  // Hand to a point. Both elbow sides are tried; the winner is the one inside the joint limits whose elbow sits further
  // out from the body and lower (how a real arm hangs), unless `side` says "out", "in", "up" or "down".
  function armIK(rig, P, st, k, t, side) {
    var A = rig.arms[k], s = SGN[k], S = st.pts["shoulder_" + k], chestA = st.chestA;
    var L1 = A.upper * P["len_upper_" + k], L2 = A.fore * P["len_fore_" + k], w = P["wrist_" + k] * D2R;
    function withPalm(l2) { return Math.sqrt(l2 * l2 + A.palm * A.palm + 2 * l2 * A.palm * Math.cos(w)); }
    var Le = withPalm(L2), shorten = 1;                                                // forearm + palm as one bone
    // A hand asked to a spot closer than a fully folded arm can get (hand on the own chest, long arms): seen from the
    // front that arm points a little at the viewer, so both bones get shorter until the fold is enough.
    for (var it = 0, need = hyp(t[0] - S[0], t[1] - S[1]); it < 5 && need > 1; it++) {
      var near = Math.sqrt(L1 * L1 + Le * Le - 2 * L1 * Le * Math.cos(30 * D2R));   // the hand's distance at the elbow's full fold (150)
      if (need >= near || shorten <= 0.4) break;
      var f = Math.max(0.4 / shorten, 0.985 * need / near);
      L1 *= f; L2 *= f; shorten *= f; Le = withPalm(L2);
    }
    var delta = Math.atan2(A.palm * Math.sin(w), L2 + A.palm * Math.cos(w)) * R2D;
    function solveBoth() {
      return [1, -1].map(function (bend) {
        var sol = ik2(S, t, L1, Le, bend, 1.08, 0.03);
        var sh = wrap(s * (sol.f1 - chestA) - 10) + 10;                                     // keep it in (-170, 190]
        var el = wrap(s * (sol.f2 - sol.f1) - delta);
        var tmp = {}; tmp["shoulder_" + k] = sh;
        var er = range(tmp, "elbow_" + k), sr = PER_SIDE.shoulder;
        var ok = sh >= sr[1] && sh <= sr[2] && el >= er[0] && el <= er[1];
        var out = -s * (sol.J[0] - S[0]), down = sol.J[1] - (S[1] + t[1]) / 2;
        return { shoulder: sh, elbow: el, stretch: sol.stretch, reached: sol.reached, gap: sol.gap, ok: ok, J: sol.J,
          out: out, down: down, score: out + 0.5 * down, shorten: shorten };
      });
    }
    var cands = solveBoth();
    // Within reach, but both ways of folding the arm break a joint limit (a raised elbow folded too far back in):
    // shorter bones need less fold, so keep shortening until one way is allowed.
    for (var more = 0; more < 12 && !cands[0].ok && !cands[1].ok && shorten > 0.4 && hyp(t[0] - S[0], t[1] - S[1]) < L1 + Le; more++) {
      L1 *= 0.95; L2 *= 0.95; shorten *= 0.95; Le = withPalm(L2);
      delta = Math.atan2(A.palm * Math.sin(w), L2 + A.palm * Math.cos(w)) * R2D;
      cands = solveBoth();
    }
    var pick;
    if (side === "out" || side === "in" || side === "up" || side === "down") {
      var key = side === "out" || side === "in" ? "out" : "down", sg = side === "out" || side === "down" ? 1 : -1;
      pick = sg * cands[0][key] >= sg * cands[1][key] ? cands[0] : cands[1];
    } else {
      cands.sort(function (a, b) { return (b.ok - a.ok) || (b.score - a.score); });
      pick = cands[0];
    }
    return pick;
  }

  Rig.prototype.draw = function () {
    this.report = [];
    limit(this.cur, this.report);
    this.state = solve(this.rig, this.cur, this.report);
    if (this.dom) this._apply();
    return this;
  };
  Rig.prototype.pose = function (name) { this.cur = this.full(name); return this.draw(); };
  // Change some numbers of the current pose (or pass a whole pose from mix() / at()).
  Rig.prototype.set = function (angles) {
    if (angles._full) this.cur = copy(angles);
    else for (var k in angles) if (!META[k]) this.cur[k] = angles[k];
    return this.draw();
  };
  Rig.prototype.blend = function (a, b, t) { this.cur = this.mix(a, b, t); return this.draw(); };
  // "side" hand to (x, y) in the character's drawing space. Returns what happened; the pose is updated and drawn.
  Rig.prototype.reach = function (side, x, y, opts) {
    opts = opts || {};
    var own = this.cur["_len_" + side] || [this.cur["len_upper_" + side], this.cur["len_fore_" + side]];   // lengths before any reach shortened them
    this.cur["_len_" + side] = own; this.cur["len_upper_" + side] = own[0]; this.cur["len_fore_" + side] = own[1];
    var P = limit(copy(this.cur), []), st = solve(this.rig, P, [], true);
    var t = ap(inv(st.rootM), [x, y]);
    var res = armIK(this.rig, P, st, side, t, opts.elbow);
    this.cur["shoulder_" + side] = res.shoulder; this.cur["elbow_" + side] = res.elbow; this.cur["stretch_" + side] = res.stretch;
    if (res.shorten < 1) { this.cur["len_upper_" + side] = own[0] * res.shorten; this.cur["len_fore_" + side] = own[1] * res.shorten; }
    this.draw();
    var got = this.anchor("hand_" + side), miss = hyp(got[0] - x, got[1] - y);   // after the joint limits had their say
    return { reached: miss < 1, miss: n2(miss), stretch: n4(res.stretch), within_limits: res.ok,
      shoulder: n2(this.cur["shoulder_" + side]), elbow: n2(this.cur["elbow_" + side]) };
  };
  // A named point of the posed body in drawing space: hand_l, wrist_r, elbow_l, shoulder_r, hip_l, knee_r, foot_l,
  // head, head_top, ear_l, ear_r, chin, neck, chest, pelvis.
  Rig.prototype.anchor = function (name) { var p = this.state.pts[name]; return p ? ap(this.state.rootM, p) : null; };

  // Pose between two poses. Numbers move in a straight line (angles the short way round where the joint allows it);
  // words (hand shape, layer, facing) switch half-way; a foot planted in both poses stays planted, so it cannot slide.
  function lerpAngle(a, b, t, lo, hi) {
    var d = b - a, ds = wrap(d);
    return a + (ds !== d && a + ds >= lo && a + ds <= hi ? ds : d) * t;
  }
  // tf (optional): the progress of each channel, tf(channel) (follow-through: joints down a limb start later, at()).
  Rig.prototype.mix = function (a, b, t, tf) {
    var A = this.full(a), B = this.full(b), rig = this.rig, out = { _full: true, _free: true }, i, ch;
    [A, B].forEach(function (X) {
      if (!(X.plant_l || X.plant_r)) return;
      var st = solve(rig, limit(X, []), [], true);            // a planted leg has no angles of its own: use the solved ones
      SIDES.forEach(function (k) {
        if (!X["plant_" + k]) return;
        var d = st.legs[k].derived; X["hip_" + k] = d.hip; X["knee_" + k] = d.knee; X["ankle_" + k] = d.ankle;
      });
    });
    for (i = 0; i < NUMS.length; i++) {
      ch = NUMS[i];
      var base = split(ch)[0], tc = tf ? tf(ch) : t;
      if (ANGLE[base]) { var def = PER_SIDE[base] || BASE[base]; out[ch] = lerpAngle(A[ch], B[ch], tc, def[1], def[2]); }
      else out[ch] = lerp(A[ch], B[ch], tc);
    }
    // A big swing of the upper arm with a straight elbow looks like a windmill. Real arms fold on the way, so the
    // hand travels close to the body: add a fold that peaks half-way and is gone at both ends.
    var tc = clamp(t, 0, 1);
    SIDES.forEach(function (k) {
      var travel = Math.abs(B["shoulder_" + k] - A["shoulder_" + k]);
      if (travel <= 50) return;
      var e0 = A["elbow_" + k], e1 = B["elbow_" + k], way = (Math.abs(e1) >= Math.abs(e0) ? e1 : e0) >= 0 ? 1 : -1;
      var te = tf ? clamp(tf("elbow_" + k), 0, 1) : tc;
      var e = out["elbow_" + k] + way * 55 * clamp((travel - 50) / 80, 0, 1) * Math.sin(Math.PI * te);
      var r = range(out, "elbow_" + k);
      out["elbow_" + k] = clamp(e, r[0], r[1]);
    });
    var first = t < 0.5;
    ["hand_l", "hand_r", "held_l", "held_r", "foot_l", "foot_r", "palm_l", "palm_r", "facing", "layer_leg_l", "layer_leg_r"]
      .forEach(function (w) { out[w] = first ? A[w] : B[w]; });
    SIDES.forEach(function (k) {
      var la = A["layer_arm_" + k], lb = B["layer_arm_" + k];
      // an arm that goes over the head is on top for the whole move, so it never pops through the face
      out["layer_arm_" + k] = t <= 0 ? la : t >= 1 ? lb : (la === "top" || lb === "top") ? "top" : (first ? la : lb);
      out["plant_" + k] = !!(A["plant_" + k] && B["plant_" + k]);
      out["_flip_" + k] = lerp(flipOf(A, k, rig), flipOf(B, k, rig), clamp(t, 0, 1));
      out["_bend_" + k] = lerp(bendOf(A, k, rig), bendOf(B, k, rig), clamp(t, 0, 1)) >= 0 ? 1 : -1;
    });
    return out;
  };

  // back.out with overshoot c: past the target by 4c^3 / (27 (c + 1)^2) (c 1.6: 9 %), then back
  function backC(c) { return function (p) { return 1 + (c + 1) * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2); }; }
  // slow in, slow out, with an overshoot of half a backC(c) at the end only; the speed is continuous half-way
  // (c 0 is exactly EASE.inOut)
  function inOutBack(c) {
    var k = c + 3, b = backC(c);
    return function (p) { return p < 0.5 ? 0.5 * Math.pow(2 * p, k) : 0.5 + 0.5 * b(2 * p - 1); };
  }
  var BACK_C = 1.6;
  var EASE = {
    linear: function (p) { return p; },
    "in": function (p) { return p * p; },
    out: function (p) { return 1 - Math.pow(1 - p, 3); },
    inOut: function (p) { return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; },
    snap: function (p) { return 1 - Math.pow(1 - p, 4); },
    back: backC(BACK_C)   // overshoots, then settles
  };

  // ------------------------------------------------------------------ the motion grammar (decision 0037)
  // Follow-through and overlapping action: parts of a body don't move together. When the kit sets rig.motion
  // {lag, overshoot, stretch}, the joints further down a limb start `lag` seconds later per step (the pelvis and
  // spine lead; the shoulders and shrug 1 step, the elbows and the head 2, the wrists 3) and their overshoot grows
  // the same way (a "back" key's overshoot by `overshoot` per step; an "inOut" key, which stops dead at the root,
  // gets a small one at the tips). A fast arm swing stretches the arm up to `stretch`. Without rig.motion (the
  // converter's checks, the pose sheet) every channel moves together, as before.
  var TIP = { shrug: 1, shoulder: 1, len_upper: 1, stretch: 1, elbow: 2, len_fore: 2, head_tilt: 2, head_nod: 2, wrist: 3 };
  var FAST_DEG = 400;            // degrees a second at which an arm swing stretches fully
  function tipOf(ch) { return TIP[split(ch)[0]] || 0; }
  function easeOf(name, tip, ov) {
    if (!(tip > 0 && ov > 0)) return EASE[name] || EASE.inOut;
    if (name === "back") return backC(BACK_C * (1 + ov * tip));
    if (name === "inOut" || !EASE[name]) return inOutBack(4 * ov * tip);
    return EASE[name];
  }

  // Exaggeration (decision 0038): a pose `m` times as far from the stance ("rest") as written, for a key's `size`.
  // The body channels (lean, spine, crunch, shrug, the head, squash) take all of it and the arm angles half (a bigger
  // gesture commits the body more than it flings the arm); a hand sent to a spot (reach) still lands on it. Joint
  // limits clamp what is drawn (draw -> limit), so nothing can break.
  var AMP_BODY = { lean: 1, spine: 1, crunch: 1, shrug: 1, head_tilt: 1, head_nod: 1, squash: 1 };
  var AMP_ARM = { shoulder: 0.5, elbow: 0.5, wrist: 0.5 };
  Rig.prototype.amp = function (B, m) {
    if (!(m > 0) || Math.abs(m - 1) < 1e-6) return B;
    var R = this.full(this.poses.rest ? "rest" : {}), out = copy(B), i, ch, self = this;
    for (i = 0; i < NUMS.length; i++) {
      ch = NUMS[i];
      var sp = split(ch), w = sp[1] ? AMP_ARM[sp[0]] : AMP_BODY[ch];
      if (!w || (sp[1] && B["_reach_" + sp[1]])) continue;
      out[ch] = R[ch] + (B[ch] - R[ch]) * (1 + (m - 1) * w);
    }
    // a hand sent to a spot goes there again on the bigger body (a bigger shrug moves the shoulder, a nod the head)
    SIDES.forEach(function (s) {
      var rr = B["_reach_" + s];
      if (!rr) return;
      ["len_upper_", "len_fore_", "stretch_"].forEach(function (c) { out[c + s] = R[c + s]; });
      self._reach(out, s, rr[0], rr[1]);
    });
    return out;
  };

  // The pose at time t of a list of keys [{t, pose, dur, ease, part, size}] (sorted; the first key is the starting
  // pose). A key with `part` goes only that share of the way to its pose, from wherever the body is; a negative share
  // goes the other way: that is an anticipation key (reelgen/rig.py track puts one before every move). A key with
  // `size` goes to its pose made that much bigger or smaller (amp).
  // Anti-twinning (decision 0040, principle 11): a key with `twin` {side, lag, share} plays one arm of a symmetric
  // gesture a little behind the other: that side's channels start `lag` seconds later and, unless the hand was sent to
  // a spot (a clap, hands on the head: the hands must still meet), stop `share` of the way short of the pose.
  Rig.prototype._twin = function (B, tw) {
    if (!tw || !(tw.share > 0) || (tw.side !== "l" && tw.side !== "r") || B["_reach_" + tw.side]) return B;
    var R = this.full(this.poses.rest ? "rest" : {}), out = copy(B);
    ARM_OWN.forEach(function (j) { var ch = j + "_" + tw.side; out[ch] = R[ch] + (B[ch] - R[ch]) * (1 - tw.share); });
    return out;
  };
  Rig.prototype.at = function (track, t) {
    var M = this.motion || {}, lag = Math.max(0, +M.lag || 0), ov = Math.max(0, +M.overshoot || 0);
    var cur = this.full(track[0].pose);
    for (var i = 1; i < track.length; i++) {
      var k = track[i];
      if (t <= k.t) break;
      var dur = k.dur > 0 ? k.dur : 0, part = typeof k.part === "number" ? k.part : 1, el = t - k.t;
      var trail = dur > 0 ? lag : 0, tw = k.twin && (k.twin.side === "l" || k.twin.side === "r") ? k.twin : null;
      var twLag = tw && dur > 0 ? Math.max(0, +tw.lag || 0) : 0;
      if (part === 1 && (dur === 0 || el >= dur + 3 * trail + twLag)) { cur = this._twin(this.amp(this.full(k.pose), k.size), tw); continue; }
      var A = cur, B = this._twin(this.amp(this.full(k.pose), k.size), tw), name = k.ease || "inOut", o = part === 1 ? ov : 0;
      var ez = [0, 1, 2, 3].map(function (n) { return easeOf(name, n, o); });
      var prog = function (n, extra) { return dur > 0 ? clamp((el - n * trail - (extra || 0)) / dur, 0, 1) : 1; };
      var tf = trail > 0 || o > 0 || part !== 1 || twLag > 0 ? function (ch) {
        var n = tipOf(ch), late = twLag > 0 && split(ch)[1] === tw.side;
        return part * ez[n](prog(n, late ? twLag : 0));
      } : null;
      cur = this.mix(A, B, part * ez[0](prog(0)), tf);
      if (part === 1 && M.stretch > 0 && dur > 0) {
        var p1 = prog(1);
        SIDES.forEach(function (s) {
          var speed = Math.abs(wrap(B["shoulder_" + s] - A["shoulder_" + s])) / dur;
          var amt = M.stretch * clamp(speed / FAST_DEG, 0, 1) * Math.sin(Math.PI * p1);
          if (amt > 0) cur["stretch_" + s] = Math.max(cur["stretch_" + s] || 1, 1 + amt);
        });
      }
    }
    return cur;
  };
  Rig.prototype.play = function (track, t) { return this.set(this.at(track, t)); };

  // ------------------------------------------------------------------ walking in profile (decision 0033)
  // The pose of a side-view rig at time t of a walk forward (+x in its drawing). w = {t, dur, dist, steps, settle, lead}:
  // the pelvis comes `dist` drawing units forward between t and t + dur at a steady pace with a short start and stop
  // (walkEase: the curve the kit must move the actor with), in `steps` steps (walkSteps: a stride of GAIT.stride leg
  // lengths); `settle` seconds after it arrives the trailing foot comes up beside the other. A foot is planted where it lands, in the world, so it never skates: its offset from the drawing
  // is its landing place minus how far the pelvis has come. The swing foot lifts in an arc, the pelvis drops just
  // enough for both legs to reach (that is the bob), the arms swing against the legs and the body leans in a little.
  // A pure function of t, like the rest of the rig; P is the pose without the walk (rig.at(track, t)).
  var GAIT = { stride: 0.62, step_min: 0.3, step_max: 0.62, start: 0.18, lift: 0.1, crouch: 0.012, reach: 0.995,
    arm: 20, elbow: 10, lean: 3, ramp: 0.2 };
  // A walk with an attitude (decision 0038, principle 8): a walk's `mood` changes the gait (stride and cadence in leg
  // lengths and seconds, arm swing and elbow bend in degrees, lift and crouch in leg lengths) and holds a posture
  // over it, faded in and out with the walk: crunch / shrug / head_nod as in a pose (px), arm_fwd and elbow_fwd
  // (degrees forward on both arms: sneaking hands held up in front), `hand` (fists), `bounce` (a deeper dip on each
  // contact, leg lengths: a bouncy walk). `w.amount` (0-1+) scales the posture and the swing changes.
  var MOODS = {
    angry:  { stride: 0.56, step_max: 0.44, arm: 32, elbow: 40, lean: 12, crouch: 0.018, crunch: 4, shrug: 8, head_nod: 5,
              hand: "fist" },
    scared: { stride: 0.36, step_min: 0.2, step_max: 0.34, arm: 6, elbow: 60, lean: 7, lift: 0.06, crunch: 16, shrug: 14,
              head_nod: 10, arm_fwd: 14 },
    tired:  { stride: 0.5, step_min: 0.42, step_max: 0.82, arm: 6, elbow: 4, lean: 9, lift: 0.03, crouch: 0.025,
              crunch: 24, shrug: -8, head_nod: 15 },
    happy:  { stride: 0.66, arm: 28, elbow: 16, lean: 0, lift: 0.16, head_nod: -6, bounce: 0.05 },
    sneaky: { stride: 0.5, step_min: 0.36, step_max: 0.78, arm: 4, elbow: 6, lean: 14, lift: 0.22, crouch: 0.09, crunch: 8,
              head_nod: 6, arm_fwd: 40, elbow_fwd: 90 }
  };
  var MOOD_SWING = { stride: 1, step_min: 1, step_max: 1, arm: 1, elbow: 1, lean: 1, lift: 1, crouch: 1 };
  // the gait of a walk in a mood (GAIT when it has none), `amount` of the way from the plain walk
  function gaitOf(mood, amount) {
    var g = copy(GAIT), m = MOODS[mood], a = amount == null ? 1 : Math.max(0, +amount);
    if (!m) return g;
    for (var k in m) {
      if (typeof m[k] !== "number") g[k] = m[k];
      else if (MOOD_SWING[k]) g[k] = GAIT[k] + (m[k] - GAIT[k]) * a;
      else g[k] = m[k] * a;
    }
    return g;
  }
  // Progress of a walk: speeds up over the first GAIT.start of the time, steady, slows down over the last (a walk
  // keeps its pace; power1.inOut ran the middle step at twice the speed, a stride and a half long).
  function walkEase(p) {
    var r = GAIT.start, v = 1 / (1 - r);
    p = clamp(p, 0, 1);
    if (p < r) return v * p * p / (2 * r);
    if (p > 1 - r) return 1 - v * (1 - p) * (1 - p) / (2 * r);
    return v * (p - r / 2);
  }
  // How many steps a walk of `dist` drawing units in `dur` seconds takes on this rig.
  function walkSteps(rig, dist, dur, mood, amount) {
    var L = (rig.legs.l.thigh + rig.legs.l.shin + rig.legs.r.thigh + rig.legs.r.shin) / 2, G = gaitOf(mood, amount);
    var n = Math.max(1, Math.round(dist / (G.stride * L)));
    return Math.max(1, Math.min(Math.max(n, Math.ceil(dur / G.step_max)), Math.floor(dur / G.step_min)));
  }
  // The motion grammar of a walk (decision 0037), each part only when the walk asks for it (the kit does):
  //   antic, lean_back, dip   for `antic` s before the first step the body leans back `lean_back` degrees and sinks
  //                           `dip` leg lengths (the weight goes onto the back foot), then lets go over the first
  //                           `antic` s of the walk;
  //   contact                 each foot that lands squashes the body that much (area kept), hitting at full speed;
  //   lag                     the forearms swing 2 x lag behind the upper arms;
  //   follow, follow_head,    when it stops the body goes on: it leans `follow` degrees past and the head nods
  //   follow_dur              `follow_head` degrees (0.8 x follow when not given) 2 x lag after it, settling over
  //                           `follow_dur` s.
  function hit(u) { if (u <= 0) return 0; if (u < 0.04) return u / 0.04; var r = Math.max(0, 1 - (u - 0.04) / 0.16); return r * r; }
  // past and back: 0 at 0, a peak of 1 about a fifth of the way, a small swing back, still at 1
  var WAVE_PEAK = (function () { var m = 0; for (var i = 1; i < 200; i++) { var u = i / 200; m = Math.max(m, Math.sin(1.5 * Math.PI * u) * (1 - u) * (1 - u)); } return m; })();
  function settleWave(u) { return u <= 0 || u >= 1 ? 0 : Math.sin(1.5 * Math.PI * u) * (1 - u) * (1 - u) / WAVE_PEAK; }

  Rig.prototype.walk = function (P, w, t) {
    var rig = this.rig, t0 = +w.t || 0, dur = Math.max(0.05, +w.dur || 0), n = Math.max(1, Math.round(+w.steps || 1));
    var settle = w.settle == null ? 0.12 : Math.max(0.01, +w.settle), end = t0 + dur, D = +w.dist || 0;
    var fl = +w.follow || 0, fh = w.follow_head == null ? 0.8 * fl : +w.follow_head || 0;
    var pre = Math.max(0, +w.antic || 0), fol = fl || fh ? Math.max(0, +w.follow_dur || 0) : 0;
    if (!(D > 0) || rig.legless || t <= t0 - pre || t >= end + Math.max(settle, fol)) return P;
    var sd = dur / n, lead = w.lead === "l" ? "l" : "r", other = lead === "r" ? "l" : "r", Lm = 0;
    SIDES.forEach(function (k) { Lm += (rig.legs[k].thigh + rig.legs[k].shin) / 2; });
    var out = t > t0 && t < end + settle ? this._gait(P, w, t, t0, dur, n, sd, settle, end, D, Lm, lead, other) : copy(P);
    if (pre > 0) {
      var wu = smooth(t0 - pre, t0, t) * (1 - smooth(t0, t0 + pre, t));
      out.lean -= (+w.lean_back || 0) * wu;
      out.body_y += (+w.dip || 0) * Lm * wu;
    }
    if (+w.contact > 0) {
      var c = hit(t - (end + settle));                                   // the trailing foot closing up
      for (var i = 0; i < n; i++) c = Math.max(c, hit(t - (t0 + (i + 1) * sd)));
      out.squash += +w.contact * c;
    }
    if (fol > 0 && t > end) {
      var u = (t - end) / fol, ul = 2 * Math.max(0, +w.lag || 0) / fol;
      out.lean += fl * settleWave(u);
      out.head_tilt += fh * settleWave(u - ul);
    }
    return out;
  };
  // The gait itself between the first step and the trailing foot closing up (see walk()).
  Rig.prototype._gait = function (P, w, t, t0, dur, n, sd, settle, end, D, Lm, lead, other) {
    var rig = this.rig, out = copy(P), GAIT = gaitOf(w.mood, w.amount);
    var S = function (i) { return D * walkEase(i / n); };                 // where the pelvis is when step i starts
    var land = function (i) { return (S(i + 1) + S(i + 2)) / 2; };        // where step i's foot lands
    var legOf = function (i) { return i % 2 === 0 ? lead : other; };
    function swing(pos, k, from, to, v) {
      var lift = GAIT.lift * Lm * Math.min(1, Math.abs(to - from) / (2 * GAIT.stride * Lm));
      pos[k] = { x: lerp(from, to, smooth(0, 1, v)), y: -lift * Math.sin(Math.PI * clamp(v, 0, 1)) };
    }
    function feet(tt) {                                                  // the feet and the pelvis at time tt
      var plant = { l: 0, r: 0 }, pos = {}, i, j;
      if (tt < end) {
        i = Math.max(0, Math.min(n - 1, Math.floor((tt - t0) / sd)));
        for (j = 0; j < i; j++) plant[legOf(j)] = land(j);
        SIDES.forEach(function (k) { pos[k] = { x: plant[k], y: 0 }; });
        swing(pos, legOf(i), plant[legOf(i)], land(i), (tt - t0 - i * sd) / sd);
      } else {                                                           // arrived: the trailing foot closes up
        for (j = 0; j < n; j++) plant[legOf(j)] = land(j);
        SIDES.forEach(function (k) { pos[k] = { x: plant[k], y: 0 }; });
        SIDES.forEach(function (k) { if (D - plant[k] > 0.5) swing(pos, k, plant[k], D, (tt - end) / settle); });
      }
      return { pos: pos, s: D * walkEase((tt - t0) / dur) };
    }
    var F = feet(t), pos = F.pos, s = F.s, lagF = 2 * Math.max(0, +w.lag || 0), FL = lagF > 0 ? feet(t - lagF) : F;
    var env = smooth(t0, t0 + GAIT.ramp, t) * (1 - smooth(end + settle - GAIT.ramp, end + settle, t));
    var drop = GAIT.crouch * Lm * env;
    SIDES.forEach(function (k) {
      var Lg = rig.legs[k], fx = pos[k].x - s, fy = pos[k].y;
      out["plant_" + k] = true; out["foot_x_" + k] = fx; out["foot_y_" + k] = fy;
      var R = GAIT.reach * (Lg.thigh * out["len_thigh_" + k] + Lg.shin * out["len_shin_" + k]);
      var dx = (Lg.ankle[0] - Lg.hip[0]) * out.hip_w + fx - out.body_x, dy = Lg.ankle[1] + fy - Lg.hip[1];
      drop = Math.max(drop, dy - Math.sqrt(Math.max(0, R * R - dx * dx)));
    });
    if (GAIT.bounce > 0 && t < end) {           // a bouncy walk sinks deeper into every contact, knees bending
      var u = ((t - t0) % sd) / sd;
      drop += GAIT.bounce * Lm * Math.pow(Math.cos(Math.PI * u), 2) * env;
    }
    out.body_y = Math.max(P.body_y, drop);
    out.lean = P.lean + GAIT.lean * env;
    ["crunch", "shrug", "head_nod"].forEach(function (c) { if (GAIT[c]) out[c] = P[c] + GAIT[c] * env; });
    var half = GAIT.stride * Lm / 2;
    SIDES.forEach(function (k) {
      var fwd = -clamp((pos[k].x - s) / half, -1.4, 1.4);                 // an arm goes forward as its leg goes back
      var fwdL = -clamp((FL.pos[k].x - FL.s) / half, -1.4, 1.4);         // ... and the forearm comes after it
      var sg = k === "r" ? 1 : -1;                                        // + is forward on the right arm, - on the left
      out["shoulder_" + k] = P["shoulder_" + k] + sg * (GAIT.arm * fwd + (GAIT.arm_fwd || 0)) * env;
      out["elbow_" + k] = P["elbow_" + k] + sg * (GAIT.elbow * (0.6 + 0.4 * Math.max(0, fwdL)) + (GAIT.elbow_fwd || 0)) * env;
      if (GAIT.hand && !P["held_" + k] && env > 0.5) out["hand_" + k] = GAIT.hand;
    });
    return out;
  };

  // ------------------------------------------------------------------ drawing: SVG text (headless) and DOM (browser)
  function prefixIds(markup, p) {
    return p && markup ? markup.replace(/\bid="/g, 'id="' + p).replace(/url\(#/g, "url(#" + p).replace(/href="#/g, 'href="#' + p) : (markup || "");
  }
  function strokeOf(L) { return L.stroke ? ' stroke="' + L.stroke.color + '" stroke-width="' + L.stroke.width + '" stroke-linejoin="round"' : ""; }
  function handShape(hands, shape) { return hands[shape] ? shape : "rest"; }

  Rig.prototype._armMarkup = function (k) {
    var rig = this.rig, p = this.prefix, A = rig.arms[k], a = this.state.arms[k], hands = rig.parts.hands[k], back = "", front = "";
    var use = handShape(hands, a.shape), limb;
    SHAPES.forEach(function (n) {
      if (!hands[n]) return;
      var on = n === use ? "inline" : "none";
      back += '<g data-shape="' + n + '" display="' + on + '">' + prefixIds(hands[n].back, p) + "</g>";
      if (hands[n].front) front += '<g data-shape="' + n + '" display="' + on + '">' + prefixIds(hands[n].front, p) + "</g>";
    });
    if (A.runs) {
      limb = '<path id="' + p + "arm-" + k + '-upper" d="' + a.upper + '" fill="' + A.runs[0].color + '"' + strokeOf(A) + "/>";
      a.fills.forEach(function (d, i) { limb += '<path id="' + p + "arm-" + k + "-run" + (i + 1) + '" d="' + d + '" fill="' + A.runs[i + 1].color + '"/>'; });
    } else {
      limb = '<path id="' + p + "arm-" + k + '-upper" d="' + a.upper + '" fill="' + A.colors.upper + '"/>' +
        '<g id="' + p + "arm-" + k + '-cuff" transform="' + a.cuff + '"><ellipse rx="' + A.cuff.rx + '" ry="' + A.cuff.ry + '" fill="' + A.colors.cuff + '"/></g>' +
        '<path id="' + p + "arm-" + k + '-fore" d="' + a.fore + '" fill="' + A.colors.fore + '"/>';
    }
    return '<g id="' + p + "arm-" + k + '">' + limb +
      (rig.watch === k ? '<g id="' + p + 'watch" transform="' + a.watchT + '">' + prefixIds(rig.parts.watch, p) + "</g>" : "") +
      '<g id="' + p + "hand-" + k + '" transform="' + a.handT + '">' +
      '<g id="' + p + "hand-" + k + '-back">' + back + "</g>" +
      '<g id="' + p + "hand-" + k + '-held">' + (this.held[a.held] || "") + "</g>" +
      '<g id="' + p + "hand-" + k + '-front">' + front + "</g></g></g>";
  };
  Rig.prototype._legMarkup = function (k) {
    var rig = this.rig, p = this.prefix, L = rig.legs[k], g = this.state.legs[k], more = "";
    if (L.runs) g.fills.forEach(function (d, i) { more += '<path id="' + p + "leg-" + k + "-run" + (i + 1) + '" d="' + d + '" fill="' + L.runs[i + 1].color + '"/>'; });
    return '<g id="' + p + "leg-" + k + '">' +
      '<path id="' + p + "leg-" + k + '-hose" d="' + g.path + '" fill="' + (L.runs ? L.runs[0].color : L.color) + '"' + strokeOf(L) + "/>" + more +
      '<g id="' + p + "leg-" + k + '-cap" transform="' + g.capT + '" opacity="' + g.capOp + '"><ellipse rx="' + g.capR[0] + '" ry="' + g.capR[1] + '" fill="' + L.knee_tint + '"/></g>' +
      '<g id="' + p + "foot-" + k + '" transform="' + g.footT + '" display="' + (g.hide ? "none" : "inline") + '">' + prefixIds(rig.parts.feet[k], p) + "</g></g>";
  };
  function slotOf(list, layer) { return list.indexOf(layer) < 0 ? list[list.length > 2 ? 1 : 0] : layer; }
  // the frame a floppy part hangs in: the pelvis's (a tail, a skirt's end) or the chest's (a dupatta, a strap)
  function dragM(st, d) { return d.frame === "pelvis" ? st.Mp : d.frame === "head" ? st.Mh : st.Mc; }

  // The whole character as SVG markup (a <g>). opts.face = {mouth: closed|half|open, brows: px, eyes: scale} is for stills.
  Rig.prototype.markup = function (opts) {
    opts = opts || {};
    var rig = this.rig, st = this.state, p = this.prefix, self = this, sh = rig.shadow, P = rig.parts;
    var slots = { "arm-back": "", "arm-mid": "", "arm-top": "", "leg-back": "", "leg-front": "" };
    SIDES.forEach(function (k) {
      if (!rig.legless) slots["leg-" + slotOf(LEG_LAYERS, st.legs[k].layer)] += self._legMarkup(k);
      slots["arm-" + slotOf(ARM_LAYERS, st.arms[k].layer)] += self._armMarkup(k);
    });
    function extra(id, markup, m) {              // a part only converted rigs have
      return markup ? '<g id="' + p + id + '"' + (m ? ' transform="' + mstr(m) + '"' : "") + ">" + prefixIds(markup, p) + "</g>" : "";
    }
    // floppy parts the converter took out of the torso (decision 0040): each drawn whole in its bone's frame (chest or
    // pelvis) at its place in the drawing order; the kit swings what is inside (its [data-drag] group)
    function drag(layer) {
      var out = "";
      (P.drag || []).forEach(function (d, i) {
        if ((d.layer || "torso") !== layer) return;
        out += '<g id="' + p + "drag-" + i + '" transform="' + mstr(dragM(st, d)) + '">' + prefixIds(d.markup, p) + "</g>";
      });
      return out;
    }
    var head = prefixIds(P.head, p), f = opts.face;
    if (f) {
      ["closed", "half", "open"].forEach(function (m) {
        head = head.replace(new RegExp('<g id="' + p + "mouth-" + m + '"( opacity="[^"]*")?'), '<g id="' + p + "mouth-" + m + '" opacity="' + ((f.mouth || "closed") === m ? 1 : 0) + '"');
      });
      if (f.brows) head = head.replace('<g id="' + p + 'brows"', '<g id="' + p + 'brows" transform="translate(0 ' + f.brows + ')"');
      if (f.eyes && rig.head && rig.head.eyes) {
        var e = rig.head.eyes;
        head = head.replace('<g id="' + p + 'eyes"', '<g id="' + p + 'eyes" transform="translate(' + e[0] + " " + e[1] + ") scale(" + f.eyes + ") translate(" + (-e[0]) + " " + (-e[1]) + ')"');
      }
    }
    head = head.replace('<g id="' + p + 'face"', '<g id="' + p + 'face" transform="' + mstr(st.face || mT(0, 0.6 * this.cur.head_nod)) + '"');
    function slot(n) { return '<g id="' + p + "slot-" + n + '">' + slots[n] + "</g>"; }
    return '<g id="' + p + (opts.bodyId || this.bodyId || "rig") + '">' +
      (P.defs ? "<defs>" + prefixIds(P.defs, p) + "</defs>" : "") +
      '<ellipse id="' + p + 'shadow" cx="' + st.shadow.cx + '" cy="' + sh.cy + '" rx="' + st.shadow.rx + '" ry="' + sh.ry + '" fill="' + sh.fill + '"/>' +
      '<g id="' + p + 'root" transform="' + mstr(st.rootM) + '">' +
      extra("under", P.under) + drag("under") +
      slot("arm-back") +
      '<g id="' + p + 'seat" transform="' + mstr(st.Ms) + '">' + prefixIds(P.seat, p) + "</g>" +
      slot("leg-back") +
      '<g id="' + p + 'pelvis" transform="' + mstr(st.Mp) + '">' + prefixIds(P.pelvis, p) + "</g>" +
      '<g id="' + p + 'chest" transform="' + mstr(st.Mc) + '">' + prefixIds(P.chest, p) + "</g>" + drag("torso") +
      slot("leg-front") + slot("arm-mid") +
      extra("pelvis-over", P.pelvis_over, st.Mp) + extra("chest-over", P.chest_over, st.Mc) + drag("over") +
      '<g id="' + p + 'head-wrap" transform="' + mstr(st.Mh) + '">' + head + "</g>" +
      extra("top", P.top) + drag("top") +
      slot("arm-top") +
      "</g></g>";
  };
  Rig.prototype.svg = function (opts) {
    var vb = this.rig.viewbox;
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + vb[0] + " " + vb[1] + '">' + this.markup(opts) + "</svg>";
  };

  // Browser: build the character once inside `el` (an <svg> or <g>), then every draw() only rewrites attributes.
  Rig.prototype.mount = function (el, opts) {
    opts = opts || {};
    this.prefix = opts.prefix || "";
    this.bodyId = opts.bodyId || "rig";
    if (opts.held) this.held = opts.held;
    this.draw();
    el.innerHTML = this.markup();
    var p = this.prefix, q = function (id) { return el.querySelector("#" + p + id); }, d = { el: q(this.bodyId), last: {}, n: {} };
    ["shadow", "root", "seat", "pelvis", "chest", "head-wrap", "face", "watch", "slot-arm-back", "slot-arm-mid", "slot-arm-top", "slot-leg-back", "slot-leg-front",
      "pelvis-over", "chest-over"].forEach(function (id) { d.n[id] = q(id); });
    var rg = this.rig;
    ((rg.parts && rg.parts.drag) || []).forEach(function (dp, i) { d.n["drag-" + i] = q("drag-" + i); });
    SIDES.forEach(function (k) {
      ((rg.arms[k].runs || []).slice(1)).forEach(function (r, i) { d.n["arm-" + k + "-run" + (i + 1)] = q("arm-" + k + "-run" + (i + 1)); });
      ((rg.legs[k].runs || []).slice(1)).forEach(function (r, i) { d.n["leg-" + k + "-run" + (i + 1)] = q("leg-" + k + "-run" + (i + 1)); });
    });
    SIDES.forEach(function (k) {
      ["arm-" + k, "arm-" + k + "-upper", "arm-" + k + "-cuff", "arm-" + k + "-fore", "hand-" + k, "hand-" + k + "-back", "hand-" + k + "-held",
        "hand-" + k + "-front", "leg-" + k, "leg-" + k + "-hose", "leg-" + k + "-cap", "foot-" + k].forEach(function (id) { d.n[id] = q(id); });
    });
    this.dom = d;
    this._apply();
    return this;
  };
  Rig.prototype._apply = function () {
    var d = this.dom, st = this.state, self = this;
    function A(id, attr, v) {
      var key = id + "|" + attr; v = String(v);
      if (d.last[key] === v || !d.n[id]) return;
      d.last[key] = v; d.n[id].setAttribute(attr, v);
    }
    function place(id, slot) {
      var key = id + "|slot";
      if (d.last[key] === slot || !d.n[id]) return;
      d.last[key] = slot; d.n["slot-" + slot].appendChild(d.n[id]);
    }
    A("shadow", "cx", st.shadow.cx); A("shadow", "rx", st.shadow.rx);
    A("root", "transform", mstr(st.rootM)); A("seat", "transform", mstr(st.Ms)); A("pelvis", "transform", mstr(st.Mp));
    A("chest", "transform", mstr(st.Mc)); A("head-wrap", "transform", mstr(st.Mh)); A("face", "transform", mstr(mT(0, 0.6 * this.cur.head_nod)));
    A("pelvis-over", "transform", mstr(st.Mp)); A("chest-over", "transform", mstr(st.Mc));
    ((self.rig.parts && self.rig.parts.drag) || []).forEach(function (dp, i) { A("drag-" + i, "transform", mstr(dragM(st, dp))); });
    SIDES.forEach(function (k) {
      var a = st.arms[k], g = st.legs[k];
      A("arm-" + k + "-upper", "d", a.upper);
      if (a.fills) a.fills.forEach(function (fd, i) { A("arm-" + k + "-run" + (i + 1), "d", fd); });
      else { A("arm-" + k + "-cuff", "transform", a.cuff); A("arm-" + k + "-fore", "d", a.fore); }
      if (self.rig.watch === k) A("watch", "transform", a.watchT);
      A("hand-" + k, "transform", a.handT);
      var sk = "hand-" + k + "|shape", use = handShape(self.rig.parts.hands[k], a.shape);
      if (d.last[sk] !== use) {
        d.last[sk] = use;
        ["back", "front"].forEach(function (z) {
          var kids = d.n["hand-" + k + "-" + z].children;
          for (var i = 0; i < kids.length; i++) kids[i].setAttribute("display", kids[i].getAttribute("data-shape") === use ? "inline" : "none");
        });
      }
      var hk = "hand-" + k + "|held";
      if (d.last[hk] !== a.held) { d.last[hk] = a.held; d.n["hand-" + k + "-held"].innerHTML = self.held[a.held] || ""; }
      place("arm-" + k, "arm-" + slotOf(ARM_LAYERS, a.layer));
      if (g.drawn) return;                                   // arms-only rig: no leg to redraw
      A("leg-" + k + "-hose", "d", g.path); A("leg-" + k + "-cap", "transform", g.capT); A("leg-" + k + "-cap", "opacity", g.capOp);
      if (g.fills) g.fills.forEach(function (fd, i) { A("leg-" + k + "-run" + (i + 1), "d", fd); });
      A("foot-" + k, "transform", g.footT); A("foot-" + k, "display", g.hide ? "none" : "inline");
      place("leg-" + k, "leg-" + slotOf(LEG_LAYERS, g.layer));
    });
  };

  return {
    create: function (rig, poses) { return new Rig(rig, poses); },
    EASE: EASE, ik2: ik2, range: range, channels: NUMS, GAIT: GAIT, MOODS: MOODS, gaitOf: gaitOf, walkEase: walkEase, walkSteps: walkSteps,
    backC: backC, inOutBack: inOutBack, tipOf: tipOf, easeOf: easeOf, settleWave: settleWave,
    // Front-facing pose seen in a mirror: sides swap, sideways numbers change sign.
    mirror: function (pose) {
      var out = {}, neg = { lean: 1, spine: 1, head_tilt: 1, body_x: 1, foot_x_l: 1, foot_x_r: 1 };
      for (var k in pose) {
        var m = /^(.*)_([lr])$/.exec(k), v = pose[k];
        out[m ? m[1] + "_" + (m[2] === "l" ? "r" : "l") : k] = neg[k] && typeof v === "number" ? -v : v;
      }
      return out;
    },
    // A walking pose (facing left / right) with the other foot leading: sides swap, and because "+" means outward
    // (forward for one leg, backward for the other) the swing angles change sign.
    swapLead: function (pose) {
      var out = {}, neg = { shoulder: 1, elbow: 1, wrist: 1, hip: 1, knee: 1 };
      for (var k in pose) {
        var m = /^(.*)_([lr])$/.exec(k), v = pose[k];
        out[m ? m[1] + "_" + (m[2] === "l" ? "r" : "l") : k] = m && neg[m[1]] && typeof v === "number" ? -v : v;
      }
      return out;
    }
  };
});
