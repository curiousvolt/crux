// Notes, answers and settings live in this browser only (localStorage), under the "crux:" prefix.
export const store = {
  get(key: string): string { try { return localStorage.getItem("crux:" + key) || ""; } catch { return ""; } },
  set(key: string, value: string) { try { localStorage.setItem("crux:" + key, value); } catch { /* storage may be blocked */ } },
  all(): Record<string, string> {
    const out: Record<string, string> = {};
    try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i)!; if (k.startsWith("crux:")) out[k] = localStorage.getItem(k) || ""; } } catch { /* ignore */ }
    return out;
  },
  clear() { try { Object.keys(this.all()).forEach((k) => localStorage.removeItem(k)); } catch { /* ignore */ } },
};

// Light is the default. "dark" is chosen by the reader; "system" follows the operating system.
export type Theme = "system" | "dark" | "light";
const osDark = () => { try { return matchMedia("(prefers-color-scheme: dark)").matches; } catch { return false; } };
export function applyTheme(t: Theme) {
  const dark = t === "dark" || (t === "system" && osDark());
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}
export function setTheme(t: Theme) {
  store.set("theme", t);
  applyTheme(t);
}
export const getTheme = (): Theme => { const t = store.get("theme"); return t === "dark" || t === "system" ? t : "light"; };
try {
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (getTheme() === "system") applyTheme("system"); });
} catch { /* no media queries: stay on the chosen theme */ }
