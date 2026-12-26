// Reads the catalog and course files at build time.
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { marked } from "marked";

// astro build/dev runs with web/apps/site as the working directory.
const root = resolve(process.cwd(), "../../../courses");
const course = (slug: string) => JSON.parse(readFileSync(resolve(root, slug, "course.json"), "utf8"));
const stageOf = (slug: string, id: string) => course(slug).stages.find((s: any) => s.id === id);
const render = (path: string) =>
  existsSync(path) ? (marked.parse(readFileSync(path, "utf8").replace(/^#\s.*\r?\n/, "")) as string) : null;

export const lessonHtml = (slug: string, id: string) => {
  const lesson = stageOf(slug, id)?.lesson;
  return lesson ? render(resolve(root, slug, lesson)) : null;
};
export const readingFor = (slug: string, id: string): { title: string; url: string; where: string }[] => stageOf(slug, id)?.reading ?? [];

// Markdown to HTML with an id on every h2, plus the list of those headings for a contents menu.
export function withToc(md: string): { html: string; toc: { id: string; text: string }[] } {
  const toc: { id: string; text: string }[] = [];
  const renderer = new marked.Renderer();
  renderer.heading = function ({ tokens, depth }) {
    const text = this.parser.parseInline(tokens);
    if (depth !== 2) return `<h${depth}>${text}</h${depth}>`;
    const plain = text.replace(/<[^>]+>/g, "");
    const id = plain.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
    toc.push({ id, text: plain });
    return `<h2 id="${id}">${text}</h2>`;
  };
  return { html: marked.parse(md, { renderer, async: false }) as string, toc };
}
export const futureOf = (slug: string) => withToc(readFileSync(resolve(root, slug, "future.md"), "utf8").replace(/^#\s.*\r?\n/, ""));
