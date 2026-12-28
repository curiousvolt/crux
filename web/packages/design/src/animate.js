// Calm, looping motion for the course dot pictures. Plain ES module, no dependencies, no layout work.
// animate(host, slug) finds the svg from textureSvg() inside host, draws the same dots on a canvas and moves them.
// It returns stop(). Nothing runs under prefers-reduced-motion (the static svg stays), off screen, or in a hidden tab.
import { textureGrid, texturePattern, textureSet } from "./texture.js";

const TICK = 1000 / 18; // about 18 frames a second: calm, and light on the CPU
const TAU = Math.PI * 2;
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const sm = (a, b, x) => { x = clamp((x - a) / (b - a)); return x * x * (3 - 2 * x); };
const frac = (x) => x - Math.floor(x);
const hash = (x, y) => {
  let h = (x * 374761393 + y * 668265263) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
};

// Each effect gets the cell (grid position, resting strength s) and time t in seconds.
// It returns [alpha, dx, dy, s] where dx/dy move the dot in cell pitches, and s may change the cell.
const EFFECTS = {
  // Loose dots flow right and pack into the tight stream; the stream stays put.
  gzip(c, t) {
    if (c.s >= 0.5) return [1, 0, 0, c.s];
    const p = frac(t / 7 + hash(c.i, c.j));
    return [0.75 + 0.25 * Math.sin(Math.PI * p), -1.2 * (1 - p), 0, c.s];
  },

  // Pale bars always stay at their resting shape. The dark caps grow up from the bottom bar by bar, then empty again.
  "agent-energy"(c, t, ctx) {
    if (c.s <= 0.05) return [0, 0, 0, 0];
    if (c.s < 0.6) return [1, 0, 0, c.s];
    const p = frac(t / 10);
    const f = clamp(p * 7 - c.bin) * (p < 0.8 ? 1 : 1 - (p - 0.8) / 0.2);
    const lo = ctx.colLow[c.bin], top = ctx.colMax[c.bin];
    return (1 - c.v) <= lo + (top - lo) * f + 1e-6 ? [1, 0, 0, c.s] : [0, 0, 0, 0];
  },

  // Three waves travel right. The middle one breaks at the gap and heals, then breaks again.
  "crash-db"(c, t) {
    const u = c.u, v = c.v;
    let s = 0;
    for (let k = 0; k < 3; k++) {
      const cy = 0.18 + 0.32 * k + 0.045 * Math.sin(u * 9 + k * 1.3 - t * 0.9);
      const d = Math.abs(v - cy) / 0.125;
      let a = Math.max(0, 1 - d * d);
      if (k === 1) {
        const gap = sm(0.36, 0.44, u) * (1 - sm(0.6, 0.72, u));
        const broken = 0.5 + 0.5 * Math.cos((TAU * t) / 9); // 1 = broken, 0 = healed
        a *= 1 - gap * broken;
        if (gap * broken > 0.4 && hash(c.i, c.j) > 0.86 && Math.abs(v - cy) < 0.2) a = 0.4;
      }
      s = Math.max(s, a);
    }
    return s > 0.05 ? [1, 0, 0, s] : [0, 0, 0, 0];
  },

  // Pulses of light run along the crossing paths.
  "msg-bus"(c, t) {
    if (c.s <= 0) return [0, 0, 0, 0];
    // the pulse makes the dot stronger and larger, it does not dim the rest
    const pulse = Math.max(0, Math.sin(c.u * 10 - t * 2.2)) ** 6;
    return [1, 0, 0, Math.min(1, c.s + 0.35 * pulse)];
  },

  // Columns of tokens light up one after another, with a short trail.
  "llm-engine"(c, t) {
    if (c.s <= 0) return [0, 0, 0, 0];
    const head = frac(t * 0.16);
    const behind = frac(head - c.u);
    const lit = clamp(1 - behind / 0.4);
    return [1, 0, 0, Math.min(1, c.s + 0.4 * lit)];
  },

  // Default for any other course: a slow sweep across the picture.
  default(c, t) {
    if (c.s <= 0) return [0, 0, 0, 0];
    const sweep = 0.5 + 0.5 * Math.sin(c.u * 5 - t * 0.9 + c.v * 1.5);
    return [1, 0, 0, Math.min(1, c.s + 0.3 * sweep * sweep)];
  },
};

// Keys and radii follow textureSvg(): strength bands 1/2/3, idle cells to the right of progress.
function keyOf(s) { return s < 0.42 ? 1 : s < 0.78 ? 2 : 3; }

/**
 * animate(host, slug) -> stop()
 * host: an element that contains the svg from textureSvg(). slug: the course slug (picks the colours and the motion).
 */
export function animate(host, slug, options = {}) {
  const noop = () => {};
  if (!host || typeof window === "undefined") return noop;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return noop;
  const svg = host.querySelector("svg");
  if (!svg || !svg.viewBox || !svg.viewBox.baseVal) return noop;
  const vb = svg.viewBox.baseVal;
  const W = vb.width, H = vb.height;
  const pitch = Number(svg.dataset.pitch) || undefined;
  const progress = svg.dataset.progress !== undefined ? Number(svg.dataset.progress) : undefined;
  const variant = svg.dataset.variant;
  const { z, nx, ny, ox, oy } = textureGrid({ width: W, height: H, pitch });
  const pat = texturePattern(slug, variant);
  const effect = EFFECTS[slug] || EFFECTS.default;
  // mode "fill": the picture starts neutral grey, colour sweeps in left to right, holds, sweeps out and rests (9 s loop)
  const mode = options.mode || svg.dataset.animMode || "";

  // Resting strength of every grid cell, and each column's tallest cell (for agent-energy).
  const cells = [];
  const colMax = new Array(6).fill(0); // six bars for agent-energy
  const colLow = new Array(6).fill(1); // lowest dark cap in each bar
  for (let j = 0; j < ny; j++) {
    for (let i = 0; i < nx; i++) {
      const u = (i + 0.5) / nx, v = (j + 0.5) / ny;
      const s = pat(u, v, i, j);
      const bin = Math.min(5, Math.floor(u * 6));
      cells.push({ i, j, u, v, s, bin });
      if (s > 0.05) colMax[bin] = Math.max(colMax[bin], 1 - v);
      if (s >= 0.6) colLow[bin] = Math.min(colLow[bin], 1 - v);
    }
  }

  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  canvas.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none";
  const ctx = canvas.getContext("2d");
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
  if (getComputedStyle(host).position === "static") host.style.position = "relative";
  host.appendChild(canvas);
  svg.style.visibility = "hidden";

  let colours = null, colourAt = -Infinity, raf = 0, last = 0, running = false, t0 = performance.now();
  const readColours = () => {
    const cs = getComputedStyle(host);
    const set = textureSet(slug);
    const pick = (k) => cs.getPropertyValue(`--c-tex-${set}-${k}`).trim() || "#888";
    colours = { 1: pick(1), 2: pick(2), 3: pick(3), idle: cs.getPropertyValue("--c-tex-idle").trim() || "#ccc" };
  };

  // Fill mode: each dot blends between neutral and its colour; the wipe edge is soft and the dots slide in as they colour.
  const LOOP = 9;
  function drawFill(t) {
    const p = t % LOOP;
    const EDGE = 0.08;
    const buckets = new Map();
    const add = (fill, a, x, y, r) => {
      const al = Math.round(clamp(a) * 10) / 10;
      if (al <= 0.02) return;
      const bk = `${fill}|${al}`;
      let b = buckets.get(bk);
      if (!b) { b = { fill, a: al, xs: [] }; buckets.set(bk, b); }
      b.xs.push(x, y, r);
    };
    for (const c of cells) {
      if (c.s <= 0.05) continue;
      let w;
      if (p < 3.5) { const front = p / 3.5; w = clamp(0.5 + (front - c.u) / EDGE); }
      else if (p < 5.5) w = 1;
      else if (p < 7.5) { const front = (p - 5.5) / 2; w = clamp(0.5 + (c.u - front) / EDGE); }
      else w = 0;
      const slide = w > 0 && w < 1 ? -0.8 * (1 - w) : 0; // converging: the edge dots slide in from the left
      const r = z * 0.47 * (0.28 + 0.72 * c.s);
      const y = oy + (c.j + 0.5) * z;
      const xr = ox + (c.i + 0.5) * z;
      add(colours.idle, 1 - w, xr, y, r);
      add(colours[keyOf(c.s)], w, xr + slide * z, y, r);
    }
    for (const b of buckets.values()) {
      ctx.globalAlpha = b.a;
      ctx.fillStyle = b.fill;
      ctx.beginPath();
      for (let k = 0; k < b.xs.length; k += 3) {
        const x = b.xs[k], y = b.xs[k + 1], r = b.xs[k + 2];
        ctx.moveTo(x + r, y);
        ctx.arc(x, y, r, 0, TAU);
      }
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  function draw(now) {
    if (now - colourAt > 1000) { readColours(); colourAt = now; }
    const t = (now - t0) / 1000;
    ctx.setTransform(canvas.width / W, 0, 0, canvas.height / H, 0, 0);
    ctx.clearRect(0, 0, W, H);
    if (mode === "fill") { drawFill(t); return; }
    // bucket dots by colour and alpha so each bucket is one fill
    const buckets = new Map();
    for (const c of cells) {
      const r0 = effect(c, t, { colMax, colLow });
      const alpha = r0[0];
      if (!alpha) continue;
      let s = r0[3] ?? c.s;
      if (!s || s <= 0.05) continue;
      let r = z * 0.47 * (0.28 + 0.72 * s);
      let key = keyOf(s);
      if (r0[4] !== undefined && r0[4] < 0.02) continue;
      if (progress !== undefined && !Number.isNaN(progress) && c.u > progress) { key = "idle"; r *= 0.62; }
      const x = ox + (c.i + 0.5) * z + (r0[1] || 0) * z;
      const y = oy + (c.j + 0.5) * z + (r0[2] || 0) * z;
      const a = Math.round(clamp(alpha) * 10) / 10;
      const bk = `${key}|${a}`;
      let b = buckets.get(bk);
      if (!b) { b = { key, a, xs: [] }; buckets.set(bk, b); }
      b.xs.push(x, y, r);
    }
    for (const b of buckets.values()) {
      ctx.globalAlpha = b.a;
      ctx.fillStyle = colours[b.key];
      ctx.beginPath();
      for (let k = 0; k < b.xs.length; k += 3) {
        const x = b.xs[k], y = b.xs[k + 1], r = b.xs[k + 2];
        ctx.moveTo(x + r, y);
        ctx.arc(x, y, r, 0, TAU);
      }
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  function loop(now) {
    raf = 0;
    if (!running) return;
    if (now - last >= TICK) { last = now; draw(now); }
    raf = requestAnimationFrame(loop);
  }
  function start() {
    if (running) return;
    running = true; readColours(); colourAt = performance.now();
    raf = requestAnimationFrame(loop);
  }
  function halt() {
    running = false;
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
  }
  function onVis() { if (document.visibilityState === "visible" && onScreen) start(); else halt(); }

  let onScreen = true;
  const io = "IntersectionObserver" in window
    ? new IntersectionObserver((entries) => {
        onScreen = entries.some((e) => e.isIntersecting);
        if (onScreen && document.visibilityState === "visible") start(); else halt();
      })
    : null;
  if (io) io.observe(host);
  document.addEventListener("visibilitychange", onVis);
  // first frame is the resting picture
  draw(performance.now());
  if (!io) start();

  return function stop() {
    halt();
    if (io) io.disconnect();
    document.removeEventListener("visibilitychange", onVis);
    canvas.remove();
    svg.style.visibility = "";
  };
}
