// Hash routes: #/  #/courses  #/c/slug  #/c/slug/s/id  #/c/slug/future  #/guide  #/progress  #/settings[/tab]
export interface Route { name: "library" | "courses" | "course" | "stage" | "future" | "guide" | "progress" | "settings" | "missing"; slug?: string; id?: string; tab?: string }

function parse(): Route {
  const p = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  if (!p.length) return { name: "library" };
  if (p[0] === "courses" && p.length === 1) return { name: "courses" };
  if (p[0] === "c" && p[1]) {
    if (p.length === 2) return { name: "course", slug: p[1] };
    if (p[2] === "s" && p[3] && p.length === 4) return { name: "stage", slug: p[1], id: p[3] };
    if (p[2] === "future" && p.length === 3) return { name: "future", slug: p[1] };
  }
  if (p[0] === "guide" && p.length === 1) return { name: "guide" };
  if (p[0] === "progress" && p.length === 1) return { name: "progress" };
  if (p[0] === "settings" && p.length <= 2) return { name: "settings", tab: p[1] };
  return { name: "missing" };
}

export const router = $state<{ route: Route }>({ route: parse() });
window.addEventListener("hashchange", () => { router.route = parse(); window.scrollTo(0, 0); });
export const go = (hash: string) => { location.hash = hash; };
