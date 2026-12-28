<script lang="ts">
  import { onMount } from "svelte";
  import { api, message } from "../api";
  import type { CourseCard } from "../types";
  import Enrol from "../lib/Enrol.svelte";
  import Texture from "../lib/Texture.svelte";
  let courses = $state<CourseCard[] | null>(null);
  let err = $state("");
  let q = $state("");
  let level = $state("");
  let lang = $state("");
  const LEVELS = ["Beginner", "Intermediate", "Advanced"];
  const TRACKS: Record<string, string> = { SDE: "Software engineering", ML: "Machine learning" };
  const languages = $derived([...new Set((courses ?? []).map((c) => c.language).filter(Boolean))] as string[]);
  const shown = $derived((courses ?? []).filter((c) => (!lang || c.language === lang) && (!level || c.level === level) &&
    q.toLowerCase().split(/\s+/).every((w) => [c.slug, c.title, c.summary, c.language, c.track, c.level, ...c.checked_against].join(" ").toLowerCase().includes(w))));
  // the courses you are working on come first, then everything else by track, easiest first
  const groups = $derived.by(() => {
    const rest = shown.filter((x) => !x.enrolled).sort((a, b) => LEVELS.indexOf(a.level) - LEVELS.indexOf(b.level));
    const tracks = [...new Set(["SDE", "ML", ...rest.map((x) => x.track)])];
    return [{ title: "Working on", items: shown.filter((x) => x.enrolled) },
      ...tracks.map((t) => ({ title: TRACKS[t] ?? t, items: rest.filter((x) => x.track === t) }))].filter((g) => g.items.length);
  });
  async function load() {
    try { courses = (await api("/courses")).courses as CourseCard[]; } catch (e) { err = message(e); }
  }
  onMount(() => { load(); });
  const mine = $derived(courses?.filter((c) => c.enrolled) ?? []);
  const total = $derived(mine.reduce((n, c) => n + c.stages_total, 0));
  const done = $derived(mine.reduce((n, c) => n + c.stages_passed, 0));
  const passedOf = (c: CourseCard) => (c.stages_total ? c.stages_passed / c.stages_total : 0);
</script>

<section class="hero">
  <div class="hero-text">
    <h1 class="course-title">Courses</h1>
    {#if courses}<p class="lead-line">{mine.length ? `Working on ${mine.length} of ${courses.length} courses · ${done} of ${total} stages passed` : `${courses.length} courses · tick the ones you are working on`}</p>{/if}
  </div>
  <div class="hero-cta"><a class="btn" href="#/guide">Read the guide</a></div>
</section>

{#if err}<p class="bad" role="alert">{err}</p>{/if}

{#if courses}
  <section class="section" aria-label="All courses">
    <div class="finder" role="search">
      <input class="input" type="search" bind:value={q} placeholder="Search courses, tools or languages" aria-label="Search courses" />
      <div class="chips" role="group" aria-label="Level">
        {#each ["", ...LEVELS] as l}<button type="button" class="chip" aria-pressed={level === l} onclick={() => (level = l)}>{l || "All"}</button>{/each}
      </div>
      <select class="input select" bind:value={lang} aria-label="Language"><option value="">Any language</option>{#each languages as l}<option>{l}</option>{/each}</select>
    </div>

    {#each groups as g (g.title)}
      <div class="group-head"><h2>{g.title}</h2><span>{g.items.length}</span></div>
      <ul class="courses">
        {#each g.items as c (c.slug)}
          <li class="course-item">
            <a class="course-row" href={"#/c/" + c.slug}>
              <Texture slug={c.slug} progress={c.enrolled ? passedOf(c) : undefined} width={120} height={120} animated={!!c.enrolled} />
              <div><h3>{c.title}</h3><p>{c.summary}</p></div>
              <span class="meta lang-col">{c.language}</span>
              <span class="meta">{c.level}</span>
              <span class="meta prog">{!c.enrolled ? `${c.stages_total} stages` : c.stages_passed === c.stages_total ? "Complete" : `${c.stages_passed} / ${c.stages_total} stages`}</span>
              <span class="go" aria-hidden="true"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 10h11M11 5l5 5-5 5"/></svg></span>
            </a>
            <div class="course-enrol"><Enrol slug={c.slug} enrolled={c.enrolled} onchange={load} /></div>
          </li>
        {/each}
      </ul>
    {:else}
      <p class="dim">No course matches. Try another word.</p>
    {/each}
  </section>
{:else if !err}<p class="dim">Loading…</p>{/if}
