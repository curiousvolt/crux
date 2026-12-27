<script lang="ts">
  import { markdown } from "../md";
  let { text, class: cls = "" }: { text: string; class?: string } = $props();
  // a copy button on every code block
  function copyable(node: HTMLElement, _: string) {
    // each code block sits in a wrapper that does not scroll, so the Copy button stays put while the code scrolls
    const add = () => node.querySelectorAll("pre").forEach((pre) => {
      if (pre.parentElement?.classList.contains("code-wrap")) return;
      const wrap = document.createElement("div"); wrap.className = "code-wrap";
      pre.replaceWith(wrap); wrap.appendChild(pre);
      const b = document.createElement("button"); b.type = "button"; b.className = "copy-code"; b.textContent = "Copy";
      b.onclick = () => { navigator.clipboard.writeText((pre.querySelector("code") ?? pre).textContent?.replace(/\n$/, "") ?? "").then(() => { b.textContent = "Copied"; setTimeout(() => (b.textContent = "Copy"), 1500); }, () => {}); };
      wrap.appendChild(b);
    });
    add();
    return { update: () => queueMicrotask(add) };
  }
</script>
<div class={"md " + cls} use:copyable={text}>{@html markdown(text)}</div>
