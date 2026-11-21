/*
 * hose.js: rubber-hose rig runtime (prototype, experiments/rig). Plain JavaScript, no dependencies.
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
 *   squash             + shorter and wider, - taller and thinner, around the ground point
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
    shoulder: [0, -60, 190], elbow: [0, -150, 150], wrist: [0, -80, 80],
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
  function hosePath(pts, width) {
    var n = pts.length, L = [], R = [], i;
    for (i = 0; i < n; i++) {
      var a = pts[Math.max(0, i - 1)], b = pts[Math.min(n - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], len = hyp(dx, dy);
      if (len < 1e-6) { dx = 0; dy = 1; len = 1; }
      var nx = -dy / len, ny = dx / len, r = width(pts[i][2]) / 2;
      L.push([pts[i][0] + nx * r, pts[i][1] + ny * r]); R.push([pts[i][0] - nx * r, pts[i][1] - ny * r]);
    }
    L = unloop(L); R = unloop(R);
    var r0 = n2(width(pts[0][2]) / 2), rn = n2(width(pts[n - 1][2]) / 2), d = "M" + n2(L[0][0]) + "," + n2(L[0][1]);
    for (i = 1; i < L.length; i++) d += "L" + n2(L[i][0]) + "," + n2(L[i][1]);
    d += "A" + rn + "," + rn + " 0 0,0 " + n2(R[R.length - 1][0]) + "," + n2(R[R.length - 1][1]);
    for (i = R.length - 2; i >= 0; i--) d += "L" + n2(R[i][0]) + "," + n2(R[i][1]);
    return d + "A" + r0 + "," + r0 + " 0 0,0 " + n2(L[0][0]) + "," + n2(L[0][1]) + "Z";
  }

  // ------------------------------------------------------------------ pose -> skeleton -> drawing instructions
  function flipOf(P, k) {                 // which way a shoe points: 1 = as drawn (outwards), -1 = mirrored
    if (P["_flip_" + k] != null) return P["_flip_" + k];
    if (P.facing === "front") return 1;
    return (P.facing === "right") === (k === "r") ? 1 : -1;
  }
  function bendOf(P, k) {                 // which way a planted leg's knee goes
    if (P["_bend_" + k] != null) return P["_bend_" + k];
    return P.facing === "front" ? SGN[k] : (P.facing === "right" ? -1 : 1);
  }

  function solve(rig, P, report, bonesOnly) {
    var st = { report: report, arms: {}, legs: {}, pts: {} };
    var G = rig.ground, P0 = rig.pelvis, W0 = rig.waist, N0 = rig.neck, soft = rig.softness;   // {arm, leg}: how much of each bone the bend may round off
    var q = 1 - P.squash;
    var sqx = P0[0] + P.body_x;
    st.rootM = mS(1 / Math.sqrt(q), q, sqx, G[1]);
    var Mp = mul(mT(P.body_x, P.body_y), mR(P.lean, P0[0], P0[1]));
    var Mc = mul(mul(Mp, mT(0, P.crunch)), mR(P.spine, W0[0], W0[1]));
    var Mh = mul(mul(Mc, mT(0, P.head_nod + 0.3 * P.shrug)), mR(P.head_tilt, N0[0], N0[1]));
    var chestA = P.lean + P.spine;
    st.Mp = Mp; st.Mc = Mc; st.Mh = Mh; st.chestA = chestA;
    st.Ms = mul(Mp, mS(P.hip_w, 1, P0[0], P0[1]));          // the seat of the trousers narrows with the hips
    st.pts.pelvis = ap(Mp, P0); st.pts.chest = ap(Mc, [W0[0], (W0[1] + N0[1]) / 2]); st.pts.neck = ap(Mc, N0);
    var hd = rig.head || {};
    ["head", "head_top", "ear_l", "ear_r", "chin"].forEach(function (n) { if (hd[n]) st.pts[n] = ap(Mh, hd[n]); });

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

      // ---- leg: planted feet are solved backwards from the floor, lifted legs go forward from the angles
      var Lg = rig.legs[k], H = ap(Mp, [P0[0] + (Lg.hip[0] - P0[0]) * P.hip_w, Lg.hip[1]]);
      var l1 = Lg.thigh * P["len_thigh_" + k], l2 = Lg.shin * P["len_shin_" + k];
      var flip = flipOf(P, k), fs = flip < 0 ? -1 : 1, g1, g2, K, An, gf;
      var leg = { H: H, layer: P["layer_leg_" + k], hide: P["foot_" + k] === "hide", planted: !!P["plant_" + k] };
      if (P["plant_" + k]) {
        var Tg = [P0[0] + (Lg.ankle[0] - P0[0]) * P.hip_w + P["foot_x_" + k], Lg.ankle[1] + P["foot_y_" + k]];
        Tg[0] = sqx + (Tg[0] - sqx) * Math.sqrt(q);            // squash widens the body: aim narrower so the foot stays put
        // Seen from the front, a knee that bends points at the viewer: the leg just gets shorter. So a planted leg
        // that has to fold takes it up mostly by foreshortening both bones; `splay` (0..1) is the share that shows as
        // knees going out sideways (1 = frog squat). Walking sideways the knee bend is fully visible.
        var room = hyp(Tg[0] - H[0], Tg[1] - H[1]) / (l1 + l2), splay = P.facing === "front" ? P["splay_" + k] : 1;
        var fore = room < 1 ? lerp(Math.max(room, 0.25), 1, splay) : 1;
        l1 *= fore; l2 *= fore; leg.fore = fore;
        var sol = ik2(H, Tg, l1, l2, bendOf(P, k) >= 0 ? 1 : -1, 1.05, 0);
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
    if (bonesOnly) return st;

    SIDES.forEach(function (k) {
      var A = rig.arms[k], arm = st.arms[k], w = A.width;
      var line = centreline(arm.S, arm.E, arm.W, soft.arm);
      arm.upper = hosePath(part(line, 0, A.sleeve_u), function (u) { return lerp(w[0], w[1], clamp(u, 0, 1)); });
      arm.fore = hosePath(part(line, A.fore_u, 2), function (u) { return lerp(w[2], w[3], clamp(u - 1, 0, 1)); });
      var c0 = pointAt(line, 0.96), c1 = pointAt(line, 1.04), c = pointAt(line, 1);
      arm.cuff = "translate(" + n2(c[0]) + " " + n2(c[1]) + ") rotate(" + n2(phiOf(c1[0] - c0[0], c1[1] - c0[1])) + ")";
      arm.watchT = "translate(" + n2(arm.W[0]) + " " + n2(arm.W[1]) + ") rotate(" + n2(arm.f2) + ")";
      arm.handT = "translate(" + n2(arm.W[0]) + " " + n2(arm.W[1]) + ") rotate(" + n2(arm.f3) + ") scale(" + n2(arm.turn) + " 1)";

      var Lg = rig.legs[k], leg = st.legs[k], lw = Lg.width, P_t = P["len_thigh_" + k] * (leg.fore || 1), P_s = P["len_shin_" + k] * (leg.fore || 1);
      var fat = 1 + 0.2 * (1 - Math.min(P_t, P_s));          // a limb that points at you looks thicker
      var ll = centreline(leg.H, leg.K, leg.A, soft.leg);
      leg.path = hosePath(ll, function (u) { return u <= 1 ? lerp(lw[0] * fat, lw[1] * fat, u) : lerp(lw[1] * fat, lw[2], u - 1); });
      leg.footT = "translate(" + n2(leg.A[0]) + " " + n2(leg.A[1]) + ") rotate(" + n2(leg.gf) + ") scale(" + n2(leg.flip) + " 1)";
      leg.capOp = n2(1 - smooth(0.5, 0.85, P_t));             // knee-cap highlight when the thigh points at the viewer
      var kc = along(leg.K, leg.g1, -6);
      leg.capT = "translate(" + n2(kc[0]) + " " + n2(kc[1]) + ")";
      leg.capR = [n2(lw[1] * fat * 0.42), n2(lw[1] * 0.17)];
    });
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
      if (!r) return;
      var st = solve(self.rig, limit(copy(out), []), [], true);
      var t = typeof r[0] === "string" ? [st.pts[r[0]][0] + (r[1] || 0), st.pts[r[0]][1] + (r[2] || 0)] : [r[0], r[1]];
      var res = armIK(self.rig, out, st, s, t, src["elbow_side_" + s]);
      out["shoulder_" + s] = res.shoulder; out["elbow_" + s] = res.elbow; out["stretch_" + s] = res.stretch;
    });
    return out;
  };
  function copy(o) { var c = {}; for (var k in o) c[k] = o[k]; return c; }

  // Hand to a point. Both elbow sides are tried; the winner is the one inside the joint limits whose elbow sits further
  // out from the body and lower (how a real arm hangs), unless `side` says "out", "in", "up" or "down".
  function armIK(rig, P, st, k, t, side) {
    var A = rig.arms[k], s = SGN[k], S = st.pts["shoulder_" + k], chestA = st.chestA;
    var L1 = A.upper * P["len_upper_" + k], L2 = A.fore * P["len_fore_" + k], w = P["wrist_" + k] * D2R;
    var Le = Math.sqrt(L2 * L2 + A.palm * A.palm + 2 * L2 * A.palm * Math.cos(w));      // forearm + palm as one bone
    var delta = Math.atan2(A.palm * Math.sin(w), L2 + A.palm * Math.cos(w)) * R2D;
    var cands = [1, -1].map(function (bend) {
      var sol = ik2(S, t, L1, Le, bend, 1.08, 0.03);
      var sh = wrap(s * (sol.f1 - chestA) - 10) + 10;                                     // keep it in (-170, 190]
      var el = wrap(s * (sol.f2 - sol.f1) - delta);
      var tmp = {}; tmp["shoulder_" + k] = sh;
      var er = range(tmp, "elbow_" + k), sr = PER_SIDE.shoulder;
      var ok = sh >= sr[1] && sh <= sr[2] && el >= er[0] && el <= er[1];
      var out = -s * (sol.J[0] - S[0]), down = sol.J[1] - (S[1] + t[1]) / 2;
      return { shoulder: sh, elbow: el, stretch: sol.stretch, reached: sol.reached, gap: sol.gap, ok: ok, J: sol.J,
        out: out, down: down, score: out + 0.5 * down };
    });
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
    var P = limit(copy(this.cur), []), st = solve(this.rig, P, [], true);
    var t = ap(inv(st.rootM), [x, y]);
    var res = armIK(this.rig, P, st, side, t, opts.elbow);
    this.cur["shoulder_" + side] = res.shoulder; this.cur["elbow_" + side] = res.elbow; this.cur["stretch_" + side] = res.stretch;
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
  Rig.prototype.mix = function (a, b, t) {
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
      var base = split(ch)[0];
      if (ANGLE[base]) { var def = PER_SIDE[base] || BASE[base]; out[ch] = lerpAngle(A[ch], B[ch], t, def[1], def[2]); }
      else out[ch] = lerp(A[ch], B[ch], t);
    }
    // A big swing of the upper arm with a straight elbow looks like a windmill. Real arms fold on the way, so the
    // hand travels close to the body: add a fold that peaks half-way and is gone at both ends.
    var tc = clamp(t, 0, 1);
    SIDES.forEach(function (k) {
      var travel = Math.abs(B["shoulder_" + k] - A["shoulder_" + k]);
      if (travel <= 50) return;
      var e0 = A["elbow_" + k], e1 = B["elbow_" + k], way = (Math.abs(e1) >= Math.abs(e0) ? e1 : e0) >= 0 ? 1 : -1;
      var e = out["elbow_" + k] + way * 55 * clamp((travel - 50) / 80, 0, 1) * Math.sin(Math.PI * tc);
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
      out["_flip_" + k] = lerp(flipOf(A, k), flipOf(B, k), clamp(t, 0, 1));
      out["_bend_" + k] = lerp(bendOf(A, k), bendOf(B, k), clamp(t, 0, 1)) >= 0 ? 1 : -1;
    });
    return out;
  };

  var EASE = {
    linear: function (p) { return p; },
    "in": function (p) { return p * p; },
    out: function (p) { return 1 - Math.pow(1 - p, 3); },
    inOut: function (p) { return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; },
    snap: function (p) { return 1 - Math.pow(1 - p, 4); },
    back: function (p) { var c = 1.6; return 1 + (c + 1) * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2); }   // overshoots, then settles
  };
  // The pose at time t of a list of keys [{t, pose, dur, ease}] (sorted; the first key is the starting pose).
  Rig.prototype.at = function (track, t) {
    var cur = this.full(track[0].pose);
    for (var i = 1; i < track.length; i++) {
      var k = track[i];
      if (t <= k.t) break;
      var p = k.dur > 0 ? (t - k.t) / k.dur : 1;
      cur = p >= 1 ? this.full(k.pose) : this.mix(cur, k.pose, (EASE[k.ease] || EASE.inOut)(p));
    }
    return cur;
  };
  Rig.prototype.play = function (track, t) { return this.set(this.at(track, t)); };

  // ------------------------------------------------------------------ drawing: SVG text (headless) and DOM (browser)
  function prefixIds(markup, p) { return p ? markup.replace(/\bid="/g, 'id="' + p) : markup; }

  Rig.prototype._armMarkup = function (k) {
    var rig = this.rig, p = this.prefix, A = rig.arms[k], a = this.state.arms[k], hands = rig.parts.hands[k], back = "", front = "";
    SHAPES.forEach(function (n) {
      var on = n === a.shape ? "inline" : "none";
      back += '<g data-shape="' + n + '" display="' + on + '">' + hands[n].back + "</g>";
      if (hands[n].front) front += '<g data-shape="' + n + '" display="' + on + '">' + hands[n].front + "</g>";
    });
    return '<g id="' + p + "arm-" + k + '">' +
      '<path id="' + p + "arm-" + k + '-upper" d="' + a.upper + '" fill="' + A.colors.upper + '"/>' +
      '<g id="' + p + "arm-" + k + '-cuff" transform="' + a.cuff + '"><ellipse rx="' + A.cuff.rx + '" ry="' + A.cuff.ry + '" fill="' + A.colors.cuff + '"/></g>' +
      '<path id="' + p + "arm-" + k + '-fore" d="' + a.fore + '" fill="' + A.colors.fore + '"/>' +
      (rig.watch === k ? '<g id="' + p + 'watch" transform="' + a.watchT + '">' + rig.parts.watch + "</g>" : "") +
      '<g id="' + p + "hand-" + k + '" transform="' + a.handT + '">' +
      '<g id="' + p + "hand-" + k + '-back">' + back + "</g>" +
      '<g id="' + p + "hand-" + k + '-held">' + (this.held[a.held] || "") + "</g>" +
      '<g id="' + p + "hand-" + k + '-front">' + front + "</g></g></g>";
  };
  Rig.prototype._legMarkup = function (k) {
    var rig = this.rig, p = this.prefix, L = rig.legs[k], g = this.state.legs[k];
    return '<g id="' + p + "leg-" + k + '">' +
      '<path id="' + p + "leg-" + k + '-hose" d="' + g.path + '" fill="' + L.color + '"/>' +
      '<g id="' + p + "leg-" + k + '-cap" transform="' + g.capT + '" opacity="' + g.capOp + '"><ellipse rx="' + g.capR[0] + '" ry="' + g.capR[1] + '" fill="' + L.knee_tint + '"/></g>' +
      '<g id="' + p + "foot-" + k + '" transform="' + g.footT + '" display="' + (g.hide ? "none" : "inline") + '">' + rig.parts.feet[k] + "</g></g>";
  };
  function slotOf(list, layer) { return list.indexOf(layer) < 0 ? list[list.length > 2 ? 1 : 0] : layer; }

  // The whole character as SVG markup (a <g>). opts.face = {mouth: closed|half|open, brows: px, eyes: scale} is for stills.
  Rig.prototype.markup = function (opts) {
    opts = opts || {};
    var rig = this.rig, st = this.state, p = this.prefix, self = this, sh = rig.shadow, P = rig.parts;
    var slots = { "arm-back": "", "arm-mid": "", "arm-top": "", "leg-back": "", "leg-front": "" };
    SIDES.forEach(function (k) {
      slots["leg-" + slotOf(LEG_LAYERS, st.legs[k].layer)] += self._legMarkup(k);
      slots["arm-" + slotOf(ARM_LAYERS, st.arms[k].layer)] += self._armMarkup(k);
    });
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
    return '<g id="' + p + 'rig">' +
      '<ellipse id="' + p + 'shadow" cx="' + st.shadow.cx + '" cy="' + sh.cy + '" rx="' + st.shadow.rx + '" ry="' + sh.ry + '" fill="' + sh.fill + '"/>' +
      '<g id="' + p + 'root" transform="' + mstr(st.rootM) + '">' +
      slot("arm-back") +
      '<g id="' + p + 'seat" transform="' + mstr(st.Ms) + '">' + P.seat + "</g>" +
      slot("leg-back") +
      '<g id="' + p + 'pelvis" transform="' + mstr(st.Mp) + '">' + P.pelvis + "</g>" +
      '<g id="' + p + 'chest" transform="' + mstr(st.Mc) + '">' + P.chest + "</g>" +
      slot("leg-front") + slot("arm-mid") +
      '<g id="' + p + 'head-wrap" transform="' + mstr(st.Mh) + '">' + head + "</g>" +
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
    if (opts.held) this.held = opts.held;
    this.draw();
    el.innerHTML = this.markup();
    var p = this.prefix, q = function (id) { return el.querySelector("#" + p + id); }, d = { el: q("rig"), last: {}, n: {} };
    ["shadow", "root", "seat", "pelvis", "chest", "head-wrap", "face", "watch", "slot-arm-back", "slot-arm-mid", "slot-arm-top", "slot-leg-back", "slot-leg-front"]
      .forEach(function (id) { d.n[id] = q(id); });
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
    SIDES.forEach(function (k) {
      var a = st.arms[k], g = st.legs[k];
      A("arm-" + k + "-upper", "d", a.upper); A("arm-" + k + "-cuff", "transform", a.cuff); A("arm-" + k + "-fore", "d", a.fore);
      if (self.rig.watch === k) A("watch", "transform", a.watchT);
      A("hand-" + k, "transform", a.handT);
      var sk = "hand-" + k + "|shape";
      if (d.last[sk] !== a.shape) {
        d.last[sk] = a.shape;
        ["back", "front"].forEach(function (z) {
          var kids = d.n["hand-" + k + "-" + z].children;
          for (var i = 0; i < kids.length; i++) kids[i].setAttribute("display", kids[i].getAttribute("data-shape") === a.shape ? "inline" : "none");
        });
      }
      var hk = "hand-" + k + "|held";
      if (d.last[hk] !== a.held) { d.last[hk] = a.held; d.n["hand-" + k + "-held"].innerHTML = self.held[a.held] || ""; }
      place("arm-" + k, "arm-" + slotOf(ARM_LAYERS, a.layer));
      A("leg-" + k + "-hose", "d", g.path); A("leg-" + k + "-cap", "transform", g.capT); A("leg-" + k + "-cap", "opacity", g.capOp);
      A("foot-" + k, "transform", g.footT); A("foot-" + k, "display", g.hide ? "none" : "inline");
      place("leg-" + k, "leg-" + slotOf(LEG_LAYERS, g.layer));
    });
  };

  return {
    create: function (rig, poses) { return new Rig(rig, poses); },
    EASE: EASE, ik2: ik2, range: range, channels: NUMS,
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
