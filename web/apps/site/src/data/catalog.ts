// Reads the catalog and course files at build time.
import data from "../../../../generated/catalog.json";
export const catalog = data;
export const courses = data.courses;
export const REPO = "https://github.com/curiousvolt/crux";
export const brokenTotal = courses.reduce((n, c) => n + c.trust.broken_versions.length, 0);
export const installCommand = (slug: string) =>
  `git clone --filter=blob:none --sparse ${REPO} && cd crux && git sparse-checkout set cli ui courses/${slug} && python cli/crux.py start ${slug}`;
export const newest = [...courses].sort((a, b) => b.added.localeCompare(a.added)).slice(0, 3);
export const tracks = ["SDE", "ML", ...new Set(courses.map((c) => c.track).filter((t) => t !== "SDE" && t !== "ML"))].filter((t) => courses.some((c) => c.track === t));
export const trackName: Record<string, string> = { SDE: "Software engineering", ML: "Machine learning" };
export const levels = ["Beginner", "Intermediate", "Advanced"];
