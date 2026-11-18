// kit_motion.js - deterministic GSAP motion helpers for the creative layer.
// Exposed as window.kitMotion(tl, k) -> helper object (kit.js sets k.m = window.kitMotion(tl, k)).
// Every tween sits at an ABSOLUTE time on the paused timeline and has explicit from values, so seeking is exact.
(function () {
  "use strict";

  function hashStr(s) {
    var h = 1779033703 ^ s.length;
    for (var i = 0; i < s.length; i++) { h = Math.imul(h ^ s.charCodeAt(i), 3432918353); h = (h << 13) | (h >>> 19); }
    return h >>> 0;
  }
  function mulberry32(a) {
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function r3(x) { return Math.round(x * 1000) / 1000; }

  window.kitMotion = function (tl, k) {
    var rng = mulberry32(hashStr(String(k && k.id || "motion"))); // reserved for any seeded variation
    void rng;

    // element, selector string, or array/NodeList of elements -> array of elements
    function one(t) {
      if (!t) return null;
      if (typeof t === "string") return k.el(t) || null;
      if (t.nodeType === 1) return t;
      if (t.length && t[0] && t[0].nodeType === 1) return t[0];
      return null;
    }
    function many(t) {
      var out = [], i;
      if (!t) return out;
      if (typeof t === "string") {
        var nl = k.all(t);
        for (i = 0; i < nl.length; i++) out.push(nl[i]);
      } else if (t.nodeType === 1) out.push(t);
      else if (t.length) for (i = 0; i < t.length; i++) if (t[i] && t[i].nodeType === 1) out.push(t[i]);
      return out;
    }
    function opts(o) { return o || {}; }
    function num(v, d) { return typeof v === "number" && isFinite(v) ? v : d; }

    // ---- say: kinetic words ------------------------------------------------
    function makeWord(doc, txt) {
      var s = doc.createElement("span");
      s.className = "w";
      s.style.display = "inline-block";
      s.style.whiteSpace = "nowrap";
      s.textContent = txt;
      return s;
    }
    function splitNode(el) {
      var doc = el.ownerDocument, kids = Array.prototype.slice.call(el.childNodes);
      for (var i = 0; i < kids.length; i++) {
        var n = kids[i];
        if (n.nodeType === 3) {
          var parts = n.nodeValue.split(/(\s+)/), frag = doc.createDocumentFragment();
          for (var j = 0; j < parts.length; j++) {
            if (!parts[j]) continue;
            if (/^\s+$/.test(parts[j])) frag.appendChild(doc.createTextNode(" "));
            else frag.appendChild(makeWord(doc, parts[j]));
          }
          el.replaceChild(frag, n);
        } else if (n.nodeType === 1 && n.className && String(n.className).indexOf("hl") >= 0 && !/\bw\b/.test(String(n.className))) {
          splitNode(n); // words inside a highlight stay inside it
        }
      }
    }
    function say(target, t, o) {
      o = opts(o);
      var el = one(target);
      if (!el) return t;
      var words = el.querySelectorAll("span.w");
      if (!words.length) { splitNode(el); words = el.querySelectorAll("span.w"); }
      if (!words.length) return t;
      var dur = o.dur || 0.5, st = o.stagger || 0.08;
      tl.fromTo(words, { opacity: 0, yPercent: 60, scaleY: 1.3 },
        { opacity: 1, yPercent: 0, scaleY: 1, duration: dur, ease: "power3.out", stagger: st }, t);
      var landed = r3(t + st * (words.length - 1) + dur), end = landed;
      var pills = el.querySelectorAll(".hl > i");
      for (var i = 0; i < pills.length; i++) {
        var at = r3(landed + 0.05 + 0.15 * i);
        tl.fromTo(pills[i], { scaleX: 0, transformOrigin: "0% 50%" },
          { scaleX: 1, transformOrigin: "0% 50%", duration: 0.35, ease: "power3.out" }, at);
        end = Math.max(end, r3(at + 0.35));
      }
      return end;
    }

    // ---- pop / slam / shake ------------------------------------------------
    function pop(target, t, o) {
      o = opts(o);
      var els = many(target);
      if (!els.length) return;
      var rot = o.rot || 0;
      tl.fromTo(els, { opacity: 0, scale: o.from || 0.3, rotation: rot - 12, filter: "blur(6px)" },
        { opacity: 1, scale: 1, rotation: rot, filter: "blur(0px)", duration: o.dur || 0.38, ease: o.ease || "back.out(1.6)" }, t);
    }
    function shake(t, o) {
      o = opts(o);
      var host = document.getElementById(k.host + "-in");
      if (!host) return;
      var amp = (o.amp || 10) / 10.8, dur = o.dur || 0.25, n = 6, step = dur / n;
      var px = 0, py = 0;
      for (var i = 0; i < n; i++) {
        var nx = 0, ny = 0;
        if (i < n - 1) {
          var d = 1 - i / n, sg = i % 2 === 0 ? 1 : -1;
          nx = sg * amp * d;
          ny = -sg * amp * 0.5 * d;
        }
        tl.fromTo(host, { xPercent: px, yPercent: py },
          { xPercent: r3(nx), yPercent: r3(ny), duration: step, ease: "none", immediateRender: false }, r3(t + i * step));
        px = r3(nx); py = r3(ny);
      }
    }
    function slam(target, t, o) {
      o = opts(o);
      var els = many(target);
      if (!els.length) return;
      tl.fromTo(els, { opacity: 0, scale: o.from || 1.7 },
        { opacity: 1, scale: 1, duration: o.dur || 0.28, ease: "power4.out" }, t);
      shake(r3(t + 0.06), { amp: o.amp || 12 });
    }

    // ---- fly / out / fall --------------------------------------------------
    function offs(dir, d) {
      if (dir === "left") return { x: -d, y: 0 };
      if (dir === "right") return { x: d, y: 0 };
      if (dir === "top") return { x: 0, y: -d };
      return { x: 0, y: d };
    }
    function fly(target, t, o) {
      o = opts(o);
      var els = many(target);
      if (!els.length) return;
      var f = offs(o.from || "right", num(o.dist, 700)), b = num(o.blur, 10);
      tl.fromTo(els, { x: f.x, y: f.y, opacity: 0, filter: "blur(" + b + "px)" },
        { x: 0, y: 0, opacity: 1, filter: "blur(0px)", duration: o.dur || 0.6, ease: "power3.out" }, t);
    }
    function out(target, t, o) {
      o = opts(o);
      var els = many(target);
      if (!els.length) return;
      var f = offs(o.to || "left", num(o.dist, 700)), b = num(o.blur, 10);
      tl.fromTo(els, { x: 0, y: 0, opacity: 1, filter: "blur(0px)" },
        { x: f.x, y: f.y, opacity: 0, filter: "blur(" + b + "px)", duration: o.dur || 0.45, ease: "power2.in", immediateRender: false }, t);
    }
    function fall(target, t, o) {
      o = opts(o);
      var els = many(target);
      if (!els.length) return;
      var fx = num(o.fromX, 0), fy = num(o.fromY, 0), fr = num(o.fromRot, 0);
      tl.fromTo(els, { x: fx, y: fy, rotation: fr },
        { x: fx + (o.dx || 0), y: fy + 2200, rotation: fr + (o.rot || 18), duration: o.dur || 0.8, ease: "power2.in", immediateRender: false }, t);
    }

    // ---- drawOn ------------------------------------------------------------
    var SHAPES = { path: 1, line: 1, polyline: 1, polygon: 1, circle: 1, ellipse: 1, rect: 1 };
    function drawOn(target, t, o) {
      o = opts(o);
      var els = many(target), shapes = [], i, j;
      for (i = 0; i < els.length; i++) {
        var tag = els[i].tagName ? els[i].tagName.toLowerCase() : "";
        if (SHAPES[tag]) shapes.push(els[i]);
        else {
          var kids = els[i].querySelectorAll("path,line,polyline,polygon,circle,ellipse,rect");
          for (j = 0; j < kids.length; j++) shapes.push(kids[j]);
        }
      }
      for (i = 0; i < shapes.length; i++) {
        var s = shapes[i], len = 1000;
        try { len = s.getTotalLength() || 1000; } catch (e) { len = 1000; }
        len = Math.ceil(len) + 1;
        s.style.strokeDasharray = len + " " + len;
        tl.set(s, { opacity: 0, strokeDashoffset: len }, 0);
        tl.set(s, { opacity: 1 }, t);
        tl.fromTo(s, { strokeDashoffset: len }, { strokeDashoffset: 0, duration: o.dur || 0.6, ease: "power2.inOut", immediateRender: false }, t);
      }
    }

    // ---- count -------------------------------------------------------------
    function count(target, from, to, t, dur, o) {
      o = opts(o);
      var el = one(target);
      if (!el) return;
      var N = o.steps || Math.min(24, Math.max(6, Math.round(dur * 15)));
      var dec = o.decimals || 0, pre = o.prefix || "", suf = o.suffix || "";
      var doc = el.ownerDocument, spans = [], i;
      var cs = window.getComputedStyle ? window.getComputedStyle(el) : null;
      el.textContent = "";
      el.setAttribute("data-layout-ignore", "");          // stacked values overlap on purpose
      el.style.fontVariantNumeric = "tabular-nums";
      el.style.display = "inline-grid";
      el.style.justifyItems = cs && cs.textAlign === "center" ? "center" : "start";
      for (i = 0; i < N; i++) {
        var p = N > 1 ? i / (N - 1) : 1, e = 1 - (1 - p) * (1 - p);
        var s = doc.createElement("span");
        s.style.gridArea = "1 / 1";
        s.style.whiteSpace = "nowrap";
        s.style.visibility = i === 0 ? "visible" : "hidden";
        s.textContent = pre + (from + (to - from) * e).toFixed(dec) + suf;
        el.appendChild(s);
        spans.push(s);
      }
      tl.set(spans[0], { visibility: "visible" }, 0);
      for (i = 1; i < N; i++) tl.set(spans[i], { visibility: "hidden" }, 0);
      for (i = 1; i < N; i++) {
        var at = r3(t + dur * i / (N - 1));
        tl.set(spans[i - 1], { visibility: "hidden" }, at);
        tl.set(spans[i], { visibility: "visible" }, at);
      }
    }

    // ---- sway / sticker ----------------------------------------------------
    function sway(target, t0, t1, o) {
      o = opts(o);
      var els = many(target);
      if (!els.length) return;
      var amp = num(o.amp, 1.5), per = o.per || 2.4, leg = per / 2;
      var legs = Math.max(1, Math.floor((t1 - t0) / leg));
      var org = o.origin || "50% 100%";
      tl.fromTo(els, { rotation: -amp, transformOrigin: org },
        { rotation: amp, transformOrigin: org, duration: leg, ease: "sine.inOut", yoyo: true, repeat: legs - 1, immediateRender: false }, t0);
    }
    function sticker(target) {
      var els = many(target);
      for (var i = 0; i < els.length; i++) {
        if (els[i].classList) els[i].classList.add("sticker");
      }
    }

    return { say: say, pop: pop, slam: slam, shake: shake, fly: fly, out: out, fall: fall, drawOn: drawOn, count: count, sway: sway, sticker: sticker };
  };
})();
