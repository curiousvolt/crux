import "@crux/design";
import "./app.css";
import { mount } from "svelte";
import App from "./App.svelte";

mount(App, { target: document.getElementById("app")! });

// Show a scrollbar only while its area is scrolling.
const hide = new WeakMap<Element, number>();
document.addEventListener("scroll", (e) => {
  const el = e.target === document ? document.documentElement : (e.target as Element);
  el.classList.add("is-scrolling");
  clearTimeout(hide.get(el));
  hide.set(el, window.setTimeout(() => el.classList.remove("is-scrolling"), 900));
}, { capture: true, passive: true });
