/* Headless helpers for the rig prototype (Node, no dependencies). Run from the repo root:
 *   node experiments/rig/tools.js rest            the rig in its rest pose as SVG (-> arjun_rigged.svg)
 *   node experiments/rig/tools.js sheet [--bones] the contact sheet of every pose as one SVG
 *   node experiments/rig/tools.js pose <name>     one pose as SVG
 *   node experiments/rig/tools.js limits          what the joint limits and reach do with impossible asks
 *   node experiments/rig/tools.js bench           cost per frame
 *   node experiments/rig/tools.js angles          every pose as final joint angles (reaches solved)
 */
"use strict";
var fs = require("fs"), path = require("path");
var Hose = require("./hose.js");
var HERE = __dirname;
function load(n) { return JSON.parse(fs.readFileSync(path.join(HERE, n), "utf8")); }
var RIG = load("arjun_rig.json");
var POSES = fs.existsSync(path.join(HERE, "poses.json")) ? load("poses.json") : {};
var PROPS = fs.existsSync(path.join(HERE, "props.json")) ? load("props.json") : {};
var HELD = {};
Object.keys(PROPS).forEach(function (k) { if (PROPS[k].kind === "held") HELD[k] = PROPS[k].markup; });

function make(prefix) { var r = Hose.create(RIG, POSES); r.prefix = prefix || ""; r.held = HELD; return r; }
function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;"); }

function bones(rig) {
  var p = rig.state.pts, m = rig.state.rootM, o = "";
  function pt(n) { var q = p[n]; return [m[0] * q[0] + m[2] * q[1] + m[4], m[1] * q[0] + m[3] * q[1] + m[5]]; }
  [["shoulder", "elbow", "wrist", "hand"], ["hip", "knee", "foot"]].forEach(function (ch) {
    ["l", "r"].forEach(function (k) {
      var pts = ch.map(function (n) { return pt(n + "_" + k); });
      o += '<polyline points="' + pts.map(function (q) { return q[0].toFixed(1) + "," + q[1].toFixed(1); }).join(" ") + '" fill="none" stroke="#ff2d7a" stroke-width="2.5"/>';
      pts.forEach(function (q) { o += '<circle cx="' + q[0].toFixed(1) + '" cy="' + q[1].toFixed(1) + '" r="5" fill="#fff" stroke="#ff2d7a" stroke-width="2.5"/>'; });
    });
  });
  return o;
}

// One pose in a 600x900 cell: backdrop, things behind, the character, things in front.
function cell(name, opts) {
  opts = opts || {};
  var src = POSES[name], rig = make(opts.prefix || "");
  rig.pose(name);
  var behind = "", front = "";
  (src["with"] || []).forEach(function (w) {
    var mk = '<g transform="translate(' + (w.x || 0) + " " + (w.y || 0) + ')">' + PROPS[w.prop].markup + "</g>";
    if (w.layer === "front") front += mk; else behind += mk;
  });
  var out = behind + rig.markup({ face: src.face }) + front + (opts.bones ? bones(rig) : "");
  if (src.view_x) out = '<g transform="translate(' + src.view_x + ' 0)">' + out + "</g>";      // framing in the sheet only
  return { markup: out, report: rig.report, rig: rig };
}

function sheet(opts) {
  var names = opts.only || Object.keys(POSES), extra = opts.plain ? [] : ["drawn: standing", "drawn: sitting"];
  var cols = opts.cols || 6, s = opts.scale || 0.6, cw = 600 * s, ch = 900 * s, lab = 62, pad = 18, top = 96;
  var n = names.length + extra.length, rows = Math.ceil(n / cols);
  var W = pad + cols * (cw + pad), H = top + rows * (ch + lab + pad);
  var o = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + W + " " + H + '" width="' + W + '" height="' + H + '">';
  o += '<rect width="' + W + '" height="' + H + '" fill="#1f2a44"/>';
  o += '<text x="' + pad + '" y="60" font-family="ReelTitle, sans-serif" font-weight="800" font-size="40" fill="#f6efe0">' + esc(opts.title || "Arjun: rubber-hose rig, pose library") + "</text>";
  o += '<text x="' + (W - pad) + '" y="60" text-anchor="end" font-family="ReelGrotesk, sans-serif" font-size="24" fill="#cdd9de">' + esc(opts.sub || "every pose is numbers; the last two cells are his existing drawings") + "</text>";
  var notes = [];
  for (var i = 0; i < n; i++) {
    var x = pad + (i % cols) * (cw + pad), y = top + Math.floor(i / cols) * (ch + lab + pad), name, inner, group = "", warn = "";
    if (i < names.length) {
      name = names[i];
      var c = cell(name, { prefix: "p" + i + "-", bones: opts.bones });
      inner = c.markup; group = POSES[name].group || "";
      if (c.report.length) { warn = c.report.map(function (r) { return r.joint + " " + r.why; }).join("; "); notes.push(name + ": " + JSON.stringify(c.report)); }
    } else {
      name = extra[i - names.length];
      var file = name === "drawn: sitting" ? "arjun_sitting.svg" : "arjun.svg";
      var raw = fs.readFileSync(path.join(HERE, "../../library/cast/arjun", file), "utf8");
      inner = raw.replace(/^<svg[^>]*>/, "").replace(/<\/svg>\s*$/, "").replace(/\bid="/g, 'id="d' + i + "-");
      group = "LLM drawing";
    }
    o += '<g transform="translate(' + x + " " + y + ')">';
    o += '<clipPath id="clip' + i + '"><rect width="' + cw + '" height="' + ch + '" rx="16"/></clipPath>';
    o += '<g clip-path="url(#clip' + i + ')"><rect width="' + cw + '" height="' + ch + '" fill="#f6efe0"/><rect y="' + (881 * s) + '" width="' + cw + '" height="' + (ch - 881 * s) + '" fill="#e6dcc8"/>';
    o += '<g transform="scale(' + s + ')">' + inner + "</g></g>";
    o += '<text x="4" y="' + (ch + 34) + '" font-family="ReelTitle, sans-serif" font-weight="800" font-size="27" fill="#f6efe0">' + esc(name.replace(/_/g, " ")) + "</text>";
    o += '<text x="' + (cw - 4) + '" y="' + (ch + 33) + '" text-anchor="end" font-family="ReelGrotesk, sans-serif" font-size="19" fill="#f2b632">' + esc(group) + "</text>";
    if (warn) o += '<text x="4" y="' + (ch + 56) + '" font-family="ReelGrotesk, sans-serif" font-size="15" fill="#ff9d8a">' + esc(warn.slice(0, 60)) + "</text>";
    o += "</g>";
  }
  o += "</svg>";
  return { svg: o, width: W, height: H, notes: notes };
}

function arg(flag) { var i = process.argv.indexOf(flag); return i > 0 ? process.argv[i + 1] : null; }
var cmd = process.argv[2];

if (cmd === "rest") {
  process.stdout.write(make("").pose("idle").svg());
} else if (cmd === "pose") {
  var c1 = cell(process.argv[3], { bones: process.argv.indexOf("--bones") > 0 });
  process.stdout.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900"><rect width="600" height="900" fill="#f6efe0"/>' + c1.markup + "</svg>");
} else if (cmd === "sheet") {
  var only = arg("--only");
  var sh = sheet({ bones: process.argv.indexOf("--bones") > 0, only: only ? only.split(",") : null, cols: +(arg("--cols") || 6),
    title: arg("--title"), scale: +(arg("--scale") || 0.6), sub: arg("--sub"), plain: process.argv.indexOf("--plain") > 0 });
  process.stdout.write(sh.svg);
  process.stderr.write(JSON.stringify({ width: sh.width, height: sh.height, notes: sh.notes }) + "\n");
} else if (cmd === "angles") {
  var rg = make(""), out = {};
  Object.keys(POSES).forEach(function (n) {
    var P = rg.full(n), d = rg.defaults, o = {};
    Object.keys(P).forEach(function (k) { if (k[0] !== "_" && P[k] !== d[k]) o[k] = typeof P[k] === "number" ? Math.round(P[k] * 10) / 10 : P[k]; });
    out[n] = o;
  });
  process.stdout.write(JSON.stringify(out, null, 1) + "\n");
} else if (cmd === "limits") {
  var r = make(""), log = [];
  r.pose("idle").set({ elbow_r: 170, knee_l: -40, shoulder_l: 240, head_tilt: 60 });
  log.push({ ask: "elbow_r 170, knee_l -40 (backwards), shoulder_l 240, head_tilt 60", report: r.report });
  r.pose("idle").set({ shoulder_r: 150, elbow_r: -90 });
  log.push({ ask: "arm raised to 150 then folded backwards (elbow_r -90)", report: r.report });
  r.pose("idle");
  log.push({ ask: 'reach("r", 470, 300): inside reach', result: r.reach("r", 470, 300) });
  log.push({ ask: 'reach("r", 580, 330): just out of reach, stretches', result: r.reach("r", 580, 330) });
  log.push({ ask: 'reach("r", 900, 100): far out of reach, points at it', result: r.reach("r", 900, 100) });
  log.push({ ask: 'reach("l", 250, 420): too close to the shoulder', result: r.reach("l", 250, 420) });
  r.pose("idle").set({ body_y: 200 });
  log.push({ ask: "body_y 200 with planted feet (legs cannot fold that far unless the thighs foreshorten)", report: r.report });
  process.stdout.write(JSON.stringify(log, null, 1) + "\n");
} else if (cmd === "bench") {
  var b = make(""), names = Object.keys(POSES), N = 4000, t0 = process.hrtime.bigint(), chars = 0;
  for (var i = 0; i < N; i++) { b.blend(names[i % names.length], names[(i + 1) % names.length], (i % 30) / 30); }
  var t1 = process.hrtime.bigint();
  for (i = 0; i < N; i++) { b.blend(names[i % names.length], names[(i + 1) % names.length], (i % 30) / 30); chars += b.markup().length; }
  var t2 = process.hrtime.bigint();
  process.stdout.write(JSON.stringify({ frames: N, ms_per_frame_blend_and_solve: Number(t1 - t0) / 1e6 / N,
    ms_per_frame_with_full_svg_text: Number(t2 - t1) / 1e6 / N, svg_chars_per_frame: Math.round(chars / N) }) + "\n");
} else if (cmd === "slide") {
  // Does a planted foot stay on its spot, and does any frame of the clip hit a joint limit?
  var demo = require("./demo_track.js")(Hose, POSES, RIG), rr = make(""), fps = 30, prev = {}, walk = 0, elsewhere = 0, hits = [], frames = Math.round(demo.D * fps);
  for (var fi = 0; fi <= frames; fi++) {
    var tt = fi / fps;
    rr.set(rr.at(demo.TRACK, tt));
    rr.report.forEach(function (h) { hits.push({ t: tt.toFixed(2), joint: h.joint, why: h.why, asked: h.asked }); });
    ["l", "r"].forEach(function (k) {
      var g = rr.state.legs[k], a = rr.anchor("foot_" + k), now = { down: g.planted, x: demo.xAt(tt) + a[0], y: a[1] };
      if (now.down && prev[k] && prev[k].down) {
        var d = Math.max(Math.abs(now.x - prev[k].x), Math.abs(now.y - prev[k].y));
        if (tt > 6.55 && tt <= 7.9) walk = Math.max(walk, d); else elsewhere = Math.max(elsewhere, d);
      }
      prev[k] = now;
    });
  }
  process.stdout.write(JSON.stringify({ frames: frames + 1, planted_foot_move_per_frame_during_walk_units: Math.round(walk * 1000) / 1000,
    largest_planted_foot_move_per_frame_elsewhere_units: Math.round(elsewhere * 1000) / 1000, limit_hits: hits }, null, 1) + "\n");
} else {
  process.stderr.write("usage: node experiments/rig/tools.js rest | sheet [--bones] [--only a,b] | pose <name> | limits | bench | angles\n");
  process.exit(2);
}
