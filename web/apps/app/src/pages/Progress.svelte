<script lang="ts">
  import { onMount } from "svelte";
  import { api, message, enc } from "../api";
  import type { CourseCard } from "../types";
  interface Stats {
    streak: number; best_streak: number; days: string[];
    passed: { course: string; stage: string; title: string; n: number; passed_at: string }[];
    milestones: { title: string; earned: boolean }[]; courses: { course: string; title: string; earned: boolean }[];
  }
  let courses = $state<CourseCard[] | null>(null);
  let stats = $state<Stats | null>(null);
  let err = $state("");
  let note = $state("");
  onMount(async () => {
    try {
      courses = ((await api("/courses")).courses as CourseCard[]).filter((c) => c.enrolled);
      stats = await api("/stats");
    } catch (e) { err = message(e); }
  });
  const total = $derived(courses?.reduce((n, c) => n + c.stages_total, 0) ?? 0);
  const done = $derived(courses?.reduce((n, c) => n + c.stages_passed, 0) ?? 0);
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  // the last 12 weeks, oldest first
  const calendar = $derived(Array.from({ length: 84 }, (_, i) => { const d = new Date(); d.setDate(d.getDate() - 83 + i); return { day: iso(d), on: stats?.days.includes(iso(d)) ?? false }; }));
  const when = (stamp: string) => (stamp ? new Date(stamp).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
  async function badge(slug: string) {
    note = "";
    try {
      const b = await api(`/buildlog/${enc(slug)}`);
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([b.svg], { type: "image/svg+xml" })); a.download = `crux-${slug}.svg`; a.click(); URL.revokeObjectURL(a.href);
    } catch (e) { note = message(e); }
  }
</script>
<div class="page">
  <header class="phead tx-dots"><div><p class="eyebrow">Progress</p><h1>Where you are.</h1>{#if courses}<p class="sub">{courses.length ? `${done} of ${total} stages passed` : "nothing tracked yet"}</p>{/if}</div></header>
  {#if err}<section class="sec"><p class="bad" role="alert">{err}</p></section>
  {:else if courses && stats}
    <div class="stats">
      <div><b>{stats.streak}</b><span>day streak</span></div>
      <div><b>{stats.best_streak}</b><span>best streak</span></div>
      <div><b>{stats.days.length}</b><span>active days</span></div>
    </div>
    <section class="sec"><p class="label">Last 12 weeks</p><div class="cal">{#each calendar as c}<i class:on={c.on} title={c.day}></i>{/each}</div></section>
    <div class="part-h"><span>Badges</span><span>{[...stats.milestones, ...stats.courses].filter((b) => b.earned).length} earned</span></div>
    <section class="sec badges">
      {#each stats.milestones as m}<span class="badge" class:earned={m.earned}>{m.earned ? "✓ " : ""}{m.title}</span>{/each}
      {#each stats.courses as c}
        {#if c.earned}<button type="button" class="badge earned" onclick={() => badge(c.course)}>✓ {c.title} · save</button>
        {:else}<span class="badge">{c.title}</span>{/if}
      {/each}
      {#if note}<p class="bad small" role="alert">{note}</p>{/if}
    </section>
    <div class="part-h"><span>Courses</span><span>{courses.length}</span></div>
    {#if !courses.length}<section class="sec"><p>Tick “I'm working on this” on a course in the <a href="#/">library</a> to track it here.</p></section>{/if}
    <div class="list wide">
      {#each courses as c}
        <a class="row" href={"#/c/" + c.slug}>
          <div><h4>{c.title}</h4><div class="bar" aria-hidden="true">{#each { length: c.stages_total } as _, i}<i class:ok={i < c.stages_passed}></i>{/each}</div></div>
          <span class="mono dim">{c.stages_passed} / {c.stages_total}</span>
        </a>
      {/each}
    </div>
    {#if stats.passed.length}
      <div class="part-h"><span>Passed stages</span><span>{stats.passed.length}</span></div>
      <div class="list wide">{#each stats.passed as p}<a class="row" href={`#/c/${p.course}/s/${p.stage}`}><div><h4>{p.title}</h4><p>{p.course} · stage {p.n}</p></div><span class="mono dim">{when(p.passed_at)}</span></a>{/each}</div>
    {/if}
  {:else}<section class="sec"><p class="dim">Loading…</p></section>{/if}
</div>
