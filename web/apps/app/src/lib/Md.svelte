<script lang="ts">
  import { markdown } from "../md";
  let { text, class: cls = "" }: { text: string; class?: string } = $props();
  // a copy button on every code block
  function copyable(node: HTMLElement, _: string) {
    const add = () => node.querySelectorAll("pre").forEach((pre) => {
      if (pre.querySelector(".copy-code")) return;
      const b = document.createElement("button"); b.type = "button"; b.className = "copy-code"; b.textContent = "copy";
      b.onclick = () => { navigator.clipboard.writeText((pre.querySelector("code") ?? pre).textContent?.replace(/\n$/, "") ?? "").then(() => { b.textContent = "copied"; setTimeout(() => (b.textContent = "copy"), 1500); }, () => {}); };
      pre.appendChild(b);
    });
    add();
    return { update: () => queueMicrotask(add) };
  }
</script>
<div class={"md " + cls} use:copyable={text}>{@html markdown(text)}</div>
