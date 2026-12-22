<script lang="ts">
  import { router, go } from "./router.svelte";
  import { api } from "./api";
  import Logo from "./lib/Logo.svelte";
  import Library from "./pages/Library.svelte";
  import Course from "./pages/Course.svelte";
  import Stage from "./pages/Stage.svelte";
  import Future from "./pages/Future.svelte";
  import Guide from "./pages/Guide.svelte";
  import Progress from "./pages/Progress.svelte";
  import Settings from "./pages/Settings.svelte";
  import Palette from "./lib/Palette.svelte";
  import Cruxie from "./lib/Cruxie.svelte";
  import { getTheme, setTheme } from "./store";

  let small = $state(matchMedia("(max-width: 899px)").matches);
  matchMedia("(max-width: 899px)").addEventListener("change", (e) => (small = e.matches));
  let palette = $state(false);
  let theme = $state(getTheme());
  const r = $derived(router.route);
  const onStage = $derived(r.name === "stage");

  function cycle() { theme = theme === "system" ? "dark" : theme === "dark" ? "light" : "system"; setTheme(theme); }
  function key(e: KeyboardEvent) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette = !palette; }
    if (e.key === "Escape") palette = false;
  }
  const nav = [
    { name: "library", href: "#/", label: "Library", d: "M3 3h5v5H3zM10 3h5v5h-5zM3 10h5v5H3zM10 10h5v5h-5z" },
    { name: "guide", href: "#/guide", label: "Guide", d: "M4 3h8a1 1 0 0 1 1 1v10l-5-2.5L3 14V4a1 1 0 0 1 1-1z" },
    { name: "progress", href: "#/progress", label: "Progress", d: "M4 14V9M9 14V4M14 14v-7" },
    { name: "settings", href: "#/settings", label: "Settings", d: "M3 6h12M3 12h12M7 4v4M11 10v4" },
  ];
  const active = (n: string) => r.name === n || (n === "library" && (r.name === "course" || r.name === "future" || r.name === "stage"));
</script>

<svelte:window onkeydown={key} />

{#if small}
  <div class="gate tx-dots">
    <Logo size={40} />
    <h1>Crux works on a larger screen.</h1>
    <p>The editor, the tests and the lessons need room to sit side by side. Open Crux on a desktop, laptop or large tablet.</p>
    <code class="cmd2">python cli/crux.py start</code>
  </div>
{:else}
  <a class="skip" href="#main">Skip to content</a>
  <header class="top">
    <a class="brand" href="#/" aria-label="Crux library"><Logo size={22} /><span>crux</span></a>
    <div class="crumbs" aria-live="polite">
      {#if r.name === "course" || r.name === "stage" || r.name === "future"}<span class="sep">/</span><a href={"#/c/" + r.slug}>{r.slug}</a>{/if}
      {#if r.name === "stage"}<span class="sep">/</span><span class="here">Stage</span>{/if}
      {#if r.name === "guide" || r.name === "progress" || r.name === "settings"}<span class="sep">/</span><span class="here">{r.name[0].toUpperCase() + r.name.slice(1)}</span>{/if}
    </div>
    <button type="button" class="search" onclick={() => (palette = true)}><svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5 14 14"/></svg><span>Search courses and stages</span><kbd>⌘K</kbd></button>
    <div class="chips">
      <span class="chip"><i class="dot"></i>offline · local</span>
      <button type="button" class="icon-btn" onclick={cycle} aria-label={"Theme: " + theme + ". Click to change."} title={"Theme: " + theme}>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="8" cy="8" r="5.25"/><path d="M8 2.75v10.5"/><path d="M8 2.75a5.25 5.25 0 0 1 0 10.5z" fill="currentColor"/></svg>
      </button>
    </div>
  </header>
  <div class={"shell" + (onStage ? " on-stage" : "")}>
    {#if !onStage}
      <aside class="nav" aria-label="Main">
        {#each nav as n}
          <a href={n.href} class:on={active(n.name)}><svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><path d={n.d}/></svg>{n.label}</a>
        {/each}
        <div class="nav-foot"><span class="mono">crux v0.1</span><span>Your progress lives in <code>data/progress.json</code>. Plain files.</span></div>
      </aside>
    {/if}
    <main id="main" tabindex="-1">
      {#key r.name + "/" + (r.slug ?? "") + "/" + (r.id ?? "")}
        {#if r.name === "library"}<Library />
        {:else if r.name === "course"}<Course slug={r.slug!} />
        {:else if r.name === "stage"}<Stage slug={r.slug!} id={r.id!} />
        {:else if r.name === "future"}<Future slug={r.slug!} />
        {:else if r.name === "guide"}<Guide />
        {:else if r.name === "progress"}<Progress />
        {:else if r.name === "settings"}<Settings tab={r.tab} />
        {:else}<div class="page"><h1>Not found</h1><p>There is no such page. <a href="#/">Back to the library</a>.</p></div>{/if}
      {/key}
    </main>
  </div>
  {#if palette}<Palette onclose={() => (palette = false)} />{/if}
  <Cruxie />
{/if}
