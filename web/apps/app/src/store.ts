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

export type Theme = "system" | "dark" | "light";
export function setTheme(t: Theme) {
  store.set("theme", t === "system" ? "" : t);
  if (t === "system") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
}
export const getTheme = (): Theme => (store.get("theme") as Theme) || "system";
