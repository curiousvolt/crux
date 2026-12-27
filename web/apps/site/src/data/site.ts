// Public origin for canonical links, Open Graph and share URLs. Preview images live in public/og.
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
export const SITE = "https://crux.curiousvolt.com";
// The course's generated preview image if it exists (see scripts/make-og.mjs), else the default one.
export function ogFor(slug?: string): string {
  if (slug && existsSync(fileURLToPath(new URL(`../../public/og/${slug}.png`, import.meta.url)))) return `/og/${slug}.png`;
  return "/og/default.png";
}
