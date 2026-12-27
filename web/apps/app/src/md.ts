// The Markdown subset of CONTRACT.md section 9. All text is escaped first; only http(s) links are made.
const ESC: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (s: unknown) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);

function inline(text: string): string {
  return String(text).split(/(`[^`]+`)/).map((part, i) => {
    if (i % 2) return "<code>" + esc(part.slice(1, -1)) + "</code>";
    let s = esc(part);
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (all, label, url) => /^https?:\/\//i.test(url) ? `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>` : all);
    return s;
  }).join("");
}
const tableCells = (line: string) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

// "## Common mistakes" is drawn as one callout wrapping the list.
const WARN = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" aria-hidden="true"><path d="M8 2.2 14.6 13.6H1.4z"/><path d="M8 6.6v3.2M8 11.6v.1"/></svg>';

export function markdown(src: string): string {
  const lines = String(src).replace(/\r\n?/g, "\n").split("\n");
  const out: string[] = [];
  let i = 0;
  let mistakes = false;
  const special = (l: string) => /^```/.test(l) || /^#{1,3}\s/.test(l) || /^\s*([-*]|\d+\.)\s+/.test(l) || /^\s*\|/.test(l);
  while (i < lines.length) {
    const line = lines[i];
    let m: RegExpExecArray | null;
    if (!line.trim()) { i++; continue; }
    if (/^```/.test(line)) {
      const buf: string[] = []; i++;
      while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push("<pre><code>" + esc(buf.join("\n")) + "</code></pre>");
    } else if ((m = /^(#{1,3})\s+(.*)$/.exec(line))) {
      mistakes = m[1].length === 2 && /^common mistakes$/i.test(m[2].trim());
      if (!mistakes) out.push(m[1].length === 3 ? "<h3>" + inline(m[2]) + "</h3>" : "<h2>" + inline(m[2]) + "</h2>");
      i++;
    } else if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const head = tableCells(line); i += 2;
      const rows: string[][] = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(tableCells(lines[i++]));
      out.push('<div class="scroll"><table><thead><tr>' + head.map((c) => "<th>" + inline(c) + "</th>").join("") + "</tr></thead><tbody>" +
        rows.map((r) => "<tr>" + r.map((c) => "<td>" + inline(c) + "</td>").join("") + "</tr>").join("") + "</tbody></table></div>");
    } else if ((m = /^\s*([-*]|\d+\.)\s+/.exec(line))) {
      const ordered = /\d/.test(m[1]);
      const items: string[] = [];
      while (i < lines.length && (m = /^\s*([-*]|\d+\.)\s+(.*)$/.exec(lines[i])) && /\d/.test(m[1]) === ordered) {
        items.push(m[2]); i++;
        while (i < lines.length && lines[i].trim() && /^\s{2,}\S/.test(lines[i]) && !special(lines[i])) items[items.length - 1] += " " + lines[i++].trim();
      }
      if (mistakes) { out.push(`<div class="callout callout--mistake"><div class="callout__label">${WARN}Common mistakes</div><ul>${items.map((t) => "<li>" + inline(t) + "</li>").join("")}</ul></div>`); continue; }
      const tag = ordered ? "ol" : "ul";
      out.push(`<${tag}>` + items.map((t) => "<li>" + inline(t) + "</li>").join("") + `</${tag}>`);
    } else {
      const buf = [line.trim()]; i++;
      while (i < lines.length && lines[i].trim() && !special(lines[i])) buf.push(lines[i++].trim());
      out.push("<p>" + inline(buf.join(" ")) + "</p>");
    }
  }
  return out.join("\n");
}

/** Split a lesson at "## Your task" and pull out "## Explain it back". */
export function splitLesson(src: string) {
  const lines = String(src).replace(/\r\n?/g, "\n").split("\n");
  let fence = false, task = -1, explain = -1, explainEnd = lines.length;
  lines.forEach((l, i) => {
    if (/^```/.test(l)) { fence = !fence; return; }
    if (fence) return;
    const m = /^##\s+(.+?)\s*$/.exec(l);
    if (!m) return;
    if (explain >= 0 && explainEnd === lines.length) explainEnd = i;
    const t = m[1].toLowerCase();
    if (t === "your task" && task < 0) task = i;
    if (t === "explain it back" && explain < 0) explain = i;
  });
  const explainText = explain >= 0 ? lines.slice(explain + 1, explainEnd).join("\n").trim() : "";
  const rest = explain >= 0 ? lines.slice(0, explain).concat(lines.slice(explainEnd)) : lines;
  if (explain >= 0 && task > explain) task -= explainEnd - explain;
  const join = (ls: string[]) => ls.join("\n").trim();
  return task >= 0 ? { before: join(rest.slice(0, task)), after: join(rest.slice(task)), explain: explainText } : { before: "", after: join(rest), explain: explainText };
}

export const partOf = (parts: { title: string; from: number }[], n: number) => {
  let t: string | null = null;
  for (const p of [...parts].sort((a, b) => a.from - b.from)) if (p.from <= n) t = p.title;
  return t;
};
