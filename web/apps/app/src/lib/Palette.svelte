<script lang="ts">
  import { onMount } from "svelte";
  import { api } from "../api";
  import { go } from "../router.svelte";
  let { onclose }: { onclose: () => void } = $props();
  interface Item { label: string; sub: string; href: string; key?: string }
  let items = $state<Item[]>([]);
  let q = $state("");
  let sel = $state(0);
  let input: HTMLInputElement;
  const shown = $derived(items.filter((i) => (i.label + " " + i.sub + " " + (i.key ?? "")).toLowerCase().includes(q.trim().toLowerCase())).slice(0, 12));
  onMount(async () => {
    input.focus();
    try {
      const cat = await api("/catalog");
      items = cat.courses.flatMap((c: any) => [
        { label: c.title, sub: "course · " + c.language, href: "#/c/" + c.slug },
        ...c.stages.map((s: any) => ({ label: s.title, sub: `Stage ${s.n}, ${c.title.replace(/^Build (a |an |your own )?/, "")}`, key: s.id, href: `#/c/${c.slug}/s/${s.id}` })),
      ]);
    } catch { /* the palette just stays empty */ }
  });
  function keydown(e: KeyboardEvent) {
    if (e.key === "ArrowDown") { e.preventDefault(); sel = Math.min(sel + 1, shown.length - 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(sel - 1, 0); }
    else if (e.key === "Enter" && shown[sel]) { go(shown[sel].href); onclose(); }
  }
  $effect(() => { q; sel = 0; });
</script>
<div class="scrim" role="presentation" onclick={onclose}>
  <div class="pal" role="dialog" aria-modal="true" aria-label="Search" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={keydown}>
    <label class="pal-input">
      <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5 14 14"/></svg>
      <input bind:this={input} bind:value={q} placeholder="Search courses and stages" aria-label="Search courses and stages" />
    </label>
    <ul>
      {#each shown as it, i}
        <li><a href={it.href} class:sel={i === sel} onclick={onclose}><span>{it.label}</span><small>{it.sub}</small></a></li>
      {:else}<li class="none">Nothing matches.</li>{/each}
    </ul>
  </div>
</div>
