/* The demo clip's choreography as data: pose keys over time, plus where the body stands on the floor.
 * Shared by the HyperFrames page (demo.py inlines it) and by Node (tools.js slide) so the foot-slide check tests
 * exactly what is rendered. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.RigDemo = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  return function (Hose, POSES, RIG) {
    var WC = POSES.walk_contact, WP = POSES.walk_pass, swap = Hose.swapLead;
    function plus(a, b) { var o = {}, k; for (k in a) o[k] = a[k]; for (k in b) o[k] = b[k]; return o; }
    // extra poses the walk and the jump need on top of the library (still only numbers)
    var contactR = WC, passR = WP, contactL = swap(WC);
    // The standing foot must stay where it is while the body moves on, so its numbers and the body's travel (d1..d6,
    // drawing units) are worked out together: stride = how far a foot lands ahead of the body's middle, w = how far
    // apart his feet stand in the drawing, n = the same once the hips are turned side-on for the walk.
    var stride = WC.foot_x_r, w = (RIG.legs.r.ankle[0] - RIG.legs.l.ankle[0]) / 2, n = w * WC.hip_w;
    var d2 = stride - (w - n), d1 = d2 / 2, d3 = d2 + stride, d4 = d3 + stride, d6 = d4 + stride + w - n, d5 = (d4 + d6) / 2;
    var startStep = plus(swap(WP), { foot_x_l: -(w - n) - d1 }), endStep = plus(swap(WP), { foot_x_l: stride + d4 - d5 });
    var crouch = { body_y: 24, squash: 0.09, splay_l: 0.3, splay_r: 0.3, head_nod: 6, shoulder_l: 24, elbow_l: -104, shoulder_r: 24, elbow_r: -104, hand_l: "fist", hand_r: "fist" };
    var air = plus(POSES.fist_pump, { plant_l: false, plant_r: false, body_y: -40, squash: -0.1,
      hip_l: 9, knee_l: 5, ankle_l: -24, hip_r: 9, knee_r: 5, ankle_r: -24 });
    var TRACK = [
      { t: 0, pose: "idle", label: "idle" },
      { t: 0.70, pose: "explain", dur: 0.32, ease: "back", label: "explain, open palm" },
      { t: 1.55, pose: "point", dur: 0.28, ease: "back", label: "point" },
      { t: 2.25, pose: "hands_on_head", dur: 0.2, ease: "snap", label: "hands on head" },
      { t: 3.00, pose: "slump", dur: 0.55, ease: "inOut", label: "slump" },
      { t: 3.80, pose: "phone", dur: 0.38, ease: "back", label: "phone to ear" },
      { t: 4.70, pose: "sit", dur: 0.40, ease: "in", label: "sits down" },
      { t: 5.20, pose: "typing", dur: 0.24, ease: "out", label: "types" },
      { t: 6.10, pose: "idle", dur: 0.36, ease: "back", label: "stands up" },
      { t: 6.55, pose: startStep, dur: 0.22, ease: "linear", label: "walks two steps" },
      { t: 6.77, pose: contactR, dur: 0.22, ease: "linear" },
      { t: 6.99, pose: passR, dur: 0.25, ease: "linear" },
      { t: 7.24, pose: contactL, dur: 0.25, ease: "linear" },
      { t: 7.49, pose: endStep, dur: 0.20, ease: "linear" },
      { t: 7.69, pose: "idle", dur: 0.20, ease: "linear" },
      { t: 7.95, pose: crouch, dur: 0.16, ease: "out", label: "fist pump" },
      { t: 8.11, pose: air, dur: 0.14, ease: "out" },
      { t: 8.25, pose: "fist_pump", dur: 0.14, ease: "in" }
    ];
    // Where the body is on the floor (drawing units from the start). Straight lines between the walk's keys, matched
    // to the planted foot's own numbers, so the standing foot stays on its spot.
    var XK = [[6.55, 0], [6.77, d1], [6.99, d2], [7.24, d3], [7.49, d4], [7.69, d5], [7.89, d6]];
    function xAt(t) {
      if (t <= XK[0][0]) return 0;
      for (var i = 1; i < XK.length; i++) if (t <= XK[i][0]) return XK[i - 1][1] + (XK[i][1] - XK[i - 1][1]) * (t - XK[i - 1][0]) / (XK[i][0] - XK[i - 1][0]);
      return XK[XK.length - 1][1];
    }
    return { D: 8.9, TRACK: TRACK, xAt: xAt };
  };
});
