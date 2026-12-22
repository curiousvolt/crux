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
export const futureHtml = (slug: string) => render(resolve(root, slug, "future.md"));
