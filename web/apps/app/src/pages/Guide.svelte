<script lang="ts">
  import { onMount } from "svelte";
  import { api, message } from "../api";
  import Md from "../lib/Md.svelte";
  let guide = $state<string | null>(null);
  let err = $state("");
  let doc = $state<HTMLElement>();
  const sections = $derived([...(guide ?? "").matchAll(/^## (.+)$/gm)].map((m) => m[1].replace(/[`*]/g, "").trim()));
  onMount(async () => { try { guide = (await api("/guide")).guide; } catch (e) { err = message(e); } });
</script>
<div class="page">
  <header class="phead tx-dots"><div><p class="eyebrow">Guide</p><h1>How Crux works.</h1></div></header>
  <div class="guide-grid">
  <aside class="guide-side"><div class="stick">
    <nav aria-label="Guide sections">{#each sections as t, i}<button type="button" onclick={() => doc?.querySelectorAll("h2")[i]?.scrollIntoView({ behavior: "smooth" })}>{t}</button>{/each}</nav>
    <div class="support"><b>Like Crux?</b><p>A star helps other people find it.</p><a class="btn btn-primary" href="https://github.com/curiousvolt/crux" target="_blank" rel="noopener noreferrer">★ Star on GitHub</a><p>Want to add a course or fix something?</p><a class="btn btn-secondary" href="https://github.com/curiousvolt/crux/blob/main/CONTRIBUTING.md" target="_blank" rel="noopener noreferrer">Work on the project</a><a class="quiet" href="https://github.com/curiousvolt/crux/issues" target="_blank" rel="noopener noreferrer">Report a problem ↗</a></div>
  </div></aside>
  <div class="doc-body" bind:this={doc}>
  {#if err}<p class="bad" role="alert">{err}</p>{:else if guide !== null}<Md text={guide} class="prose" />{:else}<p class="dim">Loading…</p>{/if}
  </div>
  </div>
</div>
