<script lang="ts">
  import { markdown } from "../md";
  let { text, class: cls = "" }: { text: string; class?: string } = $props();
  // a copy button on every code block
  function copyable(node: HTMLElement, _: string) {
    // each code block sits in a wrapper that does not scroll, so the Copy button stays put while the code scrolls
    const add = () => node.querySelectorAll("pre").forEach((pre) => {
      if (pre.parentElement?.classList.contains("code-wrap")) return;
      const code = pre.querySelector("code") ?? pre;
      const lines = Math.max(1, (code.textContent ?? "").replace(/\n$/, "").split("\n").length);
      const wrap = document.createElement("div"); wrap.className = "code-wrap";
      // line numbers sit beside the scrolling pre, so they stay put and are not part of the copied text
      const gutter = document.createElement("div"); gutter.className = "code-gutter"; gutter.setAttribute("aria-hidden", "true");
      gutter.textContent = Array.from({ length: lines }, (_, i) => String(i + 1)).join("\n");
      pre.replaceWith(wrap); wrap.append(gutter, pre);
      const b = document.createElement("button"); b.type = "button"; b.className = "copy-code"; b.textContent = "Copy";
      b.onclick = () => { navigator.clipboard.writeText((code.textContent ?? "").replace(/\n$/, "")).then(() => { b.textContent = "Copied"; setTimeout(() => (b.textContent = "Copy"), 1500); }, () => {}); };
      wrap.appendChild(b);
    });
    add();
    return { update: () => queueMicrotask(add) };
  }
</script>
<div class={"md " + cls} use:copyable={text}>{@html markdown(text)}</div>
