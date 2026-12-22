<script lang="ts">
  import { onMount } from "svelte";
  import { api, message } from "../api";
  import type { CourseCard } from "../types";
  import Enrol from "../lib/Enrol.svelte";
  let courses = $state<CourseCard[] | null>(null);
  let err = $state("");
  let due = $state<{ course: string; stage: string; n: number; title: string; attempts: number }[]>([]);
  let slides = $state<{ course: CourseCard; id: string; n: number; title: string }[]>([]);
  let track: HTMLElement | undefined = $state();
  let at = $state(0);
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
  function move(to: number) {
    at = Math.max(0, Math.min(slides.length - 1, to));
    track?.scrollTo({ left: at * track.clientWidth, behavior: "smooth" });
  }
  async function loadDue() { try { due = (await api("/review")).due; } catch { due = []; } }
  async function load() {
    loadDue();
    try {
      const list = (await api("/courses")).courses as CourseCard[];
      courses = list;
      const mineOpen = list.filter((c) => c.enrolled && c.stages_passed < c.stages_total).sort((a, b) => b.stages_passed - a.stages_passed);
      const pick = list.some((c) => c.enrolled) ? mineOpen : [...list].sort((a, b) => a.stages_total - b.stages_total).slice(0, 1); // nothing ticked: suggest the shortest course
      const found = await Promise.all(pick.map(async (course) => {
        const cur = (await api(`/courses/${course.slug}`)).stages.find((s: any) => s.status === "current");
        return cur ? { course, id: cur.id, n: cur.n, title: cur.title } : null;
      }));
      slides = found.filter((x) => x !== null);
      move(at);
    } catch (e) { err = message(e); }
  }
  onMount(() => { load(); });
  const mine = $derived(courses?.filter((c) => c.enrolled) ?? []);
  const total = $derived(mine.reduce((n, c) => n + c.stages_total, 0));
  const done = $derived(mine.reduce((n, c) => n + c.stages_passed, 0));
</script>

<div class="page">
  <header class="phead tx-dots">
    <div><p class="eyebrow">Library</p><h1>Pick a system. Build it.</h1>{#if courses}<p class="sub">{mine.length ? `working on ${mine.length} of ${courses.length} courses · ${done} of ${total} stages passed` : `${courses.length} courses · tick the ones you are working on`}</p>{/if}</div>
    <a class="btn btn-secondary" href="#/guide">Read the guide</a>
  </header>
  {#if err}<section class="sec"><p class="bad" role="alert">{err}</p></section>{/if}
  {#if slides.length}
    <section class="slider" aria-roledescription="carousel" aria-label="Courses you are working on">
      <div class="track" bind:this={track} onscroll={() => track && (at = Math.round(track.scrollLeft / track.clientWidth))}>
        {#each slides as s}
          <div class="slide resume">
            <div>
              <p class="label">{s.course.enrolled ? "Continue" : "Start here"}</p>
              <h2>{s.course.title}</h2>
              <p>Stage {String(s.n).padStart(2, "0")} · {s.title}</p>
              <div class="bar" aria-hidden="true">{#each { length: s.course.stages_total } as _, i}<i class:ok={i < s.course.stages_passed} class:now={i === s.course.stages_passed}></i>{/each}</div>
            </div>
            <a class="btn btn-primary" href={`#/c/${s.course.slug}/s/${s.id}`}>{s.course.stages_passed ? "Continue" : "Start"} <span aria-hidden="true">→</span></a>
          </div>
        {/each}
      </div>
      {#if slides.length > 1}
        <div class="slider-nav">
          <span class="mono dim">{at + 1} / {slides.length}</span>
          <button type="button" class="icon-btn" onclick={() => move(at - 1)} disabled={at === 0} aria-label="Previous course">←</button>
          <button type="button" class="icon-btn" onclick={() => move(at + 1)} disabled={at === slides.length - 1} aria-label="Next course">→</button>
        </div>
      {/if}
    </section>
  {/if}
  {#if due.length}
    <section class="review" aria-label="Review queue">
      <div class="part-h"><span>Review</span><span>{due.length} due</span></div>
      <p class="sec note">These stages took you {due[0].attempts >= 7 ? "many" : "several"} tries a week ago. Explaining one back to Cruxie (type <code>/review</code> in it) locks it in.</p>
      <div class="list">{#each due as d}<a class="row" href={`#/c/${d.course}/s/${d.stage}`}><b class="mono">{String(d.n).padStart(2, "0")}</b><div><h4>{d.title}</h4><p>{d.course} · {d.attempts} tries</p></div><span class="st">review →</span></a>{/each}</div>
    </section>
  {/if}
  {#if courses}
    <section aria-label="Courses">
      <div class="finder" role="search">
        <input type="search" bind:value={q} placeholder="Search courses, tools or languages" aria-label="Search courses" />
        {#each ["", ...LEVELS] as l}<button type="button" class="btn btn-secondary" aria-pressed={level === l} onclick={() => (level = l)}>{l || "All"}</button>{/each}
        <select bind:value={lang} aria-label="Language"><option value="">Any language</option>{#each languages as l}<option>{l}</option>{/each}</select>
      </div>
      {#each groups as g (g.title)}
        <div class="part-h"><span>{g.title}</span><span>{g.items.length}</span></div>
        <div class="list">
          {#each g.items as c, i (c.slug)}
          <div class="entry">
          <a class="row course" class:complete={c.stages_passed === c.stages_total} href={"#/c/" + c.slug}>
            <b class="mono">{String(i + 1).padStart(2, "0")}</b>
            <div><h3>{c.title}</h3><p>{c.summary}</p></div>
            <span class="tags"><span class="tag">{c.level}</span><span class="tag">{c.language}</span></span>
            <span class="prog"><span class="mono">{!c.enrolled ? `${c.stages_total} stages` : c.stages_passed === c.stages_total ? "✓ complete" : `${c.stages_passed} / ${c.stages_total} stages`}</span>{#if c.enrolled}<span class="meter"><i style:width={(c.stages_total ? (c.stages_passed / c.stages_total) * 100 : 0) + "%"}></i></span>{/if}</span>
            <span class="go" aria-hidden="true">→</span>
          </a>
          <Enrol slug={c.slug} enrolled={c.enrolled} onchange={load} />
          </div>
          {/each}
        </div>
      {:else}<p class="sec dim">No course matches. Try another word.</p>
      {/each}
    </section>
  {:else if !err}<section class="sec"><p class="dim">Loading…</p></section>{/if}
</div>
