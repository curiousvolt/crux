// Runs before first paint (a separate file, because the page's CSP forbids inline scripts). Light unless the reader chose otherwise.
try { var t = localStorage.getItem("crux:theme"); var dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches); document.documentElement.dataset.theme = dark ? "dark" : "light"; } catch (e) {}
