// Puts the built app (../ui) on the website at /app/, so crux.curiousvolt.com/app works with the runner on the learner's computer.
import { cpSync, rmSync, existsSync } from "node:fs";
import { resolve } from "node:path";
const from = resolve(import.meta.dirname, "../../ui");
const to = resolve(import.meta.dirname, "../apps/site/dist/app");
if (!existsSync(resolve(from, "index.html"))) throw new Error("ui/ is not built. Run: npm run build -w @crux/app");
rmSync(to, { recursive: true, force: true });
cpSync(from, to, { recursive: true });
console.log("copied the app to", to);
