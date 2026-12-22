<script lang="ts">
  import { onMount } from "svelte";
  import { api, message } from "../api";
  import type { CourseCard } from "../types";
  let courses = $state<CourseCard[] | null>(null);
  let err = $state("");
  let due = $state<{ course: string; stage: string; n: number; title: string; attempts: number }[]>([]);
  let next = $state<{ course: CourseCard; id: string; n: number; title: string } | null>(null);
  onMount(async () => {
    api("/review").then((r) => { due = r.due; }).catch(() => { due = []; });
    try {
      const list = (await api("/courses")).courses as CourseCard[];
      courses = list;
      const started = list.filter((c) => c.stages_passed > 0 && c.stages_passed < c.stages_total).sort((a, b) => b.stages_passed - a.stages_passed)[0] ?? [...list].sort((a, b) => a.stages_total - b.stages_total)[0]; // nothing started: suggest the shortest course
      if (started) {
        const c = await api(`/courses/${started.slug}`);
        const cur = c.stages.find((s: any) => s.status === "current");
        if (cur) next = { course: started, id: cur.id, n: cur.n, title: cur.title };
      }
    } catch (e) { err = message(e); }
  });
  const total = $derived(courses?.reduce((n, c) => n + c.stages_total, 0) ?? 0);
  const done = $derived(courses?.reduce((n, c) => n + c.stages_passed, 0) ?? 0);
</script>

<div class="page">
  <div class="head">
    <div><h1>Library</h1>{#if courses}<p class="sub mono">{courses.length} courses · {done} of {total} stages passed · everything on this machine</p>{/if}</div>
    <a class="btn btn-secondary" href="#/guide">Open the guide</a>
  </div>
  {#if err}<p class="bad" role="alert">{err}</p>{/if}
  {#if next}
    <section class="resume tx-dots">
      <span class="pill">Continue</span>
      <h2>{next.course.title}</h2>
      <p>Stage {String(next.n).padStart(2, "0")} · {next.title}</p>
      <div class="bar" aria-hidden="true">{#each { length: next.course.stages_total } as _, i}<i class:ok={i < next.course.stages_passed} class:now={i === next.course.stages_passed}></i>{/each}</div>
      <a class="btn btn-primary" href={`#/c/${next.course.slug}/s/${next.id}`}>{next.course.stages_passed ? "Continue" : "Start"} <span aria-hidden="true">→</span></a>
    </section>
  {/if}
  {#if due.length}
    <section class="review" aria-label="Review queue">
      <h3 class="label">Review · {due.length} due</h3>
      <p class="small">These stages took you {due[0].attempts >= 7 ? "many" : "several"} tries a week ago. Explaining one back to Cruxie (type <code>/review</code> in it) locks it in.</p>
      <div class="list">{#each due as d}<a class="row" href={`#/c/${d.course}/s/${d.stage}`}><b class="mono">{String(d.n).padStart(2, "0")}</b><div><h4>{d.title}</h4><p>{d.course} · {d.attempts} tries</p></div><span class="st">review →</span></a>{/each}</div>
    </section>
  {/if}
  {#if courses}
    <h3 class="label">Your courses</h3>
    <div class="cards">
      {#each courses as c}
        {@const pct = c.stages_total ? (c.stages_passed / c.stages_total) * 100 : 0}
        <a class="card" class:complete={c.stages_passed === c.stages_total} href={"#/c/" + c.slug}>
          <div class="row"><span class="tag">{c.language}</span><span class="mono dim">{c.stages_passed === c.stages_total ? "✓ complete" : `${c.stages_passed} / ${c.stages_total}`}</span></div>
          <h3>{c.title}</h3>
          <div class="meter"><i style:width={pct + "%"}></i></div>
          <span class="act">{c.stages_passed === 0 ? "Start" : c.stages_passed === c.stages_total ? "Review" : "Continue"} →</span>
        </a>
      {/each}
    </div>
  {:else if !err}<p class="dim">Loading…</p>{/if}
</div>
