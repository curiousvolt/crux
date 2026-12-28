// Crux dot textures: the halftone pictures that stand for each course. Plain ES module, no DOM needed.
// The SVG only references CSS variables (var(--c-tex-SET-N), var(--c-tex-idle)), so light and dark come from tokens.css.
// Patterns and tone thresholds follow the Crux v3 spec ("Quiet pages, living dots").

const COURSE_SETS = {
  compression: "gzip",
  "crash-db": "crash-db",
  "msg-bus": "msg-bus",
  "llm-engine": "llm-engine",
  "agent-energy": "agent-energy",
};

const NEXT_SETS = ["next-1", "next-2", "next-3"];

const sm = (a, b, x) => {
  x = Math.max(0, Math.min(1, (x - a) / (b - a)));
  return x * x * (3 - 2 * x);
};

const hash = (x, y) => {
  let h = (x * 374761393 + y * 668265263) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
};

// stable string hash for the slug -> next-1/2/3 choice
const strHash = (s) => {
  let h = 0;
  for (let k = 0; k < s.length; k++) h = (Math.imul(h, 31) + s.charCodeAt(k)) | 0;
  return Math.abs(h);
};

const PATTERNS = {
  gzip(u, v, i, j) {
    const e = 0.5 - 0.4 * sm(0.25, 0.85, u);
    const d = Math.abs(v - 0.5) / e;
    if (d > 1) return 0;
    const r = hash(i, j);
    const loose = r > 0.38 ? 0.25 + r * 0.55 : 0;
    return loose * (1 - sm(0.35, 0.8, u)) + sm(0.35, 0.8, u) * (1 - 0.35 * d * d);
  },

  "crash-db"(u, v, i, j) {
    let s = 0;
    for (let k = 0; k < 3; k++) {
      const c = 0.18 + 0.32 * k + 0.045 * Math.sin(u * 9 + k * 1.3);
      const d = Math.abs(v - c) / 0.125;
      let a = Math.max(0, 1 - d * d);
      if (k === 1) {
        const gap = sm(0.36, 0.44, u) * (1 - sm(0.6, 0.72, u));
        a *= 1 - gap;
        if (gap > 0.4 && hash(i, j) > 0.86 && Math.abs(v - c) < 0.2) a = 0.4;
      }
      s = Math.max(s, a);
    }
    return s;
  },

  "msg-bus"(u, v) {
    let s = 0;
    const t = Math.pow(Math.abs(2 * u - 1), 1.25);
    for (let k = 0; k < 7; k++) {
      const c = 0.5 + (k - 3) * 0.148 * t;
      const d = (v - c) / 0.032;
      const a = Math.exp(-d * d) * (0.55 + 0.45 * Math.sin(u * 46 + k * 2.1));
      s = Math.max(s, a);
    }
    return s < 0.12 ? 0 : s;
  },

  "llm-engine"(u, v, i, j) {
    if (v < u - 0.01) return 0;
    const hot = hash(Math.floor(i / 2), 7) > 0.78 ? 0.45 : 0;
    return Math.min(1, 0.2 + 0.8 * Math.exp(-(v - u) * 7) + hot * (hash(i, j) > 0.25 ? 1 : 0.4));
  },

  "agent-energy"(u, v) {
    const n = 6;
    const c = Math.min(n - 1, Math.floor(u * n));
    const q = u * n - c;
    const h = 0.16 + 0.13 * c + 0.09 * Math.exp(-q * 7) + 0.015 * Math.sin(u * 60);
    const y = 1 - v;
    if (q > 0.9 || y > h) return 0;
    const old = 0.16 + 0.13 * (c - 1);
    return y < old ? 0.42 : 0.98;
  },

  "next-1"(u, v) {
    const d = Math.hypot(u - 0.3, v - 0.62);
    const e = Math.hypot(u - 0.78, v - 0.25);
    return (
      Math.max(0, 0.5 + 0.5 * Math.cos(d * 34)) * Math.max(0, 1 - d * 1.15) * 0.75 +
      Math.max(0, 0.5 + 0.5 * Math.cos(e * 34)) * Math.max(0, 1 - e * 1.5) * 0.6
    );
  },

  "next-2"(u, v) {
    const y = v + 0.07 * Math.sin(u * 7) + 0.04 * Math.sin(u * 15 + 2);
    const b = Math.floor(y * 7);
    const f = y * 7 - b;
    if (f > 0.82) return 0;
    return [0.95, 0.35, 0.6, 0.2, 0.8, 0.45, 1, 0.3][((b % 8) + 8) % 8];
  },

  "next-3"(u, v) {
    const a = 0.5 + 0.5 * Math.sin((u + v) * 17);
    const b = 0.5 + 0.5 * Math.sin((u - v) * 17);
    const over = (Math.floor((u + v) * 2.7) + Math.floor((u - v) * 2.7 + 9)) % 2;
    return Math.max(
      a > 0.55 ? (over ? a : a * 0.45) : 0,
      b > 0.55 ? (over ? b * 0.45 : b) : 0,
    );
  },
};

// 404: the crash-db picture, with the outer rows breaking apart.
function pattern404(u, v, i, j) {
  let s = PATTERNS["crash-db"](u, v, i, j);
  if (v < 0.34 || v > 0.66) {
    const gp = sm(0.3, 0.42, u) * (1 - sm(0.58, 0.7, u));
    s = gp > 0.5 ? (hash(i, j) > 0.93 ? 0.35 : 0) : s * (1 - gp);
  }
  return s;
}

/** Colour set for a course slug. Known slugs map to their own set; any other slug hashes to next-1/2/3. */
export function textureSet(slug) {
  const key = String(slug ?? "");
  if (Object.prototype.hasOwnProperty.call(COURSE_SETS, key)) return COURSE_SETS[key];
  return NEXT_SETS[strHash(key) % NEXT_SETS.length];
}

const fmt = (n) => String(Math.round(n * 100) / 100);

function defaultPitch(width, height) {
  if (Math.max(width, height) <= 120) return 6;
  if (Math.max(width, height) >= 480) return 10;
  return 8;
}

/**
 * Returns an SVG string for one course's dot picture.
 * @param {object} opts
 * @param {string} opts.slug      course slug (picks the colour set and, for other slugs, next-1/2/3)
 * @param {number} opts.width     box width in px (sets the viewBox; the SVG itself is width 100%)
 * @param {number} opts.height    box height in px
 * @param {number} [opts.pitch]   grid pitch; default 10 (large), 8 (medium), 6 when the box is <=120px
 * @param {number} [opts.progress] passed/total, 0..1. Cells right of this are drawn idle and smaller.
 * @param {"404"} [opts.variant]  "404" draws the broken crash-db picture
 */
/** Grid for a box: cell pitch and offsets. Shared by the static SVG and the animation (animate.js). */
export function textureGrid({ width = 100, height = 100, pitch } = {}) {
  const z = pitch ?? defaultPitch(width, height);
  const nx = Math.max(1, Math.floor(width / z));
  const ny = Math.max(1, Math.floor(height / z));
  return { z, nx, ny, ox: (width - nx * z) / 2, oy: (height - ny * z) / 2 };
}

/** The pattern function for a slug (or the 404 variant): (u, v, i, j) -> strength 0..1. */
export function texturePattern(slug = "", variant) {
  return variant === "404" ? pattern404 : PATTERNS[textureSet(slug)];
}

/**
 * Returns an SVG string for one course's dot picture.
 * @param {object} opts
 * @param {string} opts.slug      course slug (picks the colour set and, for other slugs, next-1/2/3)
 * @param {number} opts.width     box width in px (sets the viewBox; the SVG itself is width 100%)
 * @param {number} opts.height    box height in px
 * @param {number} [opts.pitch]   grid pitch; default 10 (large), 8 (medium), 6 when the box is <=120px
 * @param {number} [opts.progress] passed/total, 0..1. Cells right of this are drawn idle and smaller.
 * @param {"404"} [opts.variant]  "404" draws the broken crash-db picture
 */
export function textureSvg({ slug = "", width = 100, height = 100, pitch, progress, variant } = {}) {
  const set = textureSet(slug);
  const { z, nx, ny, ox, oy } = textureGrid({ width, height, pitch });
  const pat = texturePattern(slug, variant);
  const hasProgress = typeof progress === "number" && Number.isFinite(progress);

  const d = { 1: "", 2: "", 3: "", idle: "" };
  for (let j = 0; j < ny; j++) {
    for (let i = 0; i < nx; i++) {
      const u = (i + 0.5) / nx;
      const v = (j + 0.5) / ny;
      const s = pat(u, v, i, j);
      if (s <= 0.05) continue;
      let r = z * 0.47 * (0.28 + 0.72 * s);
      let key = s < 0.42 ? "1" : s < 0.78 ? "2" : "3";
      if (hasProgress && u > progress) {
        key = "idle";
        r *= 0.62;
      }
      const cx = ox + (i + 0.5) * z;
      const cy = oy + (j + 0.5) * z;
      d[key] +=
        `M${fmt(cx - r)} ${fmt(cy)}a${fmt(r)} ${fmt(r)} 0 1 0 ${fmt(2 * r)} 0` +
        `a${fmt(r)} ${fmt(r)} 0 1 0 ${fmt(-2 * r)} 0z`;
    }
  }

  const paths = Object.keys(d)
    .filter((k) => d[k])
    .map((k) => {
      const fill = k === "idle" ? "var(--c-tex-idle)" : `var(--c-tex-${set}-${k})`;
      return `<path fill="${fill}" d="${d[k]}"/>`;
    })
    .join("");
  // data-* let animate.js rebuild the same picture on a canvas (same slug, grid and progress).
  const attrs =
    `data-slug="${String(slug).replace(/[^a-z0-9-]/gi, "")}" data-pitch="${z}"` +
    (hasProgress ? ` data-progress="${progress}"` : "") + (variant ? ` data-variant="${variant}"` : "");

  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${fmt(width)} ${fmt(height)}" ${attrs} ` +
    `width="100%" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">${paths}</svg>`
  );
}
