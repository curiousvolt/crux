import { defineConfig } from "astro/config";

// The public site is static files only. wrangler.jsonc serves apps/site/dist.
export default defineConfig({
  site: "https://crux.curiousvolt.com",
  output: "static",
  trailingSlash: "ignore",
  build: { format: "file" },
  devToolbar: { enabled: false },
});
