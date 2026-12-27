// Makes the link-preview images (one sentence of each course summary, clamped to two lines): public/og/default.png and public/og/<course>.png (1200x630), from catalog.json, tokens.css and texture.js.
// Run by hand with Playwright available: `node scripts/make-og.mjs`. The PNGs are committed; the build never runs this.
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const web = join(here, "../../..");
const outDir = join(here, "../public/og");
const catalog = JSON.parse(readFileSync(join(web, "generated/catalog.json"), "utf8"));
const { textureSvg } = await import(pathToFileURL(join(web, "packages/design/src/texture.js")).href);
const tokens = readFileSync(join(web, "packages/design/src/tokens.css"), "utf8");
const lightBlock = tokens.slice(tokens.indexOf(":root {"), tokens.indexOf("\n}", tokens.indexOf(":root {")));
const fontDir = join(web, "node_modules/@fontsource-variable");
const fontUrl = (fam, file) => pathToFileURL(join(fontDir, fam, "files", file)).href;
const { chromium } = await import(process.env.PLAYWRIGHT_PATH || "playwright");

const logoMark = `<svg width="64" height="64" viewBox="0 0 96 96"><path fill="#141416" d="M0 28C0 12.5 12.5 0 28 0H92C94.2 0 96 1.8 96 4V28C96 30.2 94.2 32 92 32H40C35.6 32 32 35.6 32 40V92C32 94.2 30.2 96 28 96H4C1.8 96 0 94.2 0 92Z"/><circle cx="78" cy="78" r="18" fill="#f5a524"/></svg>`;

function card({ slug, title, line, kicker, picture }) {
  return `<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{font-family:"Funnel Display";src:url("${fontUrl("funnel-display", "funnel-display-latin-wght-normal.woff2")}") format("woff2");font-weight:200 800;}
@font-face{font-family:"Funnel Sans";src:url("${fontUrl("funnel-sans", "funnel-sans-latin-wght-normal.woff2")}") format("woff2");font-weight:300 800;}
:root{${lightBlock.replace(":root {", "")}}
*{box-sizing:border-box;margin:0}
html,body{width:1200px;height:630px;overflow:hidden}
body{background:var(--c-bg);color:var(--c-ink);font-family:"Funnel Sans",sans-serif;position:relative}
.pic{position:absolute;right:56px;top:70px;width:440px;height:490px}
.pic svg{width:100%;height:100%;display:block}
.copy{position:absolute;left:72px;top:64px;width:600px;height:500px;display:flex;flex-direction:column}
.brand{display:flex;align-items:center;gap:14px}
.brand span{font:600 34px/1 "Funnel Display",sans-serif;letter-spacing:-0.02em}
.kicker{margin-top:auto;font:500 22px/28px "Funnel Sans",sans-serif;color:var(--c-dim)}
h1{flex:none;margin-top:22px;font:600 ${title.length > 34 ? 70 : 84}px/${title.length > 34 ? 76 : 88}px "Funnel Display",sans-serif;letter-spacing:-0.03em}
.line{flex:none;margin-top:26px;font:400 28px/38px "Funnel Sans",sans-serif;color:var(--c-body);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.foot{flex:none;margin-top:40px;font:500 22px/28px "Funnel Sans",sans-serif;color:var(--c-dim)}
</style></head><body>
<div class="copy"><div class="brand">${logoMark}<span>crux</span></div>
<h1>${title}</h1><div class="line">${line}</div>
<div class="foot">${kicker}</div></div>
<div class="pic">${picture}</div>
</body></html>`;
}

const cards = [
  {
    slug: "default",
    title: "Build the real thing.",
    line: "Build real systems, one stage at a time.",
    kicker: "crux.curiousvolt.com · free and open source",
    picture: textureSvg({ slug: "compression", width: 440, height: 490 }),
  },
  ...catalog.courses.map((c) => ({
    slug: c.slug,
    title: c.title,
    line: c.summary.split(/(?<=\.)\s/)[0],
    kicker: `${c.stages_total ?? c.stages.length} stages · crux.curiousvolt.com`,
    picture: textureSvg({ slug: c.slug, width: 440, height: 490 }),
  })),
];

mkdirSync(outDir, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1 });
const tmp = join(tmpdir(), "crux-og");
mkdirSync(tmp, { recursive: true });
for (const c of cards) {
  const file = join(tmp, `${c.slug}.html`);
  writeFileSync(file, card(c));
  await page.goto(pathToFileURL(file).href, { waitUntil: "load" });
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: join(outDir, `${c.slug}.png`), clip: { x: 0, y: 0, width: 1200, height: 630 } });
  console.log("wrote", `public/og/${c.slug}.png`);
}
await browser.close();
