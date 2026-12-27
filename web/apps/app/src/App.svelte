<script lang="ts">
  import { router, go } from "./router.svelte";
  import { api, isLocal, runnerBase, setRunner, DEFAULT_RUNNER } from "./api";
  import { onMount } from "svelte";
  import Logo from "./lib/Logo.svelte";
  import Texture from "./lib/Texture.svelte";
  import Library from "./pages/Library.svelte";
  import Courses from "./pages/Courses.svelte";
  import Course from "./pages/Course.svelte";
  import Stage from "./pages/Stage.svelte";
  import Future from "./pages/Future.svelte";
  import Guide from "./pages/Guide.svelte";
  import Progress from "./pages/Progress.svelte";
  import Settings from "./pages/Settings.svelte";
  import Palette from "./lib/Palette.svelte";
  import Cruxie from "./lib/Cruxie.svelte";
  import { applyTheme, getTheme } from "./store";

  // the theme is applied before first paint (public/theme.js); this keeps "system" in step with the OS
  applyTheme(getTheme());

  let small = $state(matchMedia("(max-width: 899px)").matches);
  matchMedia("(max-width: 899px)").addEventListener("change", (e) => (small = e.matches));
  let palette = $state(false);
  const r = $derived(router.route);

  // On the website the app needs the Crux runner on this computer. Ping it, and keep trying while it is away.
  let link = $state<"checking" | "ok" | "down">(isLocal ? "ok" : "checking");
  let runnerAddr = $state(runnerBase() || DEFAULT_RUNNER);
  let linkNote = $state("");
  async function ping() {
    try { await api("/ping"); link = "ok"; linkNote = ""; localStorage.setItem("crux:connected", "1"); } // lets the website pages show your progress
    catch { link = "down"; }
  }
  function reconnect() { setRunner(runnerAddr.trim().replace(/\/$/, "")); link = "checking"; linkNote = "Trying " + runnerAddr + " …"; ping(); }
  onMount(() => { if (isLocal) return; ping(); const t = setInterval(() => { if (link !== "ok") ping(); }, 2500); return () => clearInterval(t); });

  function key(e: KeyboardEvent) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette = !palette; }
    if (e.key === "Escape") palette = false;
  }
  const nav = [
    { name: "library", href: "#/", label: "Library" },
    { name: "progress", href: "#/progress", label: "Progress" },
    { name: "guide", href: "#/guide", label: "Guide" },
    { name: "settings", href: "#/settings", label: "Settings" },
  ];
  const active = (n: string) => r.name === n || (n === "library" && (r.name === "courses" || r.name === "course" || r.name === "future" || r.name === "stage"));
</script>

<svelte:window onkeydown={key} />

{#if !isLocal && link !== "ok"}
  <section class="gate">
    <div class="gate-text">
      <Logo size={40} />
      <h1>{link === "checking" ? "Looking for Crux on this computer…" : "Start Crux on your computer."}</h1>
      <p>Your code and tests run on your own machine, so the app needs the Crux runner. It keeps your progress in plain files and never sends them anywhere. Run this in your Crux folder, then come back here. This page connects by itself.</p>
      <div class="code-sheet cmd"><pre><code>python cli/crux.py start</code></pre></div>
      <form class="runner" onsubmit={(e) => { e.preventDefault(); reconnect(); }}>
        <label>Runner address <input bind:value={runnerAddr} spellcheck="false" aria-label="Runner address" /></label>
        <button class="btn" type="submit">Connect</button>
      </form>
      {#if linkNote}<p class="small">{linkNote}</p>{/if}
      <p class="small">No Crux yet? <a class="link dim" href="/guide">Read the guide</a>. Safari blocks this kind of connection; use Chrome, Edge or Firefox, or open the same app at the address the runner prints.</p>
    </div>
    <div class="gate-pic"><Texture slug="msg-bus" progress={0.45} width={600} height={520} pitch={10} /></div>
  </section>
{:else if small}
  <section class="gate is-small">
    <div class="gate-text">
      <Logo size={40} />
      <h1>Crux works on a larger screen.</h1>
      <p>The editor, the tests and the lessons need room to sit side by side. Open Crux on a desktop, laptop or large tablet.</p>
      <div class="code-sheet cmd"><pre><code>python cli/crux.py start</code></pre></div>
    </div>
  </section>
{:else}
  <a class="skip" href="#main">Skip to content</a>
  <header class="top">
    <div class="wrap top-in">
      <a class="brand" href="#/" aria-label="Crux library"><Logo size={26} /><span>crux</span></a>
      <nav class="nav" aria-label="Main">
        {#each nav as n}<a href={n.href} aria-current={active(n.name) ? "page" : undefined}>{n.label}</a>{/each}
      </nav>
      <div class="top-right">
        <span class={"status" + (link === "ok" ? "" : " is-down")} title={isLocal ? undefined : runnerAddr}><i></i>{link === "ok" ? "Running on this computer" : "Runner not found"}</span>
        <button type="button" class="search" onclick={() => (palette = true)} aria-label="Search courses and stages (Ctrl K)">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5 14 14"/></svg>
          <span>Search</span><kbd>Ctrl K</kbd>
        </button>
      </div>
    </div>
  </header>
  <main id="main" class="wrap page" tabindex="-1">
    {#key r.name + "/" + (r.slug ?? "") + "/" + (r.id ?? "")}
      {#if r.name === "library"}<Library />
      {:else if r.name === "courses"}<Courses />
      {:else if r.name === "course"}<Course slug={r.slug!} />
      {:else if r.name === "stage"}<Stage slug={r.slug!} id={r.id!} />
      {:else if r.name === "future"}<Future slug={r.slug!} />
      {:else if r.name === "guide"}<Guide />
      {:else if r.name === "progress"}<Progress />
      {:else if r.name === "settings"}<Settings tab={r.tab} />
      {:else}<section class="gate is-small"><div class="gate-text"><h1>Not found</h1><p>There is no such page. <a class="link" href="#/">Back to the library</a>.</p></div></section>{/if}
    {/key}
  </main>
  {#if palette}<Palette onclose={() => (palette = false)} />{/if}
  <Cruxie />
{/if}
