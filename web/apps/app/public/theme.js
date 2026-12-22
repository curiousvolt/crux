// Runs before first paint (a separate file, because the page's CSP forbids inline scripts).
try { var t = localStorage.getItem("crux:theme"); if (t === "light" || t === "dark") document.documentElement.dataset.theme = t; } catch (e) {}
