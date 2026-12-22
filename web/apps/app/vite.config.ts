import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { fileURLToPath } from "node:url";

// The app is built into ../../../ui (committed) so `python cli/crux.py start` needs no Node.
export default defineConfig({
  base: "./",
  plugins: [svelte()],
  build: {
    outDir: fileURLToPath(new URL("../../../ui", import.meta.url)),
    emptyOutDir: true,
    assetsInlineLimit: 0, // the page's CSP forbids inline data: fonts/scripts; keep every asset a real file
    cssCodeSplit: false,
    sourcemap: false,
    target: "es2022",
  },
  server: { proxy: { "/api": "http://127.0.0.1:8787" } },
});
