// Every public page, for search engines. robots.txt points here.
import { courses } from "../data/catalog";
import { SITE } from "../data/site";
export function GET() {
  const paths = ["/", "/courses", "/guide", "/note", "/changelog", ...courses.flatMap((c) => [
    `/courses/${c.slug}`, ...c.stages.map((s) => `/courses/${c.slug}/${s.id}`), ...(c.has_future ? [`/courses/${c.slug}/future`] : []),
  ])];
  const urls = paths.map((p) => `  <url><loc>${new URL(p, SITE).href}</loc></url>`).join("\n");
  return new Response(`<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`, { headers: { "Content-Type": "application/xml" } });
}
