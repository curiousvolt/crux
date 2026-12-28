export type TextureSet = "gzip" | "crash-db" | "msg-bus" | "llm-engine" | "agent-energy" | "next-1" | "next-2" | "next-3";

export interface TextureOptions {
  /** Course slug. Picks the colour set; unknown slugs hash to next-1/2/3. */
  slug?: string;
  /** Box width in px. Sets the viewBox. */
  width?: number;
  /** Box height in px. Sets the viewBox. */
  height?: number;
  /** Grid pitch in px. Default: 6 when the box is <= 120px, 10 when large (>= 480px), otherwise 8. */
  pitch?: number;
  /** passed / total, 0..1. Cells to the right are drawn in --c-tex-idle and smaller. */
  progress?: number;
  /** "404" draws the broken crash-db picture. */
  variant?: "404";
}

/** Returns an aria-hidden SVG string. Fills use var(--c-tex-SET-N) and var(--c-tex-idle). */
export function textureSvg(options?: TextureOptions): string;

/** Colour set for a course slug. */
export function textureSet(slug: string): TextureSet;

/** Grid for a box: cell pitch and offsets (used by animate.js). */
export function textureGrid(options?: { width?: number; height?: number; pitch?: number }): { z: number; nx: number; ny: number; ox: number; oy: number };
/** Pattern function for a slug (or the 404 variant): (u, v, i, j) -> strength 0..1. */
export function texturePattern(slug?: string, variant?: "404"): (u: number, v: number, i: number, j: number) => number;
